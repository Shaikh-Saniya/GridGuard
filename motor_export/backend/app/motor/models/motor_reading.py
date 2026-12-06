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
    Integer,
    String,
)

from app.motor.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class MotorReading(Base):
    __tablename__ = "motor_readings"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    motor_id = Column(String, nullable=False)
    device_id = Column(String, nullable=True)
    run_id = Column(String, nullable=False)
    source = Column(String, nullable=False)
    ts = Column(DateTime, nullable=False, default=_utcnow)
    t_amb = Column(Float, nullable=True)
    humidity = Column(Float, nullable=True)
    t_motor = Column(Float, nullable=True)
    current_mA = Column(Float, nullable=True)
    voltage_V = Column(Float, nullable=True)
    power_W = Column(Float, nullable=True)
    vibration_count = Column(Integer, nullable=True)
    pwm_setting = Column(Integer, nullable=True)
    motor_state = Column(String, nullable=True)
    sensor_ok = Column(Boolean, nullable=False, default=True)
    reason_code = Column(String, nullable=True)
    validity_status = Column(JSON, nullable=True)
    raw_value = Column(JSON, nullable=True)
    label = Column(String, nullable=True)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    __table_args__ = (
        CheckConstraint(
            "source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')",
            name="ck_motor_reading_source",
        ),
        Index("ix_motor_readings_motor_source_ts", "motor_id", "source", "ts"),
        Index("ix_motor_readings_run_ts", "run_id", "ts"),
    )
