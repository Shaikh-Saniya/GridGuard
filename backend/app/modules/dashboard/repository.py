"""Database access for dashboard health history."""

from datetime import datetime

from sqlalchemy.orm import Session

from app.modules.dashboard.models import HealthScore


class HealthScoreRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, score: HealthScore) -> HealthScore:
        self.db.add(score)
        return score

    def history_since(self, transformer_id: str, cutoff: datetime) -> list[HealthScore]:
        return (
            self.db.query(HealthScore)
            .filter(
                HealthScore.transformer_id == transformer_id,
                HealthScore.timestamp >= cutoff,
            )
            .order_by(HealthScore.timestamp.asc())
            .all()
        )
