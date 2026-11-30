from pydantic import BaseModel
from typing import Optional, Dict, Any, List
from datetime import datetime

class AnomalyResultResponse(BaseModel):
    id: Optional[str] = None
    transformer_id: str
    timestamp: datetime
    anomaly_score: float
    reconstruction_error: float
    threshold: float
    is_anomaly: bool
    status: str
    health_score: float
    risk_category: str # "LOW", "MEDIUM", "HIGH", "CRITICAL"
    temperature_deviation: Optional[float] = None
    explanation: Optional[str] = None
    raw_features: Optional[Dict[str, float]] = None

    class Config:
        from_attributes = True

class ReconstructionPoint(BaseModel):
    x: Optional[int] = None
    timestamp: Optional[str] = None
    value: float
    is_anomaly: bool

class AnomalyHistoryResponse(BaseModel):
    transformer_id: str
    current_result: AnomalyResultResponse
    model_status: str
    reconstruction_history: List[ReconstructionPoint] = []
