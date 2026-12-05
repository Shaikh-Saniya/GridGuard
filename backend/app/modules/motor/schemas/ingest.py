from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

MotorSource = Literal["LIVE", "DUMMY", "RECORDED", "REPLAY", "SIMULATION"]


class IngestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    timestamp: datetime = Field(..., description="ISO-8601 UTC timestamp")
    run_id: str
    source: MotorSource
    motor_id: str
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
    accepted: bool
    power_W_derived: float | None = None
    validity: dict[str, ValiditySensor]
    state: str
    features: dict[str, Any]
    rules: list[dict[str, Any]]
    health: HealthBlock
    data_quality: DataQualityBlock
    alarm: bool
