"""Alert lifecycle model (§12)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class AlertStatus(str, Enum):
    ACTIVE = "ACTIVE"
    STALE = "STALE"
    CLOSED = "CLOSED"


CLOSURE_REASONS = ("recovered", "stale_timeout", "administrative_reset")


@dataclass
class Alert:
    """One Layer 1 alert with full traceability."""

    alert_id: str
    device_id: str
    rule_id: str
    rule_name: str
    parameter: str
    status: AlertStatus = AlertStatus.ACTIVE
    initial_severity: str = "warning"
    current_severity: str = "warning"
    started_at: datetime | None = None
    confirmed_at: datetime | None = None
    last_updated_at: datetime | None = None
    closed_at: datetime | None = None
    peak_value: float | None = None
    peak_at: datetime | None = None
    trough_value: float | None = None
    trough_at: datetime | None = None
    stale_since: datetime | None = None
    stale_reason: str | None = None
    closure_reason: str | None = None
    configuration_version: str = "unknown"
    source: str = "layer1"
    history: list[dict[str, Any]] = field(default_factory=list)

    @property
    def is_open(self) -> bool:
        return self.status in (AlertStatus.ACTIVE, AlertStatus.STALE)

    def add_history(self, entry: dict[str, Any]) -> None:
        self.history.append(entry)

    def to_dict(self) -> dict[str, Any]:
        return {
            "alert_id": self.alert_id,
            "device_id": self.device_id,
            "rule_id": self.rule_id,
            "rule_name": self.rule_name,
            "parameter": self.parameter,
            "status": self.status.value,
            "initial_severity": self.initial_severity,
            "current_severity": self.current_severity,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "confirmed_at": self.confirmed_at.isoformat() if self.confirmed_at else None,
            "last_updated_at": self.last_updated_at.isoformat() if self.last_updated_at else None,
            "closed_at": self.closed_at.isoformat() if self.closed_at else None,
            "peak_value": self.peak_value,
            "peak_at": self.peak_at.isoformat() if self.peak_at else None,
            "trough_value": self.trough_value,
            "trough_at": self.trough_at.isoformat() if self.trough_at else None,
            "stale_since": self.stale_since.isoformat() if self.stale_since else None,
            "stale_reason": self.stale_reason,
            "closure_reason": self.closure_reason,
            "configuration_version": self.configuration_version,
            "source": self.source,
            "history": self.history,
        }


@dataclass
class AlertEvent:
    """One alert transition emitted while processing a reading."""

    event_type: str  # created | escalated | downgraded | resumed | marked_stale | closed | ...
    alert_id: str
    rule_id: str
    device_id: str
    severity: str | None = None
    status: str | None = None
    timestamp_utc: datetime | None = None
    reason: str = ""
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_type": self.event_type,
            "alert_id": self.alert_id,
            "rule_id": self.rule_id,
            "device_id": self.device_id,
            "severity": self.severity,
            "status": self.status,
            "timestamp_utc": self.timestamp_utc.isoformat() if self.timestamp_utc else None,
            "reason": self.reason,
            "detail": self.detail,
        }
