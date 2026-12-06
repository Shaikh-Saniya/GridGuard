from __future__ import annotations

import math
import random
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.motor.baseline import baseline_store
from app.motor.config import motor_config
from app.motor.database import SessionLocal
from app.motor.models.motor_run import MotorRun
from app.motor.models.motor_runtime_state import MotorRuntimeState
from app.motor.schemas.ingest import IngestPayload
from app.motor.service import MotorService
from app.motor.validity import clear_sensor_histories
from app.motor.ws import schedule_broadcast

SCENARIO_NAMES = (
    "NORMAL",
    "HIGH_TEMPERATURE",
    "VERY_HIGH_TEMPERATURE",
    "HIGH_LOAD",
    "ABNORMAL_HEATING",
    "COOLING_PROBLEM",
)

SCENARIO_DESCRIPTIONS = {
    "NORMAL": "Normal ambient, load, and thermal curve.",
    "HIGH_TEMPERATURE": "Elevated motor temperature with other values normal.",
    "VERY_HIGH_TEMPERATURE": "Sustained critical ambient and motor temperature.",
    "HIGH_LOAD": "Overrated current and power, with an elevated ambient temperature.",
    "ABNORMAL_HEATING": "Unusually fast motor temperature rise, targeting R3 (and R6 on high swing).",
    "COOLING_PROBLEM": "Slow cooling after stop, targeting R5.",
}

SCENARIO_DEFAULT_PARAMS = {
    "NORMAL": {"t_amb_base_C": 32.0, "current_mA": 1000.0},
    "HIGH_TEMPERATURE": {"t_amb_base_C": 36.0, "current_mA": 1200.0, "target_delta_C": 18.0},
    "VERY_HIGH_TEMPERATURE": {"t_amb_offset_C": 1.0, "current_mA": 1400.0, "target_temp_C": 79.0},
    "HIGH_LOAD": {"current_mA": 2600.0, "t_amb_peak_C": 40.0},
    "ABNORMAL_HEATING": {"t_amb_base_C": 34.0, "current_mA": 1400.0, "max_temp_C": 93.0},
    "COOLING_PROBLEM": {
        "cooling_start_s": float(motor_config.dummy_feed["scenarios"]["cooling_problem"]["cooling_start_s"]),
        "tau_factor": float(motor_config.dummy_feed["scenarios"]["slow_cooling"]["tau_factor"]),
    },
}

ACTIVE_SIMULATION_RUNS: dict[str, dict[str, Any]] = {}
_simulation_lock = threading.Lock()


