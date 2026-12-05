from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.v1.ws import broadcast_telemetry
from app.database.dependencies import get_db
from app.modules.simulation.service import DevelopmentSimulatorService

router = APIRouter(prefix="/dev", tags=["Development Simulator"])


@router.post("/simulate")
async def trigger_simulation_tick(
    transformer_id: str = Query(default="TX-101"),
    db: Session = Depends(get_db),
):
    """
    Manually triggers a development simulator telemetry tick.
    Produces realistic noisy sensor data, computes thermal stress, runs the
    configured inference path, evaluates rules, and records alerts.
    """
    result = await run_in_threadpool(DevelopmentSimulatorService.generate_tick, db, transformer_id)
    if result.get("sensor_data"):
        await broadcast_telemetry(result["transformer_id"], {
            "transformer_id": result["transformer_id"],
            "timestamp": result["timestamp"],
            "health_score": result["health_score"],
            "thermal_stress_index": result["thermal_stress_index"],
            "thermal_stress_level": result["thermal_stress_level"],
            "status": result["status"],
            "anomaly": result["anomaly"],
            **result["sensor_data"],
        })
    return {"success": True, "data": result}
