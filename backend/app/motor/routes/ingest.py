from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.motor.schemas.ingest import IngestPayload
from app.motor.service import MotorService

router = APIRouter(prefix="/motor", tags=["Motor"])


@router.post("/ingest")
def ingest_motor(payload: IngestPayload, db: Session = Depends(get_db)):
    return MotorService.process_ingest(payload, db)
