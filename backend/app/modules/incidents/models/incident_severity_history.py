"""Append-only unified-incident severity history.

Rows are never updated or deleted. A deterministic ``history_fingerprint`` makes
re-persistence of the same transition idempotent.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
)

from app.database.base import Base
from app.modules.incidents.constants import (
    SEVERITY_ORIGINS,
    UNIFIED_INCIDENT_SEVERITIES,
    sql_in,
)


class IncidentSeverityHistory(Base):
    __tablename__ = "incident_severity_history"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    incident_id = Column(
        String,
        ForeignKey("unified_incidents.id", ondelete="CASCADE"),
        nullable=False,
    )
    severity = Column(String, nullable=False)
    severity_origin = Column(String, nullable=False)
    reason = Column(String, nullable=False)
    changed_at_utc = Column(DateTime, nullable=False)
    history_fingerprint = Column(String, nullable=False, unique=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        CheckConstraint(
            f"severity IN ({sql_in(UNIFIED_INCIDENT_SEVERITIES)})",
            name="ck_incident_severity_history_severity",
        ),
        CheckConstraint(
            f"severity_origin IN ({sql_in(SEVERITY_ORIGINS)})",
            name="ck_incident_severity_history_origin",
        ),
        Index(
            "ix_incident_severity_history_incident_changed",
            "incident_id",
            "changed_at_utc",
        ),
    )
