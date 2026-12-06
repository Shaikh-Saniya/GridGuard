import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Column, DateTime, Integer, String

from app.motor.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class MotorDevice(Base):
    __tablename__ = "motor_devices"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    device_id = Column(String, unique=True, nullable=False, index=True)
    motor_id = Column(String, nullable=False, default="motor-A")
    name = Column(String, nullable=False, default="ESP32 Motor Node")
    firmware_version = Column(String, nullable=True)
    hardware_profile = Column(String, nullable=False, default="dc_bench_12v")
    api_key_hash = Column(String, nullable=True)
    last_seen_ts = Column(DateTime, nullable=True)
    last_successful_ingest_ts = Column(DateTime, nullable=True)
    wifi_rssi = Column(Integer, nullable=True)
    uptime_s = Column(Integer, nullable=True)
    ip_address = Column(String, nullable=True)
    sensor_health_json = Column(JSON, nullable=False, default=dict)
    heartbeat_timeout_s = Column(Integer, nullable=False, default=15)
    total_ingests = Column(Integer, nullable=False, default=0)
    rejected_ingests = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)
