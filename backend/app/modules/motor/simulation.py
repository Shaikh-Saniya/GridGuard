import math
import random
import threading
import time
import uuid
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.database.session import SessionLocal
from app.modules.motor.baseline import baseline_store
from app.modules.motor.config import motor_config
from app.modules.motor.models.motor_run import MotorRun
from app.modules.motor.models.motor_runtime_state import MotorRuntimeState
from app.modules.motor.schemas.ingest import IngestPayload
from app.modules.motor.service import MotorService
from app.modules.motor.validity import clear_sensor_histories
from app.modules.motor.ws import schedule_broadcast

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
    "VERY_HIGH_TEMPERATURE": "Sustained critical motor temperature.",
    "HIGH_LOAD": "Overrated current and power, with an optional ambient increase.",
    "ABNORMAL_HEATING": "Unusually fast motor temperature rise, targeting R3.",
    "COOLING_PROBLEM": "Slow cooling after stop, targeting R5.",
}

ACTIVE_SIMULATION_RUNS = {}
_simulation_lock = threading.Lock()


class SimulationFeed:
    def __init__(
        self,
        motor_id: str,
        scenario: str,
        duration_s: float = 180.0,
        speed_multiplier: float = 1.0,
        started_at: datetime | None = None,
    ):
        self.motor_id = motor_id
        self.scenario = scenario.upper()
        self.duration_s = duration_s
        self.speed_multiplier = max(0.1, min(20.0, speed_multiplier))
        self.run_id = f"sim_{uuid.uuid4().hex}"
        self.elapsed_s = 0.0
        self.started_at = started_at or datetime.utcnow()
        self.t_amb = 32.0
        self.t_motor = 36.0
        self.current_mA = 1000.0
        self.voltage_V = 230.0
        self.vibration_count = 3
        self.motor_state = "RUNNING"
        self.cooling_tau_s = (
            motor_config.physics["tau_s"]
            * motor_config.dummy_feed["scenarios"]["slow_cooling"]["tau_factor"]
        )

    def tick(self) -> IngestPayload:
        elapsed = self.elapsed_s
        tau_s = motor_config.physics["tau_s"]

        if self.scenario == "NORMAL":
            t_amb = 32.0 + 0.15 * math.sin(elapsed / 18.0)
            current = 1000.0 + 20.0 * math.sin(elapsed / 12.0)
            target_temp = 36.0 + 2.0 * (1.0 - math.exp(-elapsed / tau_s))
            self.t_motor += (target_temp - self.t_motor) * 0.08
            motor_state = "RUNNING"
        elif self.scenario == "HIGH_TEMPERATURE":
            t_amb = 36.0 + 0.10 * math.sin(elapsed / 12.0)
            current = 1200.0 + random.uniform(-5.0, 5.0)
            target_temp = 42.0 + 12.0 * (1.0 - math.exp(-elapsed / 60.0))
            self.t_motor += (target_temp - self.t_motor) * 0.12
            motor_state = "RUNNING"
        elif self.scenario == "VERY_HIGH_TEMPERATURE":
            r1_critical_ambient = motor_config.rules["R1"]["crit_abs_C"]
            t_amb = r1_critical_ambient + 1.0 + 0.10 * math.sin(elapsed / 12.0)
            current = 1400.0 + random.uniform(-5.0, 5.0)
            target_temp = 76.0 + 3.0 * (1.0 - math.exp(-elapsed / (motor_config.physics["tau_s"] * 0.26)))
            self.t_motor += (target_temp - self.t_motor) * 0.10
            motor_state = "RUNNING"
        elif self.scenario == "HIGH_LOAD":
            t_amb = 32.0 + (8.0 * (1.0 - math.exp(-elapsed / 20.0)))
            current = 2600.0 + random.uniform(-5.0, 5.0)
            target_temp = 38.0 + 5.0 * (1.0 - math.exp(-elapsed / 75.0))
            self.t_motor += (target_temp - self.t_motor) * 0.10
            motor_state = "RUNNING"
        elif self.scenario == "ABNORMAL_HEATING":
            t_amb = 34.0 + 0.10 * math.sin(elapsed / 12.0)
            current = 1400.0 + random.uniform(-5.0, 5.0)
            target_temp = 38.0 + 55.0 * (elapsed / max(1.0, 75.0))
            target_temp = min(93.0, target_temp)
            self.t_motor += (target_temp - self.t_motor) * 0.22
            motor_state = "RUNNING"
        else:
            t_amb = 34.0 + 0.10 * math.sin(elapsed / 12.0)
            cooling_start_s = float(
                motor_config.dummy_feed["scenarios"]["cooling_problem"]["cooling_start_s"]
            )
            if elapsed < cooling_start_s:
                current = 1000.0 + random.uniform(-5.0, 5.0)
                target_temp = 68.0
                motor_state = "RUNNING"
            else:
                current = 100.0
                cooling_elapsed = elapsed - cooling_start_s
                target_temp = t_amb + (68.0 - t_amb) * math.exp(-cooling_elapsed / self.cooling_tau_s)
                motor_state = "COOLING"
            if motor_state == "COOLING":
                self.t_motor = target_temp + random.uniform(-0.10, 0.10)
            else:
                self.t_motor += (target_temp - self.t_motor) * 0.12

        self.t_amb = t_amb
        self.current_mA = current
        self.motor_state = motor_state
        if motor_state == "COOLING":
            current = max(0.0, current + random.uniform(-8.0, 8.0))
        self.vibration_count = round(3.0 + random.uniform(-1.8, 1.8))
        self.voltage_V = 230.0 + random.uniform(-1.0, 1.0)
        power_W = round(self.voltage_V * current / 1000.0, 3)
        self.elapsed_s += 15.0  # match interval_s

        return IngestPayload(
            timestamp=self.started_at + timedelta(seconds=elapsed),
            run_id=self.run_id,
            source="SIMULATION",
            motor_id=self.motor_id,
            interval_s=15.0,  # demo mode interval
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
    db: Session = SessionLocal()
    try:
        db.query(MotorRuntimeState).filter(
            MotorRuntimeState.motor_id == motor_id,
            MotorRuntimeState.source == "SIMULATION",
        ).delete()
        db.commit()
    finally:
        db.close()


def run_scenario(scenario: str, motor_id: str = "motor-A", duration_s: float = 180.0, speed_multiplier: float = 1.0) -> str:
    scenario = scenario.upper()
    if scenario not in SCENARIO_NAMES:
        raise ValueError("Unknown simulation scenario")

    with _simulation_lock:
        for active_run_id, active in list(ACTIVE_SIMULATION_RUNS.items()):
            if active["motor_id"] == motor_id:
                active["running"] = False

    _reset_simulation_runtime(motor_id)
    baseline_store.seed_source(motor_id, "SIMULATION", motor_config)
    started_at = datetime.utcnow()
    feed = SimulationFeed(motor_id, scenario, duration_s, speed_multiplier, started_at)
    sim_run_id = feed.run_id

    def worker():
        while True:
            with _simulation_lock:
                active = ACTIVE_SIMULATION_RUNS.get(sim_run_id)
                if active is None or not active.get("running"):
                    break
            if feed.elapsed_s >= duration_s:
                break
            payload = feed.tick()
            db: Session = SessionLocal()
            try:
                result = MotorService.process_ingest(payload, db)
            finally:
                db.close()
            schedule_broadcast(
                f"motor:{motor_id}:source:SIMULATION",
                {"type": "motor_simulation_tick", "sim_run_id": sim_run_id, **(result if isinstance(result, dict) else {})},
                state_motor_id=motor_id if isinstance(result, dict) and result.get("state_transitioned") else None,
                state_payload=(
                    {
                        "type": "motor_state",
                        "motor_id": motor_id,
                        "source": "SIMULATION",
                        "state": result.get("state"),
                    }
                    if isinstance(result, dict)
                    else None
                ),
            )
            time.sleep(max(0.02, 1.0 / feed.speed_multiplier))
        # Finalize the run row so replays can detect a completed source
        # instead of a still-recording (previously stuck-RUNNING) run.
        final_db: Session = SessionLocal()
        try:
            run_row = final_db.query(MotorRun).filter(MotorRun.run_id == sim_run_id).first()
            if run_row is not None and run_row.status == "RUNNING":
                run_row.status = "COMPLETED"
                run_row.ended_at = datetime.utcnow()
                final_db.commit()
        finally:
            final_db.close()
        with _simulation_lock:
            ACTIVE_SIMULATION_RUNS.pop(sim_run_id, None)

    with _simulation_lock:
        ACTIVE_SIMULATION_RUNS[sim_run_id] = {
            "running": True,
            "motor_id": motor_id,
            "scenario": scenario,
            "duration_s": duration_s,
            "speed_multiplier": speed_multiplier,
        }
    thread = threading.Thread(target=worker, daemon=True, name=f"motor-simulation-{sim_run_id}")
    thread.start()
    return sim_run_id


def stop_scenario(sim_run_id: str) -> bool:
    with _simulation_lock:
        active = ACTIVE_SIMULATION_RUNS.get(sim_run_id)
        if active is None:
            return False
        active["running"] = False
        return True
