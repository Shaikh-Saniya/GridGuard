from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.modules.transformer.layer1_models import (
    Layer1AlertRecord,
    Layer1ConfigurationRecord,
    Layer1ReadingIdentity,
    Layer1RuleStateRecord,
)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _state_payload(state: Any) -> dict[str, Any]:
    return {
        "state": state.state.value,
        "candidate_count": state.candidate_count,
        "candidate_start_ts": _iso(state.candidate_start_ts),
        "candidate_all_critical": state.candidate_all_critical,
        "candidate_peak_value": state.candidate_peak_value,
        "candidate_peak_at": _iso(state.candidate_peak_at),
        "candidate_trough_value": state.candidate_trough_value,
        "candidate_trough_at": _iso(state.candidate_trough_at),
        "recovery_count": state.recovery_count,
        "escalation_count": state.escalation_count,
        "downgrade_count": state.downgrade_count,
        "current_severity": state.current_severity,
        "last_valid_ts": _iso(state.last_valid_ts),
        "consecutive_missing": state.consecutive_missing,
        "active_alert_id": state.active_alert_id,
    }


def _state_snapshot(device_id: str, rule_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {"device_id": device_id, "rule_id": rule_id, **payload}


def _alert_snapshot(alert: dict[str, Any]) -> dict[str, Any]:
    return {
        **alert,
        "started_at": alert.get("started_at"),
        "confirmed_at": alert.get("confirmed_at"),
        "last_updated_at": alert.get("last_updated_at"),
        "closed_at": alert.get("closed_at"),
        "peak_at": alert.get("peak_at"),
        "trough_at": alert.get("trough_at"),
        "stale_since": alert.get("stale_since"),
        "history_json": json.dumps(alert.get("history") or []),
        "severity_history_json": json.dumps(alert.get("severity_history") or []),
        "severity_changed_at": alert.get("severity_changed_at"),
    }


class BackendLayer1Persistence:
    """Layer 1 persistence adapter sharing the backend SQLAlchemy transaction."""

    def __init__(self, db: Session, device_id: str) -> None:
        self.db = db
        self.device_id = device_id

    def record_configuration(self, rule_set: Any) -> None:
        row = self.db.get(Layer1ConfigurationRecord, rule_set.configuration_version)
        if row is None:
            row = Layer1ConfigurationRecord(
                configuration_version=rule_set.configuration_version,
                configuration_hash=rule_set.settings.configuration_hash,
            )
            self.db.add(row)
        elif row.configuration_hash != rule_set.settings.configuration_hash:
            row.configuration_hash = rule_set.settings.configuration_hash

    def load_runtime_snapshot(self, rule_set: Any) -> dict[str, Any]:
        rule_states = self.db.query(Layer1RuleStateRecord).filter(
            Layer1RuleStateRecord.device_id == self.device_id
        ).all()
        alerts = self.db.query(Layer1AlertRecord).filter(
            Layer1AlertRecord.device_id == self.device_id
        ).all()
        identities = self.db.query(Layer1ReadingIdentity).filter(
            Layer1ReadingIdentity.device_id == self.device_id
        ).all()
        return {
            "configuration_version": rule_set.configuration_version,
            "devices": {
                self.device_id: {
                    "rule_states": [
                        _state_snapshot(self.device_id, row.rule_id, dict(row.state))
                        for row in rule_states
                    ],
                    "alerts": [
                        _alert_snapshot(dict(row.alert))
                        for row in alerts
                    ],
                    "identities": [
                        {
                            "device_id": row.device_id,
                            "ts_utc": row.timestamp_utc,
                            "payload_hash": row.payload_hash,
                        }
                        for row in identities
                    ],
                }
            },
        }

    def persist_reading(
        self,
        reading: Any,
        runtime: Any,
        *,
        configuration_version: str,
    ) -> None:
        timestamp_utc = reading.timestamp_utc.isoformat()
        existing = (
            self.db.query(Layer1ReadingIdentity)
            .filter(
                Layer1ReadingIdentity.device_id == reading.device_id,
                Layer1ReadingIdentity.timestamp_utc == timestamp_utc,
            )
            .one_or_none()
        )
        if existing is not None:
            if existing.payload_hash != reading.payload_hash:
                raise ValueError("conflicting Layer 1 reading identity")
            return

        self.db.add(
            Layer1ReadingIdentity(
                device_id=reading.device_id,
                timestamp_utc=timestamp_utc,
                payload_hash=reading.payload_hash,
                reading={
                    "source_timestamp": reading.source_timestamp_text,
                    "values": reading.values,
                    "parameter_quality": reading.parameter_quality,
                    "configuration_version": configuration_version,
                },
            )
        )

        for state in runtime.rule_states.values():
            row = self.db.get(
                Layer1RuleStateRecord,
                {"device_id": reading.device_id, "rule_id": state.rule_id},
            )
            if row is None:
                row = Layer1RuleStateRecord(device_id=reading.device_id, rule_id=state.rule_id)
                self.db.add(row)
            row.state = _state_payload(state)

        for alert in runtime.alerts.values():
            row = self.db.get(Layer1AlertRecord, alert.alert_id)
            if row is None:
                row = Layer1AlertRecord(
                    alert_id=alert.alert_id,
                    device_id=alert.device_id,
                    rule_id=alert.rule_id,
                    alert=alert.to_dict(),
                )
                self.db.add(row)
            else:
                row.alert = alert.to_dict()

        self.db.flush()

    def load_pending_write(self, device_id: str) -> None:
        return None

    def record_pending_write(self, **_: Any) -> None:
        return None

    def resolve_pending_write(self, pending_id: int) -> None:
        return None

    def append_audit(self, entry: dict[str, Any]) -> None:
        return None
