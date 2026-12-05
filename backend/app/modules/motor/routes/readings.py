from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.models.motor_feature import MotorFeature
from app.modules.motor.models.motor_reading import MotorReading

router = APIRouter(prefix="/motor/readings", tags=["Motor"])


@router.get("/latest")
def latest_reading(motor_id: str = "motor-A", source: str = "LIVE", db: Session = Depends(get_db)):
    reading = (
        db.query(MotorReading)
        .filter(MotorReading.motor_id == motor_id, MotorReading.source == source)
        .order_by(MotorReading.ts.desc())
        .first()
    )
    feature = None
    if reading:
        feature = (
            db.query(MotorFeature)
            .filter(MotorFeature.motor_id == motor_id, MotorFeature.source == source, MotorFeature.run_id == reading.run_id)
            .order_by(MotorFeature.ts.desc())
            .first()
        )
    return {"reading": reading, "feature": feature}


@router.get("")
def reading_history(
    motor_id: str = "motor-A",
    source: str = "LIVE",
    from_time: datetime | None = None,
    to_time: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    query = db.query(MotorReading).filter(MotorReading.motor_id == motor_id, MotorReading.source == source)
    if from_time:
        query = query.filter(MotorReading.ts >= from_time)
    if to_time:
        query = query.filter(MotorReading.ts <= to_time)
    return query.order_by(MotorReading.ts.desc()).limit(limit).all()
