from datetime import datetime

from pydantic import BaseModel


class ReportCreate(BaseModel):
    title: str
    report_type: str # DAILY, WEEKLY, MONTHLY, CUSTOM
    from_date: str | None = None
    to_date: str | None = None

class ReportResponse(BaseModel):
    id: str
    title: str
    report_type: str
    date_range: str
    file_format: str
    file_path: str | None = None
    generated_at: datetime

    class Config:
        from_attributes = True
