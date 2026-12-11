from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.models.motor_health_history import MotorHealthHistory

router = APIRouter(prefix="/motor/health", tags=["Motor"])


@router.get("")
def health_history(
    motor_id: str = "motor-A",
    source: str = "LIVE",
    db: Session = Depends(get_db),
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
        .order_by(MotorHealthHistory.ts.desc())
        .limit(100)
        .all()
    )
    history.reverse()
    def serialize(item):
        if item is None:
            return None
        breakdown = item.breakdown_json or {}
        total_deduction = round(
            sum(float(result.get("deduction") or 0.0) for result in breakdown.values()),
            2,
        )
        return {
            "id": item.id,
            "motor_id": item.motor_id,
            "source": item.source,
            "ts": item.ts,
            "score": item.score,
            "band": item.band,
            "status": item.status,
            "provisional": item.provisional,
            "highest_active_severity": item.highest_active_severity,
            "breakdown_json": breakdown,
            "total_deduction": total_deduction,
            "created_at": item.created_at,
            "updated_at": item.updated_at,
        }

    return {
        "latest": serialize(latest),
        "history": [serialize(item) for item in history],
    }
