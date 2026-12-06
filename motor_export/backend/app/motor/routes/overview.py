from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.motor.config import motor_config
from app.motor.database import get_motor_db
from app.motor.models.motor_alert import MotorAlert
from app.motor.models.motor_device import MotorDevice
from app.motor.models.motor_feature import MotorFeature
from app.motor.models.motor_health_history import MotorHealthHistory
from app.motor.models.motor_reading import MotorReading
from app.motor.models.motor_rule_event import MotorRuleEvent
from app.motor.models.motor_runtime_state import MotorRuntimeState
from app.motor.routes.devices import _serialize_device
from app.motor.simulation import get_simulation_status
from app.motor.replay import get_replay_statuses

router = APIRouter(tags=["Motor Overview"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.get("/motor/overview")
def motor_overview(
    motor_id: str = "motor-A",
    source: str = "LIVE",
    db: Session = Depends(get_motor_db),
):
    latest_reading = (
        db.query(MotorReading)
        .filter(MotorReading.motor_id == motor_id, MotorReading.source == source)
        .order_by(MotorReading.ts.desc())
        .first()
    )
    latest_feature = (
        db.query(MotorFeature)
        .filter(MotorFeature.motor_id == motor_id, MotorFeature.source == source)
        .order_by(MotorFeature.ts.desc())
        .first()
    )
    latest_health = (
        db.query(MotorHealthHistory)
        .filter(MotorHealthHistory.motor_id == motor_id, MotorHealthHistory.source == source)
        .order_by(MotorHealthHistory.ts.desc())
        .first()
    )
    runtime = (
        db.query(MotorRuntimeState)
        .filter(MotorRuntimeState.motor_id == motor_id, MotorRuntimeState.source == source)
        .first()
    )
    active_alerts = (
        db.query(MotorAlert)
        .filter(
            MotorAlert.motor_id == motor_id,
            MotorAlert.source == source,
            MotorAlert.status == "ACTIVE",
        )
        .order_by(MotorAlert.last_seen_ts.desc())
        .limit(20)
        .all()
    )
    recent_alerts = (
        db.query(MotorAlert)
        .filter(MotorAlert.motor_id == motor_id)
        .order_by(MotorAlert.last_seen_ts.desc())
        .limit(15)
        .all()
    )
    rules = []
    for rule_id in ("R1", "R2", "R3", "R4", "R5", "R6", "R7"):
        item = (
            db.query(MotorRuleEvent)
            .filter(
                MotorRuleEvent.motor_id == motor_id,
                MotorRuleEvent.source == source,
                MotorRuleEvent.rule_id == rule_id,
            )
            .order_by(MotorRuleEvent.ts.desc())
            .first()
        )
        if item:
            rules.append(item)

    devices = [
        _serialize_device(d)
        for d in db.query(MotorDevice).filter(MotorDevice.motor_id == motor_id).all()
    ]
    online_device = any(d.connected for d in devices)
    if source == "LIVE":
        effective_connectivity = (
            "LIVE"
            if online_device
            else ("SENSOR_ERROR" if runtime and runtime.motor_state == "SENSOR_ERROR" else "OFFLINE")
        )
    else:
        effective_connectivity = source

    return {
        "motor_id": motor_id,
        "source": source,
        "effective_status": effective_connectivity,
        "online": online_device,
        "motor_state": runtime.motor_state if runtime else "OFF",
        "protective_trip_latched": bool(runtime.protective_trip_latched) if runtime else False,
        "protective_trip_rule": runtime.protective_trip_rule if runtime else None,
        "latest_reading": latest_reading,
        "latest_feature": latest_feature,
        "latest_health": latest_health,
        "active_alerts": active_alerts,
        "recent_alerts": recent_alerts,
        "rules": rules,
        "devices": devices,
        "active_simulations": get_simulation_status(motor_id),
        "active_replays": get_replay_statuses(motor_id),
        "heartbeat_timeout_s": motor_config.iot["heartbeat_timeout_s"],
        "server_time_utc": _utcnow().isoformat() + "Z",
    }


@router.get("/unified/overview")
def unified_overview(
    request: Request,
    motor_id: str = "motor-A",
    motor_source: str = "LIVE",
    db: Session = Depends(get_motor_db),
):
    """Combined Transformer + Motor overview preserving independent source semantics."""
    tx_db = request.app.state.db
    tx_replay = request.app.state.replay_manager.get_state(include_history=False)
    tx_metrics = tx_db.get_overview_metrics()
    motor_data = motor_overview(motor_id=motor_id, source=motor_source, db=db)

    # Also inspect SIMULATION source separately so UI can show active simulation without spoofing LIVE
    sim_health = (
        db.query(MotorHealthHistory)
        .filter(MotorHealthHistory.motor_id == motor_id, MotorHealthHistory.source == "SIMULATION")
        .order_by(MotorHealthHistory.ts.desc())
        .first()
    )

    return {
        "transformer": {
            "source_label": tx_replay.get("data_label", "SIMULATED"),
            "replay_status": tx_replay.get("status", "idle"),
            "case_id": tx_replay.get("case_id"),
            "scenario_name": tx_replay.get("scenario_name"),
            "severity": (tx_replay.get("latest_layer3") or {}).get("current_severity", "NORMAL"),
            "metrics": tx_metrics,
        },
        "motor": motor_data,
        "motor_simulation_health": sim_health,
    }
