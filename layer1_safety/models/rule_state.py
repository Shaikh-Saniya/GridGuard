"""Per-device, per-rule evaluation state (§7.1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class RuleEvaluationState(str, Enum):
    NORMAL = "NORMAL"
    CANDIDATE = "CANDIDATE"
    ACTIVE = "ACTIVE"
    RECOVERING = "RECOVERING"


@dataclass
class RuleState:
    """Mutable evaluation state for one rule on one device.

    Counters that depend on uninterrupted readings are reset on data gaps,
    missing parameters, invalid parameters and device restarts without a
    verified state restoration (§7.3, §9.1, §10).
    """

    rule_id: str
    device_id: str
    state: RuleEvaluationState = RuleEvaluationState.NORMAL
    candidate_count: int = 0
    candidate_start_ts: datetime | None = None
    # OTI direct-critical tracking: True while every candidate reading is also
    # >= critical activation (§6.4 new-alert rule 2).
    candidate_all_critical: bool = True
    # Peak/trough observed across the candidate sequence; seeded into the alert
    # on confirmation so peak/trough span the whole alert (§12).
    candidate_peak_value: float | None = None
    candidate_peak_at: datetime | None = None
    candidate_trough_value: float | None = None
    candidate_trough_at: datetime | None = None
    recovery_count: int = 0
    escalation_count: int = 0
    downgrade_count: int = 0
    # Severity of the open OTI alert (WARNING or CRITICAL); None for other rules.
    current_severity: str | None = None
    # Per-parameter last valid reading timestamp (used for stale_since, §9.1/§10.1).
    last_valid_ts: datetime | None = None
    # Consecutive received readings with this parameter missing (§10.1).
    consecutive_missing: int = 0
    active_alert_id: str | None = None

    def reset_candidate(self) -> None:
        """Clear the pending activation candidate and its extremes."""

        self.candidate_count = 0
        self.candidate_start_ts = None
        self.candidate_all_critical = True
        self.candidate_peak_value = None
        self.candidate_peak_at = None
        self.candidate_trough_value = None
        self.candidate_trough_at = None

    def reset_transient_counters(self) -> None:
        """Reset counters that must never continue across a discontinuity."""

        self.reset_candidate()
        self.recovery_count = 0
        self.escalation_count = 0
        self.downgrade_count = 0
        if self.state in (RuleEvaluationState.CANDIDATE, RuleEvaluationState.RECOVERING):
            self.state = RuleEvaluationState.ACTIVE if self.active_alert_id else RuleEvaluationState.NORMAL
            if not self.active_alert_id:
                self.current_severity = None

    def reset_to_normal(self) -> None:
        self.state = RuleEvaluationState.NORMAL
        self.reset_transient_counters()
        self.current_severity = None
        self.active_alert_id = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "device_id": self.device_id,
            "state": self.state.value,
            "candidate_count": self.candidate_count,
            "recovery_count": self.recovery_count,
            "escalation_count": self.escalation_count,
            "downgrade_count": self.downgrade_count,
            "current_severity": self.current_severity,
            "last_valid_ts": self.last_valid_ts.isoformat() if self.last_valid_ts else None,
            "consecutive_missing": self.consecutive_missing,
            "active_alert_id": self.active_alert_id,
        }
