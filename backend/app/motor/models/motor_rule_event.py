import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, Column, DateTime, Float, JSON, String
from sqlalchemy import Index

from app.core.database import Base


class MotorRuleEvent(Base):
    __tablename__ = "motor_rule_events"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    motor_id = Column(String, nullable=False)
    source = Column(String, nullable=False)
    run_id = Column(String, nullable=False)
    ts = Column(DateTime, nullable=False)
    rule_id = Column(String, nullable=False)
    status = Column(String, nullable=False)
    level = Column(String, nullable=True)
    value = Column(Float, nullable=True)
    threshold = Column(Float, nullable=True)
    reason = Column(String, nullable=False)
    reason_code = Column(String, nullable=False)
    requires = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY')", name="ck_motor_rule_event_source"),
        CheckConstraint("rule_id IN ('R1','R2','R3','R4','R5','R6','R7')", name="ck_motor_rule_id"),
        CheckConstraint("level IS NULL OR level IN ('Normal','Warning','Critical')", name="ck_motor_rule_level"),
        Index("ix_motor_rule_events_motor_source_rule_ts", "motor_id", "source", "rule_id", "ts"),
    )
