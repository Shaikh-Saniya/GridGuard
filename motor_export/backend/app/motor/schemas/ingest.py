from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MotorSource = Literal["LIVE", "DUMMY", "RECORDED", "REPLAY", "SIMULATION"]

_ID_RE = re.compile(r"^[a-zA-Z0-9._-]{2,64}$")


class IngestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    timestamp: datetime = Field(..., description="ISO-8601 UTC timestamp")
    run_id: str = Field(..., min_length=1, max_length=128)
    source: MotorSource
    motor_id: str = Field(..., min_length=2, max_length=64)
    device_id: str | None = Field(default=None, max_length=64)
    t_amb: float | None = None
    humidity: float | None = None
    t_motor: float | None = None
    current_mA: float | None = Field(default=None, alias="current_mA")
    voltage_V: float | None = Field(default=None, alias="voltage_V")
    power_W: float | None = None
    vibration_count: int | None = None
    pwm_setting: int = 0
    motor_state: str = "OFF"
    sensor_ok: bool = True
    reason_code: str = "OK"
    label: str | None = None
    wifi_rssi: int | None = None
    uptime_s: int | None = None
    firmware_version: str | None = None
    hardware_profile: str | None = None

    @field_validator("motor_id")
    @classmethod
    def validate_motor_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not _ID_RE.match(cleaned):
            raise ValueError("motor_id must match ^[a-zA-Z0-9._-]{2,64}$")
        return cleaned

    @field_validator("device_id")
    @classmethod
    def validate_device_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not _ID_RE.match(cleaned):
            raise ValueError("device_id must match ^[a-zA-Z0-9._-]{2,64}$")
        return cleaned


class ValiditySensor(BaseModel):
    ok: bool
    reason: str
    detail: str | None = None


class HealthBlock(BaseModel):
    score: float
    band: str
    status: str
    provisional: bool
    highest_active_severity: str | None
    breakdown: dict[str, Any] = Field(default_factory=dict)
    explanation: str = ""
    disclaimer: str = (
        "Diagnostic software health indicator only; not a certified electrical safety or failure probability."
    )


class DataQualityBlock(BaseModel):
    score: float
    valid_sensors: int
    total_sensors: int


class IngestResponse(BaseModel):
    reading_id: str
    accepted: bool
    source: str
    motor_id: str
    device_id: str | None = None
    timestamp: str
    power_W_derived: float | None = None
    validity: dict[str, ValiditySensor]
    state: str
    features: dict[str, Any]
    rules: list[dict[str, Any]]
    health: HealthBlock
    data_quality: DataQualityBlock
    alarm: bool
    protective_trip: dict[str, Any] = Field(default_factory=dict)
