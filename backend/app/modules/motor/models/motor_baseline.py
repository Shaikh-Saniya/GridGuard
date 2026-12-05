import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    String,
    UniqueConstraint,
)

from app.database.base import Base


class MotorBaseline(Base):
    __tablename__ = "motor_baselines"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    motor_id = Column(String, nullable=False)
    source = Column(String, nullable=False)
    metric = Column(String, nullable=False)
    mean = Column(Float, nullable=True)
    std = Column(Float, nullable=True)
    min = Column(Float, nullable=True)
    max = Column(Float, nullable=True)
    p50 = Column(Float, nullable=True)
    p95 = Column(Float, nullable=True)
    sample_count = Column(Float, nullable=False, default=0)
    seeded = Column(Boolean, nullable=False, default=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("motor_id", "source", "metric", name="uq_motor_baseline_source_metric"),
        CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')", name="ck_motor_baseline_source"),
    )