class SimulationFeed:
    def __init__(
        self,
        motor_id: str,
        scenario: str,
        duration_s: float = 180.0,
        speed_multiplier: float = 1.0,
        params: dict[str, Any] | None = None,
    ):
        self.motor_id = motor_id
        self.scenario = scenario.upper()
        if self.scenario not in SCENARIO_NAMES:
            raise ValueError(f"Unknown simulation scenario '{scenario}'")
        self.duration_s = float(duration_s)
        self.speed_multiplier = max(0.1, min(20.0, float(speed_multiplier)))
        self.params = dict(SCENARIO_DEFAULT_PARAMS.get(self.scenario, {}))
        if params:
            self.params.update(params)
        self.run_id = f"sim_{uuid.uuid4().hex}"
        self.elapsed_s = 0.0
        self.t_amb = 32.0
        self.t_motor = 36.0
        self.current_mA = 1000.0
        self.voltage_V = 230.0
        self.vibration_count = 3
        self.motor_state = "RUNNING"
        self.sim_ts = datetime.now(timezone.utc).replace(tzinfo=None)
        tau_factor = float(
            self.params.get(
                "tau_factor",
                motor_config.dummy_feed["scenarios"]["slow_cooling"]["tau_factor"],
            )
        )
        self.cooling_tau_s = float(motor_config.physics["tau_s"]) * tau_factor

    def tick(self) -> IngestPayload:
        elapsed = self.elapsed_s
        tau_s = float(motor_config.physics["tau_s"])
        self.sim_ts = self.sim_ts + timedelta(seconds=1)

        if self.scenario == "NORMAL":
            t_amb_base = float(self.params.get("t_amb_base_C", 32.0))
            t_amb = t_amb_base + 0.15 * math.sin(elapsed / 18.0)
            current = float(self.params.get("current_mA", 1000.0)) + 20.0 * math.sin(elapsed / 12.0)
            target_temp = (t_amb_base + 4.0) + 2.0 * (1.0 - math.exp(-elapsed / tau_s))
            self.t_motor += (target_temp - self.t_motor) * 0.08
            motor_state = "RUNNING"
        elif self.scenario == "HIGH_TEMPERATURE":
            t_amb_base = float(self.params.get("t_amb_base_C", 36.0))
            t_amb = t_amb_base + 0.10 * math.sin(elapsed / 12.0)
            current = float(self.params.get("current_mA", 1200.0))
            target_delta = float(self.params.get("target_delta_C", 18.0))
            target_temp = (t_amb_base + 6.0) + (target_delta - 6.0) * (1.0 - math.exp(-elapsed / 60.0))
            self.t_motor += (target_temp - self.t_motor) * 0.12
            motor_state = "RUNNING"
        elif self.scenario == "VERY_HIGH_TEMPERATURE":
            r1_critical_ambient = float(motor_config.rules["R1"]["crit_abs_C"])
            offset = float(self.params.get("t_amb_offset_C", 1.0))
            t_amb = r1_critical_ambient + offset + 0.10 * math.sin(elapsed / 12.0)
            current = float(self.params.get("current_mA", 1400.0))
            target_high = float(self.params.get("target_temp_C", 79.0))
            target_temp = (target_high - 3.0) + 3.0 * (1.0 - math.exp(-elapsed / (tau_s * 0.26)))
            self.t_motor += (target_temp - self.t_motor) * 0.10
            motor_state = "RUNNING"
        elif self.scenario == "HIGH_LOAD":
            t_amb_peak = float(self.params.get("t_amb_peak_C", 40.0))
            t_amb = 32.0 + ((t_amb_peak - 32.0) * (1.0 - math.exp(-elapsed / 20.0)))
            current = float(self.params.get("current_mA", 2600.0))
            target_temp = 38.0 + 5.0 * (1.0 - math.exp(-elapsed / 75.0))
            self.t_motor += (target_temp - self.t_motor) * 0.10
            motor_state = "RUNNING"
        elif self.scenario == "ABNORMAL_HEATING":
            t_amb = float(self.params.get("t_amb_base_C", 34.0)) + 0.10 * math.sin(elapsed / 12.0)
            current = float(self.params.get("current_mA", 1400.0))
            max_temp = float(self.params.get("max_temp_C", 93.0))
            target_temp = 38.0 + (max_temp - 38.0) * (elapsed / 75.0)
            target_temp = min(max_temp, target_temp)
            self.t_motor += (target_temp - self.t_motor) * 0.22
            motor_state = "RUNNING"
        else:
            # COOLING_PROBLEM
            t_amb = 34.0 + 0.10 * math.sin(elapsed / 12.0)
            cooling_start_s = float(
                self.params.get(
                    "cooling_start_s",
                    motor_config.dummy_feed["scenarios"]["cooling_problem"]["cooling_start_s"],
                )
            )
            if elapsed < cooling_start_s:
                current = 1000.0
                target_temp = 68.0
                motor_state = "RUNNING"
                self.t_motor += (target_temp - self.t_motor) * 0.12
            else:
                current = 100.0
                cooling_elapsed = elapsed - cooling_start_s
                target_temp = t_amb + (68.0 - t_amb) * math.exp(-cooling_elapsed / self.cooling_tau_s)
                motor_state = "COOLING"
                self.t_motor = target_temp + random.uniform(-0.04, 0.04)

        self.t_amb = t_amb
        self.current_mA = current
        self.motor_state = motor_state
        # Small realistic ADC measurement noise on current so constant-load scenarios do not trigger flatline
        current = max(0.0, current + random.uniform(-4.0, 4.0))
        self.vibration_count = max(0, round(3.0 + random.uniform(-1.8, 1.8)))
        self.voltage_V = 230.0 + random.uniform(-1.0, 1.0)
        power_W = round(self.voltage_V * current / 1000.0, 3)
        self.elapsed_s += 1.0

        return IngestPayload(
            timestamp=self.sim_ts,
            run_id=self.run_id,
            source="SIMULATION",
            motor_id=self.motor_id,
            t_amb=round(t_amb, 3),
            humidity=round(54.0 + random.uniform(-0.4, 0.4), 3),
            t_motor=round(self.t_motor, 3),
            current_mA=round(current, 3),
            voltage_V=round(self.voltage_V, 3),
            power_W=power_W,
            vibration_count=self.vibration_count,
            pwm_setting=5,
            motor_state=motor_state,
            sensor_ok=True,
            reason_code="OK",
            label=self.scenario.lower(),
        )


def _reset_simulation_runtime(motor_id: str) -> None:
    clear_sensor_histories(motor_id, "SIMULATION")
    baseline_store.clear_source(motor_id, "SIMULATION")
    db = SessionLocal()
    try:
        db.query(MotorRuntimeState).filter(
            MotorRuntimeState.motor_id == motor_id,
            MotorRuntimeState.source == "SIMULATION",
        ).delete()
        db.commit()
    finally:
        db.close()


