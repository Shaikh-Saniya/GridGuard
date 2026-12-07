from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, String, UniqueConstraint

from app.database.base import Base


class Layer1RuleStateRecord(Base):
    __tablename__ = "layer1_rule_states"

    device_id = Column(String, primary_key=True)
    rule_id = Column(String, primary_key=True)
    state = Column(JSON, nullable=False)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class Layer1AlertRecord(Base):
    __tablename__ = "layer1_alert_records"

    alert_id = Column(String, primary_key=True)
    device_id = Column(String, nullable=False, index=True)
    rule_id = Column(String, nullable=False, index=True)
    alert = Column(JSON, nullable=False)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class Layer1ReadingIdentity(Base):
    __tablename__ = "layer1_reading_identities"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    device_id = Column(String, nullable=False, index=True)
    timestamp_utc = Column(String, nullable=False)
    payload_hash = Column(String, nullable=False)
    reading = Column(JSON, nullable=False)
    processed_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("device_id", "timestamp_utc", name="uq_layer1_reading_identity"),
    )


class Layer1ConfigurationRecord(Base):
    __tablename__ = "layer1_configuration_records"

    configuration_version = Column(String, primary_key=True)
    configuration_hash = Column(String, nullable=False)
    recorded_at = Column(DateTime, nullable=False, default=datetime.utcnow)
