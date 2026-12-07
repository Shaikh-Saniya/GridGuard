"""Persistent ReplayRun and ReplayEvent ORM models (Phase 2)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Column, DateTime, Integer, String, UniqueConstraint

from app.database.base import Base


class ReplayRun(Base):
    __tablename__ = "replay_runs"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(String, unique=True, nullable=False, index=True)
    case_id = Column(String, nullable=False, index=True)
    device_id = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, default="IDLE")
    speed = Column(String, nullable=False, default="1x")
    current_index = Column(Integer, nullable=False, default=0)
    total_readings = Column(Integer, nullable=False, default=0)
    processed_readings = Column(Integer, nullable=False, default=0)
    valid_readings = Column(Integer, nullable=False, default=0)
    invalid_readings = Column(Integer, nullable=False, default=0)
    last_seq = Column(Integer, nullable=False, default=0)
    source_file = Column(String, nullable=True)
    current_source_timestamp = Column(String, nullable=True)
    attempt = Column(Integer, nullable=False, default=0)
    worker_id = Column(String, nullable=True)
    started_at = Column(DateTime, nullable=True)
    paused_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    last_heartbeat_at = Column(DateTime, nullable=True)
    error_code = Column(String, nullable=True)
    error_message = Column(String, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class ReplayEvent(Base):
    __tablename__ = "replay_events"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(String, nullable=False, index=True)
    seq = Column(Integer, nullable=False)
    case_id = Column(String, nullable=True)
    device_id = Column(String, nullable=True)
    source_row_index = Column(Integer, nullable=True)
    event_type = Column(String, nullable=False)
    source_timestamp = Column(String, nullable=True)
    processed_at = Column(DateTime, nullable=True)
    layer_source = Column(String, nullable=True)
    rule_id = Column(String, nullable=True)
    severity = Column(String, nullable=True)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        UniqueConstraint("run_id", "seq", name="uq_replay_events_run_seq"),
    )
