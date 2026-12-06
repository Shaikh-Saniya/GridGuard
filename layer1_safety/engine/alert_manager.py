"""Alert lifecycle management (§12).

All transitions are recorded on the alert's history and forwarded to the
engine's structured audit log. Closed alert IDs are never reused.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from ..models.alert import Alert, AlertEvent, AlertStatus
from ..models.device_status import DeviceRuntime
from ..models.rule import RuleDefinition


class AlertManager:
    def __init__(self, audit_hook: Callable[[dict[str, Any]], None] | None = None) -> None:
        self.audit_hook = audit_hook

    # ------------------------------------------------------------------
    def _audit(self, event: str, **fields: Any) -> dict[str, Any]:
        entry = {"event": event, **fields}
        if self.audit_hook is not None:
            self.audit_hook(entry)
        return entry

    def _emit(self, runtime: DeviceRuntime, event: AlertEvent) -> dict[str, Any]:
        payload = event.to_dict()
        self._audit(f"alert_{event.event_type}", **payload)
        return payload

    # ------------------------------------------------------------------
    def create_alert(
        self,
        *,
        runtime: DeviceRuntime,
        rule: RuleDefinition,
        started_at: datetime,
        confirmed_at: datetime,
        severity: str,
        seed_peak: dict[str, Any],
    ) -> Alert:
        alert_id = runtime.next_alert_id(rule.rule_id)
        alert = Alert(
            alert_id=alert_id,
            device_id=runtime.status.device_id,
            rule_id=rule.rule_id,
            rule_name=rule.rule_name,
            parameter=rule.input_parameter,
            status=AlertStatus.ACTIVE,
            initial_severity=severity,
            current_severity=severity,
            started_at=started_at,
            confirmed_at=confirmed_at,
            last_updated_at=confirmed_at,
            peak_value=seed_peak.get("peak_value"),
            peak_at=seed_peak.get("peak_at"),
            trough_value=seed_peak.get("trough_value"),
            trough_at=seed_peak.get("trough_at"),
            configuration_version=rule.configuration_version,
        )
        alert.add_history(
            {
                "event": "created",
                "timestamp_utc": confirmed_at.isoformat(),
                "severity": severity,
                "detail": {"started_at": started_at.isoformat()},
            }
        )
        # Severity history: the creation transition is the first append-only
        # entry; direct CRITICAL creation counts as the first critical episode.
        alert.record_severity(severity, confirmed_at, "created")
        if severity == "critical":
            alert.critical_episode_count = 1
        runtime.alerts[alert_id] = alert
        self._emit(
            runtime,
            AlertEvent(
                event_type="created",
                alert_id=alert_id,
                rule_id=rule.rule_id,
                device_id=runtime.status.device_id,
                severity=severity,
                status=alert.status.value,
                timestamp_utc=confirmed_at,
                reason=f"{rule.activation_count} consecutive activation readings",
            ),
        )
        return alert

    # ------------------------------------------------------------------
    def update_peak_trough(self, runtime: DeviceRuntime, alert_id: str, value: float, ts_utc: datetime) -> None:
        alert = runtime.alerts.get(alert_id)
        if alert is None or not alert.is_open:
            return
        changed = False
        if alert.peak_value is None or value > alert.peak_value:
            alert.peak_value = value
            alert.peak_at = ts_utc
            changed = True
        if alert.trough_value is None or value < alert.trough_value:
            alert.trough_value = value
            alert.trough_at = ts_utc
            changed = True
        if changed:
            alert.last_updated_at = ts_utc

    # ------------------------------------------------------------------
    def escalate_alert(self, *, runtime: DeviceRuntime, alert_id: str, ts_utc: datetime) -> Alert:
        alert = runtime.alerts[alert_id]
        if alert.current_severity != "critical":
            # Idempotent transition: exactly one critical episode per entry into
            # CRITICAL (W→C increments; a repeated call while already CRITICAL
            # must not increment again).
            alert.enter_critical(ts_utc, "escalated_from_warning")
        alert.last_updated_at = ts_utc
        alert.add_history(
            {"event": "escalated", "timestamp_utc": ts_utc.isoformat(), "severity": "critical"}
        )
        self._emit(
            runtime,
            AlertEvent(
                event_type="escalated",
                alert_id=alert_id,
                rule_id=alert.rule_id,
                device_id=alert.device_id,
                severity="critical",
                status=alert.status.value,
                timestamp_utc=ts_utc,
                reason="consecutive readings at or above critical activation",
            ),
        )
        return alert

    def downgrade_alert(self, *, runtime: DeviceRuntime, alert_id: str, ts_utc: datetime) -> Alert:
        alert = runtime.alerts[alert_id]
        # Downgrade is a severity transition (recorded) but never a new
        # critical episode; the severity history stays append-only.
        alert.record_severity("warning", ts_utc, "downgraded_from_critical")
        alert.last_updated_at = ts_utc
        alert.add_history(
            {"event": "downgraded", "timestamp_utc": ts_utc.isoformat(), "severity": "warning"}
        )
        self._emit(
            runtime,
            AlertEvent(
                event_type="downgraded",
                alert_id=alert_id,
                rule_id=alert.rule_id,
                device_id=alert.device_id,
                severity="warning",
                status=alert.status.value,
                timestamp_utc=ts_utc,
                reason="consecutive readings at or below critical downgrade threshold",
            ),
        )
        return alert

    # ------------------------------------------------------------------
    def mark_stale(self, *, runtime: DeviceRuntime, alert_id: str, stale_since: datetime, reason: str, ts_utc: datetime) -> AlertEvent:
        alert = runtime.alerts[alert_id]
        # stale_since is set only once per stale episode (§9.1 item 9).
        if alert.stale_since is None:
            alert.stale_since = stale_since
            alert.stale_reason = reason
        alert.status = AlertStatus.STALE
        alert.last_updated_at = ts_utc
        alert.add_history(
            {
                "event": "marked_stale",
                "timestamp_utc": ts_utc.isoformat(),
                "stale_since": stale_since.isoformat(),
                "reason": reason,
            }
        )
        return self._emit(
            runtime,
            AlertEvent(
                event_type="marked_stale",
                alert_id=alert_id,
                rule_id=alert.rule_id,
                device_id=alert.device_id,
                severity=alert.current_severity,
                status=alert.status.value,
                timestamp_utc=ts_utc,
                reason=reason,
                detail={"stale_since": stale_since.isoformat()},
            ),
        )

    def resume_alert(self, *, runtime: DeviceRuntime, alert_id: str, ts_utc: datetime) -> AlertEvent:
        alert = runtime.alerts[alert_id]
        alert.status = AlertStatus.ACTIVE
        # The stale episode has ended; stale_since is preserved in history.
        alert.stale_since = None
        alert.last_updated_at = ts_utc
        alert.add_history({"event": "resumed", "timestamp_utc": ts_utc.isoformat()})
        return self._emit(
            runtime,
            AlertEvent(
                event_type="resumed",
                alert_id=alert_id,
                rule_id=alert.rule_id,
                device_id=alert.device_id,
                severity=alert.current_severity,
                status=alert.status.value,
                timestamp_utc=ts_utc,
                reason="valid reading resumed before stale timeout",
            ),
        )

    def close_alert(self, *, runtime: DeviceRuntime, alert_id: str, reason: str, ts_utc: datetime) -> Alert:
        alert = runtime.alerts[alert_id]
        alert.status = AlertStatus.CLOSED
        alert.closed_at = ts_utc
        alert.closure_reason = reason
        alert.last_updated_at = ts_utc
        alert.add_history(
            {"event": "closed", "timestamp_utc": ts_utc.isoformat(), "closure_reason": reason}
        )
        self._emit(
            runtime,
            AlertEvent(
                event_type="closed",
                alert_id=alert_id,
                rule_id=alert.rule_id,
                device_id=alert.device_id,
                severity=alert.current_severity,
                status=alert.status.value,
                timestamp_utc=ts_utc,
                reason=reason,
            ),
        )
        return alert

    def administrative_reset(self, *, runtime: DeviceRuntime, alert_id: str, ts_utc: datetime) -> Alert:
        alert = self.close_alert(
            runtime=runtime, alert_id=alert_id, reason="administrative_reset", ts_utc=ts_utc
        )
        alert.add_history({"event": "administrative_reset", "timestamp_utc": ts_utc.isoformat()})
        return alert
