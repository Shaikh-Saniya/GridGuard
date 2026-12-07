"""Durable Layer 1 repositories (§11): identity, rule state, alerts, pending writes.

``SQLitePersistence.persist_reading`` runs inside a single ``BEGIN IMMEDIATE``
transaction and is idempotent: re-persisting the same (device, timestamp,
payload-hash) identity never duplicates alerts or counter updates.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..models.alert import Alert, AlertStatus
from ..models.device_status import DeviceRuntime, DeviceStatus
from ..models.reading import ParsedReading
from ..models.rule import RuleSet
from ..models.rule_state import RuleEvaluationState, RuleState
from .database import Database


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _from_iso(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


_RULE_STATE_UPSERT = """
INSERT INTO rule_state (
    device_id, rule_id, state, candidate_count, candidate_start_ts,
    candidate_all_critical, candidate_peak_value, candidate_peak_at,
    candidate_trough_value, candidate_trough_at, recovery_count,
    escalation_count, downgrade_count, current_severity, last_valid_ts,
    consecutive_missing, active_alert_id, configuration_version
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(device_id, rule_id) DO UPDATE SET
    state=excluded.state,
    candidate_count=excluded.candidate_count,
    candidate_start_ts=excluded.candidate_start_ts,
    candidate_all_critical=excluded.candidate_all_critical,
    candidate_peak_value=excluded.candidate_peak_value,
    candidate_peak_at=excluded.candidate_peak_at,
    candidate_trough_value=excluded.candidate_trough_value,
    candidate_trough_at=excluded.candidate_trough_at,
    recovery_count=excluded.recovery_count,
    escalation_count=excluded.escalation_count,
    downgrade_count=excluded.downgrade_count,
    current_severity=excluded.current_severity,
    last_valid_ts=excluded.last_valid_ts,
    consecutive_missing=excluded.consecutive_missing,
    active_alert_id=excluded.active_alert_id,
    configuration_version=excluded.configuration_version
"""

_ALERT_UPSERT = """
INSERT INTO alerts (
    alert_id, device_id, rule_id, parameter, status, initial_severity,
    current_severity, started_at, confirmed_at, last_updated_at, closed_at,
    peak_value, peak_at, trough_value, trough_at, stale_since, stale_reason,
    closure_reason, configuration_version, source, history_json,
    severity_history_json, severity_changed_at, max_severity, critical_episode_count
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(alert_id) DO UPDATE SET
    status=excluded.status,
    current_severity=excluded.current_severity,
    last_updated_at=excluded.last_updated_at,
    closed_at=excluded.closed_at,
    peak_value=excluded.peak_value,
    peak_at=excluded.peak_at,
    trough_value=excluded.trough_value,
    trough_at=excluded.trough_at,
    stale_since=excluded.stale_since,
    stale_reason=excluded.stale_reason,
    closure_reason=excluded.closure_reason,
    history_json=excluded.history_json,
    severity_history_json=excluded.severity_history_json,
    severity_changed_at=excluded.severity_changed_at,
    max_severity=excluded.max_severity,
    critical_episode_count=excluded.critical_episode_count
"""


class SQLitePersistence:
    """SQLite-backed persistence implementing the engine's persistence port."""

    def __init__(self, db_path: str | Path, *, busy_timeout_ms: int = 5000) -> None:
        self.db = Database(db_path, busy_timeout_ms=busy_timeout_ms)
        self.db.connect()

    # ------------------------------------------------------------------
    # Idempotent per-reading commit
    # ------------------------------------------------------------------
    def persist_reading(
        self,
        reading: ParsedReading,
        runtime: DeviceRuntime,
        *,
        configuration_version: str,
    ) -> None:
        """Durably record one accepted reading's state changes (§11).

        Raises ``sqlite3.Error`` on failure so the RetryManager can retry.
        Idempotent: a repeated identical identity is a no-op.
        """

        with self.db.transaction() as connection:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO reading_identity (device_id, ts_utc, payload_hash, accepted) "
                "VALUES (?, ?, ?, 1)",
                (reading.device_id, reading.timestamp_utc.isoformat(), reading.payload_hash),
            )
            if cursor.rowcount == 0:
                existing = connection.execute(
                    "SELECT payload_hash FROM reading_identity WHERE device_id = ? AND ts_utc = ?",
                    (reading.device_id, reading.timestamp_utc.isoformat()),
                ).fetchone()
                if existing is None or existing["payload_hash"] != reading.payload_hash:
                    raise sqlite3_integrity_error()
                # Identical identity already durably recorded: idempotent no-op.

            for state in runtime.rule_states.values():
                connection.execute(
                    _RULE_STATE_UPSERT,
                    (
                        reading.device_id,
                        state.rule_id,
                        state.state.value,
                        state.candidate_count,
                        _iso(state.candidate_start_ts),
                        1 if state.candidate_all_critical else 0,
                        state.candidate_peak_value,
                        _iso(state.candidate_peak_at),
                        state.candidate_trough_value,
                        _iso(state.candidate_trough_at),
                        state.recovery_count,
                        state.escalation_count,
                        state.downgrade_count,
                        state.current_severity,
                        _iso(state.last_valid_ts),
                        state.consecutive_missing,
                        state.active_alert_id,
                        configuration_version,
                    ),
                )

            for alert in runtime.alerts.values():
                self._upsert_alert(connection, alert)

    # ------------------------------------------------------------------
    def _upsert_alert(self, connection, alert: Alert) -> None:
        connection.execute(
            _ALERT_UPSERT,
            (
                alert.alert_id,
                alert.device_id,
                alert.rule_id,
                alert.parameter,
                alert.status.value,
                alert.initial_severity,
                alert.current_severity,
                _iso(alert.started_at),
                _iso(alert.confirmed_at),
                _iso(alert.last_updated_at),
                _iso(alert.closed_at),
                alert.peak_value,
                _iso(alert.peak_at),
                alert.trough_value,
                _iso(alert.trough_at),
                _iso(alert.stale_since),
                alert.stale_reason,
                alert.closure_reason,
                alert.configuration_version,
                alert.source,
                json.dumps(alert.history, default=str),
                json.dumps(alert.severity_history, default=str),
                _iso(alert.severity_changed_at),
                alert.max_severity,
                int(alert.critical_episode_count),
            ),
        )

    # ------------------------------------------------------------------
    # Pending writes (§11.2-§11.3)
    # ------------------------------------------------------------------
    def record_pending_write(
        self,
        *,
        device_id: str,
        identity_key: str,
        payload_hash: str,
        snapshot: dict[str, Any],
    ) -> int:
        with self.db.transaction() as connection:
            cursor = connection.execute(
                "INSERT INTO pending_writes (device_id, identity_key, payload_hash, snapshot_json, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    device_id,
                    identity_key,
                    payload_hash,
                    json.dumps(snapshot, default=str),
                    _utcnow(),
                ),
            )
            return int(cursor.lastrowid)

    def load_pending_write(self, device_id: str) -> dict[str, Any] | None:
        rows = self.db.query(
            "SELECT * FROM pending_writes WHERE device_id = ? AND resolved = 0 ORDER BY id DESC LIMIT 1",
            (device_id,),
        )
        if not rows:
            return None
        row = rows[0]
        return {
            "id": row["id"],
            "device_id": row["device_id"],
            "identity_key": row["identity_key"],
            "payload_hash": row["payload_hash"],
            "snapshot": json.loads(row["snapshot_json"]),
        }

    def resolve_pending_write(self, pending_id: int) -> None:
        with self.db.transaction() as connection:
            connection.execute(
                "UPDATE pending_writes SET resolved = 1 WHERE id = ?", (pending_id,)
            )

    # ------------------------------------------------------------------
    # State restoration (§11.5)
    # ------------------------------------------------------------------
    def load_runtime_snapshot(self, rule_set: RuleSet) -> dict[str, Any]:
        """Return persisted devices/rule states/alerts/identities."""

        devices: dict[str, Any] = {}
        for row in self.db.query("SELECT * FROM rule_state"):
            devices.setdefault(row["device_id"], {"rule_states": [], "alerts": [], "identities": []})
            devices[row["device_id"]]["rule_states"].append(dict(row))
        for row in self.db.query("SELECT * FROM alerts ORDER BY started_at"):
            devices.setdefault(row["device_id"], {"rule_states": [], "alerts": [], "identities": []})
            devices[row["device_id"]]["alerts"].append(dict(row))
        for row in self.db.query("SELECT * FROM reading_identity"):
            devices.setdefault(row["device_id"], {"rule_states": [], "alerts": [], "identities": []})
            devices[row["device_id"]]["identities"].append(dict(row))
        return {"configuration_version": rule_set.configuration_version, "devices": devices}

    def record_configuration(self, rule_set: RuleSet) -> None:
        with self.db.transaction() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO config_versions (configuration_version, configuration_hash, created_at) "
                "VALUES (?, ?, ?)",
                (
                    rule_set.configuration_version,
                    rule_set.settings.configuration_hash,
                    _utcnow(),
                ),
            )

    def append_audit(self, entry: dict[str, Any]) -> None:
        try:
            with self.db.transaction() as connection:
                connection.execute(
                    "INSERT INTO audit_log (event_timestamp, event, device_id, rule_id, alert_id, detail_json) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        str(entry.get("timestamp_utc") or entry.get("event_timestamp") or ""),
                        str(entry.get("event", "")),
                        entry.get("device_id"),
                        entry.get("rule_id"),
                        entry.get("alert_id"),
                        json.dumps(entry, default=str),
                    ),
                )
        except Exception:  # noqa: BLE001 - audit must never break processing
            pass


