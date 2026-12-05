from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.modules.motor.simulation import (
    ACTIVE_SIMULATION_RUNS,
    SCENARIO_DESCRIPTIONS,
    SCENARIO_NAMES,
    run_scenario,
    stop_scenario,
)

router = APIRouter(prefix="/motor/simulation", tags=["Motor"])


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
    duration_s: float = Field(default=180.0, gt=0)
    speed_multiplier: float = Field(default=1.0, ge=0.1, le=10.0)


class SimulationStop(BaseModel):
    sim_run_id: str


@router.post("/start")
def start_simulation(payload: SimulationStart):
    sim_run_id = run_scenario(
        payload.scenario,
        payload.motor_id,
        payload.duration_s,
        payload.speed_multiplier,
    )
    return {"sim_run_id": sim_run_id}


@router.post("/stop")
def stop_simulation(payload: SimulationStop):
    stopped = stop_scenario(payload.sim_run_id)
    if not stopped:
        raise HTTPException(status_code=404, detail="Simulation run not found")
    return {"stopped": True, "sim_run_id": payload.sim_run_id}


@router.get("/active")
def active_simulations():
    return [
        {
            "sim_run_id": sim_run_id,
            "motor_id": active["motor_id"],
            "scenario": active["scenario"],
            "duration_s": active["duration_s"],
            "speed_multiplier": active["speed_multiplier"],
        }
        for sim_run_id, active in ACTIVE_SIMULATION_RUNS.items()
    ]


@router.get("/scenarios")
def simulation_scenarios():
    expected_rules = {
        "NORMAL": ["R1", "R2", "R3", "R4", "R5", "R6", "R7"],
        "HIGH_TEMPERATURE": ["R1"],
        "VERY_HIGH_TEMPERATURE": ["R1"],
        "HIGH_LOAD": ["R2"],
        "ABNORMAL_HEATING": ["R3"],
        "COOLING_PROBLEM": ["R5"],
    }
    return [
        {
            "scenario": name,
            "description": SCENARIO_DESCRIPTIONS[name],
            "expected_rules": expected_rules[name],
        }
        for name in SCENARIO_NAMES
    ]
