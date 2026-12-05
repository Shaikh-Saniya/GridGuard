from datetime import datetime

from pydantic import BaseModel


class TransformerBase(BaseModel):
    transformer_code: str
    name: str
    location: str
    capacity: str = "100 MVA"
    installation_date: str = "2020-01-15"
    status: str = "Normal"

class TransformerCreate(TransformerBase):
    pass

class TransformerUpdate(BaseModel):
    name: str | None = None
    location: str | None = None
    capacity: str | None = None
    status: str | None = None

class TransformerResponse(TransformerBase):
    id: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
