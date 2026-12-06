from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.motor.database import get_motor_db
from app.motor.models.motor_alert import MotorAlert
from app.motor.models.motor_alert_hit_history import MotorAlertHitHistory

router = APIRouter(prefix="/motor/alerts", tags=["Motor"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.get("")
def list_alerts(
    motor_id: str | None = None,
    source: str | None = None,
    status: str | None = None,
    severity: str | None = None,
    acknowledged: bool | None = None,
    alert_kind: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_motor_db),
):
    query = db.query(MotorAlert)
    if motor_id:
        query = query.filter(MotorAlert.motor_id == motor_id)
    if source:
        query = query.filter(MotorAlert.source == source)
    if status:
        query = query.filter(MotorAlert.status == status)
    if severity:
        query = query.filter(MotorAlert.severity == severity)
    if acknowledged is not None:
        query = query.filter(MotorAlert.acknowledged == acknowledged)
    if alert_kind:
        query = query.filter(MotorAlert.alert_kind == alert_kind)
    return query.order_by(MotorAlert.last_seen_ts.desc()).offset(offset).limit(limit).all()


@router.get("/{alert_id}")
def alert_detail(alert_id: str, db: Session = Depends(get_motor_db)):
    alert = db.query(MotorAlert).filter(MotorAlert.id == alert_id).first()
    if alert is None:
        raise HTTPException(status_code=404, detail="Motor alert not found")
    history = (
        db.query(MotorAlertHitHistory)
        .filter(MotorAlertHitHistory.alert_id == alert_id)
        .order_by(MotorAlertHitHistory.event_ts.asc())
        .all()
    )
    return {
        "id": alert.id,
        "motor_id": alert.motor_id,
        "source": alert.source,
        "alert_kind": alert.alert_kind,
        "rule_id": alert.rule_id,
        "reason_code": alert.reason_code,
        "reason": alert.reason,
        "severity": alert.severity,
        "status": alert.status,
        "hit_count": alert.hit_count,
        "last_seen_ts": alert.last_seen_ts,
        "cleared_ts": alert.cleared_ts,
        "auto_cleared": alert.auto_cleared,
        "acknowledged": alert.acknowledged,
        "acknowledged_at": alert.acknowledged_at,
        "acknowledged_by": alert.acknowledged_by,
        "hit_history": [
            {
                "event_ts": item.event_ts,
                "severity": item.severity,
                "reason_code": item.reason_code,
                "source": item.source,
                "run_id": item.run_id,
                "evidence": item.evidence,
            }
            for item in history
        ],
    }


@router.post("/{alert_id}/ack")
def acknowledge_alert(alert_id: str, db: Session = Depends(get_motor_db)):
    alert = db.query(MotorAlert).filter(MotorAlert.id == alert_id).first()
    if alert is None:
        raise HTTPException(status_code=404, detail="Motor alert not found")
    if alert.acknowledged:
        raise HTTPException(status_code=409, detail="Motor alert already acknowledged")
    alert.acknowledged = True
    alert.acknowledged_at = _utcnow()
    alert.acknowledged_by = "operator"
    db.commit()
    db.refresh(alert)
    return alert_detail(alert_id, db)
