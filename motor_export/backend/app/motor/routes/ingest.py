from __future__ import annotations

import hashlib
import os
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.motor.config import motor_config
from app.motor.database import get_motor_db
from app.motor.models.motor_device import MotorDevice
from app.motor.schemas.ingest import IngestPayload
from app.motor.service import MotorService
from app.motor.ws import broadcast_motor, broadcast_motor_state

router = APIRouter(prefix="/motor", tags=["Motor"])


def _hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def _verify_device_auth(
    payload: IngestPayload,
    db: Session,
    x_device_key: str | None,
) -> None:
    if payload.source != "LIVE":
        return

    auth_mode = str(motor_config.iot.get("auth_mode", "optional_key")).lower()
    env_keys_raw = os.getenv("MOTOR_DEVICE_API_KEYS", "").strip()
    env_keys = {k.strip() for k in env_keys_raw.split(",") if k.strip()}

    device_id = payload.device_id or f"esp32-{payload.motor_id}"
    device = db.query(MotorDevice).filter(MotorDevice.device_id == device_id).first()

    requires_key = auth_mode == "required" or (
        device is not None and bool(device.api_key_hash)
    ) or bool(env_keys)

    if not requires_key and x_device_key is None:
        return

    if not x_device_key:
        if device is not None:
            device.rejected_ingests = int(device.rejected_ingests or 0) + 1
            db.commit()
        raise HTTPException(
            status_code=401,
            detail="Missing X-Device-Key header for authenticated LIVE motor ingestion",
        )

    valid = False
    if device is not None and device.api_key_hash:
        valid = secrets.compare_digest(_hash_key(x_device_key), device.api_key_hash)
    if not valid and env_keys:
        valid = any(secrets.compare_digest(x_device_key, allowed) for allowed in env_keys)
    if not valid and auth_mode == "optional_key" and not env_keys and (device is None or not device.api_key_hash):
        valid = True

    if not valid:
        if device is not None:
            device.rejected_ingests = int(device.rejected_ingests or 0) + 1
            db.commit()
        raise HTTPException(status_code=403, detail="Invalid device API key")


@router.post("/ingest")
async def ingest_motor(
    payload: IngestPayload,
    request: Request,
    db: Session = Depends(get_motor_db),
    x_device_key: str | None = Header(default=None, alias="X-Device-Key"),
):
    _verify_device_auth(payload, db, x_device_key)
    client_ip = request.client.host if request.client else None
    response = MotorService.process_ingest(payload, db, client_ip=client_ip)
    channel = f"motor:{payload.motor_id}:source:{payload.source}"
    await broadcast_motor(channel, {"type": "motor_reading", **response})
    if response.get("state_transitioned"):
        await broadcast_motor_state(
            payload.motor_id,
            {
                "type": "motor_state",
                "motor_id": payload.motor_id,
                "source": payload.source,
                "state": response["state"],
                "reason": response.get("state_reason"),
                "timestamp": response["timestamp"],
            },
        )
    return response
