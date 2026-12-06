from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.motor.database import get_motor_db
from app.motor.models.motor_health_history import MotorHealthHistory

router = APIRouter(prefix="/motor/health", tags=["Motor"])


@router.get("")
def health_history(
    motor_id: str = "motor-A",
    source: str = "LIVE",
    db: Session = Depends(get_motor_db),
):
    latest = (
        db.query(MotorHealthHistory)
        .filter(MotorHealthHistory.motor_id == motor_id, MotorHealthHistory.source == source)
        .order_by(MotorHealthHistory.ts.desc())
        .first()
    )
    history = (
        db.query(MotorHealthHistory)
        .filter(MotorHealthHistory.motor_id == motor_id, MotorHealthHistory.source == source)
        .order_by(MotorHealthHistory.ts.asc())
        .limit(200)
        .all()
    )
    return {"latest": latest, "history": history}
