"""The Layer 1 safety engine (§2, §7-§10).

Orchestrates validation, duplicate/ordering protection, gap and stale
handling, per-device/per-rule state, missing and invalid parameter handling,
and structured audit logging. The engine is directly importable so the API and
the CSV replay adapter use the exact same code path.

Persistence is layered on top of this engine in Stage 5; the engine itself
keeps authoritative in-memory state and produces results with a ``persisted``
field the persistence layer fills in.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from ..models.alert import AlertStatus
from ..models.device_status import (
    MONITORING_DEGRADED,
    MONITORING_FAILED,
    MONITORING_HEALTHY,
    DeviceRuntime,
    DeviceStatus,
)
from ..models.reading import (
    QUALITY_INVALID,
    QUALITY_MISSING,
    QUALITY_UNKNOWN,
    QUALITY_VALID,
    ParsedReading,
    ReadingResult,
    RuleEvaluation,
)
from ..models.rule import RuleSet
from ..models.rule_state import RuleState
from ..persistence.repositories import build_runtime_from_snapshot
from ..persistence.retry_manager import PersistenceExhaustedError, RetryManager
from .alert_manager import AlertManager
from .state_machine import process_oti_rule, process_ordinary_rule
from .stale_manager import finalize_replay, handle_gap_for_device, sweep_silent_devices
from .validator import ConflictError, ValidationError, validate_payload


class SafetyEngine:
    """Independent rule-based safety monitoring engine.

    ``persistence`` is optional (Stage 5): when provided, every accepted
    reading is committed inside a bounded-retry transaction; failed or pending
    persistence surfaces as HTTP 503 / DEGRADED / MONITORING_FAILED and never
    as successful storage (§11).
    """

    def __init__(
        self,
        rule_set: RuleSet,
        *,
        persistence=None,
        retry_manager: RetryManager | None = None,
        persist_audit: bool = False,
        audit_hook=None,
    ) -> None:
        self.rule_set = rule_set
        self.settings = rule_set.settings
        self.persistence = persistence
        self.persist_audit = bool(persist_audit)
        self.retry_manager = retry_manager or RetryManager(
            max_attempts=int(self.settings.persistence.get("max_attempts", 5)),
            window_seconds=float(self.settings.persistence.get("retry_window_seconds", 60)),
        )
        self.runtimes: dict[str, DeviceRuntime] = {}
        self.audit: list[dict[str, Any]] = []
        self.alert_manager = AlertManager(audit_hook=self._write_audit)
        self._external_audit_hook = audit_hook
        self._write_audit(
            {
                "event": "configuration_loaded",
                "configuration_version": self.rule_set.configuration_version,
                "configuration_hash": self.settings.configuration_hash,
                "rule_count": len(self.rule_set.rules),
            }
        )
        if self.persistence is not None:
            self._restore_from_persistence()

    # ------------------------------------------------------------------
    # Audit trail (§19)
    # ------------------------------------------------------------------
    def _write_audit(self, entry: dict[str, Any]) -> None:
        record = {
            "configuration_version": self.rule_set.configuration_version,
            **entry,
        }
        self.audit.append(record)
        if self._external_audit_hook is not None:
            self._external_audit_hook(record)
        if self.persistence is not None and self.persist_audit:
            self.persistence.append_audit(record)

    # ------------------------------------------------------------------
    # Persistence integration (§11)
    # ------------------------------------------------------------------
    def _restore_from_persistence(self) -> None:
        try:
            self.persistence.record_configuration(self.rule_set)
            snapshot = self.persistence.load_runtime_snapshot(self.rule_set)
            restored = build_runtime_from_snapshot(self.rule_set, snapshot)
            # §11.5: uncertain state after restart is never reported as NORMAL.
            for device_id, runtime in restored.items():
                try:
                    pending = self.persistence.load_pending_write(device_id)
                except Exception:  # noqa: BLE001
                    pending = None
                if pending is not None:
                    runtime.status.pending_write = True
                    runtime.status.monitoring_status = MONITORING_DEGRADED
            self.runtimes.update(restored)
            self._write_audit(
                {
                    "event": "state_restored",
                    "detail": {"devices": sorted(restored)},
                }
            )
        except Exception as exc:  # noqa: BLE001 - startup must not claim durable state
            self._write_audit(
                {
                    "event": "persistence_unavailable_at_startup",
                    "reason": f"{type(exc).__name__}: {exc}",
                }
            )

    def _persist_reading(
        self, raw: dict[str, Any], reading: ParsedReading, runtime: DeviceRuntime
    ) -> bool:
        try:
            self.retry_manager.execute(
                lambda: self.persistence.persist_reading(
                    reading,
                    runtime,
                    configuration_version=self.rule_set.configuration_version,
                )
            )
        except PersistenceExhaustedError as exc:
            runtime.status.monitoring_status = MONITORING_FAILED
            runtime.status.pending_write = True
            try:
                self.persistence.record_pending_write(
                    device_id=reading.device_id,
                    identity_key=reading.timestamp_utc.isoformat(),
                    payload_hash=reading.payload_hash,
                    # Store the raw input so reconciliation can re-validate and
                    # re-persist exactly this reading (§11.2 item 3).
                    snapshot={"reading": json.loads(json.dumps(raw, default=str))},
                )
            except Exception:  # noqa: BLE001 - in-memory failure status must stand alone
                pass
            self._write_audit(
                {
                    "event": "persistence_failed",
                    "device_id": reading.device_id,
                    "reason": str(exc),
                    "monitoring_status": MONITORING_FAILED,
                }
            )
            return False
        runtime.status.pending_write = False
        if runtime.status.monitoring_status in (MONITORING_FAILED, MONITORING_DEGRADED):
            runtime.status.monitoring_status = MONITORING_HEALTHY
            self._write_audit(
                {
                    "event": "monitoring_restored",
                    "device_id": reading.device_id,
                }
            )
        return True

    def recover_device(self, device_id: str) -> dict[str, Any]:
        """Reconcile a pending write before resuming a device (§11.5)."""

        runtime = self.runtimes.get(device_id)
        if runtime is None:
            return {"device_id": device_id, "recovered": False, "reason": "unknown_device"}
        pending = None
        if self.persistence is not None:
            try:
                pending = self.persistence.load_pending_write(device_id)
            except Exception as exc:  # noqa: BLE001
                pending = None
                self._write_audit(
                    {
                        "event": "persistence_unavailable_during_recovery",
                        "device_id": device_id,
                        "reason": str(exc),
                    }
                )
        if pending is None:
            # Nothing reconcilable: never silently resume from an uncertain state.
            return {
                "device_id": device_id,
                "recovered": False,
                "monitoring_status": runtime.status.monitoring_status,
                "reason": "no_pending_write_could_be_reconciled",
            }
        raw_reading = pending["snapshot"].get("reading")
        try:
            reading = validate_payload(raw_reading, self.settings)
            self.retry_manager.execute(
                lambda: self.persistence.persist_reading(
                    reading,
                    runtime,
                    configuration_version=self.rule_set.configuration_version,
                )
            )
            self.persistence.resolve_pending_write(pending["id"])
        except Exception as exc:  # noqa: BLE001
            self._write_audit(
                {
                    "event": "reconciliation_failed",
                    "device_id": device_id,
                    "reason": str(exc),
                }
            )
            return {
                "device_id": device_id,
                "recovered": False,
                "monitoring_status": runtime.status.monitoring_status,
                "reason": "reconciliation_failed",
            }
        runtime.status.pending_write = False
        runtime.status.monitoring_status = MONITORING_HEALTHY
        self._write_audit({"event": "monitoring_restored", "device_id": device_id})
        return {
            "device_id": device_id,
            "recovered": True,
            "monitoring_status": runtime.status.monitoring_status,
            "pending_write_id": pending["id"],
        }

    # ------------------------------------------------------------------
    def _runtime(self, device_id: str) -> DeviceRuntime:
        runtime = self.runtimes.get(device_id)
        if runtime is None:
            status = DeviceStatus(
                device_id=device_id,
                parameter_quality={parameter: "UNKNOWN" for parameter in self._parameters()},
                missing_counts={parameter: 0 for parameter in self._parameters()},
                last_valid_parameter_ts={parameter: None for parameter in self._parameters()},
            )
            runtime = DeviceRuntime(status=status)
            self.runtimes[device_id] = runtime
        for rule in self.rule_set.rules:
            if rule.rule_id not in runtime.rule_states:
                runtime.rule_states[rule.rule_id] = RuleState(rule_id=rule.rule_id, device_id=device_id)
        return runtime

    def _parameters(self) -> tuple[str, ...]:
        return tuple({rule.input_parameter for rule in self.rule_set.rules})

    # ------------------------------------------------------------------
    # Reading pipeline
    # ------------------------------------------------------------------
    def process_reading(self, raw: Any) -> ReadingResult:
        """Validate and evaluate one reading. Never raises for rejected input."""

        try:
            reading = validate_payload(raw, self.settings)
        except ValidationError as exc:
            self._write_audit(
                {
                    "event": "reading_rejected",
                    "reason": exc.error_code,
                    "detail": str(exc),
                    "device_id": raw.get("device_id") if isinstance(raw, dict) else None,
                }
            )
            return ReadingResult(
                device_id=str(raw.get("device_id", "")) if isinstance(raw, dict) else "",
                source_timestamp=str(raw.get("timestamp", "")) if isinstance(raw, dict) else "",
                timestamp_utc="",
                status="rejected",
                http_status=exc.http_status,
                error_code=exc.error_code,
                monitoring_status=MONITORING_HEALTHY,
            )

        runtime = self._runtime(reading.device_id)
        identity_key = reading.timestamp_utc.isoformat()
        timestamp_iso = reading.timestamp_utc.isoformat()

        # A device with an unresolved pending write or exhausted retries must
        # not consume further readings (§11.3, §11.4).
        if runtime.status.monitoring_status == MONITORING_FAILED:
            return self._block_reading(reading, "device_monitoring_failed")
        if runtime.status.pending_write:
            return self._block_reading(reading, "device_write_pending")

        # Identical duplicate vs conflicting duplicate (§8.3).
        cache_key = (reading.device_id, identity_key)
        cached_hash = runtime.duplicate_cache.get(cache_key)
        if cached_hash is not None:
            if cached_hash == reading.payload_hash:
                self._write_audit(
                    {
                        "event": "duplicate_ignored",
                        "device_id": reading.device_id,
                        "timestamp_utc": timestamp_iso,
                        "reason": "identical_reading_identity",
                    }
                )
                return ReadingResult(
                    device_id=reading.device_id,
                    source_timestamp=reading.source_timestamp_text,
                    timestamp_utc=timestamp_iso,
                    status="duplicate_ignored",
                    http_status=200,
                    duplicate_ignored=True,
                    monitoring_status=runtime.status.monitoring_status,
                    timezone_offset_mismatch=reading.timezone_offset_mismatch,
                )
            self._write_audit(
                {
                    "event": "reading_rejected",
                    "device_id": reading.device_id,
                    "timestamp_utc": timestamp_iso,
                    "reason": "conflicting_duplicate",
                }
            )
            return ReadingResult(
                device_id=reading.device_id,
                source_timestamp=reading.source_timestamp_text,
                timestamp_utc=timestamp_iso,
                status="rejected",
                http_status=409,
                error_code="conflicting_duplicate",
                monitoring_status=runtime.status.monitoring_status,
                timezone_offset_mismatch=reading.timezone_offset_mismatch,
            )

        # Out-of-order and too-close protection (§8.2, §8.3).
        try:
            self._check_ordering(runtime, reading)
        except ConflictError as exc:
            self._write_audit(
                {
                    "event": "reading_rejected",
                    "device_id": reading.device_id,
                    "timestamp_utc": timestamp_iso,
                    "reason": exc.error_code,
                    "detail": str(exc),
                }
            )
            return ReadingResult(
                device_id=reading.device_id,
                source_timestamp=reading.source_timestamp_text,
                timestamp_utc=timestamp_iso,
                status="rejected",
                http_status=exc.http_status,
                error_code=exc.error_code,
                monitoring_status=runtime.status.monitoring_status,
                timezone_offset_mismatch=reading.timezone_offset_mismatch,
            )

        # Data-gap detection (§9.1) before evaluating the new reading.
        gap_seconds: float | None = None
        if runtime.last_accepted_ts is not None:
            delta = (reading.timestamp_utc - runtime.last_accepted_ts).total_seconds()
            if delta > self.settings.interval_max_seconds:
                gap_seconds = delta
                self._write_audit(
                    {
                        "event": "timestamp_gap_detected",
                        "device_id": reading.device_id,
                        "timestamp_utc": timestamp_iso,
                        "gap_seconds": gap_seconds,
                    }
                )

        alert_events: list[dict[str, Any]] = []
        evaluations: list[RuleEvaluation] = []
        notes: list[str] = []

        if gap_seconds is not None:
            alert_events.extend(
                handle_gap_for_device(
                    runtime=runtime,
                    rules=list(self.rule_set.rules),
                    settings=self.settings,
                    manager=self.alert_manager,
                    reading_ts_utc=reading.timestamp_utc,
                )
            )

        for rule in self.rule_set.rules:
            if not rule.enabled:
                continue
            state = runtime.rule_states[rule.rule_id]
            parameter = rule.input_parameter
            quality = reading.parameter_quality.get(parameter, QUALITY_MISSING)
            value = reading.values.get(parameter)
            previous_state = state.state.value

            if quality == QUALITY_MISSING:
                # §10.1: reset the candidate, do not touch recovery counters,
                # preserve the existing active alert, count consecutive missing.
                state.consecutive_missing += 1
                if state.active_alert_id is None and state.state.value == "CANDIDATE":
                    state.reset_candidate()
                    from ..models.rule_state import RuleEvaluationState

                    state.state = RuleEvaluationState.NORMAL
                else:
                    state.reset_candidate()
                if state.active_alert_id:
                    alert = runtime.alerts.get(state.active_alert_id)
                    if (
                        alert is not None
                        and alert.is_open
                        and alert.status is AlertStatus.ACTIVE
                        and state.consecutive_missing >= self.settings.missing_readings_to_stale
                    ):
                        alert_events.append(
                            self.alert_manager.mark_stale(
                                runtime=runtime,
                                alert_id=alert.alert_id,
                                stale_since=state.last_valid_ts or runtime.status.last_valid_reading_utc,
                                reason="parameter_unavailable",
                                ts_utc=reading.timestamp_utc,
                            )
                        )
                evaluations.append(
                    RuleEvaluation(
                        rule_id=rule.rule_id,
                        parameter=parameter,
                        value=None,
                        quality=quality,
                        previous_state=previous_state,
                        new_state=state.state.value,
                        transition="missing_parameter",
                        detail=f"consecutive_missing={state.consecutive_missing}",
                    )
                )
                self._write_audit(
                    {
                        "event": "missing_parameter_detected",
                        "device_id": reading.device_id,
                        "rule_id": rule.rule_id,
                        "timestamp_utc": timestamp_iso,
                        "consecutive_missing": state.consecutive_missing,
                    }
                )
                continue

            if quality == QUALITY_INVALID:
                # §10.2: do not evaluate this rule; other parameters continue.
                evaluations.append(
                    RuleEvaluation(
                        rule_id=rule.rule_id,
                        parameter=parameter,
                        value=value,
                        quality=quality,
                        previous_state=previous_state,
                        new_state=state.state.value,
                        transition="parameter_invalid",
                        detail="supplied OTI_ATI_DIFF conflicts with OTI - ATI beyond tolerance",
                    )
                )
                self._write_audit(
                    {
                        "event": "invalid_parameter_detected",
                        "device_id": reading.device_id,
                        "rule_id": rule.rule_id,
                        "timestamp_utc": timestamp_iso,
                        "reason": "derived_difference_conflict",
                    }
                )
                continue

            if quality == QUALITY_UNKNOWN:
                evaluations.append(
                    RuleEvaluation(
                        rule_id=rule.rule_id,
                        parameter=parameter,
                        value=value,
                        quality=quality,
                        previous_state=previous_state,
                        new_state=state.state.value,
                        transition="derived_diff_unknown",
                        detail="ATI or OTI missing; derived difference cannot be validated",
                    )
                )
                continue

            # Valid parameter value.
            state.consecutive_missing = 0
            state.last_valid_ts = reading.timestamp_utc
            runtime.status.last_valid_parameter_ts[parameter] = reading.timestamp_utc

            alert = runtime.alerts.get(state.active_alert_id) if state.active_alert_id else None
            if alert is not None and alert.status is AlertStatus.STALE:
                # §9.3: resume before the timeout; counters were reset at the gap.
                alert_events.append(
                    self.alert_manager.resume_alert(
                        runtime=runtime, alert_id=alert.alert_id, ts_utc=reading.timestamp_utc
                    )
                )

            if rule.rule_type == "upper_with_critical_tier":
                transition = process_oti_rule(
                    rule,
                    state,
                    value,
                    reading.timestamp_utc,
                    self.alert_manager,
                    runtime,
                )
            else:
                transition = process_ordinary_rule(
                    rule,
                    state,
                    value,
                    reading.timestamp_utc,
                    self.alert_manager,
                    runtime,
                )

            if state.active_alert_id:
                self.alert_manager.update_peak_trough(
                    runtime, state.active_alert_id, value, reading.timestamp_utc
                )

            evaluations.append(
                RuleEvaluation(
                    rule_id=rule.rule_id,
                    parameter=parameter,
                    value=value,
                    quality=quality,
                    previous_state=previous_state,
                    new_state=state.state.value,
                    transition=transition,
                )
            )

        if any(quality == QUALITY_VALID for quality in reading.parameter_quality.values()):
            runtime.status.last_valid_reading_utc = reading.timestamp_utc
            runtime.status.data_quality = "VALID"
        runtime.status.parameter_quality = dict(reading.parameter_quality)

        runtime.duplicate_cache[cache_key] = reading.payload_hash
        runtime.last_accepted_ts = reading.timestamp_utc

        if reading.timezone_offset_mismatch:
            notes.append("supplied UTC offset differs from the configured source timezone; offset respected as-is")
            self._write_audit(
                {
                    "event": "timezone_offset_mismatch",
                    "device_id": reading.device_id,
                    "timestamp_utc": timestamp_iso,
                    "reason": "explicit_offset_differs_from_source_convention",
                }
            )

        self._write_audit(
            {
                "event": "reading_accepted",
                "device_id": reading.device_id,
                "timestamp_utc": timestamp_iso,
            }
        )

        result = ReadingResult(
            device_id=reading.device_id,
            source_timestamp=reading.source_timestamp_text,
            timestamp_utc=timestamp_iso,
            status="accepted",
            http_status=200,
            gap_detected=gap_seconds is not None,
            gap_seconds=gap_seconds,
            evaluations=evaluations,
            alert_events=alert_events,
            parameter_quality=dict(reading.parameter_quality),
            monitoring_status=runtime.status.monitoring_status,
            timezone_offset_mismatch=reading.timezone_offset_mismatch,
            notes=notes,
        )

        if self.persistence is not None:
            # The first failed write is never treated as successful delivery.
            result.persisted = self._persist_reading(raw, reading, runtime)
            result.monitoring_status = runtime.status.monitoring_status

        return result

    def _block_reading(self, reading: ParsedReading, error_code: str) -> ReadingResult:
        """Return HTTP 503 for an unconsumed reading (§11.3, §11.4)."""

        runtime = self.runtimes.get(reading.device_id)
        self._write_audit(
            {
                "event": "reading_blocked",
                "device_id": reading.device_id,
                "timestamp_utc": reading.timestamp_utc.isoformat(),
                "reason": error_code,
            }
        )
        return ReadingResult(
            device_id=reading.device_id,
            source_timestamp=reading.source_timestamp_text,
            timestamp_utc=reading.timestamp_utc.isoformat(),
            status="rejected",
            http_status=503,
            error_code=error_code,
            monitoring_status=runtime.status.monitoring_status if runtime else MONITORING_FAILED,
        )

    def _check_ordering(self, runtime: DeviceRuntime, reading: ParsedReading) -> None:
        from .validator import check_ordering_and_interval

        check_ordering_and_interval(runtime.last_accepted_ts, reading.timestamp_utc, self.settings)

    # ------------------------------------------------------------------
    # Stale sweepers (§9.4, §9.5)
    # ------------------------------------------------------------------
    def run_stale_sweeper(self, now_utc: datetime | None = None) -> list[dict[str, Any]]:
        """Live-mode background sweep. Uses wall clock when ``now_utc`` is None."""

        now = now_utc or datetime.now(timezone.utc)
        events = sweep_silent_devices(
            runtimes=self.runtimes,
            rules=list(self.rule_set.rules),
            settings=self.settings,
            manager=self.alert_manager,
            now_utc=now,
        )
        if events:
            self._write_audit({"event": "stale_sweeper_actions", "count": len(events)})
        return events

    def finalize_replay(self, end_utc: datetime) -> list[dict[str, Any]]:
        """Deterministic replay end-of-stream timeout evaluation (§9.5)."""

        return finalize_replay(
            runtimes=self.runtimes,
            rules=list(self.rule_set.rules),
            settings=self.settings,
            manager=self.alert_manager,
            end_utc=end_utc,
        )

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------
    def all_alerts(self) -> list[dict[str, Any]]:
        alerts: list[dict[str, Any]] = []
        for runtime in self.runtimes.values():
            for alert in runtime.alerts.values():
                alerts.append(alert.to_dict())
        return alerts

    def list_alerts(
        self,
        *,
        device_id: str | None = None,
        rule_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        selected = []
        for alert in self.all_alerts():
            if device_id and alert["device_id"] != device_id:
                continue
            if rule_id and alert["rule_id"] != rule_id:
                continue
            if status and alert["status"] != status:
                continue
            selected.append(alert)
        return selected

    def get_alert(self, alert_id: str) -> dict[str, Any] | None:
        for runtime in self.runtimes.values():
            alert = runtime.alerts.get(alert_id)
            if alert is not None:
                return alert.to_dict()
        return None

    def administrative_reset(self, alert_id: str, ts_utc: datetime | None = None) -> dict[str, Any] | None:
        for runtime in self.runtimes.values():
            alert = runtime.alerts.get(alert_id)
            if alert is not None:
                now = ts_utc or datetime.now(timezone.utc)
                self.alert_manager.administrative_reset(runtime=runtime, alert_id=alert_id, ts_utc=now)
                for state in runtime.rule_states.values():
                    if state.active_alert_id == alert_id:
                        state.reset_to_normal()
                return alert.to_dict()
        return None

    def device_health(self, device_id: str) -> dict[str, Any] | None:
        runtime = self.runtimes.get(device_id)
        if runtime is None:
            return None
        payload = runtime.status.to_dict()
        payload["rule_states"] = {
            rule_id: state.to_dict() for rule_id, state in runtime.rule_states.items()
        }
        return payload

    def health(self) -> dict[str, Any]:
        devices = {
            device_id: {
                "monitoring_status": runtime.status.monitoring_status,
                "data_quality": runtime.status.data_quality,
                "last_valid_reading_utc": runtime.status.last_valid_reading_utc.isoformat()
                if runtime.status.last_valid_reading_utc
                else None,
            }
            for device_id, runtime in self.runtimes.items()
        }
        statuses = [entry["monitoring_status"] for entry in devices.values()]
        overall = MONITORING_HEALTHY
        if any(status == "MONITORING_FAILED" for status in statuses):
            overall = "MONITORING_FAILED"
        elif any(status == "DEGRADED" for status in statuses):
            overall = "DEGRADED"
        return {
            "status": overall,
            "configuration_version": self.rule_set.configuration_version,
            "configuration_hash": self.settings.configuration_hash,
            "source_timezone": self.settings.source_timezone_name,
            "devices": devices,
            "open_alerts": len(self.list_alerts(status="ACTIVE"))
            + len(self.list_alerts(status="STALE")),
        }
