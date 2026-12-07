from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.modules.incidents.models.incident_event_history import IncidentEventHistory
from app.modules.incidents.models.incident_severity_history import (
    IncidentSeverityHistory,
)
from app.modules.incidents.models.incident_source_link import IncidentSourceLink
from app.modules.incidents.models.layer_source_event import LayerSourceEvent
from app.modules.incidents.models.unified_incident import UnifiedIncident


def serialize_incident(
    db: Session,
    incident: UnifiedIncident,
    *,
    include_history: bool = False,
) -> dict[str, Any]:
    links = (
        db.query(IncidentSourceLink)
        .filter(IncidentSourceLink.incident_id == incident.id)
        .all()
    )
    sources = [
        db.get(LayerSourceEvent, link.source_event_row_id)
        for link in links
    ]
    sources = sorted(
        (source for source in sources if source is not None),
        key=lambda source: source.snapshot_at_utc,
    )
    source_events = [
        {
            "source_layer": source.source_layer,
            "source_event_id": source.source_event_id,
            "rule_id": source.rule_id,
            "severity": source.source_severity,
            "deduction": source.individual_deduction or 0,
            "source_status": source.source_status,
            "source_timestamp": source.snapshot_at_utc.isoformat(),
            "snapshot": dict(source.payload or {}),
        }
        for source in sources
    ]
    result: dict[str, Any] = {
        "incident_id": incident.id,
        "device_id": incident.device_id,
        "run_id": incident.demo_run_id,
        "status": incident.status,
        "current_severity": incident.severity,
        "max_severity": incident.max_severity,
        "critical_episode_count": incident.critical_episode_count,
        "closure_reason": incident.close_reason,
        "data_quality_status": incident.data_quality_status,
        "data_quality_reason": incident.data_quality_reason,
        "first_triggered": (
            incident.first_detected_at_utc.isoformat()
            if incident.first_detected_at_utc
            else None
        ),
        "last_updated": (
            incident.last_updated_at_utc.isoformat()
            if incident.last_updated_at_utc
            else None
        ),
        "snapshot": source_events[-1]["snapshot"] if source_events else {},
        "source_events": source_events,
    }
    if include_history:
        severity_history = (
            db.query(IncidentSeverityHistory)
            .filter(IncidentSeverityHistory.incident_id == incident.id)
            .order_by(IncidentSeverityHistory.changed_at_utc.asc())
            .all()
        )
        result["severity_history"] = [
            {
                "severity": item.severity,
                "timestamp": item.changed_at_utc.isoformat(),
                "reason": item.reason,
            }
            for item in severity_history
        ]
        event_history = (
            db.query(IncidentEventHistory)
            .filter(IncidentEventHistory.incident_id == incident.id)
            .order_by(IncidentEventHistory.occurred_at_utc.asc())
            .all()
        )
        result["event_history"] = [
            {
                "from_status": item.from_status,
                "to_status": item.to_status,
                "timestamp": item.occurred_at_utc.isoformat(),
                "reason": item.reason,
            }
            for item in event_history
        ]
    return result
