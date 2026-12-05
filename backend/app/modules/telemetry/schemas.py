from datetime import datetime

from pydantic import BaseModel, Field, FiniteFloat


class TelemetryPayload(BaseModel):
    transformer_id: str = Field(..., description="Transformer code or UUID (e.g. TX-101)")
    timestamp: datetime | None = Field(default_factory=datetime.utcnow)
    temperature: FiniteFloat = Field(..., description="Transformer surface/oil temperature in °C")
    ambient_temperature: FiniteFloat | None = Field(default=32.7, description="Ambient temperature in °C")
    humidity: float = Field(..., description="Relative humidity in %")
    vibration: float = Field(..., description="Vibration level in mm/s")
    current: float = Field(..., description="Load current in Amperes")
    voltage: float | None = Field(default=230.0, description="Line voltage in Volts")
    load: float | None = Field(default=None, description="Current load reading")
    power_factor: float | None = Field(default=0.95)

class TelemetryResponse(TelemetryPayload):
    id: str
    created_at: datetime | None = None

    class Config:
        from_attributes = True

class TelemetryHistoryQuery(BaseModel):
    from_date: datetime | None = None
    to_date: datetime | None = None
    interval: str | None = "5m"
    limit: int = 100
    offset: int = 0
