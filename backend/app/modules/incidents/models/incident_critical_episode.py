"""Critical-episode tracking for unified incidents.

The unified incident keeps its own critical-episode count, separate from the
Layer 1 source alert's count. Episode rows are keyed by a deterministic
fingerprint so a replay cannot double count an episode.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)

from app.database.base import Base


class IncidentCriticalEpisode(Base):
    __tablename__ = "incident_critical_episodes"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    incident_id = Column(
        String,
        ForeignKey("unified_incidents.id", ondelete="CASCADE"),
        nullable=False,
    )
    episode_index = Column(Integer, nullable=False)
    entered_at_utc = Column(DateTime, nullable=False)
    exited_at_utc = Column(DateTime, nullable=True)
    trigger_source_event_id = Column(String, nullable=True)
    episode_fingerprint = Column(String, nullable=False, unique=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint(
            "incident_id",
            "episode_index",
            name="uq_incident_critical_episode_index",
        ),
        Index(
            "ix_incident_critical_episodes_incident",
            "incident_id",
        ),
    )
