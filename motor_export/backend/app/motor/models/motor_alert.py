import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Index,
    Integer,
    String,
)

from app.motor.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class MotorAlert(Base):
    __tablename__ = "motor_alerts"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    motor_id = Column(String, nullable=False)
    source = Column(String, nullable=False)
    ts = Column(DateTime, nullable=False, default=_utcnow)
    alert_kind = Column(String, nullable=False)
    rule_id = Column(String, nullable=True)
    reason_code = Column(String, nullable=False)
    reason = Column(String, nullable=False)
    status = Column(String, nullable=False, default="ACTIVE")
    severity = Column(String, nullable=False)
    hit_count = Column(Integer, nullable=False, default=1)
    last_seen_ts = Column(DateTime, nullable=False, default=_utcnow)
    cleared_ts = Column(DateTime, nullable=True)
    auto_cleared = Column(Boolean, nullable=False, default=False)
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
            name="ck_motor_alert_source",
        ),
        CheckConstraint("status IN ('ACTIVE','CLEARED')", name="ck_motor_alert_status"),
        CheckConstraint("severity IN ('WARNING','CRITICAL')", name="ck_motor_alert_severity"),
        CheckConstraint(
            "alert_kind IN ('RULE_WARNING','RULE_CRITICAL','ESCALATION','PROTECTIVE_TRIP')",
            name="ck_motor_alert_kind",
        ),
        Index("ix_motor_alert_motor_source_status_seen", "motor_id", "source", "status", "last_seen_ts"),
        Index("ix_motor_alert_dedup", "motor_id", "source", "alert_kind", "rule_id", "reason_code"),
    )
