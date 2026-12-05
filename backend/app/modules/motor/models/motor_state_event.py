import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, Column, DateTime, String

from app.database.base import Base


class MotorStateEvent(Base):
    __tablename__ = "motor_state_events"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    motor_id = Column(String, nullable=False)
    source = Column(String, nullable=False)
    ts = Column(DateTime, nullable=False)
    from_state = Column(String, nullable=False)
    to_state = Column(String, nullable=False)
    reason = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        CheckConstraint("source IN ('LIVE','DUMMY','RECORDED','REPLAY','SIMULATION')", name="ck_motor_state_event_source"),
    )
