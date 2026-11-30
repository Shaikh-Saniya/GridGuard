from typing import Literal
from uuid import uuid4

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/motor/scenario", tags=["Motor"])

_active: dict[str, dict] = {}


class ScenarioStart(BaseModel):
    motor_id: str = "motor-A"
    scenario: Literal["normal", "high_ambient", "high_load", "restricted_airflow", "slow_cooling", "repeated_cycling", "sensor_unplugged", "spike", "flatline"]
    duration_s: float | None = None
    speed_multiplier: float = 1.0


class ScenarioStop(BaseModel):
    run_id: str


@router.post("/start")
def start_scenario(payload: ScenarioStart):
    run_id = f"dummy_{uuid4().hex}"
    _active[run_id] = {
        "motor_id": payload.motor_id,
        "scenario": payload.scenario,
        "run_id": run_id,
        "duration_s": payload.duration_s,
        "speed_multiplier": payload.speed_multiplier,
    }
    return {"run_id": run_id}


@router.post("/stop")
def stop_scenario(payload: ScenarioStop):
    removed = _active.pop(payload.run_id, None)
    return {"stopped": removed is not None, "run_id": payload.run_id}


@router.get("/active")
def active_scenarios():
    return list(_active.values())
