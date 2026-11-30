from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime

class RecommendedAction(BaseModel):
    action: str
    priority: str = "WARNING" # CHECK, WARNING, CRITICAL

class MaintenanceResponse(BaseModel):
    id: Optional[str] = None
    transformer_id: str
    timestamp: datetime
    health_score: float
    anomaly_score: float
    reconstruction_error: float
    risk_category: str # "LOW", "MEDIUM", "HIGH", "CRITICAL"
    risk_level: str # "Low Risk", "Moderate Risk", "High Risk", "Critical Risk"
    risk_score: float # percentage 0-100
    is_anomaly: bool
    recommended_actions: List[str]
    reasons: List[str]
    suggested_timeframe: str = "Within 3 Days"
    is_resolved: bool = False

    class Config:
        from_attributes = True
