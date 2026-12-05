from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.models.motor_reading import MotorReading

router = APIRouter(prefix="/motor/dq", tags=["Motor"])


@router.get("")
def data_quality(motor_id: str = "motor-A", source: str = "LIVE", db: Session = Depends(get_db)):
    reading = (
        db.query(MotorReading)
        .filter(MotorReading.motor_id == motor_id, MotorReading.source == source)
        .order_by(MotorReading.ts.desc())
        .first()
    )
    if reading is None:
        return {"score": 0.0, "valid_sensors": 0, "total_sensors": 5}
    status = reading.validity_status or {}
    valid = sum(1 for item in status.values() if item.get("reason") == "OK")
    return {"score": valid / 5 * 100.0, "valid_sensors": valid, "total_sensors": 5}
