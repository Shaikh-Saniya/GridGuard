"""Reading schema and per-reading evaluation results."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

PARAMETERS: tuple[str, ...] = (
    "ATI",
    "OTI",
    "OTI_ATI_DIFF",
    "CURRENT_AGG",
    "VOLTAGE_AGG",
)

# Parameter data-quality values (§10). Data quality is kept strictly separate
# from rule evaluation state.
QUALITY_VALID = "VALID"
QUALITY_MISSING = "MISSING"
QUALITY_INVALID = "INVALID"
QUALITY_UNKNOWN = "UNKNOWN"


@dataclass
class ParsedReading:
    """A validated reading with normalized timestamps and quality flags."""

    device_id: str
    source_timestamp_text: str
    source_timestamp: datetime
    timestamp_utc: datetime
    values: dict[str, float | None]
    parameter_quality: dict[str, str]
    payload_hash: str
    timezone_offset_mismatch: bool = False

    def value(self, parameter: str) -> float | None:
        return self.values.get(parameter)


@dataclass
class RuleEvaluation:
    """Outcome of evaluating one rule for one reading."""

    rule_id: str
    parameter: str
    value: float | None
    quality: str
    previous_state: str
    new_state: str
    transition: str
    detail: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ReadingResult:
    """Full result of feeding one reading through the engine."""

    device_id: str
    source_timestamp: str
    timestamp_utc: str
    status: str  # accepted | duplicate_ignored | rejected
    http_status: int  # 200 | 409 | 422
    error_code: str | None = None
    duplicate_ignored: bool = False
    gap_detected: bool = False
    gap_seconds: float | None = None
    evaluations: list[RuleEvaluation] = field(default_factory=list)
    alert_events: list[dict[str, Any]] = field(default_factory=list)
    parameter_quality: dict[str, str] = field(default_factory=dict)
    monitoring_status: str = "HEALTHY"
    persisted: bool | None = None  # set by the persistence layer (Stage 5)
    timezone_offset_mismatch: bool = False
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "source_timestamp": self.source_timestamp,
            "timestamp_utc": self.timestamp_utc,
            "status": self.status,
            "http_status": self.http_status,
            "error_code": self.error_code,
            "duplicate_ignored": self.duplicate_ignored,
            "gap_detected": self.gap_detected,
            "gap_seconds": self.gap_seconds,
            "evaluations": [
                {
                    "rule_id": e.rule_id,
                    "parameter": e.parameter,
                    "value": e.value,
                    "quality": e.quality,
                    "previous_state": e.previous_state,
                    "new_state": e.new_state,
                    "transition": e.transition,
                    "detail": e.detail,
                }
                for e in self.evaluations
            ],
            "alert_events": self.alert_events,
            "parameter_quality": self.parameter_quality,
            "monitoring_status": self.monitoring_status,
            "persisted": self.persisted,
            "timezone_offset_mismatch": self.timezone_offset_mismatch,
            "notes": self.notes,
        }
