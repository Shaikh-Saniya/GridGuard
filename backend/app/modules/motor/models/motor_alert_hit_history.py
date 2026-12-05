import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
)

from app.database.base import Base


class MotorAlertHitHistory(Base):
    __tablename__ = "motor_alert_hit_history"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    alert_id = Column(String, ForeignKey("motor_alerts.id", ondelete="CASCADE"), nullable=False)
    event_ts = Column(DateTime, nullable=False)
    severity = Column(String, nullable=False)
    reason_code = Column(String, nullable=False)
    source = Column(String, nullable=False)
    run_id = Column(String, nullable=True)
    evidence = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        CheckConstraint("severity IN ('WARNING','CRITICAL')", name="ck_motor_alert_hit_severity"),
        CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')", name="ck_motor_alert_hit_source"),
        Index("ix_motor_alert_hit_alert_ts", "alert_id", "event_ts"),
    )
