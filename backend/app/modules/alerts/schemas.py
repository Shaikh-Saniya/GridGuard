from datetime import datetime

from pydantic import BaseModel


class AlertBase(BaseModel):
    transformer_id: str
    alert_type: str
    severity: str
    title: str
    message: str

class AlertCreate(AlertBase):
    pass

class AlertResponse(AlertBase):
    id: str
    timestamp: datetime
    acknowledged: bool
    acknowledged_at: datetime | None = None

    class Config:
        from_attributes = True
