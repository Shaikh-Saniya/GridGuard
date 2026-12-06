from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.motor.simulation import (
    SCENARIO_DEFAULT_PARAMS,
    SCENARIO_DESCRIPTIONS,
    SCENARIO_NAMES,
    get_simulation_status,
    pause_scenario,
    reset_scenario,
    resume_scenario,
    run_scenario,
    set_scenario_speed,
    stop_scenario,
)

router = APIRouter(prefix="/motor/simulation", tags=["Motor Simulation"])


class SimulationStart(BaseModel):
    scenario: Literal[
        "NORMAL",
        "HIGH_TEMPERATURE",
        "VERY_HIGH_TEMPERATURE",
        "HIGH_LOAD",
        "ABNORMAL_HEATING",
        "COOLING_PROBLEM",
    ]
    motor_id: str = "motor-A"
    duration_s: float = Field(default=180.0, gt=0, le=3600)
    speed_multiplier: float = Field(default=1.0, ge=0.1, le=20.0)
    params: dict[str, Any] | None = None


class SimulationStop(BaseModel):
    sim_run_id: str


class SimulationSpeed(BaseModel):
    sim_run_id: str
    speed_multiplier: float = Field(..., ge=0.1, le=20.0)


@router.post("/start")
def start_simulation(payload: SimulationStart):
    sim_run_id = run_scenario(
        payload.scenario,
        payload.motor_id,
        payload.duration_s,
        payload.speed_multiplier,
        params=payload.params,
    )
    return {
        "sim_run_id": sim_run_id,
        "motor_id": payload.motor_id,
        "scenario": payload.scenario,
        "source": "SIMULATION",
        "synthetic": True,
    }


@router.post("/pause")
def pause_simulation(payload: SimulationStop):
    res = pause_scenario(payload.sim_run_id)
    if res is None:
        raise HTTPException(status_code=404, detail="Simulation run not found")
    return res


@router.post("/resume")
def resume_simulation(payload: SimulationStop):
    res = resume_scenario(payload.sim_run_id)
    if res is None:
        raise HTTPException(status_code=404, detail="Simulation run not found or stopped")
    return res


@router.post("/speed")
def change_simulation_speed(payload: SimulationSpeed):
    res = set_scenario_speed(payload.sim_run_id, payload.speed_multiplier)
    if res is None:
        raise HTTPException(status_code=404, detail="Simulation run not found")
    return res


@router.post("/stop")
def stop_simulation(payload: SimulationStop):
    stopped = stop_scenario(payload.sim_run_id)
    if not stopped:
        raise HTTPException(status_code=404, detail="Simulation run not found")
    return {"stopped": True, "sim_run_id": payload.sim_run_id}


@router.post("/reset")
def reset_simulation(motor_id: str = "motor-A"):
    return reset_scenario(motor_id)


@router.get("/active")
def active_simulations(motor_id: str | None = None):
    return get_simulation_status(motor_id)


@router.get("/scenarios")
def simulation_scenarios():
    expected_rules = {
        "NORMAL": [],
        "HIGH_TEMPERATURE": ["R4", "R1"],
        "VERY_HIGH_TEMPERATURE": ["R1", "R7"],
        "HIGH_LOAD": ["R2"],
        "ABNORMAL_HEATING": ["R3", "R6"],
        "COOLING_PROBLEM": ["R5"],
    }
    return [
        {
            "scenario": name,
            "description": SCENARIO_DESCRIPTIONS[name],
            "expected_rules": expected_rules[name],
            "default_params": SCENARIO_DEFAULT_PARAMS.get(name, {}),
            "synthetic": True,
        }
        for name in SCENARIO_NAMES
    ]
