from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.motor.database import get_motor_db
from app.motor.models.motor_feature import MotorFeature
from app.motor.models.motor_reading import MotorReading

router = APIRouter(prefix="/motor/readings", tags=["Motor"])


@router.get("/latest")
def latest_reading(motor_id: str = "motor-A", source: str = "LIVE", db: Session = Depends(get_motor_db)):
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
            .filter(
                MotorFeature.motor_id == motor_id,
                MotorFeature.source == source,
                MotorFeature.run_id == reading.run_id,
            )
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
    db: Session = Depends(get_motor_db),
):
    query = db.query(MotorReading).filter(MotorReading.motor_id == motor_id, MotorReading.source == source)
    if from_time:
        query = query.filter(MotorReading.ts >= from_time)
    if to_time:
        query = query.filter(MotorReading.ts <= to_time)
    readings = query.order_by(MotorReading.ts.desc()).limit(limit).all()

    feat_query = db.query(MotorFeature).filter(MotorFeature.motor_id == motor_id, MotorFeature.source == source)
    if from_time:
        feat_query = feat_query.filter(MotorFeature.ts >= from_time)
    if to_time:
        feat_query = feat_query.filter(MotorFeature.ts <= to_time)
    features = feat_query.order_by(MotorFeature.ts.desc()).limit(limit).all()
    feat_by_ts = {f.ts: f for f in features}

    return [
        {
            "reading": r,
            "feature": feat_by_ts.get(r.ts),
        }
        for r in readings
    ]
