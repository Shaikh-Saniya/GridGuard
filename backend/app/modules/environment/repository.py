"""Database access for environmental readings."""

from sqlalchemy.orm import Session

from app.modules.environment.models import EnvironmentalReading


class EnvironmentalReadingRepository:
    def __init__(self, db: Session):
        self.db = db

    def count(self) -> int:
        return self.db.query(EnvironmentalReading).count()

    def latest(self) -> EnvironmentalReading | None:
        return (
            self.db.query(EnvironmentalReading)
            .order_by(EnvironmentalReading.timestamp.desc())
            .first()
        )
