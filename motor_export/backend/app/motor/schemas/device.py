from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class DeviceRegisterRequest(BaseModel):
    device_id: str = Field(..., min_length=2, max_length=64)
    motor_id: str = Field(default="motor-A", min_length=2, max_length=64)
    name: str = Field(default="ESP32 Motor Monitor", min_length=1, max_length=128)
    firmware_version: str | None = None
    hardware_profile: str = Field(default="dc_bench_12v")
    api_key: str | None = Field(default=None, min_length=8, max_length=128)
    heartbeat_timeout_s: int = Field(default=15, ge=5, le=3600)


class DeviceStatusResponse(BaseModel):
    device_id: str
    motor_id: str
    name: str
    status: str  # ONLINE | DEGRADED | OFFLINE
    connected: bool
    firmware_version: str | None = None
    hardware_profile: str
    ina219_safe_for_profile: bool
    last_seen_ts: datetime | None = None
    last_successful_ingest_ts: datetime | None = None
    seconds_since_last_seen: float | None = None
    heartbeat_timeout_s: int
    wifi_rssi: int | None = None
    uptime_s: int | None = None
    ip_address: str | None = None
    sensor_health: dict[str, Any] = Field(default_factory=dict)
    total_ingests: int = 0
    rejected_ingests: int = 0
    auth_configured: bool = False
