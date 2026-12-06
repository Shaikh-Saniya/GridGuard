from sqlalchemy import Column, DateTime, Float, String

from app.database.base import Base


class MotorProtectiveTrip(Base):
    __tablename__ = "motor_protective_trips"

    id = Column(String, primary_key=True)
    motor_id = Column(String, nullable=False)
    source = Column(String, nullable=False)
    rule_id = Column(String, nullable=True)
    reason_code = Column(String, nullable=False)
    tripped_at = Column(DateTime, nullable=False)
    cleared_at = Column(DateTime, nullable=True)
    temperature_C = Column(Float, nullable=True)
    created_at = Column(DateTime, nullable=True)
