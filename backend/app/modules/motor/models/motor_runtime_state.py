import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    String,
    UniqueConstraint,
)

from app.database.base import Base


class MotorRuntimeState(Base):
    __tablename__ = "motor_runtime_state"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    motor_id = Column(String, nullable=False)
    source = Column(String, nullable=False)
    last_ts = Column(DateTime, nullable=True)
    ewma_residual_K = Column(Float, nullable=True)
    cusum_pos = Column(Float, nullable=True)
    cusum_neg = Column(Float, nullable=True)
    cycle_count_abnormal = Column(Float, nullable=False, default=0)
    last_abnormal_cycle_ts = Column(DateTime, nullable=True)
    above_high_flag = Column(Boolean, nullable=False, default=False)
    degree_minutes_window = Column(Float, nullable=False, default=0.0)
    degree_minutes_lifetime = Column(Float, nullable=False, default=0.0)
    last_baseline_snapshot_id = Column(String, nullable=True)
    protective_trip_latched = Column(Boolean, nullable=False, default=False)
    protective_trip_rule = Column(String, nullable=True)
    protective_clear_since = Column(DateTime, nullable=True)
    rule_state = Column(JSON, nullable=False, default=dict)
    per_sensor_last_valid_ts = Column(JSON, nullable=False, default=dict)
    per_sensor_last_value = Column(JSON, nullable=False, default=dict)
    calibration_status = Column(String, nullable=False, default="default")
    motor_state = Column(String, nullable=False, default="OFF")
    motor_state_entered_at = Column(DateTime, nullable=True)
    starting_entered_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("motor_id", "source", name="uq_motor_runtime_motor_source"),
        CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')", name="ck_motor_runtime_source"),
        CheckConstraint("calibration_status IN ('default','calibrated')", name="ck_motor_runtime_calibration"),
    )
