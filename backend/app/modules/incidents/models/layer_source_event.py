"""Source-event snapshot persisted in the backend database.

Both Layer 1 alerts/events and Layer 2 event states are stored here as
normalized snapshots. The row identity is a deterministic composite
fingerprint (source layer + device + source event id + original event start
timestamp) so that a source event is never duplicated and never mapped to more
than one unified incident.

State-only snapshots (for example Layer 2 ``CANDIDATE``, ``UNRELIABLE`` or
``UNAVAILABLE``) have no source event id; they receive a deterministic
state-snapshot fingerprint instead so they are persisted rather than bridged.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    Text,
)

from app.database.base import Base
from app.modules.incidents.constants import (
    SEVERITY_ORIGINS,
    SOURCE_LAYERS,
    SOURCE_STATUSES,
    sql_in,
)


class LayerSourceEvent(Base):
    __tablename__ = "layer_source_events"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))

    # Composite identity: layer + device + source event id + original start.
    # For state-only snapshots this is a deterministic state fingerprint.
    source_fingerprint = Column(String, nullable=False, unique=True)
    demo_run_id = Column(String, nullable=True)
    source_layer = Column(String, nullable=False)
    device_id = Column(String, nullable=False)

    source_event_id = Column(String, nullable=True)
    event_start_at_utc = Column(DateTime, nullable=True)
    is_confirmed_event = Column(Boolean, nullable=False, default=False)

    source_status = Column(String, nullable=False)
    source_severity = Column(String, nullable=True)
    severity_origin = Column(String, nullable=True)
    rule_id = Column(String, nullable=True)
    individual_deduction = Column(
        Integer,
        nullable=True,
    )
    confirmed_at_utc = Column(DateTime, nullable=True)
    event_end_at_utc = Column(DateTime, nullable=True)
    close_reason = Column(String, nullable=True)

    # Original, unmodified timestamp text and the source timezone convention,
    # retained for audit alongside the UTC-normalized values.
    original_start_timestamp_text = Column(String, nullable=True)
    original_timezone_name = Column(String, nullable=True)

    snapshot_at_utc = Column(DateTime, nullable=False)
    first_seen_at_utc = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_seen_at_utc = Column(DateTime, nullable=False, default=datetime.utcnow)

    payload = Column(JSON, nullable=False, default=dict)
    contract_version = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        CheckConstraint(
            f"source_layer IN ({sql_in(SOURCE_LAYERS)})",
            name="ck_layer_source_event_layer",
        ),
        CheckConstraint(
            f"source_status IN ({sql_in(SOURCE_STATUSES)})",
            name="ck_layer_source_event_status",
        ),
        CheckConstraint(
            "source_severity IS NULL OR source_severity IN ('WARNING','CRITICAL')",
            name="ck_layer_source_event_severity",
        ),
        CheckConstraint(
            f"severity_origin IS NULL OR severity_origin IN ({sql_in(SEVERITY_ORIGINS)})",
            name="ck_layer_source_event_severity_origin",
        ),
        Index(
            "ix_layer_source_events_device_layer_status",
            "device_id",
            "source_layer",
            "source_status",
        ),
        Index("ix_layer_source_events_demo_run", "demo_run_id"),
        Index(
            "ix_layer_source_events_event",
            "source_layer",
            "device_id",
            "source_event_id",
            "event_start_at_utc",
        ),
    )
