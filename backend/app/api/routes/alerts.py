from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime
from app.core.database import get_db
from app.models.alert import Alert
from app.models.transformer import Transformer
from app.schemas.alert import AlertResponse

router = APIRouter(prefix="/alerts", tags=["Alerts"])

@router.get("", response_model=List[AlertResponse])
def get_alerts(
    transformer_id: Optional[str] = Query(default=None),
    acknowledged: Optional[bool] = Query(default=None),
    limit: int = Query(default=50),
    db: Session = Depends(get_db)
):
    query = db.query(Alert)

    if transformer_id:
        tx = (
            db.query(Transformer)
            .filter((Transformer.id == transformer_id) | (Transformer.transformer_code == transformer_id))
            .first()
        )
        if tx:
            query = query.filter(Alert.transformer_id == tx.id)

    if acknowledged is not None:
        query = query.filter(Alert.acknowledged == acknowledged)

    alerts = query.order_by(Alert.timestamp.desc()).limit(limit).all()

    if not alerts:
        return []

    res = []
    for a in alerts:
        data = AlertResponse.model_validate(a)
        res.append(data)
    return res

@router.patch("/{alert_id}/acknowledge", response_model=AlertResponse)
def acknowledge_alert(alert_id: str, db: Session = Depends(get_db)):
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    
    alert.acknowledged = True
    alert.acknowledged_at = datetime.utcnow()
    db.commit()
    db.refresh(alert)
    return alert