def sqlite3_integrity_error() -> Exception:
    import sqlite3

    return sqlite3.IntegrityError("reading identity conflict during persistence")


def build_runtime_from_snapshot(rule_set: RuleSet, snapshot: dict[str, Any]) -> dict[str, DeviceRuntime]:
    """Rebuild in-memory runtimes from a persisted snapshot (§11.5)."""

    runtimes: dict[str, DeviceRuntime] = {}
    for device_id, data in snapshot.get("devices", {}).items():
        status = DeviceStatus(device_id=device_id)
        runtime = DeviceRuntime(status=status)
        for row in data.get("rule_states", []):
            state = RuleState(rule_id=row["rule_id"], device_id=device_id)
            state.state = RuleEvaluationState(row["state"])
            state.candidate_count = row["candidate_count"]
            state.candidate_start_ts = _from_iso(row["candidate_start_ts"])
            state.candidate_all_critical = bool(row["candidate_all_critical"])
            state.candidate_peak_value = row["candidate_peak_value"]
            state.candidate_peak_at = _from_iso(row["candidate_peak_at"])
            state.candidate_trough_value = row["candidate_trough_value"]
            state.candidate_trough_at = _from_iso(row["candidate_trough_at"])
            state.recovery_count = row["recovery_count"]
            state.escalation_count = row["escalation_count"]
            state.downgrade_count = row["downgrade_count"]
            state.current_severity = row["current_severity"]
            state.last_valid_ts = _from_iso(row["last_valid_ts"])
            state.consecutive_missing = row["consecutive_missing"]
            state.active_alert_id = row["active_alert_id"]
            runtime.rule_states[state.rule_id] = state
        for row in data.get("alerts", []):
            try:
                rule_name = rule_set.by_id(row["rule_id"]).rule_name
            except KeyError:
                rule_name = row["rule_id"]
            alert = Alert(
                alert_id=row["alert_id"],
                device_id=row["device_id"],
                rule_id=row["rule_id"],
                rule_name=rule_name,
                parameter=row["parameter"],
                status=AlertStatus(row["status"]),
                initial_severity=row["initial_severity"],
                current_severity=row["current_severity"],
                started_at=_from_iso(row["started_at"]),
                confirmed_at=_from_iso(row["confirmed_at"]),
                last_updated_at=_from_iso(row["last_updated_at"]),
                closed_at=_from_iso(row["closed_at"]),
                peak_value=row["peak_value"],
                peak_at=_from_iso(row["peak_at"]),
                trough_value=row["trough_value"],
                trough_at=_from_iso(row["trough_at"]),
                stale_since=_from_iso(row["stale_since"]),
                stale_reason=row["stale_reason"],
                closure_reason=row["closure_reason"],
                configuration_version=row["configuration_version"],
                source=row["source"],
                history=json.loads(row["history_json"]),
            )
            # Severity history (Work 1): restored intact after restarts; older
            # databases without the columns keep their defaults.
            try:
                alert.severity_history = json.loads(row["severity_history_json"] or "[]")
                alert.severity_changed_at = _from_iso(row["severity_changed_at"])
                alert.max_severity = row["max_severity"] or "warning"
                alert.critical_episode_count = int(row["critical_episode_count"] or 0)
            except (KeyError, TypeError, ValueError):
                pass
            runtime.alerts[alert.alert_id] = alert
        runtime.alert_sequence = max(
            (
                int(alert_id.rsplit("-", 1)[-1])
                for alert_id in runtime.alerts
                if alert_id.rsplit("-", 1)[-1].isdigit()
            ),
            default=0,
        )
        for row in data.get("identities", []):
            runtime.duplicate_cache[(row["device_id"], row["ts_utc"])] = row["payload_hash"]
        for state in runtime.rule_states.values():
            if state.last_valid_ts is not None:
                runtime.status.last_valid_parameter_ts[
                    rule_set.by_id(state.rule_id).input_parameter
                ] = state.last_valid_ts
        valid_times = [ts for ts in runtime.status.last_valid_parameter_ts.values() if ts]
        runtime.status.last_valid_reading_utc = max(valid_times) if valid_times else None
        runtime.last_accepted_ts = runtime.status.last_valid_reading_utc
        runtimes[device_id] = runtime
    return runtimes
