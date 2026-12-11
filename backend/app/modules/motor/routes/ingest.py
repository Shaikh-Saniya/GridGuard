import logging

from fastapi import APIRouter, Depends
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.schemas.ingest import IngestPayload
from app.modules.motor.service import MotorService
from app.modules.motor.ws import broadcast_motor

router = APIRouter(prefix="/motor", tags=["Motor"])
logger = logging.getLogger(__name__)


@router.post("/ingest")
async def ingest_motor(payload: IngestPayload, db: Session = Depends(get_db)):
    try:
        response = MotorService.process_ingest(payload, db)
    except Exception:
        logger.exception(
            "Motor ingest failed motor_id=%s source=%s run_id=%s timestamp=%s",
            payload.motor_id,
            payload.source,
            payload.run_id,
            payload.timestamp,
        )
        raise
    if response.get("deduplicated"):
        return response
    channel = f"motor:{payload.motor_id}:source:{payload.source}"
    try:
        subscribers = await broadcast_motor(channel, jsonable_encoder(response))
    except Exception:
        logger.exception(
            "Motor reading persisted but WebSocket broadcast failed reading_id=%s channel=%s",
            response["reading_id"],
            channel,
        )
        subscribers = 0
    logger.info(
        "Motor ingest accepted reading_id=%s motor_id=%s source=%s timestamp=%s websocket_subscribers=%s",
        response["reading_id"],
        payload.motor_id,
        payload.source,
        response["timestamp"],
        subscribers,
    )
    return response
