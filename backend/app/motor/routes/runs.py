from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.motor.models.motor_reading import MotorReading
from app.motor.models.motor_run import MotorRun

router = APIRouter(prefix="/motor/runs", tags=["Motor"])


@router.get("")
def list_runs(
    motor_id: str | None = None,
    source: str | None = None,
    limit: int = Query(default=20, ge=1, le=500),
    db: Session = Depends(get_db),
):
    query = db.query(MotorRun)
    if motor_id:
        query = query.filter(MotorRun.motor_id == motor_id)
    if source:
        query = query.filter(MotorRun.source == source)
    return query.order_by(MotorRun.started_at.desc()).limit(limit).all()


@router.get("/{run_id}")
def run_detail(run_id: str, db: Session = Depends(get_db)):
    return db.query(MotorRun).filter(MotorRun.run_id == run_id).first()


@router.get("/{run_id}/readings")
def run_readings(
    run_id: str,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return (
        db.query(MotorReading)
        .filter(MotorReading.run_id == run_id)
        .order_by(MotorReading.ts.asc())
        .offset(offset)
        .limit(limit)
        .all()
    )
