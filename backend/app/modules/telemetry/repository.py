"""Database access for sensor telemetry."""

from datetime import datetime

from sqlalchemy.orm import Session

from app.modules.telemetry.models import SensorReading


class SensorReadingRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, reading: SensorReading) -> SensorReading:
        self.db.add(reading)
        self.db.commit()
        self.db.refresh(reading)
        return reading

    def latest_for(self, transformer_id: str) -> SensorReading | None:
        return (
            self.db.query(SensorReading)
            .filter(SensorReading.transformer_id == transformer_id)
            .order_by(SensorReading.timestamp.desc())
            .first()
        )

    def latest_window(self, transformer_id: str, limit: int = 96) -> list[SensorReading]:
        """Return the most recent ``limit`` readings, oldest first.

        ``order_by(...desc()).limit(limit)`` selects the *latest* window; the
        rows are then reversed so sequence consumers receive chronological
        order.
        """
        rows = (
            self.db.query(SensorReading)
            .filter(SensorReading.transformer_id == transformer_id)
            .order_by(SensorReading.timestamp.desc())
            .limit(limit)
            .all()
        )
        return list(reversed(rows))

    def list_for_transformer(
        self,
        transformer_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
    ) -> list[SensorReading]:
        query = self.db.query(SensorReading).filter(
            SensorReading.transformer_id == transformer_id
        )
        if from_date:
            query = query.filter(SensorReading.timestamp >= from_date)
        if to_date:
            query = query.filter(SensorReading.timestamp <= to_date)
        return (
            query.order_by(SensorReading.timestamp.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )

    def recent(self, limit: int = 100) -> list[SensorReading]:
        return (
            self.db.query(SensorReading)
            .order_by(SensorReading.timestamp.desc())
            .limit(limit)
            .all()
        )
