from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.motor.dummy_feed import (
    list_active_dummy_scenarios,
    pause_dummy_scenario,
    reset_dummy_state,
    resume_dummy_scenario,
    start_dummy_scenario,
    stop_dummy_scenario,
)

router = APIRouter(prefix="/motor/scenario", tags=["Motor"])


class ScenarioStart(BaseModel):
    motor_id: str = "motor-A"
    scenario: Literal[
        "normal",
        "high_ambient",
        "high_load",
        "restricted_airflow",
        "slow_cooling",
        "repeated_cycling",
        "sensor_unplugged",
        "spike",
        "flatline",
    ]
    duration_s: float | None = Field(default=120.0, gt=0)
    speed_multiplier: float = Field(default=1.0, ge=0.1, le=20.0)


class ScenarioRunRef(BaseModel):
    run_id: str


@router.post("/start")
def start_scenario(payload: ScenarioStart):
    return start_dummy_scenario(
        motor_id=payload.motor_id,
        scenario=payload.scenario,
        duration_s=payload.duration_s,
        speed_multiplier=payload.speed_multiplier,
    )


@router.post("/pause")
def pause_scenario_route(payload: ScenarioRunRef):
    if not pause_dummy_scenario(payload.run_id):
        raise HTTPException(status_code=404, detail="Running scenario not found")
    return {"paused": True, "run_id": payload.run_id}


@router.post("/resume")
def resume_scenario_route(payload: ScenarioRunRef):
    if not resume_dummy_scenario(payload.run_id):
        raise HTTPException(status_code=404, detail="Paused scenario not found")
    return {"resumed": True, "run_id": payload.run_id}


@router.post("/stop")
def stop_scenario_route(payload: ScenarioRunRef):
    stopped = stop_dummy_scenario(payload.run_id)
    return {"stopped": stopped, "run_id": payload.run_id}


@router.post("/reset")
def reset_scenario_route(motor_id: str = "motor-A"):
    reset_dummy_state(motor_id)
    return {"reset": True, "motor_id": motor_id, "source": "DUMMY"}


@router.get("/active")
def active_scenarios():
    return list_active_dummy_scenarios()
