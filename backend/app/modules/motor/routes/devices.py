from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.models.motor_device import MotorDevice
from app.modules.motor.models.motor_run import MotorRun

router = APIRouter(prefix="/motor/devices", tags=["Motor"])


@router.get("")
def list_motor_devices(db: Session = Depends(get_db)):
    registered = db.query(MotorDevice).order_by(MotorDevice.motor_id.asc()).all()
    if registered:
        return [
            {
                "motor_id": device.motor_id,
                "name": device.name,
                "status": device.status,
                "active": device.active,
            }
            for device in registered
        ]
    motor_ids = (
        db.query(MotorRun.motor_id)
        .filter(MotorRun.motor_id.isnot(None))
        .distinct()
        .all()
    )
    ids = [row.motor_id for row in motor_ids]
    if "motor-A" not in ids:
        ids.insert(0, "motor-A")
    return [
        {
            "motor_id": motor_id,
            "name": motor_id,
            "status": "ACTIVE" if motor_id == "motor-A" else "REGISTERED",
        }
        for motor_id in ids
    ]
