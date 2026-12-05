"""Database access for maintenance recommendations."""

from sqlalchemy.orm import Session

from app.modules.maintenance.models import MaintenanceRecommendation


class MaintenanceRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, recommendation: MaintenanceRecommendation) -> MaintenanceRecommendation:
        self.db.add(recommendation)
        return recommendation

    def count_for(self, transformer_id: str) -> int:
        return (
            self.db.query(MaintenanceRecommendation)
            .filter(MaintenanceRecommendation.transformer_id == transformer_id)
            .count()
        )
