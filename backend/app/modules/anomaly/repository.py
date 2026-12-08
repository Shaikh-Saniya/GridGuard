"""Database access for anomaly results."""


from sqlalchemy.orm import Session

from app.modules.anomaly.models import AnomalyResult


class AnomalyResultRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, result: AnomalyResult) -> AnomalyResult:
        self.db.add(result)
        return result

    def recent_for(self, transformer_id: str, limit: int = 10) -> list[AnomalyResult]:
        return (
            self.db.query(AnomalyResult)
            .filter(AnomalyResult.transformer_id == transformer_id)
            .order_by(AnomalyResult.timestamp.asc())
            .limit(limit)
            .all()
        )

    def latest_for(self, transformer_id: str) -> AnomalyResult | None:
        return (
            self.db.query(AnomalyResult)
            .filter(AnomalyResult.transformer_id == transformer_id)
            .order_by(AnomalyResult.timestamp.desc())
            .first()
        )
