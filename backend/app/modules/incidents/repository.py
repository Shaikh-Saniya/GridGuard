"""Idempotent persistence helpers for Layer 3 incident management.

These helpers own storage, deduplication and append-only history. They do not
decide whether two events belong together; that association decision belongs to
the Phase 4 engine. Every helper is safe to call again during replay:

* source snapshots are keyed by a deterministic composite fingerprint,
* a source event can be linked to at most one unified incident,
* severity and state histories are append-only and fingerprint-deduplicated,
* critical episodes increment the unified count exactly once.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.modules.incidents.constants import (
    ASSOCIATION_POLICY_VERSION,
    DEFAULT_ASSOCIATION_RULE,
    SEVERITY_ORIGIN_LAYER1_AUTHORITY,
    SOURCE_EVENT_CONTRACT_VERSION,
)
from app.modules.incidents.models.incident_critical_episode import (
    IncidentCriticalEpisode,
)
from app.modules.incidents.models.incident_event_history import IncidentEventHistory
from app.modules.incidents.models.incident_severity_history import (
    IncidentSeverityHistory,
)
from app.modules.incidents.models.incident_source_link import IncidentSourceLink
from app.modules.incidents.models.layer_source_event import LayerSourceEvent
from app.modules.incidents.models.unified_incident import UnifiedIncident
from app.modules.incidents.schemas import SourceEventSnapshotIn

_SEVERITY_RANK = {"WARNING": 1, "CRITICAL": 2}


class SourceEventAlreadyLinkedError(RuntimeError):
    """Raised when a source event is already linked to a different incident."""


def _digest(*parts: object) -> str:
    separator = "\x1f"
    payload = separator.join("" if part is None else str(part) for part in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _to_naive_utc(value: datetime | None) -> datetime | None:
    """Convert to naive UTC for storage; identity never depends on locale."""

    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _higher_severity(left: str, right: str) -> str:
    return left if _SEVERITY_RANK.get(left, 0) >= _SEVERITY_RANK.get(right, 0) else right


def compute_source_fingerprint(snapshot: SourceEventSnapshotIn) -> str:
    """Composite fingerprint for a source snapshot.

    For a real source event: source layer + device id + demo run + source
    event id + original event start timestamp (when known). A state-only
    snapshot (no event id) uses layer + device + status + snapshot time.
    """

    start = _to_naive_utc(snapshot.event_start_at_utc)
    if snapshot.source_event_id:
        return _digest(
            "event",
            snapshot.source_layer,
            snapshot.device_id,
            snapshot.demo_run_id,
            snapshot.source_event_id,
            start.isoformat() if start is not None else None,
        )
    snapshot_at = _to_naive_utc(snapshot.snapshot_at_utc)
    return _digest(
        "state",
        snapshot.source_layer,
        snapshot.device_id,
        snapshot.source_status,
        snapshot_at.isoformat() if snapshot_at is not None else None,
    )


def compute_incident_key(
    device_id: str,
    demo_run_id: str | None,
    first_detected_at_utc: datetime,
    disambiguator: str | None = None,
) -> str:
    detected = _to_naive_utc(first_detected_at_utc)
    token = _digest(device_id, demo_run_id, detected.isoformat())
    if disambiguator:
        token = _digest(token, disambiguator)
    return f"INC-{token[:24].upper()}"


def find_source_event_by_event_id(
    db: Session,
    source_layer: str,
    device_id: str,
    source_event_id: str,
    demo_run_id: str | None = None,
) -> LayerSourceEvent | None:
    """Look up the most recent source-event snapshot within its run identity."""

    return (
        db.query(LayerSourceEvent)
        .filter(
            LayerSourceEvent.source_layer == source_layer,
            LayerSourceEvent.device_id == device_id,
            LayerSourceEvent.source_event_id == source_event_id,
            LayerSourceEvent.demo_run_id == demo_run_id,
        )
        .order_by(
            LayerSourceEvent.event_start_at_utc.desc(),
            LayerSourceEvent.updated_at.desc(),
        )
        .first()
    )


def upsert_source_event_snapshot(
    db: Session,
    snapshot: SourceEventSnapshotIn,
    *,
    contract_version: str = SOURCE_EVENT_CONTRACT_VERSION,
) -> tuple[LayerSourceEvent, bool]:
    """Insert or refresh one source snapshot. Identity is never changed."""

    fingerprint = compute_source_fingerprint(snapshot)
    now = datetime.utcnow()
    start_utc = _to_naive_utc(snapshot.event_start_at_utc)
    row = (
        db.query(LayerSourceEvent)
        .filter(LayerSourceEvent.source_fingerprint == fingerprint)
        .one_or_none()
    )
    if row is None and snapshot.source_event_id:
        candidates = (
            db.query(LayerSourceEvent)
            .filter(
                LayerSourceEvent.source_layer == snapshot.source_layer,
                LayerSourceEvent.device_id == snapshot.device_id,
                LayerSourceEvent.demo_run_id == snapshot.demo_run_id,
                LayerSourceEvent.source_event_id == snapshot.source_event_id,
            )
            .all()
        )
        matching = [
            candidate
            for candidate in candidates
            if candidate.event_start_at_utc is None
            or start_utc is None
            or candidate.event_start_at_utc == start_utc
        ]
        if len(matching) > 1:
            raise RuntimeError(
                "source event identity is ambiguous across multiple persisted snapshots"
            )
        if matching:
            row = matching[0]

    is_event = bool(snapshot.source_event_id) and snapshot.source_status != "CANDIDATE"
    confirmed_utc = _to_naive_utc(snapshot.confirmed_at_utc)
    end_utc = _to_naive_utc(snapshot.event_end_at_utc)
    snapshot_at = _to_naive_utc(snapshot.snapshot_at_utc) or now

    if row is None:
        row = LayerSourceEvent(
            source_fingerprint=fingerprint,
            demo_run_id=snapshot.demo_run_id,
            source_layer=snapshot.source_layer,
            device_id=snapshot.device_id,
            source_event_id=snapshot.source_event_id,
            event_start_at_utc=start_utc,
            is_confirmed_event=is_event,
            source_status=snapshot.source_status,
            source_severity=snapshot.source_severity,
            severity_origin=snapshot.severity_origin,
            rule_id=snapshot.rule_id,
            individual_deduction=snapshot.individual_deduction,
            confirmed_at_utc=confirmed_utc,
            event_end_at_utc=end_utc,
            close_reason=snapshot.close_reason,
            original_start_timestamp_text=snapshot.original_start_timestamp_text,
            original_timezone_name=snapshot.original_timezone_name,
            snapshot_at_utc=snapshot_at,
            first_seen_at_utc=now,
            last_seen_at_utc=now,
            payload=dict(snapshot.payload or {}),
            contract_version=contract_version,
        )
        db.add(row)
        created = True
    else:
        identity_start = start_utc or row.event_start_at_utc
        canonical_snapshot = snapshot.model_copy(
            update={"event_start_at_utc": identity_start}
        )
        row.source_fingerprint = compute_source_fingerprint(canonical_snapshot)
        row.demo_run_id = snapshot.demo_run_id or row.demo_run_id
        row.is_confirmed_event = row.is_confirmed_event or is_event
        row.source_status = snapshot.source_status
        if row.event_start_at_utc is None and start_utc is not None:
            row.event_start_at_utc = start_utc
        if snapshot.source_severity is not None:
            row.source_severity = snapshot.source_severity
        if snapshot.severity_origin is not None:
            row.severity_origin = snapshot.severity_origin
        if snapshot.rule_id is not None:
            row.rule_id = snapshot.rule_id
        if snapshot.individual_deduction is not None:
            row.individual_deduction = snapshot.individual_deduction
        if confirmed_utc is not None:
            row.confirmed_at_utc = confirmed_utc
        if end_utc is not None:
            row.event_end_at_utc = end_utc
        if snapshot.close_reason is not None:
            row.close_reason = snapshot.close_reason
        if snapshot.original_start_timestamp_text is not None:
            row.original_start_timestamp_text = snapshot.original_start_timestamp_text
        if snapshot.original_timezone_name is not None:
            row.original_timezone_name = snapshot.original_timezone_name
        row.snapshot_at_utc = max(row.snapshot_at_utc or snapshot_at, snapshot_at)
        row.last_seen_at_utc = now
        row.payload = dict(snapshot.payload or {})
        row.contract_version = contract_version
        created = False

    db.flush()
    return row, created


def get_or_create_incident(
    db: Session,
    *,
    device_id: str,
    demo_run_id: str | None,
    first_detected_at_utc: datetime,
    incident_key: str | None = None,
    primary_source_layer: str | None = None,
    association_policy_version: str = ASSOCIATION_POLICY_VERSION,
) -> tuple[UnifiedIncident, bool]:
    """Return the incident for ``incident_key`` or create it idempotently."""

    key = incident_key or compute_incident_key(device_id, demo_run_id, first_detected_at_utc)
    existing = (
        db.query(UnifiedIncident)
        .filter(UnifiedIncident.incident_key == key)
        .one_or_none()
    )
    if existing is not None:
        return existing, False

    detected = _to_naive_utc(first_detected_at_utc) or datetime.utcnow()
    incident = UnifiedIncident(
        incident_key=key,
        demo_run_id=demo_run_id,
        device_id=device_id,
        status="ACTIVE",
        severity="WARNING",
        severity_origin=SEVERITY_ORIGIN_LAYER1_AUTHORITY,
        max_severity="WARNING",
        critical_episode_count=0,
        primary_source_layer=primary_source_layer,
        association_policy_version=association_policy_version,
        first_detected_at_utc=detected,
        last_updated_at_utc=detected,
    )
    db.add(incident)
    db.flush()
    return incident, True


def link_source_to_incident(
    db: Session,
    incident: UnifiedIncident,
    source_row: LayerSourceEvent,
    *,
    association_rule: str = DEFAULT_ASSOCIATION_RULE,
    linked_at_utc: datetime | None = None,
) -> tuple[IncidentSourceLink, bool]:
    """Link a source event to an incident at most once.

    Raises :class:`SourceEventAlreadyLinkedError` if the source event already
    belongs to a different incident, which prevents duplicate incidents per
    source event.
    """

    existing = (
        db.query(IncidentSourceLink)
        .filter(IncidentSourceLink.source_event_row_id == source_row.id)
        .one_or_none()
    )
    if existing is not None:
        if existing.incident_id != incident.id:
            raise SourceEventAlreadyLinkedError(
                f"source event {source_row.id} already linked to incident "
                f"{existing.incident_id}, cannot link to {incident.id}"
            )
        return existing, False

    link = IncidentSourceLink(
        incident_id=incident.id,
        source_event_row_id=source_row.id,
        association_rule=association_rule,
        linked_at_utc=_to_naive_utc(linked_at_utc) or datetime.utcnow(),
    )
    db.add(link)
    db.flush()
    return link, True


def append_severity_history(
    db: Session,
    incident: UnifiedIncident,
    *,
    severity: str,
    severity_origin: str,
    reason: str,
    changed_at_utc: datetime,
) -> tuple[IncidentSeverityHistory, bool]:
    """Append a severity transition once and refresh current severity."""

    changed = _to_naive_utc(changed_at_utc) or datetime.utcnow()
    fingerprint = _digest("severity", incident.id, severity, severity_origin, changed.isoformat())
    existing = (
        db.query(IncidentSeverityHistory)
        .filter(IncidentSeverityHistory.history_fingerprint == fingerprint)
        .one_or_none()
    )
    if existing is not None:
        return existing, False

    row = IncidentSeverityHistory(
        incident_id=incident.id,
        severity=severity,
        severity_origin=severity_origin,
        reason=reason,
        changed_at_utc=changed,
        history_fingerprint=fingerprint,
    )
    db.add(row)

    incident.severity = severity
    incident.severity_origin = severity_origin
    incident.max_severity = _higher_severity(incident.max_severity, severity)
    if incident.last_updated_at_utc is None or changed > incident.last_updated_at_utc:
        incident.last_updated_at_utc = changed
    db.flush()
    return row, True


def append_event_history(
    db: Session,
    incident: UnifiedIncident,
    *,
    from_status: str | None,
    to_status: str,
    reason: str,
    occurred_at_utc: datetime,
    close_reason: str | None = None,
) -> tuple[IncidentEventHistory, bool]:
    """Append a unified state transition once and refresh incident status."""

    occurred = _to_naive_utc(occurred_at_utc) or datetime.utcnow()
    fingerprint = _digest(
        "event",
        incident.id,
        from_status,
        to_status,
        occurred.isoformat(),
        reason,
    )
    existing = (
        db.query(IncidentEventHistory)
        .filter(IncidentEventHistory.history_fingerprint == fingerprint)
        .one_or_none()
    )
    if existing is not None:
        return existing, False

    row = IncidentEventHistory(
        incident_id=incident.id,
        from_status=from_status,
        to_status=to_status,
        reason=reason,
        occurred_at_utc=occurred,
        history_fingerprint=fingerprint,
    )
    db.add(row)

    incident.status = to_status
    if incident.last_updated_at_utc is None or occurred > incident.last_updated_at_utc:
        incident.last_updated_at_utc = occurred
    if to_status == "CLOSED":
        incident.closed_at_utc = occurred
        incident.close_reason = close_reason or reason
    else:
        incident.closed_at_utc = None
        incident.close_reason = None
    db.flush()
    return row, True


def register_critical_episode(
    db: Session,
    incident: UnifiedIncident,
    *,
    entered_at_utc: datetime,
    trigger_source_event_id: str | None = None,
) -> tuple[IncidentCriticalEpisode, bool]:
    """Record a unified critical episode exactly once.

    Idempotent on the episode fingerprint, so replay never double counts.
    """

    entered = _to_naive_utc(entered_at_utc) or datetime.utcnow()
    fingerprint = _digest("critical", incident.id, entered.isoformat())
    existing = (
        db.query(IncidentCriticalEpisode)
        .filter(IncidentCriticalEpisode.episode_fingerprint == fingerprint)
        .one_or_none()
    )
    if existing is not None:
        return existing, False

    current_max = (
        db.query(func.max(IncidentCriticalEpisode.episode_index))
        .filter(IncidentCriticalEpisode.incident_id == incident.id)
        .scalar()
        or 0
    )
    row = IncidentCriticalEpisode(
        incident_id=incident.id,
        episode_index=int(current_max) + 1,
        entered_at_utc=entered,
        trigger_source_event_id=trigger_source_event_id,
        episode_fingerprint=fingerprint,
    )
    db.add(row)
    incident.critical_episode_count = int(incident.critical_episode_count or 0) + 1
    db.flush()
    return row, True


def close_critical_episode(
    db: Session,
    incident: UnifiedIncident,
    *,
    exited_at_utc: datetime,
    entered_at_utc: datetime | None = None,
) -> IncidentCriticalEpisode | None:
    """Close the matching open critical episode, if any. Idempotent."""

    exited = _to_naive_utc(exited_at_utc) or datetime.utcnow()
    query = db.query(IncidentCriticalEpisode).filter(
        IncidentCriticalEpisode.incident_id == incident.id,
        IncidentCriticalEpisode.exited_at_utc.is_(None),
    )
    if entered_at_utc is not None:
        query = query.filter(
            IncidentCriticalEpisode.entered_at_utc == _to_naive_utc(entered_at_utc)
        )
    episode = query.order_by(IncidentCriticalEpisode.episode_index.desc()).first()
    if episode is None:
        return None
    if episode.exited_at_utc is None:
        episode.exited_at_utc = exited
        db.flush()
    return episode
