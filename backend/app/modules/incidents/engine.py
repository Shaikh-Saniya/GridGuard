"""Layer 3 unified incident decision engine.

Turns normalized Layer 1 / Layer 2 source-event snapshots into unified
incidents using the Phase 3 association policy, while preserving Layer 1
authority and keeping STALE / UNRELIABLE / UNAVAILABLE distinct.

This module owns decision logic only. Frozen scoring, thresholds, rules and the
event policy live in the frozen Layer 1 / Layer 2 engines.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.modules.incidents import repository as repo
from app.modules.incidents.adapters import layer1_alert_to_snapshot, layer2_output_to_snapshot
from app.modules.incidents.constants import (
    ASSOCIATION_POLICY_VERSION,
    DEFAULT_ASSOCIATION_RULE,
    SEVERITY_ORIGIN_LAYER1_AUTHORITY,
    SEVERITY_ORIGIN_LAYER3_DEFAULT,
    SOURCE_LAYER_LAYER2,
    SOURCE_LAYER_LAYER1,
    UNIFIED_INCIDENT_STATUSES,
    UNIFIED_INCIDENT_SEVERITIES,
    DATA_QUALITY_STALE,
    DATA_QUALITY_UNRELIABLE,
    DATA_QUALITY_UNAVAILABLE,
)
from app.modules.incidents.models.incident_source_link import IncidentSourceLink
from app.modules.incidents.models.layer_source_event import LayerSourceEvent
from app.modules.incidents.models.unified_incident import UnifiedIncident
from app.modules.incidents.schemas import SourceEventSnapshotIn

OPEN_SOURCE_STATUSES = ("ACTIVE", "STALE", "CONFIRMED", "RECOVERING")
LAYER2_EVENT_STATUSES = ("CONFIRMED", "ACTIVE", "RECOVERING")
SEVERITY_RANK = {"WARNING": 1, "CRITICAL": 2}
LAYER2_UNRELIABLE = "UNRELIABLE"
LAYER2_UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class AssociationContext:
    association_rule: str | None = None
    scenario_id: str | None = None

    @property
    def rule_id(self) -> str | None:
        return self.association_rule or self.scenario_id or None


@dataclass
class IngestResult:
    snapshot_id: str
    snapshot_created: bool
    source_status: str
    unified_incident_id: str | None = None
    unified_incident_key: str | None = None
    created_incident: bool = False
    linked_source: bool = False
    association_used: str = "none"
    unified_status: str | None = None
    unified_severity: str | None = None
    unified_severity_origin: str | None = None
    unified_data_quality_status: str | None = None
    unified_data_quality_reason: str | None = None
    critical_episode_count: int | None = None
    ignored: bool = False
    ignore_reason: str | None = None


@dataclass
class DerivedUnifiedState:
    status: str
    severity: str
    severity_origin: str
    data_quality_status: str
    data_quality_reason: str | None
    first_detected_at_utc: datetime


class Layer3DecisionEngine:
    """Unified incident decision engine (Phase 4)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # Public ingestion API
    # ------------------------------------------------------------------
    def ingest(
        self,
        snapshot: SourceEventSnapshotIn,
        *,
        association: AssociationContext | None = None,
    ) -> IngestResult:
        resolved = self._resolve_event_identity(snapshot)
        row, snapshot_created = repo.upsert_source_event_snapshot(self.db, resolved)
        now = resolved.snapshot_at_utc or datetime.now(timezone.utc)
        result = IngestResult(
            snapshot_id=row.id,
            snapshot_created=snapshot_created,
            source_status=resolved.source_status,
        )

        # State-only snapshots (Layer 2 candidates, unreliable, unavailable,
        # warming-up, normal) never create incidents; they are persisted so the
        # telemetry gap is not silently bridged.
        if resolved.source_event_id is None:
            applied_quality = self._apply_data_quality_state(resolved)
            return IngestResult(
                snapshot_id=row.id,
                snapshot_created=snapshot_created,
                source_status=resolved.source_status,
                unified_data_quality_status=applied_quality,
                unified_data_quality_reason=(
                    "layer2_unreliable"
                    if resolved.source_status == LAYER2_UNRELIABLE
                    else "layer2_unavailable"
                    if resolved.source_status == LAYER2_UNAVAILABLE
                    else "layer1_stale"
                    if resolved.source_status == "STALE"
                    else None
                ),
                ignored=True,
                ignore_reason="state_only_snapshot_no_incident",
            )

        incident, created_incident, linked_source, association_used = (
            self._resolve_or_create_incident(resolved, row, association=association)
        )
        state = self._derive_unified_state(incident, resolved)
        transition_ts = self._naive_utc(
            resolved.event_start_at_utc
            or resolved.confirmed_at_utc
            or resolved.snapshot_at_utc
            or now
        ) or datetime.now(timezone.utc)

        if created_incident or incident.status != state.status:
            self._open_incident(
                incident,
                from_status=None if created_incident else incident.status,
                to_status=state.status,
                transition_ts=transition_ts,
                reason="incident_created" if created_incident else "source_update",
            )

        self._set_severity_once(
            incident,
            state=state,
            from_severity=None if created_incident else incident.severity,
            to_severity=state.severity,
            origin=state.severity_origin,
            reason="incident_created" if created_incident else "source_update",
            transition_ts=transition_ts,
            trigger_source_event_id=resolved.source_event_id,
            created=created_incident,
        )

        self._set_data_quality(incident, state, transition_ts=transition_ts)
        self._touch(incident, transition_ts)

        result.unified_incident_id = incident.id
        result.unified_incident_key = incident.incident_key
        result.created_incident = created_incident
        result.linked_source = linked_source
        result.association_used = association_used
        result.unified_status = incident.status
        result.unified_severity = incident.severity
        result.unified_severity_origin = incident.severity_origin
        result.unified_data_quality_status = incident.data_quality_status
        result.unified_data_quality_reason = incident.data_quality_reason
        result.critical_episode_count = int(incident.critical_episode_count or 0)
        return result

    def ingest_layer1_alert(
        self,
        alert: dict[str, Any],
        *,
        demo_run_id: str | None = None,
        source_timezone: str | None = None,
    ) -> IngestResult:
        snapshot = layer1_alert_to_snapshot(
            alert,
            demo_run_id=demo_run_id,
            source_timezone=source_timezone,
        )
        return self.ingest(snapshot, association=None)

    def ingest_layer2_output(
        self,
        output: dict[str, Any],
        *,
        demo_run_id: str | None = None,
        source_timezone: str | None = None,
        event_start_at_utc: str | None = None,
        confirmed_at_utc: str | None = None,
        association: AssociationContext | None = None,
    ) -> IngestResult:
        snapshot = layer2_output_to_snapshot(
            output,
            demo_run_id=demo_run_id,
            source_timezone=source_timezone,
            event_start_at_utc=event_start_at_utc,
            confirmed_at_utc=confirmed_at_utc,
        )
        return self.ingest(snapshot, association=association)

    def ingest_layer2_state(
        self,
        source_status: str,
        *,
        device_id: str,
        demo_run_id: str | None = None,
        snapshot_at_utc: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> IngestResult:
        snapshot = SourceEventSnapshotIn(
            source_layer="LAYER2",
            device_id=device_id,
            demo_run_id=demo_run_id,
            source_event_id=None,
            source_status=source_status,
            snapshot_at_utc=snapshot_at_utc or "2020-01-01T00:00:00+00:00",
            payload=dict(payload or {}),
        )
        return self.ingest(snapshot, association=None)

    # ------------------------------------------------------------------
    # Event resolution and association
    # ------------------------------------------------------------------
    def _resolve_event_identity(
        self, snapshot: SourceEventSnapshotIn
    ) -> SourceEventSnapshotIn:
        if snapshot.source_event_id is None or snapshot.event_start_at_utc is not None:
            return snapshot
        prior = repo.find_source_event_by_event_id(
            self.db,
            snapshot.source_layer,
            snapshot.device_id,
            snapshot.source_event_id,
        )
        if prior is None or prior.event_start_at_utc is None:
            return snapshot
        return snapshot.model_copy(
            update={
                "event_start_at_utc": prior.event_start_at_utc,
                "confirmed_at_utc": prior.confirmed_at_utc or snapshot.confirmed_at_utc,
                "event_end_at_utc": prior.event_end_at_utc,
                "close_reason": prior.close_reason if prior.close_reason else snapshot.close_reason,
                "source_status": prior.source_status,
                "source_severity": prior.source_severity,
                "severity_origin": prior.severity_origin,
                "snapshot_at_utc": prior.snapshot_at_utc,
            }
        )

    def _resolve_or_create_incident(
        self,
        snapshot: SourceEventSnapshotIn,
        source_row: LayerSourceEvent,
        *,
        association: AssociationContext | None,
    ) -> tuple[UnifiedIncident, bool, bool, str]:
        db = self.db
        existing_link = (
            db.query(IncidentSourceLink)
            .filter(IncidentSourceLink.source_event_row_id == source_row.id)
            .one_or_none()
        )
        if existing_link is not None:
            incident = self._load_incident(existing_link.incident_id)
            return incident, False, True, "existing_source"

        context = AssociationContext(
            association_rule=association.association_rule if association is not None else None,
            scenario_id=association.scenario_id if association is not None else None,
        )
        rule_id = context.rule_id
        if rule_id:
            best = self._find_best_candidate(source_row)
            if best is not None:
                repo.link_source_to_incident(
                    db,
                    best,
                    source_row,
                    association_rule=rule_id,
                )
                return best, False, True, rule_id

        first_detected = snapshot.event_start_at_utc or snapshot.snapshot_at_utc or datetime.now(timezone.utc)
        incident, created = repo.get_or_create_incident(
            db,
            device_id=snapshot.device_id,
            demo_run_id=snapshot.demo_run_id,
            first_detected_at_utc=first_detected,
            incident_key=repo.compute_incident_key(
                snapshot.device_id,
                snapshot.demo_run_id,
                first_detected,
                disambiguator=source_row.source_fingerprint,
            ),
            primary_source_layer=(
                snapshot.source_layer
                if snapshot.source_layer in (SOURCE_LAYER_LAYER1, SOURCE_LAYER_LAYER2)
                else None
            ),
            association_policy_version=ASSOCIATION_POLICY_VERSION,
        )
        linked = False
        if created:
            repo.link_source_to_incident(
                db,
                incident,
                source_row,
                association_rule=rule_id or DEFAULT_ASSOCIATION_RULE,
            )
            linked = True
        return incident, created, linked, "new_incident"

    def _find_best_candidate(
        self, source_row: LayerSourceEvent
    ) -> UnifiedIncident | None:
        db = self.db
        candidates = (
            db.query(UnifiedIncident)
            .filter(
                UnifiedIncident.device_id == source_row.device_id,
                UnifiedIncident.demo_run_id == source_row.demo_run_id,
                UnifiedIncident.status.in_(list(UNIFIED_INCIDENT_STATUSES)),
            )
            .all()
        )
        new_start = source_row.event_start_at_utc or source_row.snapshot_at_utc
        new_end = source_row.event_end_at_utc or source_row.snapshot_at_utc
        if new_end < new_start:
            new_end = new_start
        best: UnifiedIncident | None = None
        best_overlap = 0.0
        for incident in candidates:
            for source in self._sources_for_incident(incident.id):
                if source.source_status not in OPEN_SOURCE_STATUSES:
                    continue
                src_start = source.event_start_at_utc or source.snapshot_at_utc
                src_end = source.event_end_at_utc or source.snapshot_at_utc
                if src_end < src_start:
                    src_end = src_start
                seconds = (
                    min(new_end, src_end) - max(new_start, src_start)
                ).total_seconds()
                if seconds <= 0:
                    continue
                if best is None or seconds > best_overlap:
                    best = incident
                    best_overlap = seconds
        return best

    # ------------------------------------------------------------------
    # Source-state data quality
    # ------------------------------------------------------------------
    def _apply_data_quality_state(self, snapshot: SourceEventSnapshotIn) -> str | None:
        db = self.db
        status = snapshot.source_status
        if status == "STALE":
            data_quality_status = DATA_QUALITY_STALE
            data_quality_reason = "layer1_stale"
        elif status == LAYER2_UNRELIABLE:
            data_quality_status = DATA_QUALITY_UNRELIABLE
            data_quality_reason = "layer2_unreliable"
        elif status == LAYER2_UNAVAILABLE:
            data_quality_status = DATA_QUALITY_UNAVAILABLE
            data_quality_reason = "layer2_unavailable"
        elif status == "NORMAL":
            data_quality_status = None
            data_quality_reason = None
        else:
            return None

        incidents = (
            db.query(UnifiedIncident)
            .filter(
                UnifiedIncident.device_id == snapshot.device_id,
                UnifiedIncident.demo_run_id == snapshot.demo_run_id,
                UnifiedIncident.status.in_(list(UNIFIED_INCIDENT_STATUSES)),
            )
            .all()
        )
        applied: str | None = None
        for incident in incidents:
            if data_quality_status is None:
                if incident.data_quality_status != "NORMAL":
                    incident.data_quality_status = "NORMAL"
                    incident.data_quality_reason = None
                    incident.last_updated_at_utc = snapshot.snapshot_at_utc or incident.last_updated_at_utc
                    self.db.flush()
                    applied = "NORMAL"
            else:
                if incident.data_quality_status != data_quality_status:
                    incident.data_quality_status = data_quality_status
                    incident.data_quality_reason = data_quality_reason
                    incident.last_updated_at_utc = (
                        snapshot.snapshot_at_utc or incident.last_updated_at_utc
                    )
                    self.db.flush()
                    applied = data_quality_status
        return applied

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _load_incident(self, incident_id: str) -> UnifiedIncident:
        incident = self.db.get(UnifiedIncident, incident_id)
        if incident is None:
            raise RuntimeError(f"unified incident {incident_id} not found")
        return incident

    def _sources_for_incident(self, incident_id: str) -> list[LayerSourceEvent]:
        links = (
            self.db.query(IncidentSourceLink)
            .filter(IncidentSourceLink.incident_id == incident_id)
            .all()
        )
        sources: list[LayerSourceEvent] = []
        for link in links:
            source = self.db.get(LayerSourceEvent, link.source_event_row_id)
            if source is not None:
                sources.append(source)
        return sources

    def _open_sources_for_incident(self, incident_id: str) -> list[LayerSourceEvent]:
        sources = self._sources_for_incident(incident_id)
        return [source for source in sources if source.source_status in OPEN_SOURCE_STATUSES]

    def _derive_unified_state(
        self, incident: UnifiedIncident, snapshot: SourceEventSnapshotIn
    ) -> DerivedUnifiedState:
        sources = self._open_sources_for_incident(incident.id)
        layer1_open = [
            source for source in sources if source.source_layer == SOURCE_LAYER_LAYER1
        ]
        layer2_open = [
            source
            for source in sources
            if source.source_layer == SOURCE_LAYER_LAYER2
            and source.source_status in LAYER2_EVENT_STATUSES
        ]

        layer1_active = any(source.source_status == "ACTIVE" for source in layer1_open)
        layer1_stale = any(source.source_status == "STALE" for source in layer1_open)
        layer1_severities = [
            str(source.source_severity)
            for source in layer1_open
            if source.source_severity in UNIFIED_INCIDENT_SEVERITIES
        ]

        if layer1_open:
            severity = (
                max(layer1_severities, key=lambda value: SEVERITY_RANK.get(value, 0))
                if layer1_severities
                else "WARNING"
            )
            severity_origin = SEVERITY_ORIGIN_LAYER1_AUTHORITY
        elif layer2_open:
            severity = "WARNING"
            severity_origin = SEVERITY_ORIGIN_LAYER3_DEFAULT
        else:
            severity = str(incident.severity or "WARNING")
            severity_origin = str(
                incident.severity_origin or SEVERITY_ORIGIN_LAYER1_AUTHORITY
            )

        if layer1_active:
            status = "ACTIVE"
        elif layer1_stale:
            status = "STALE"
        elif layer2_open:
            status = (
                "ACTIVE"
                if any(
                    source.source_status in ("CONFIRMED", "ACTIVE")
                    for source in layer2_open
                )
                else "RECOVERING"
            )
        else:
            status = "CLOSED"

        data_quality_status = "NORMAL"
        data_quality_reason = None
        if layer1_stale:
            data_quality_status = DATA_QUALITY_STALE
            data_quality_reason = "layer1_stale"
        elif snapshot.source_layer == SOURCE_LAYER_LAYER2 and snapshot.source_status == LAYER2_UNRELIABLE:
            data_quality_status = DATA_QUALITY_UNRELIABLE
            data_quality_reason = "layer2_unreliable"
        elif snapshot.source_layer == SOURCE_LAYER_LAYER2 and snapshot.source_status == LAYER2_UNAVAILABLE:
            data_quality_status = DATA_QUALITY_UNAVAILABLE
            data_quality_reason = "layer2_unavailable"

        return DerivedUnifiedState(
            status=status,
            severity=severity,
            severity_origin=severity_origin,
            data_quality_status=data_quality_status,
            data_quality_reason=data_quality_reason,
            first_detected_at_utc=incident.first_detected_at_utc,
        )

    def _set_data_quality(
        self, incident: UnifiedIncident, state: DerivedUnifiedState, *, transition_ts: datetime
    ) -> None:
        changed = (
            incident.data_quality_status != state.data_quality_status
            or incident.data_quality_reason != state.data_quality_reason
        )
        if changed:
            incident.data_quality_status = state.data_quality_status
            incident.data_quality_reason = state.data_quality_reason
            if transition_ts > (incident.last_updated_at_utc or transition_ts):
                incident.last_updated_at_utc = transition_ts
            self.db.flush()

    def _touch(self, incident: UnifiedIncident, ts: datetime) -> None:
        current = incident.last_updated_at_utc
        if current is None or (ts is not None and ts > current):
            incident.last_updated_at_utc = ts

    @staticmethod
    def _naive_utc(value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    # ------------------------------------------------------------------
    # History / severity helpers
    # ------------------------------------------------------------------
    def _open_incident(
        self,
        incident: UnifiedIncident,
        *,
        from_status: str | None,
        to_status: str,
        transition_ts: datetime,
        reason: str,
    ) -> None:
        repo.append_event_history(
            self.db,
            incident,
            from_status=from_status,
            to_status=to_status,
            reason=reason,
            occurred_at_utc=transition_ts,
        )
        self._touch(incident, transition_ts)

    def _set_severity_once(
        self,
        incident: UnifiedIncident,
        *,
        state: DerivedUnifiedState,
        from_severity: str | None,
        to_severity: str,
        origin: str,
        reason: str,
        transition_ts: datetime,
        trigger_source_event_id: str | None,
        created: bool,
    ) -> None:
        previous = str(incident.severity) if from_severity is None else from_severity
        if created or previous != state.severity or str(incident.severity_origin) != state.severity_origin:
            repo.append_severity_history(
                self.db,
                incident,
                severity=state.severity,
                severity_origin=state.severity_origin,
                reason=reason,
                changed_at_utc=transition_ts,
            )
            if (
                state.severity == "CRITICAL"
                and SEVERITY_RANK.get(str(previous), 0) < SEVERITY_RANK.get("CRITICAL", 0)
            ):
                repo.register_critical_episode(
                    self.db,
                    incident,
                    entered_at_utc=transition_ts,
                    trigger_source_event_id=trigger_source_event_id,
                )
            elif state.severity != "CRITICAL" and SEVERITY_RANK.get(str(previous), 0) >= SEVERITY_RANK.get("CRITICAL", 0):
                repo.close_critical_episode(
                    self.db,
                    incident,
                    exited_at_utc=transition_ts,
                )
