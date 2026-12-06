import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    Index,
    String,
)

from app.motor.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class MotorHealthHistory(Base):
    __tablename__ = "motor_health_history"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    motor_id = Column(String, nullable=False)
    source = Column(String, nullable=False)
    ts = Column(DateTime, nullable=False)
    score = Column(Float, nullable=False)
    band = Column(String, nullable=False)
    status = Column(String, nullable=False)
    provisional = Column(Boolean, nullable=False, default=False)
    highest_active_severity = Column(String, nullable=True)
    breakdown_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    __table_args__ = (
        CheckConstraint(
            "source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')",
            name="ck_motor_health_source",
        ),
        CheckConstraint(
            "band IN ('Healthy','Warning','Good','Degraded','Poor','Critical')",
            name="ck_motor_health_band",
        ),
        CheckConstraint(
            "status IN ('OK','PROVISIONAL','PROTECTIVE_TRIP')",
            name="ck_motor_health_status",
        ),
        Index("ix_motor_health_motor_source_ts", "motor_id", "source", "ts"),
    )
