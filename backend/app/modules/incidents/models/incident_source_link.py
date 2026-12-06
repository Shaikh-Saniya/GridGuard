"""Idempotent mapping between a unified incident and a source-event snapshot."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)

from app.database.base import Base


class IncidentSourceLink(Base):
    __tablename__ = "incident_source_links"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    incident_id = Column(
        String,
        ForeignKey("unified_incidents.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_event_row_id = Column(
        String,
        ForeignKey("layer_source_events.id", ondelete="CASCADE"),
        nullable=False,
    )
    association_rule = Column(String, nullable=False)
    linked_at_utc = Column(DateTime, nullable=False, default=datetime.utcnow)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        # A source event maps to at most one unified incident: no duplicate
        # incidents per source event.
        UniqueConstraint("source_event_row_id", name="uq_incident_source_event"),
        UniqueConstraint(
            "incident_id",
            "source_event_row_id",
            name="uq_incident_source_pair",
        ),
        Index("ix_incident_source_links_incident", "incident_id"),
    )
