"""Unified Layer 3 incident.

One incident groups one or more source events that the association policy has
explicitly linked (same device, same demo run, overlapping active intervals,
supported by a scenario/correlation rule). Overlapping intervals alone never
merge incidents.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Index,
    Integer,
    String,
)

from app.database.base import Base
from app.modules.incidents.constants import (
    DATA_QUALITY_STATUSES,
    SEVERITY_ORIGINS,
    SOURCE_LAYERS,
    UNIFIED_INCIDENT_SEVERITIES,
    UNIFIED_INCIDENT_STATUSES,
    sql_in,
)


class UnifiedIncident(Base):
    __tablename__ = "unified_incidents"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    incident_key = Column(String, nullable=False, unique=True)
    demo_run_id = Column(String, nullable=True)
    device_id = Column(String, nullable=False)

    status = Column(String, nullable=False, default="ACTIVE")
    severity = Column(String, nullable=False, default="WARNING")
    severity_origin = Column(String, nullable=False, default="LAYER1_AUTHORITY")
    max_severity = Column(String, nullable=False, default="WARNING")

    # Unified incident critical episodes are counted separately and idempotently
    # from the Layer 1 source alert's own critical episode history.
    critical_episode_count = Column(Integer, nullable=False, default=0)

    primary_source_layer = Column(String, nullable=True)
    association_policy_version = Column(String, nullable=False)

    # Data quality is deliberately separate from lifecycle status so STALE,
    # UNRELIABLE and UNAVAILABLE remain distinguishable from NORMAL.
    data_quality_status = Column(
        String, nullable=False, default="NORMAL", server_default="NORMAL"
    )
    data_quality_reason = Column(String, nullable=True)

    first_detected_at_utc = Column(DateTime, nullable=False)
    last_updated_at_utc = Column(DateTime, nullable=False)
    closed_at_utc = Column(DateTime, nullable=True)
    close_reason = Column(String, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        CheckConstraint(
            f"status IN ({sql_in(UNIFIED_INCIDENT_STATUSES)})",
            name="ck_unified_incident_status",
        ),
        CheckConstraint(
            f"severity IN ({sql_in(UNIFIED_INCIDENT_SEVERITIES)})",
            name="ck_unified_incident_severity",
        ),
        CheckConstraint(
            f"max_severity IN ({sql_in(UNIFIED_INCIDENT_SEVERITIES)})",
            name="ck_unified_incident_max_severity",
        ),
        CheckConstraint(
            f"severity_origin IN ({sql_in(SEVERITY_ORIGINS)})",
            name="ck_unified_incident_severity_origin",
        ),
        CheckConstraint(
            f"primary_source_layer IS NULL OR primary_source_layer IN ({sql_in(SOURCE_LAYERS)})",
            name="ck_unified_incident_primary_layer",
        ),
        CheckConstraint(
            f"data_quality_status IN ({sql_in(DATA_QUALITY_STATUSES)})",
            name="ck_unified_incident_data_quality",
        ),
        Index("ix_unified_incidents_device_status", "device_id", "status"),
        Index("ix_unified_incidents_demo_run", "demo_run_id"),
    )
