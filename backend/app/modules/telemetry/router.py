from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.v1.ws import broadcast_telemetry
from app.database.dependencies import get_db
from app.modules.incidents.models.unified_incident import UnifiedIncident
from app.modules.incidents.serialization import serialize_incident
from app.modules.replay.active_state import (
    build_replay_snapshot,
    get_active_replay_run,
    is_primary_replay_target,
)
from app.modules.telemetry.repository import SensorReadingRepository
from app.modules.telemetry.schemas import TelemetryPayload, TelemetryResponse
from app.modules.telemetry.service import TelemetryService
from app.modules.transformer.repository import TransformerRepository

router = APIRouter(tags=["Telemetry Ingestion & History"])

@router.post("/telemetry")
async def ingest_telemetry(payload: TelemetryPayload, db: Session = Depends(get_db)):
    """
    ESP32 Hardware & Development Simulator Software Ingestion Endpoint.
    Validates payload using Pydantic, calculates thermal stress, triggers ML inference,
    updates health score, evaluates maintenance recommendations, and emits alerts.
    """
    result = await run_in_threadpool(TelemetryService.process_telemetry, db, payload)
    await broadcast_telemetry(result["transformer_id"], {
        "transformer_id": result["transformer_id"],
        "timestamp": result["timestamp"],
        "temperature": payload.temperature,
        "ambient_temperature": payload.ambient_temperature,
        "humidity": payload.humidity,
        "vibration": payload.vibration,
        "current": payload.current,
        "voltage": payload.voltage,
        "health_score": result["health_score"],
        "thermal_stress_index": result["thermal_stress_index"],
        "thermal_stress_level": result["thermal_stress_level"],
        "status": result["status"],
        "anomaly": result["anomaly"],
    })
    for incident_id in dict.fromkeys(result.get("layer3_incident_ids") or []):
        incident = db.get(UnifiedIncident, incident_id)
        if incident is None:
            raise RuntimeError(
                f"Layer 3 incident {incident_id} was not found after telemetry ingestion"
            )
        await broadcast_telemetry(
            result["transformer_id"],
            {
                "event": "incident.updated",
                "incident": serialize_incident(db, incident),
            },
        )
    return {"success": True, "data": result}

@router.get("/transformers/{transformer_id}/telemetry", response_model=list[TelemetryResponse])
def get_telemetry_history(
    transformer_id: str,
    limit: int = Query(default=100, le=1000),
    offset: int = Query(default=0, ge=0),
    from_date: datetime | None = None,
    to_date: datetime | None = None,
    db: Session = Depends(get_db)
):
    tx = TransformerRepository(db).get(transformer_id)
    if not tx:
        return []

    if is_primary_replay_target(db, transformer_id):
        replay_run = get_active_replay_run(db)
        if replay_run is not None:
            snap = build_replay_snapshot(db, replay_run)
            points = snap["valid_points"]
            if from_date:
                points = [p for p in points if p["timestamp"] >= from_date]
            if to_date:
                points = [p for p in points if p["timestamp"] <= to_date]
            points = list(reversed(points))
            sliced = points[offset : offset + limit]
            return [
                TelemetryResponse(
                    id=f"{replay_run.run_id}-seq-{p['seq']}",
                    transformer_id=tx.transformer_code,
                    timestamp=p["timestamp"],
                    temperature=p["oti"],
                    ambient_temperature=p["ati"],
                    humidity=0.0,
                    vibration=0.0,
                    current=p["current"],
                    voltage=p["voltage"],
                    load=p["current"],
                    power_factor=0.95,
                )
                for p in sliced
            ]

    readings = SensorReadingRepository(db).list_for_transformer(
        tx.id,
        limit=limit,
        offset=offset,
        from_date=from_date,
        to_date=to_date,
    )

    # Map back transformer_code into response
    res = []
    for r in readings:
        data = TelemetryResponse.model_validate(r)
        data.transformer_id = tx.transformer_code
        res.append(data)
    return res
