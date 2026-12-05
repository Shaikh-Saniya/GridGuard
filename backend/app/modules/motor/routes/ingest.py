from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.schemas.ingest import IngestPayload
from app.modules.motor.service import MotorService
from app.modules.motor.ws import broadcast_motor

router = APIRouter(prefix="/motor", tags=["Motor"])


@router.post("/ingest")
async def ingest_motor(payload: IngestPayload, db: Session = Depends(get_db)):
    response = MotorService.process_ingest(payload, db)
    channel = f"motor:{payload.motor_id}:source:{payload.source}"
    await broadcast_motor(channel, response)
    return response
