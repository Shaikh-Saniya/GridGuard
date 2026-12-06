from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.motor.config import motor_config
from app.motor.database import get_motor_db
from app.motor.models.motor_baseline import MotorBaseline

router = APIRouter(prefix="/motor", tags=["Motor"])


@router.get("/config")
def get_motor_config():
    return motor_config.redacted_dict()


@router.get("/baselines")
def get_motor_baselines(
    motor_id: str = "motor-A",
    source: str = "LIVE",
    db: Session = Depends(get_motor_db),
):
    rows = (
        db.query(MotorBaseline)
        .filter(MotorBaseline.motor_id == motor_id, MotorBaseline.source == source)
        .order_by(MotorBaseline.metric.asc())
        .all()
    )
    return {
        "motor_id": motor_id,
        "source": source,
        "min_samples_required": motor_config.baseline["min_samples"],
        "baselines": rows,
    }
