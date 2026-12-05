from fastapi import APIRouter

from app.modules.motor.config import motor_config

router = APIRouter(prefix="/motor", tags=["Motor"])


@router.get("/config")
def get_motor_config():
    return motor_config.redacted_dict()
