from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.motor.config import motor_config
from app.motor.database import get_motor_db
from app.motor.models.motor_device import MotorDevice
from app.motor.schemas.device import DeviceRegisterRequest, DeviceStatusResponse

router = APIRouter(prefix="/motor/devices", tags=["Motor IoT"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _serialize_device(dev: MotorDevice) -> DeviceStatusResponse:
    now = _utcnow()
    timeout_s = int(dev.heartbeat_timeout_s or motor_config.iot["heartbeat_timeout_s"])
    secs_since: float | None = None
    connected = False
    status = "OFFLINE"

    if dev.last_seen_ts is not None:
        secs_since = round(max(0.0, (now - dev.last_seen_ts).total_seconds()), 2)
        if secs_since <= timeout_s:
            connected = True
            sensor_health = dev.sensor_health_json or {}
            bad_sensors = sum(
                1 for item in sensor_health.values() if isinstance(item, dict) and not item.get("ok", True)
            )
            status = "DEGRADED" if bad_sensors > 0 else "ONLINE"

    profile_cfg = motor_config.electrical_profiles.get(dev.hardware_profile, {})
    return DeviceStatusResponse(
        device_id=dev.device_id,
        motor_id=dev.motor_id,
        name=dev.name,
        status=status,
        connected=connected,
        firmware_version=dev.firmware_version,
        hardware_profile=dev.hardware_profile,
        ina219_safe_for_profile=bool(profile_cfg.get("ina219_safe", False)),
        last_seen_ts=dev.last_seen_ts,
        last_successful_ingest_ts=dev.last_successful_ingest_ts,
        seconds_since_last_seen=secs_since,
        heartbeat_timeout_s=timeout_s,
        wifi_rssi=dev.wifi_rssi,
        uptime_s=dev.uptime_s,
        ip_address=dev.ip_address,
        sensor_health=dev.sensor_health_json or {},
        total_ingests=int(dev.total_ingests or 0),
        rejected_ingests=int(dev.rejected_ingests or 0),
        auth_configured=bool(dev.api_key_hash),
    )


@router.get("", response_model=list[DeviceStatusResponse])
def list_devices(motor_id: str | None = None, db: Session = Depends(get_motor_db)):
    query = db.query(MotorDevice)
    if motor_id:
        query = query.filter(MotorDevice.motor_id == motor_id)
    devices = query.order_by(MotorDevice.updated_at.desc()).all()
    return [_serialize_device(d) for d in devices]


@router.post("/register", response_model=DeviceStatusResponse)
def register_device(payload: DeviceRegisterRequest, db: Session = Depends(get_motor_db)):
    if payload.hardware_profile not in motor_config.electrical_profiles:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown hardware_profile '{payload.hardware_profile}'. Allowed: {list(motor_config.electrical_profiles)}",
        )
    device = db.query(MotorDevice).filter(MotorDevice.device_id == payload.device_id).first()
    if device is None:
        device = MotorDevice(device_id=payload.device_id)
        db.add(device)
    device.motor_id = payload.motor_id
    device.name = payload.name
    device.firmware_version = payload.firmware_version
    device.hardware_profile = payload.hardware_profile
    device.heartbeat_timeout_s = payload.heartbeat_timeout_s
    if payload.api_key:
        device.api_key_hash = hashlib.sha256(payload.api_key.encode("utf-8")).hexdigest()
    db.commit()
    db.refresh(device)
    return _serialize_device(device)


@router.get("/{device_id}", response_model=DeviceStatusResponse)
def get_device(device_id: str, db: Session = Depends(get_motor_db)):
    device = db.query(MotorDevice).filter(MotorDevice.device_id == device_id).first()
    if device is None:
        raise HTTPException(status_code=404, detail="Motor device not found")
    return _serialize_device(device)
