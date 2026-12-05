"""Database access for generated reports."""


from sqlalchemy.orm import Session

from app.modules.reports.models import Report


class ReportRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_recent(self) -> list[Report]:
        return self.db.query(Report).order_by(Report.generated_at.desc()).all()

    def get(self, report_id: str) -> Report | None:
        return self.db.query(Report).filter(Report.id == report_id).first()

    def latest_of_type(self, report_type: str) -> Report | None:
        return (
            self.db.query(Report)
            .filter(Report.report_type == report_type)
            .order_by(Report.generated_at.desc())
            .first()
        )

    def count(self) -> int:
        return self.db.query(Report).count()
