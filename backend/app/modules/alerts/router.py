
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.alerts.repository import AlertRepository
from app.modules.alerts.schemas import AlertResponse
from app.modules.transformer.repository import TransformerRepository

router = APIRouter(prefix="/alerts", tags=["Alerts"])


@router.get("", response_model=list[AlertResponse])
def get_alerts(
    transformer_id: str | None = Query(default=None),
    acknowledged: bool | None = Query(default=None),
    limit: int = Query(default=50),
    db: Session = Depends(get_db),
):
    internal_id = None
    if transformer_id:
        tx = TransformerRepository(db).get(transformer_id)
        internal_id = tx.id if tx else None

    alerts = AlertRepository(db).list(
        transformer_id=internal_id, acknowledged=acknowledged, limit=limit
    )
    return [AlertResponse.model_validate(a) for a in alerts]


@router.patch("/{alert_id}/acknowledge", response_model=AlertResponse)
def acknowledge_alert(alert_id: str, db: Session = Depends(get_db)):
    repository = AlertRepository(db)
    alert = repository.get(alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    return repository.acknowledge(alert)
