import uuid
from datetime import datetime, timezone

from sqlalchemy import (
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


class MotorFeature(Base):
    __tablename__ = "motor_features"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    motor_id = Column(String, nullable=False)
    source = Column(String, nullable=False)
    run_id = Column(String, nullable=False)
    ts = Column(DateTime, nullable=False)
    t_amb = Column(Float, nullable=True)
    t_motor = Column(Float, nullable=True)
    humidity = Column(Float, nullable=True)
    current_mA = Column(Float, nullable=True)
    voltage_V = Column(Float, nullable=True)
    power_W = Column(Float, nullable=True)
    power_source = Column(String, nullable=True)
    vibration_rate_per_min = Column(Float, nullable=True)
    delta_t = Column(Float, nullable=True)
    rise_rate_c_per_min = Column(Float, nullable=True)
    tau_s = Column(Float, nullable=True)
    cycle_count_abnormal = Column(Float, nullable=True)
    degree_minutes_window = Column(Float, nullable=False, default=0.0)
    degree_minutes_lifetime = Column(Float, nullable=False, default=0.0)
    expected_temp_C = Column(Float, nullable=True)
    residual_K = Column(Float, nullable=True)
    ewma_residual_K = Column(Float, nullable=True)
    cusum_pos = Column(Float, nullable=True)
    cusum_neg = Column(Float, nullable=True)
    cold_start = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    __table_args__ = (
        CheckConstraint(
            "source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')",
            name="ck_motor_feature_source",
        ),
        Index("ix_motor_features_motor_source_ts", "motor_id", "source", "ts"),
    )
