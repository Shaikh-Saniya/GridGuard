import uuid
from datetime import datetime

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
    UniqueConstraint,
)

from app.database.base import Base


class MotorReading(Base):
    __tablename__ = "motor_readings"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    motor_id = Column(String, nullable=False)
    run_id = Column(String, nullable=False)
    source = Column(String, nullable=False)
    boot_id = Column(String, nullable=True)
    seq = Column(Integer, nullable=True)
    interval_s = Column(Float, nullable=True)
    ts = Column(DateTime, nullable=False, default=datetime.utcnow)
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
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')", name="ck_motor_reading_source"),
        Index("ix_motor_readings_motor_source_ts", "motor_id", "source", "ts"),
        Index("ix_motor_readings_run_ts", "run_id", "ts"),
        UniqueConstraint("boot_id", "seq", name="uq_motor_readings_boot_seq"),
    )
