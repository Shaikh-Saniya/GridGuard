"""Per-device runtime: monitoring health, quality counters and rule states."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .alert import Alert
from .rule_state import RuleState

MONITORING_HEALTHY = "HEALTHY"
MONITORING_DEGRADED = "DEGRADED"
MONITORING_FAILED = "MONITORING_FAILED"


@dataclass
class DeviceStatus:
    """Data-quality and monitoring health for one device (§10, §13)."""

    device_id: str
    monitoring_status: str = MONITORING_HEALTHY
    data_quality: str = "VALID"
    last_valid_reading_utc: datetime | None = None
    parameter_quality: dict[str, str] = field(default_factory=dict)
    missing_counts: dict[str, int] = field(default_factory=dict)
    last_valid_parameter_ts: dict[str, datetime | None] = field(default_factory=dict)
    pending_write: bool = False
    pending_write_since: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "monitoring_status": self.monitoring_status,
            "data_quality": self.data_quality,
            "last_valid_reading_utc": self.last_valid_reading_utc.isoformat()
            if self.last_valid_reading_utc
            else None,
            "parameter_quality": dict(self.parameter_quality),
            "missing_counts": dict(self.missing_counts),
            "last_valid_parameter_ts": {
                key: value.isoformat() if value else None
                for key, value in self.last_valid_parameter_ts.items()
            },
            "pending_write": self.pending_write,
        }


@dataclass
class DeviceRuntime:
    """Everything Layer 1 keeps per device, fully isolated from other devices."""

    status: DeviceStatus
    rule_states: dict[str, RuleState] = field(default_factory=dict)
    alerts: dict[str, Alert] = field(default_factory=dict)
    duplicate_cache: dict[tuple[str, str], str] = field(default_factory=dict)
    last_accepted_ts: datetime | None = None
    alert_sequence: int = 0

    def next_alert_id(self, rule_id: str) -> str:
        """Unique, never-reused alert id (§12)."""

        self.alert_sequence += 1
        return f"L1-{rule_id}-{self.status.device_id}-{self.alert_sequence:06d}"
