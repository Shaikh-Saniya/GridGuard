"""Data-gap, stale-alert and timeout handling (§9).

* A gap is an interval >= 961 s between consecutive valid readings.
* ``stale_since`` is always the last valid reading timestamp before the gap,
  never the discovery timestamp, and is set only once per stale episode.
* The six-hour timeout uses ``reading_timestamp - stale_since >= 21600``.
* Replay uses source timestamps only; end-of-stream never invents readings.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..models.alert import AlertStatus
from ..models.device_status import DeviceRuntime
from ..models.rule import RuleDefinition, Settings
from ..models.rule_state import RuleEvaluationState
from .alert_manager import AlertManager


def handle_gap_for_device(
    *,
    runtime: DeviceRuntime,
    rules: list[RuleDefinition],
    settings: Settings,
    manager: AlertManager,
    reading_ts_utc: datetime,
) -> list[dict[str, Any]]:
    """Apply §9.1/§9.2 when a gap is detected before evaluating the new reading."""

    events: list[dict[str, Any]] = []
    last_valid = runtime.status.last_valid_reading_utc

    for rule in rules:
        state = runtime.rule_states[rule.rule_id]
        alert = runtime.alerts.get(state.active_alert_id) if state.active_alert_id else None

        if alert is not None and alert.is_open and alert.status is AlertStatus.ACTIVE:
            since = alert.stale_since or state.last_valid_ts or last_valid
            if since is not None and (reading_ts_utc - since).total_seconds() >= settings.stale_timeout_seconds:
                manager.close_alert(
                    runtime=runtime, alert_id=alert.alert_id, reason="stale_timeout", ts_utc=reading_ts_utc
                )
                state.active_alert_id = None
                state.current_severity = None
                state.state = RuleEvaluationState.NORMAL
            else:
                events.append(
                    manager.mark_stale(
                        runtime=runtime,
                        alert_id=alert.alert_id,
                        stale_since=state.last_valid_ts or last_valid or reading_ts_utc,
                        reason="data_gap",
                        ts_utc=reading_ts_utc,
                    )
                )

        # §9.1 items 1-4: no counter continues across the gap.
        state.reset_transient_counters()

    return events


def sweep_silent_devices(
    *,
    runtimes: dict[str, DeviceRuntime],
    rules: list[RuleDefinition],
    settings: Settings,
    manager: AlertManager,
    now_utc: datetime,
) -> list[dict[str, Any]]:
    """Background timeout sweeper for live mode (§9.4). Uses wall-clock time."""

    events: list[dict[str, Any]] = []
    for runtime in runtimes.values():
        last_valid = runtime.status.last_valid_reading_utc
        if last_valid is None:
            continue
        silence = (now_utc - last_valid).total_seconds()
        if silence <= settings.expected_interval_seconds:
            continue
        runtime.status.data_quality = "STALE"
        for rule in rules:
            state = runtime.rule_states[rule.rule_id]
            alert = runtime.alerts.get(state.active_alert_id) if state.active_alert_id else None
            if alert is None or not alert.is_open:
                continue
            since = alert.stale_since or state.last_valid_ts or last_valid
            if alert.status is AlertStatus.ACTIVE:
                events.append(
                    manager.mark_stale(
                        runtime=runtime,
                        alert_id=alert.alert_id,
                        stale_since=since,
                        reason="device_silent",
                        ts_utc=now_utc,
                    )
                )
            elif alert.status is AlertStatus.STALE and since is not None:
                if (now_utc - since).total_seconds() >= settings.stale_timeout_seconds:
                    manager.close_alert(
                        runtime=runtime, alert_id=alert.alert_id, reason="stale_timeout", ts_utc=now_utc
                    )
                    state.active_alert_id = None
                    state.current_severity = None
                    events.append(
                        {
                            "event_type": "closed",
                            "alert_id": alert.alert_id,
                            "closure_reason": "stale_timeout",
                            "closed_at": now_utc.isoformat(),
                        }
                    )
    return events


def finalize_replay(
    *,
    runtimes: dict[str, DeviceRuntime],
    rules: list[RuleDefinition],
    settings: Settings,
    manager: AlertManager,
    end_utc: datetime,
) -> list[dict[str, Any]]:
    """Deterministic end-of-replay timeout evaluation (§9.5).

    Uses only the explicit replay end timestamp. Unresolved stale events whose
    timeout has not been reached remain STALE; no future reading is invented.
    """

    events: list[dict[str, Any]] = []
    for runtime in runtimes.values():
        for rule in rules:
            state = runtime.rule_states[rule.rule_id]
            alert = runtime.alerts.get(state.active_alert_id) if state.active_alert_id else None
            if alert is None or not alert.is_open:
                continue
            if alert.status is AlertStatus.STALE and alert.stale_since is not None:
                if (end_utc - alert.stale_since).total_seconds() >= settings.stale_timeout_seconds:
                    manager.close_alert(
                        runtime=runtime, alert_id=alert.alert_id, reason="stale_timeout", ts_utc=end_utc
                    )
                    state.active_alert_id = None
                    state.current_severity = None
                    events.append(
                        {
                            "event_type": "closed",
                            "alert_id": alert.alert_id,
                            "closure_reason": "stale_timeout",
                            "closed_at": end_utc.isoformat(),
                        }
                    )
    return events
