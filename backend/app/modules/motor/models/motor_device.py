from sqlalchemy import Boolean, Column, DateTime, String

from app.database.base import Base


class MotorDevice(Base):
    __tablename__ = "motor_devices"

    motor_id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    status = Column(String, nullable=False, default="REGISTERED")
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=True)
