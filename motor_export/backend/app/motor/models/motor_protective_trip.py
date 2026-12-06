import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, Float, Index, String

from app.motor.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class MotorProtectiveTripEvent(Base):
    __tablename__ = "motor_protective_trips"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    motor_id = Column(String, nullable=False)
    source = Column(String, nullable=False)
    run_id = Column(String, nullable=True)
    trip_rule = Column(String, nullable=False)
    reason = Column(String, nullable=False)
    trigger_value = Column(Float, nullable=True)
    threshold = Column(Float, nullable=True)
    latched_at = Column(DateTime, nullable=False, default=_utcnow)
    active = Column(Boolean, nullable=False, default=True)
    acknowledged = Column(Boolean, nullable=False, default=False)
    acknowledged_at = Column(DateTime, nullable=True)
    acknowledged_by = Column(String(64), nullable=True)
    reset_at = Column(DateTime, nullable=True)
    reset_by = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    __table_args__ = (
        CheckConstraint(
            "source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')",
            name="ck_motor_trip_source",
        ),
        Index("ix_motor_trips_motor_source_ts", "motor_id", "source", "latched_at"),
    )
