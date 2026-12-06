"""Append-only unified-incident state/event history.

Records every unified status transition (creation, ACTIVE/RECOVERING/STALE/
CLOSED). Rows are never mutated. The deterministic ``history_fingerprint`` makes
replay idempotent.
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
    UNIFIED_INCIDENT_STATUSES,
    sql_in,
)


class IncidentEventHistory(Base):
    __tablename__ = "incident_event_history"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    incident_id = Column(
        String,
        ForeignKey("unified_incidents.id", ondelete="CASCADE"),
        nullable=False,
    )
    from_status = Column(String, nullable=True)
    to_status = Column(String, nullable=False)
    reason = Column(String, nullable=False)
    occurred_at_utc = Column(DateTime, nullable=False)
    history_fingerprint = Column(String, nullable=False, unique=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        CheckConstraint(
            f"from_status IS NULL OR from_status IN ({sql_in(UNIFIED_INCIDENT_STATUSES)})",
            name="ck_incident_event_history_from_status",
        ),
        CheckConstraint(
            f"to_status IN ({sql_in(UNIFIED_INCIDENT_STATUSES)})",
            name="ck_incident_event_history_to_status",
        ),
        Index(
            "ix_incident_event_history_incident_occurred",
            "incident_id",
            "occurred_at_utc",
        ),
    )
