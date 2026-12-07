"""Layer 3: Combined Alert Decision Engine.

Consumes actual Layer 1 rule outputs and Layer 2 LSTM Autoencoder outputs without
modifying or retraining the frozen model. Applies separate Layer 3 thresholds
(tau_on, tau_off), entry/exit persistence (n_enter, n_exit), minimum hold,
event merge gap, timestamp-gap resets, and classifies source as:
RULE_BASED | AI_BASED | COMBINED.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Set

from .config import FROZEN_INTERVAL_MINUTES, Layer3Config
from .preprocessing import parse_timestamp


SEVERITY_RANK = {"NORMAL": 0, "WARNING": 1, "HIGH": 2, "CRITICAL": 3}


def _max_severity(a: str, b: str) -> str:
    return a if SEVERITY_RANK.get(a, 0) >= SEVERITY_RANK.get(b, 0) else b


def _escalate_severity(sev: str) -> str:
    if sev == "WARNING":
        return "HIGH"
    if sev == "HIGH":
        return "CRITICAL"
    return sev


@dataclass
class CombinedAlertEvent:
    """Layer 3 unified alert event."""

    case_id: str
    event_id: str
    source: str  # RULE_BASED | AI_BASED | COMBINED
    severity: str
    start: datetime
    confirm: datetime
    end: Optional[datetime] = None
    duration_minutes: float = 0.0
    open: bool = True
    rules_triggered: List[str] = field(default_factory=list)
    max_reconstruction_error: Optional[float] = None
    dominant_signal: Optional[str] = None
    closed_reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_id": self.case_id,
            "event_id": self.event_id,
            "source": self.source,
            "severity": self.severity,
            "start": self.start.isoformat(),
            "confirm": self.confirm.isoformat(),
            "end": self.end.isoformat() if self.end else None,
            "duration_minutes": round(self.duration_minutes, 2),
            "open": self.open,
            "rules_triggered": list(self.rules_triggered),
            "max_reconstruction_error": (
                round(self.max_reconstruction_error, 6)
                if self.max_reconstruction_error is not None
                else None
            ),
            "dominant_signal": self.dominant_signal,
            "closed_reason": self.closed_reason,
        }


class Layer3CombinedEngine:
    """Combined decision engine unifying Layer 1 rule events and Layer 2 AI scores."""

    def __init__(
        self,
        config: Optional[Layer3Config] = None,
        case_id: str = "DEFAULT",
        interval_minutes: int = FROZEN_INTERVAL_MINUTES,
    ) -> None:
        self.config = config or Layer3Config()
        self.case_id = case_id
        self.expected_delta = timedelta(minutes=interval_minutes)
        self._events: List[CombinedAlertEvent] = []
        self._event_seq: int = 0
        self._reset_internal_state()

    def _reset_internal_state(self) -> None:
        self._last_timestamp: Optional[datetime] = None
        self._ai_hysteresis_active: bool = False
        self._enter_hits: int = 0
        self._pending_start: Optional[datetime] = None
        self._pending_rules: Set[str] = set()
        self._pending_seen_rule: bool = False
        self._pending_seen_ai: bool = False
        self._pending_sev: str = "NORMAL"
        self._pending_max_err: Optional[float] = None
        self._pending_dom_sig: Optional[str] = None

        self._active_event: Optional[CombinedAlertEvent] = None
        self._active_seen_rule: bool = False
        self._active_seen_ai: bool = False
        self._hold_steps_elapsed: int = 0
        self._exit_hits: int = 0

        self._last_closed_event: Optional[CombinedAlertEvent] = None
        self._steps_since_last_close: Optional[int] = None

    def reset(self, case_id: Optional[str] = None) -> None:
        if case_id is not None:
            self.case_id = case_id
        self._events = []
        self._event_seq = 0
        self._reset_internal_state()

    def _close_on_gap(self, reason: str) -> None:
        if self._active_event is not None and self._active_event.open:
            close_ts = self._last_timestamp or self._active_event.confirm
            self._active_event.end = close_ts
            self._active_event.duration_minutes = max(
                0.0, (close_ts - self._active_event.start).total_seconds() / 60.0
            )
            self._active_event.open = False
            self._active_event.closed_reason = reason
        self._ai_hysteresis_active = False
        self._enter_hits = 0
        self._pending_start = None
        self._pending_rules.clear()
        self._pending_seen_rule = False
        self._pending_seen_ai = False
        self._pending_sev = "NORMAL"
        self._pending_max_err = None
        self._pending_dom_sig = None
        self._active_event = None
        self._active_seen_rule = False
        self._active_seen_ai = False
        self._hold_steps_elapsed = 0
        self._exit_hits = 0
        # Prevent merging across timestamp gaps
        self._last_closed_event = None
        self._steps_since_last_close = None

    def _classify_source(self, seen_rule: bool, seen_ai: bool) -> str:
        if seen_rule and seen_ai:
            return "COMBINED"
        if seen_rule:
            return "RULE_BASED"
        return "AI_BASED"

    def _ai_severity(self, err: Optional[float]) -> str:
        if err is None or not self._ai_hysteresis_active:
            return "NORMAL"
        if err >= self.config.tau_on * 1.6:
            return "CRITICAL"
        if err >= self.config.tau_on:
            return "HIGH"
        return "WARNING"

    def process_step(
        self,
        timestamp: Any,
        layer1_output: Dict[str, Any],
        layer2_output: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Process synchronized Layer 1 and Layer 2 outputs for one chronological step."""
        ts = parse_timestamp(timestamp)
        if ts is None or not layer1_output.get("valid", True):
            self._close_on_gap("invalid_observation_reset")
            self._last_timestamp = None
            return {
                "valid": False,
                "gap_reset": True,
                "active_alert": None,
                "ai_hysteresis_active": False,
                "newly_opened": None,
                "newly_closed": None,
            }

        gap_reset = False
        if self._last_timestamp is not None:
            delta = ts - self._last_timestamp
            if delta <= timedelta(0) or delta != self.expected_delta:
                self._close_on_gap("timestamp_gap_reset")
                gap_reset = True

        # 1. Update Layer 3 AI hysteresis state using actual Layer 2 reconstruction error
        model_ready = bool(layer2_output.get("model_ready"))
        rec_err: Optional[float] = (
            float(layer2_output["reconstruction_error"])
            if model_ready and layer2_output.get("reconstruction_error") is not None
            else None
        )
        dom_sig: Optional[str] = layer2_output.get("dominant_signal") if model_ready else None

        if not model_ready or rec_err is None:
            self._ai_hysteresis_active = False
        else:
            if not self._ai_hysteresis_active:
                if rec_err >= self.config.tau_on:
                    self._ai_hysteresis_active = True
            else:
                if rec_err <= self.config.tau_off:
                    self._ai_hysteresis_active = False

        # 2. Evaluate Layer 1 active rule presence
        active_rules_list = layer1_output.get("active_rules", [])
        rule_names = {r["rule"] for r in active_rules_list}
        rule_active = len(active_rules_list) > 0 and self.config.allow_rule_only
        ai_active = self._ai_hysteresis_active and self.config.allow_ai_only
        condition_active = rule_active or ai_active

        step_sev = _max_severity(
            layer1_output.get("highest_severity", "NORMAL") if rule_active else "NORMAL",
            self._ai_severity(rec_err) if ai_active else "NORMAL",
        )

        newly_opened: Optional[Dict[str, Any]] = None
        newly_closed: Optional[Dict[str, Any]] = None

        if self._active_event is None and self._steps_since_last_close is not None:
            self._steps_since_last_close += 1

        if self._active_event is None:
            if condition_active:
                if self._enter_hits == 0:
                    self._pending_start = ts
                    self._pending_rules = set(rule_names)
                    self._pending_seen_rule = rule_active
                    self._pending_seen_ai = ai_active
                    self._pending_sev = step_sev
                    self._pending_max_err = rec_err if ai_active else None
                    self._pending_dom_sig = dom_sig if ai_active else None
                else:
                    self._pending_rules.update(rule_names)
                    self._pending_seen_rule = self._pending_seen_rule or rule_active
                    self._pending_seen_ai = self._pending_seen_ai or ai_active
                    self._pending_sev = _max_severity(self._pending_sev, step_sev)
                    if ai_active and rec_err is not None:
                        self._pending_max_err = (
                            rec_err
                            if self._pending_max_err is None
                            else max(self._pending_max_err, rec_err)
                        )
                        self._pending_dom_sig = dom_sig or self._pending_dom_sig
                self._enter_hits += 1

                if self._enter_hits >= max(1, self.config.n_enter):
                    # Check merge gap with last closed event (within same contiguous stream)
                    can_merge = (
                        self._last_closed_event is not None
                        and self._steps_since_last_close is not None
                        and self._steps_since_last_close <= max(0, self.config.merge_gap_steps)
                    )
                    if can_merge and self._last_closed_event is not None:
                        evt = self._last_closed_event
                        evt.open = True
                        evt.end = None
                        evt.closed_reason = ""
                        evt.duration_minutes = max(
                            0.0, (ts - evt.start).total_seconds() / 60.0
                        )
                        merged_rules = set(evt.rules_triggered) | self._pending_rules
                        evt.rules_triggered = sorted(merged_rules)
                        self._active_seen_rule = (
                            evt.source in ("RULE_BASED", "COMBINED") or self._pending_seen_rule
                        )
                        self._active_seen_ai = (
                            evt.source in ("AI_BASED", "COMBINED") or self._pending_seen_ai
                        )
                        evt.source = self._classify_source(
                            self._active_seen_rule, self._active_seen_ai
                        )
                        base_sev = _max_severity(evt.severity, self._pending_sev)
                        if evt.source == "COMBINED" and self.config.escalate_combined_severity:
                            base_sev = _escalate_severity(base_sev)
                        evt.severity = base_sev
                        if self._pending_max_err is not None:
                            evt.max_reconstruction_error = (
                                self._pending_max_err
                                if evt.max_reconstruction_error is None
                                else max(evt.max_reconstruction_error, self._pending_max_err)
                            )
                        if self._pending_dom_sig:
                            evt.dominant_signal = self._pending_dom_sig
                        self._active_event = evt
                        self._last_closed_event = None
                        self._steps_since_last_close = None
                    else:
                        self._event_seq += 1
                        source = self._classify_source(
                            self._pending_seen_rule, self._pending_seen_ai
                        )
                        sev = self._pending_sev
                        if source == "COMBINED" and self.config.escalate_combined_severity:
                            sev = _escalate_severity(sev)
                        start_ts = self._pending_start or ts
                        evt = CombinedAlertEvent(
                            case_id=self.case_id,
                            event_id=f"{self.case_id}-L3-{self._event_seq:04d}",
                            source=source,
                            severity=sev,
                            start=start_ts,
                            confirm=ts,
                            end=None,
                            duration_minutes=max(0.0, (ts - start_ts).total_seconds() / 60.0),
                            open=True,
                            rules_triggered=sorted(self._pending_rules),
                            max_reconstruction_error=self._pending_max_err,
                            dominant_signal=self._pending_dom_sig,
                        )
                        self._events.append(evt)
                        self._active_event = evt
                        self._active_seen_rule = self._pending_seen_rule
                        self._active_seen_ai = self._pending_seen_ai
                        newly_opened = evt.to_dict()

                    self._hold_steps_elapsed = 1
                    self._exit_hits = 0
                    self._enter_hits = 0
                    self._pending_start = None
                    self._pending_rules.clear()
                    self._pending_seen_rule = False
                    self._pending_seen_ai = False
                    self._pending_sev = "NORMAL"
                    self._pending_max_err = None
                    self._pending_dom_sig = None
            else:
                self._enter_hits = 0
                self._pending_start = None
                self._pending_rules.clear()
                self._pending_seen_rule = False
                self._pending_seen_ai = False
                self._pending_sev = "NORMAL"
                self._pending_max_err = None
                self._pending_dom_sig = None
        else:
            evt = self._active_event
            self._hold_steps_elapsed += 1
            evt.duration_minutes = max(0.0, (ts - evt.start).total_seconds() / 60.0)

            if condition_active:
                self._exit_hits = 0
                if rule_active:
                    self._active_seen_rule = True
                    evt.rules_triggered = sorted(set(evt.rules_triggered) | rule_names)
                if ai_active:
                    self._active_seen_ai = True
                    if rec_err is not None:
                        evt.max_reconstruction_error = (
                            rec_err
                            if evt.max_reconstruction_error is None
                            else max(evt.max_reconstruction_error, rec_err)
                        )
                    if dom_sig:
                        evt.dominant_signal = dom_sig

                new_source = self._classify_source(self._active_seen_rule, self._active_seen_ai)
                if new_source != evt.source:
                    evt.source = new_source
                    if new_source == "COMBINED" and self.config.escalate_combined_severity:
                        evt.severity = _escalate_severity(_max_severity(evt.severity, step_sev))
                    else:
                        evt.severity = _max_severity(evt.severity, step_sev)
                else:
                    evt.severity = _max_severity(evt.severity, step_sev)
            else:
                if self._hold_steps_elapsed > self.config.min_hold_steps:
                    self._exit_hits += 1
                    if self._exit_hits >= max(1, self.config.n_exit):
                        evt.end = ts
                        evt.open = False
                        evt.closed_reason = "recovered"
                        newly_closed = evt.to_dict()
                        self._last_closed_event = evt
                        self._steps_since_last_close = 0
                        self._active_event = None
                        self._active_seen_rule = False
                        self._active_seen_ai = False
                        self._hold_steps_elapsed = 0
                        self._exit_hits = 0

        self._last_timestamp = ts

        return {
            "valid": True,
            "timestamp": ts.isoformat(),
            "gap_reset": gap_reset,
            "ai_hysteresis_active": self._ai_hysteresis_active,
            "active_alert": self._active_event.to_dict() if self._active_event else None,
            "newly_opened": newly_opened,
            "newly_closed": newly_closed,
            "current_source": self._active_event.source if self._active_event else "NONE",
            "current_severity": self._active_event.severity if self._active_event else "NORMAL",
        }

    @property
    def events(self) -> List[CombinedAlertEvent]:
        return list(self._events)

    def get_events_dicts(self) -> List[Dict[str, Any]]:
        return [e.to_dict() for e in self._events]
