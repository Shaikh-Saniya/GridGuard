from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

MotorSource = Literal["LIVE", "DUMMY", "RECORDED", "REPLAY", "SIMULATION"]
SensorStatus = Literal["valid", "invalid", "unavailable", "disconnected"]


class IngestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    timestamp: datetime = Field(..., description="ISO-8601 UTC timestamp")
    run_id: str
    source: MotorSource
    motor_id: str
    boot_id: str | None = None
    seq: int | None = Field(default=None, ge=0)
    interval_s: float | None = None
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
    sensor_status: dict[str, SensorStatus] = Field(default_factory=dict)
    acquisition_timing_ms: dict[str, float | None] = Field(default_factory=dict)


class ValiditySensor(BaseModel):
    ok: bool
    reason: str


class HealthBlock(BaseModel):
    score: float
    band: str
    status: str
    provisional: bool
    highest_active_severity: str | None


class DataQualityBlock(BaseModel):
    score: float
    valid_sensors: int
    total_sensors: int


class IngestResponse(BaseModel):
    reading_id: str
    motor_id: str
    source: MotorSource
    accepted: bool
    timestamp: datetime
    t_amb: float | None = None
    humidity: float | None = None
    t_motor: float | None = None
    current_mA: float | None = None
    voltage_V: float | None = None
    vibration_count: int | None = None
    power_W_derived: float | None = None
    raw_value: dict[str, Any] = Field(default_factory=dict)
    validity: dict[str, ValiditySensor]
    state: str
    features: dict[str, Any]
    rules: list[dict[str, Any]]
    health: HealthBlock
    data_quality: DataQualityBlock
    alarm: bool
