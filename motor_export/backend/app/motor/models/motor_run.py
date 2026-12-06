import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, CheckConstraint, Column, DateTime, Float, String

from app.motor.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class MotorRun(Base):
    __tablename__ = "motor_runs"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(String, unique=True, nullable=False)
    original_run_id = Column(String, nullable=True)
    motor_id = Column(String, nullable=False)
    source = Column(String, nullable=False)
    started_at = Column(DateTime, default=_utcnow)
    ended_at = Column(DateTime, nullable=True)
    scenario = Column(String, nullable=True)
    speed_multiplier = Column(Float, nullable=False, default=1.0)
    status = Column(String, nullable=False, default="RUNNING")
    baseline_snapshot = Column(JSON, nullable=True)
    runtime_state_snapshot = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    __table_args__ = (
        CheckConstraint(
            "source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')",
            name="ck_motor_run_source",
        ),
    )
