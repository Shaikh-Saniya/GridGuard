"""Layer 1: Independent Rule-Based Detection Engine.

Implements 6 configurable operational rules with ON/OFF hysteresis, persistence counters,
minimum hold duration, recovery confirmation, and timestamp-gap resets.
Operates completely independently of Layer 2 AI inference.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from .config import FROZEN_INTERVAL_MINUTES, Layer1Config, RuleThresholdConfig
from .preprocessing import parse_timestamp, validate_numeric


RULE_METADATA: Dict[str, Dict[str, str]] = {
    "ambient_warning": {"label": "Ambient Temperature Warning", "metric": "ambient", "unit": "°C"},
    "ambient_critical": {"label": "Ambient Temperature Critical", "metric": "ambient", "unit": "°C"},
    "current_overload": {"label": "Current Overload", "metric": "current", "unit": "A"},
    "current_critical": {"label": "Critical Current", "metric": "current", "unit": "A"},
    "voltage_low": {"label": "Low Voltage", "metric": "voltage", "unit": "V"},
    "voltage_high": {"label": "High Voltage", "metric": "voltage", "unit": "V"},
}


@dataclass
class RuleEvent:
    """Single confirmed Layer 1 rule event (open or recovered)."""

    case_id: str
    rule: str
    severity: str
    first_hit: datetime
    confirm: datetime
    end: Optional[datetime] = None
    duration_minutes: float = 0.0
    open: bool = True
    peak_value: float = 0.0
    closed_reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_id": self.case_id,
            "rule": self.rule,
            "rule_label": RULE_METADATA[self.rule]["label"],
            "severity": self.severity,
            "first_hit": self.first_hit.isoformat(),
            "confirm": self.confirm.isoformat(),
            "end": self.end.isoformat() if self.end else None,
            "duration_minutes": round(self.duration_minutes, 2),
            "open": self.open,
            "peak_value": round(self.peak_value, 3),
            "closed_reason": self.closed_reason,
        }


@dataclass
class _RuleState:
    """Internal state machine per rule."""

    pending_hits: int = 0
    pending_first_hit: Optional[datetime] = None
    pending_peak: Optional[float] = None
    active_event: Optional[RuleEvent] = None
    hold_steps_elapsed: int = 0
    recovery_hits: int = 0


class Layer1RuleDetector:
    """Stateful Layer 1 rule detector with hysteresis, persistence, hold, and gap resets."""

    def __init__(
        self,
        config: Optional[Layer1Config] = None,
        case_id: str = "DEFAULT",
        interval_minutes: int = FROZEN_INTERVAL_MINUTES,
    ) -> None:
        self.config = config or Layer1Config()
        self.case_id = case_id
        self.expected_delta = timedelta(minutes=interval_minutes)
        self._last_timestamp: Optional[datetime] = None
        self._states: Dict[str, _RuleState] = {name: _RuleState() for name in RULE_METADATA}
        self._events: List[RuleEvent] = []

    def reset(self, case_id: Optional[str] = None) -> None:
        """Reset all rule states, counters, and history for a fresh replay/case."""
        if case_id is not None:
            self.case_id = case_id
        self._last_timestamp = None
        self._states = {name: _RuleState() for name in RULE_METADATA}
        self._events = []

    def _rule_configs(self) -> Dict[str, RuleThresholdConfig]:
        return {
            "ambient_warning": self.config.ambient_warning,
            "ambient_critical": self.config.ambient_critical,
            "current_overload": self.config.current_overload,
            "current_critical": self.config.current_critical,
            "voltage_low": self.config.voltage_low,
            "voltage_high": self.config.voltage_high,
        }

    @staticmethod
    def _is_on(value: float, cfg: RuleThresholdConfig) -> bool:
        if cfg.direction == "low":
            return value <= cfg.on_threshold
        return value >= cfg.on_threshold

    @staticmethod
    def _is_off(value: float, cfg: RuleThresholdConfig) -> bool:
        if cfg.direction == "low":
            return value >= cfg.off_threshold
        return value <= cfg.off_threshold

    def _close_all_on_gap(self, reason: str) -> None:
        """Close open events at last valid timestamp and clear transient counters on gap."""
        for name, st in self._states.items():
            if st.active_event is not None and st.active_event.open:
                close_ts = self._last_timestamp or st.active_event.confirm
                st.active_event.end = close_ts
                st.active_event.duration_minutes = max(
                    0.0, (close_ts - st.active_event.first_hit).total_seconds() / 60.0
                )
                st.active_event.open = False
                st.active_event.closed_reason = reason
            st.pending_hits = 0
            st.pending_first_hit = None
            st.pending_peak = None
            st.active_event = None
            st.hold_steps_elapsed = 0
            st.recovery_hits = 0

    def process_observation(
        self, timestamp: Any, ambient: Any, current: Any, voltage: Any
    ) -> Dict[str, Any]:
        """Evaluate one observation across all 6 independent Layer 1 rules."""
        ts = parse_timestamp(timestamp)
        amb = validate_numeric(ambient)
        cur = validate_numeric(current)
        volt = validate_numeric(voltage)

        if ts is None or amb is None or cur is None or volt is None:
            self._close_all_on_gap("invalid_observation_reset")
            self._last_timestamp = None
            return {
                "valid": False,
                "gap_reset": True,
                "active_rules": [],
                "newly_confirmed": [],
                "newly_recovered": [],
                "highest_severity": "NORMAL",
            }

        gap_reset = False
        if self._last_timestamp is not None:
            delta = ts - self._last_timestamp
            if delta <= timedelta(0) or delta != self.expected_delta:
                self._close_all_on_gap("timestamp_gap_reset")
                gap_reset = True

        values = {
            "ambient_warning": amb,
            "ambient_critical": amb,
            "current_overload": cur,
            "current_critical": cur,
            "voltage_low": volt,
            "voltage_high": volt,
        }

        newly_confirmed: List[Dict[str, Any]] = []
        newly_recovered: List[Dict[str, Any]] = []
        active_rules: List[Dict[str, Any]] = []
        configs = self._rule_configs()

        for rule_name, cfg in configs.items():
            st = self._states[rule_name]
            val = values[rule_name]

            if not cfg.enabled:
                if st.active_event is not None and st.active_event.open:
                    st.active_event.end = ts
                    st.active_event.duration_minutes = max(
                        0.0, (ts - st.active_event.first_hit).total_seconds() / 60.0
                    )
                    st.active_event.open = False
                    st.active_event.closed_reason = "rule_disabled"
                    newly_recovered.append(st.active_event.to_dict())
                st.pending_hits = 0
                st.pending_first_hit = None
                st.pending_peak = None
                st.active_event = None
                st.hold_steps_elapsed = 0
                st.recovery_hits = 0
                continue

            is_on = self._is_on(val, cfg)
            is_off = self._is_off(val, cfg)

            if st.active_event is None:
                # Inactive state: evaluate persistence towards confirmation
                if is_on:
                    if st.pending_hits == 0:
                        st.pending_first_hit = ts
                        st.pending_peak = val
                    else:
                        if cfg.direction == "low":
                            st.pending_peak = min(st.pending_peak, val)  # type: ignore[arg-type]
                        else:
                            st.pending_peak = max(st.pending_peak, val)  # type: ignore[arg-type]
                    st.pending_hits += 1

                    if st.pending_hits >= max(1, cfg.persistence_steps):
                        evt = RuleEvent(
                            case_id=self.case_id,
                            rule=rule_name,
                            severity=cfg.severity,
                            first_hit=st.pending_first_hit or ts,
                            confirm=ts,
                            end=None,
                            duration_minutes=max(
                                0.0, (ts - (st.pending_first_hit or ts)).total_seconds() / 60.0
                            ),
                            open=True,
                            peak_value=float(st.pending_peak if st.pending_peak is not None else val),
                        )
                        st.active_event = evt
                        st.hold_steps_elapsed = 1
                        st.recovery_hits = 0
                        st.pending_hits = 0
                        st.pending_first_hit = None
                        st.pending_peak = None
                        self._events.append(evt)
                        newly_confirmed.append(evt.to_dict())
                else:
                    # Condition dropped before reaching persistence_steps -> reset pending counter
                    st.pending_hits = 0
                    st.pending_first_hit = None
                    st.pending_peak = None
            else:
                # Active event state: update peak, duration, hold, and recovery
                evt = st.active_event
                if cfg.direction == "low":
                    evt.peak_value = min(evt.peak_value, val)
                else:
                    evt.peak_value = max(evt.peak_value, val)
                evt.duration_minutes = max(0.0, (ts - evt.first_hit).total_seconds() / 60.0)
                st.hold_steps_elapsed += 1

                if is_off and st.hold_steps_elapsed > cfg.min_hold_steps:
                    st.recovery_hits += 1
                    if st.recovery_hits >= max(1, cfg.recovery_steps):
                        evt.end = ts
                        evt.open = False
                        evt.closed_reason = "recovered"
                        newly_recovered.append(evt.to_dict())
                        st.active_event = None
                        st.hold_steps_elapsed = 0
                        st.recovery_hits = 0
                else:
                    # Hysteresis band or still inside min_hold: reset recovery counter
                    st.recovery_hits = 0

            if st.active_event is not None and st.active_event.open:
                active_rules.append(
                    {
                        "rule": rule_name,
                        "rule_label": RULE_METADATA[rule_name]["label"],
                        "severity": cfg.severity,
                        "value": round(val, 3),
                        "on_threshold": cfg.on_threshold,
                        "off_threshold": cfg.off_threshold,
                        "hold_steps_elapsed": st.hold_steps_elapsed,
                        "recovery_hits": st.recovery_hits,
                        "event": st.active_event.to_dict(),
                    }
                )

        self._last_timestamp = ts

        sev_order = {"NORMAL": 0, "WARNING": 1, "HIGH": 2, "CRITICAL": 3}
        highest_sev = "NORMAL"
        for ar in active_rules:
            if sev_order.get(ar["severity"], 0) > sev_order[highest_sev]:
                highest_sev = ar["severity"]

        pending_rules = [
            {
                "rule": name,
                "pending_hits": st.pending_hits,
                "required_hits": configs[name].persistence_steps,
            }
            for name, st in self._states.items()
            if st.pending_hits > 0
        ]

        return {
            "valid": True,
            "timestamp": ts.isoformat(),
            "gap_reset": gap_reset,
            "active_rules": active_rules,
            "pending_rules": pending_rules,
            "newly_confirmed": newly_confirmed,
            "newly_recovered": newly_recovered,
            "highest_severity": highest_sev,
            "has_active_rule": len(active_rules) > 0,
        }

    @property
    def events(self) -> List[RuleEvent]:
        return list(self._events)

    def get_events_dicts(self) -> List[Dict[str, Any]]:
        return [e.to_dict() for e in self._events]
