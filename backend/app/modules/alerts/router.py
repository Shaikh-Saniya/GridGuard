
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.alerts.repository import AlertRepository
from app.modules.alerts.schemas import AlertResponse
from app.modules.replay.active_state import (
    build_replay_snapshot,
    get_active_replay_run,
    is_primary_replay_target,
    synthesize_replay_alerts,
)
from app.modules.transformer.repository import TransformerRepository

router = APIRouter(prefix="/alerts", tags=["Alerts"])


@router.get("", response_model=list[AlertResponse])
def get_alerts(
    transformer_id: str | None = Query(default=None),
    acknowledged: bool | None = Query(default=None),
    limit: int = Query(default=50),
    db: Session = Depends(get_db),
):
    if is_primary_replay_target(db, transformer_id):
        replay_run = get_active_replay_run(db)
        if replay_run is not None:
            snap = build_replay_snapshot(db, replay_run)
            replay_alerts = synthesize_replay_alerts(snap, transformer_code="TX-101")
            if acknowledged is not None:
                replay_alerts = [a for a in replay_alerts if a["acknowledged"] is acknowledged]
            return [AlertResponse(**a) for a in replay_alerts[:limit]]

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
