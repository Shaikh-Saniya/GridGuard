"""Database access for alerts."""

import builtins
from datetime import datetime

from sqlalchemy.orm import Session

from app.modules.alerts.models import Alert


class AlertRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, alert_id: str) -> Alert | None:
        return self.db.query(Alert).filter(Alert.id == alert_id).first()

    def list(
        self,
        *,
        transformer_id: str | None = None,
        acknowledged: bool | None = None,
        limit: int = 50,
    ) -> list[Alert]:
        query = self.db.query(Alert)
        if transformer_id:
            query = query.filter(Alert.transformer_id == transformer_id)
        if acknowledged is not None:
            query = query.filter(Alert.acknowledged == acknowledged)
        return query.order_by(Alert.timestamp.desc()).limit(limit).all()

    def count_active(self, transformer_id: str) -> int:
        return (
            self.db.query(Alert)
            .filter(Alert.transformer_id == transformer_id, Alert.acknowledged.is_(False))
            .count()
        )

    def add(self, alert: Alert) -> Alert:
        self.db.add(alert)
        return alert

    def add_all(self, alerts: builtins.list[Alert]) -> None:
        self.db.add_all(alerts)

    def acknowledge(self, alert: Alert) -> Alert:
        alert.acknowledged = True
        alert.acknowledged_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(alert)
        return alert
