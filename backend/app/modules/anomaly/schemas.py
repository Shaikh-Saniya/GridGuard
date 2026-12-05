from datetime import datetime

from pydantic import BaseModel


class AnomalyResultResponse(BaseModel):
    id: str | None = None
    transformer_id: str
    timestamp: datetime
    anomaly_score: float
    reconstruction_error: float
    threshold: float
    is_anomaly: bool
    status: str
    health_score: float
    risk_category: str # "LOW", "MEDIUM", "HIGH", "CRITICAL"
    temperature_deviation: float | None = None
    explanation: str | None = None
    raw_features: dict[str, float] | None = None

    class Config:
        from_attributes = True

class ReconstructionPoint(BaseModel):
    x: int | None = None
    timestamp: str | None = None
    value: float
    is_anomaly: bool

class AnomalyHistoryResponse(BaseModel):
    transformer_id: str
    current_result: AnomalyResultResponse
    model_status: str
    reconstruction_history: list[ReconstructionPoint] = []
