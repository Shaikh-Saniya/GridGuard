"""Adapters from the real Layer 1 / Layer 2 outputs into Layer 3 source-event
snapshots.

This module is adapter-only: it normalizes timestamps to UTC and maps source
states to the Layer 3 source vocabulary. It never reimplements rules, scores,
thresholds or the event policy, and it never touches frozen artifacts.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from app.modules.incidents.constants import (
    SOURCE_EVENT_CONTRACT_VERSION,
)
from app.modules.incidents.schemas import SourceEventSnapshotIn

_LAYER1_SEVERITY_ALIASES = {
    "warning": "WARNING",
    "critical": "CRITICAL",
}

_LAYER2_EVENT_STATE_STATUS = {
    "normal": "NORMAL",
    "pending_exceedance": "CANDIDATE",
    "event_exceedance": "ACTIVE",
    "event_hysteresis": "ACTIVE",
    "event_active": "ACTIVE",
    "exit_counting": "RECOVERING",
    "closed": "CLOSED",
    "invalid_score": "UNAVAILABLE",
    "confirmation_suspended": "UNRELIABLE",
}


def _json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "to_pydatetime"):
        return _json_safe(value.to_pydatetime())
    if hasattr(value, "tolist"):
        return _json_safe(value.tolist())
    if hasattr(value, "item"):
        return _json_safe(value.item())
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"Unsupported source-event payload value: {type(value).__name__}")


def to_zone(source_timezone: str | ZoneInfo | None) -> ZoneInfo:
    """Resolve the source timezone, defaulting to UTC for naive source stamps."""

    if isinstance(source_timezone, ZoneInfo):
        return source_timezone
    if source_timezone:
        return ZoneInfo(str(source_timezone))
    return ZoneInfo("UTC")


def normalize_utc(
    value: str | datetime | None, source_tz: ZoneInfo | None = None
) -> datetime | None:
    """Normalize a source timestamp to timezone-aware UTC.

    Naive source stamps are interpreted in the source timezone; aware stamps
    are converted to UTC. Engine time defaults to UTC.
    """

    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=source_tz or ZoneInfo("UTC"))
    return parsed.astimezone(timezone.utc)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def layer1_alert_to_snapshot(
    alert: dict[str, Any],
    *,
    demo_run_id: str | None = None,
    source_timezone: str | ZoneInfo | None = None,
    snapshot_at_utc: str | datetime | None = None,
) -> SourceEventSnapshotIn:
    """Convert a Layer 1 ``Alert.to_dict()`` payload into a source snapshot."""

    tz = to_zone(source_timezone)
    status = str(alert.get("status") or "ACTIVE")
    severity = str(
        alert.get("current_severity")
        or alert.get("max_severity")
        or "warning"
    ).lower()
    severity = _LAYER1_SEVERITY_ALIASES.get(severity, "WARNING")

    started_at = alert.get("started_at")
    confirmed_at = alert.get("confirmed_at")
    closed_at = alert.get("closed_at")
    last_updated_at = alert.get("last_updated_at")

    event_start_utc = normalize_utc(started_at, tz)
    event_end_utc = normalize_utc(closed_at, tz) if status == "CLOSED" else None

    return SourceEventSnapshotIn(
        source_layer="LAYER1",
        device_id=str(alert.get("device_id") or ""),
        demo_run_id=demo_run_id,
        source_event_id=str(alert.get("alert_id") or ""),
        event_start_at_utc=event_start_utc,
        source_status=status,
        source_severity=severity,
        severity_origin="LAYER1_AUTHORITY",
        rule_id=str(alert["rule_id"]) if alert.get("rule_id") else None,
        confirmed_at_utc=normalize_utc(confirmed_at, tz),
        event_end_at_utc=event_end_utc,
        close_reason=(
            str(alert.get("closure_reason")) if status == "CLOSED" else None
        ),
        original_start_timestamp_text=(
            str(started_at) if started_at is not None else None
        ),
        original_timezone_name=tz.key,
        snapshot_at_utc=normalize_utc(snapshot_at_utc) or _utc_now(),
        payload=_json_safe(dict(alert or {})),
    )


def layer2_output_to_snapshot(
    output: dict[str, Any],
    *,
    demo_run_id: str | None = None,
    source_timezone: str | ZoneInfo | None = None,
    event_start_at_utc: str | datetime | None = None,
    confirmed_at_utc: str | datetime | None = None,
) -> SourceEventSnapshotIn:
    """Convert a Layer 2 ``Layer2Output.to_dict()`` payload into a snapshot."""

    detail = dict(output.get("detail") or {})
    event_state = str(detail.get("event_state") or "normal")
    confirmed = detail.get("event_confirmed") or None
    closed = detail.get("event_closed") or None
    event_id = str(detail.get("event_id") or "")
    inference_status = str(output.get("inference_status") or "").lower()
    endpoint_timestamp = (
        output.get("endpoint_timestamp") or output.get("timestamp") or None
    )

    status = _LAYER2_EVENT_STATE_STATUS.get(event_state, "NORMAL")
    if inference_status in ("unavailable", "invalid_input", "warming_up") or output.get(
        "layer2_available"
    ) is False:
        status = "UNAVAILABLE"
    start_value: str | datetime | None = event_start_at_utc
    end_value: str | datetime | None = None
    close_reason: str | None = None
    source_event_id: str | None = event_id if status in (
        "CONFIRMED",
        "ACTIVE",
        "RECOVERING",
        "CLOSED",
    ) else None

    if closed is not None:
        status = "CLOSED"
        source_event_id = str(closed.get("event_id") or event_id or "")
        start_value = closed.get("event_start_timestamp")
        end_value = closed.get("event_end_timestamp")
        close_reason = str(closed.get("end_status") or "") or None
    elif confirmed is not None:
        status = "CONFIRMED"
        source_event_id = str(confirmed.get("event_id") or event_id or "")
        start_value = confirmed.get("event_start_timestamp")
        end_value = None
    else:
        # Ongoing event: identity must be resolved from a previous confirmation
        # or supplied by the replay runner via ``event_start_at_utc``.
        if source_event_id is None and status not in (
            "NORMAL",
            "CANDIDATE",
            "UNRELIABLE",
            "UNAVAILABLE",
        ):
            source_event_id = event_id or None

    start_utc = normalize_utc(start_value, to_zone(source_timezone))
    confirmed_utc = (
        normalize_utc(
            confirmed.get("confirmation_timestamp") if confirmed else None, to_zone(source_timezone)
        )
        if confirmed
        else normalize_utc(confirmed_at_utc, to_zone(source_timezone))
    )
    end_utc = normalize_utc(end_value, to_zone(source_timezone)) if end_value is not None else None

    return SourceEventSnapshotIn(
        source_layer="LAYER2",
        device_id=str(output.get("device_id") or ""),
        demo_run_id=demo_run_id,
        source_event_id=source_event_id,
        event_start_at_utc=start_utc,
        source_status=status,
        source_severity=None,
        severity_origin=None,
        confirmed_at_utc=confirmed_utc,
        event_end_at_utc=end_utc,
        close_reason=close_reason,
        original_start_timestamp_text=(
            str(start_value) if start_value is not None else None
        ),
        original_timezone_name=(
            to_zone(source_timezone).key if source_timezone is not None else "UTC"
        ),
        snapshot_at_utc=normalize_utc(endpoint_timestamp, to_zone(source_timezone)) or _utc_now(),
        payload=_json_safe(dict(output or {})),
    )


def source_event_snapshot_version(snapshot: SourceEventSnapshotIn) -> str:
    return SOURCE_EVENT_CONTRACT_VERSION