def run_scenario(
    scenario: str,
    motor_id: str = "motor-A",
    duration_s: float = 180.0,
    speed_multiplier: float = 1.0,
    params: dict[str, Any] | None = None,
) -> str:
    scenario = scenario.upper()
    if scenario not in SCENARIO_NAMES:
        raise ValueError("Unknown simulation scenario")

    with _simulation_lock:
        for active in list(ACTIVE_SIMULATION_RUNS.values()):
            if active["motor_id"] == motor_id:
                active["running"] = False
                active["status"] = "stopped"

    _reset_simulation_runtime(motor_id)
    baseline_store.seed_source(motor_id, "SIMULATION", motor_config)
    feed = SimulationFeed(motor_id, scenario, duration_s, speed_multiplier, params=params)
    sim_run_id = feed.run_id

    def worker() -> None:
        while True:
            with _simulation_lock:
                active = ACTIVE_SIMULATION_RUNS.get(sim_run_id)
                if active is None or not active.get("running"):
                    break
                paused = active.get("paused", False)
                speed = float(active.get("speed_multiplier", 1.0))
            if paused:
                time.sleep(0.1)
                continue
            if feed.elapsed_s >= duration_s:
                with _simulation_lock:
                    if sim_run_id in ACTIVE_SIMULATION_RUNS:
                        ACTIVE_SIMULATION_RUNS[sim_run_id]["status"] = "completed"
                        ACTIVE_SIMULATION_RUNS[sim_run_id]["running"] = False
                break

            payload = feed.tick()
            db: Session = SessionLocal()
            try:
                result = MotorService.process_ingest(payload, db, enforce_state_timers=True)
            finally:
                db.close()

            with _simulation_lock:
                if sim_run_id in ACTIVE_SIMULATION_RUNS:
                    ACTIVE_SIMULATION_RUNS[sim_run_id]["elapsed_s"] = feed.elapsed_s
                    ACTIVE_SIMULATION_RUNS[sim_run_id]["latest"] = result

            schedule_broadcast(
                f"motor:{motor_id}:source:SIMULATION",
                {"type": "motor_simulation_tick", **result},
                state_motor_id=motor_id if result.get("state_transitioned") else None,
                state_payload={
                    "type": "motor_state",
                    "motor_id": motor_id,
                    "source": "SIMULATION",
                    "state": result["state"],
                },
            )
            time.sleep(max(0.02, 1.0 / max(0.1, speed)))

        db = SessionLocal()
        try:
            run_row = db.query(MotorRun).filter(MotorRun.run_id == sim_run_id).first()
            if run_row is not None and run_row.status == "RUNNING":
                run_row.status = "COMPLETED"
                run_row.ended_at = feed.sim_ts
                db.commit()
        finally:
            db.close()

    with _simulation_lock:
        ACTIVE_SIMULATION_RUNS[sim_run_id] = {
            "sim_run_id": sim_run_id,
            "running": True,
            "paused": False,
            "status": "running",
            "motor_id": motor_id,
            "scenario": scenario,
            "duration_s": float(duration_s),
            "elapsed_s": 0.0,
            "speed_multiplier": float(speed_multiplier),
            "params": feed.params,
        }
    thread = threading.Thread(target=worker, daemon=True, name=f"motor-simulation-{sim_run_id}")
    thread.start()
    return sim_run_id


def pause_scenario(sim_run_id: str) -> dict[str, Any] | None:
    with _simulation_lock:
        active = ACTIVE_SIMULATION_RUNS.get(sim_run_id)
        if active is None:
            return None
        active["paused"] = True
        active["status"] = "paused"
        return {k: v for k, v in active.items() if k != "latest"}


def resume_scenario(sim_run_id: str) -> dict[str, Any] | None:
    with _simulation_lock:
        active = ACTIVE_SIMULATION_RUNS.get(sim_run_id)
        if active is None or not active.get("running"):
            return None
        active["paused"] = False
        active["status"] = "running"
        return {k: v for k, v in active.items() if k != "latest"}


def set_scenario_speed(sim_run_id: str, speed_multiplier: float) -> dict[str, Any] | None:
    with _simulation_lock:
        active = ACTIVE_SIMULATION_RUNS.get(sim_run_id)
        if active is None:
            return None
        active["speed_multiplier"] = max(0.1, min(20.0, float(speed_multiplier)))
        return {k: v for k, v in active.items() if k != "latest"}


def stop_scenario(sim_run_id: str) -> bool:
    with _simulation_lock:
        active = ACTIVE_SIMULATION_RUNS.get(sim_run_id)
        if active is None:
            return False
        active["running"] = False
        active["paused"] = False
        active["status"] = "stopped"
        return True


def reset_scenario(motor_id: str = "motor-A") -> dict[str, Any]:
    with _simulation_lock:
        for sim_run_id, active in list(ACTIVE_SIMULATION_RUNS.items()):
            if active["motor_id"] == motor_id:
                active["running"] = False
                active["paused"] = False
                active["status"] = "stopped"
                ACTIVE_SIMULATION_RUNS.pop(sim_run_id, None)
    _reset_simulation_runtime(motor_id)
    return {"reset": True, "motor_id": motor_id, "source": "SIMULATION"}


def get_simulation_status(motor_id: str | None = None) -> list[dict[str, Any]]:
    with _simulation_lock:
        items = [
            {k: v for k, v in active.items() if k != "latest"}
            for active in ACTIVE_SIMULATION_RUNS.values()
            if motor_id is None or active["motor_id"] == motor_id
        ]
    return items
