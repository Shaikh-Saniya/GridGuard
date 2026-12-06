from __future__ import annotations

import asyncio
import random
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.motor.baseline import baseline_store
from app.motor.config import motor_config
from app.motor.database import SessionLocal
from app.motor.models.motor_run import MotorRun
from app.motor.models.motor_runtime_state import MotorRuntimeState
from app.motor.schemas.ingest import IngestPayload
from app.motor.service import MotorService
from app.motor.validity import clear_sensor_histories
from app.motor.ws import schedule_broadcast

DUMMY_SCENARIOS = (
    "normal",
    "high_ambient",
    "high_load",
    "restricted_airflow",
    "slow_cooling",
    "repeated_cycling",
    "sensor_unplugged",
    "spike",
    "flatline",
)


class DummyFeed:
    def __init__(
        self,
        motor_id: str = "motor-A",
        scenario: str = "normal",
        cfg=None,
        run_id: str | None = None,
        speed_multiplier: float = 1.0,
        duration_s: float | None = None,
    ):
        self.motor_id = motor_id
        self.scenario = scenario
        self.cfg = cfg or motor_config
        self.run_id = run_id or f"dummy_{uuid.uuid4().hex}"
        self.speed_multiplier = max(0.1, min(20.0, float(speed_multiplier)))
        self.duration_s = duration_s
        self.t_amb = 32.0
        self.t_motor = 34.0
        spike_cfg = self.cfg.dummy_feed["scenarios"]["spike"]
        self.current_mA = float(spike_cfg["baseline_mA"])
        self.tick_count = 0
        self.sim_ts = datetime.now(timezone.utc).replace(tzinfo=None)

    def tick(self) -> IngestPayload:
        self.tick_count += 1
        self.sim_ts = self.sim_ts + timedelta(seconds=1)
        scenario_cfg = self.cfg.dummy_feed["scenarios"].get(self.scenario, {})
        t_amb = self.t_amb
        current = self.current_mA
        t_motor_override: float | None = None

        if self.scenario == "high_ambient":
            t_amb += float(scenario_cfg.get("t_amb_offset_C", 10.0))
        if self.scenario == "high_load":
            current = float(self.cfg.motor["rated_current_mA"]) * float(
                scenario_cfg.get("current_fraction_of_rated", 1.30)
            )
        if self.scenario == "restricted_airflow":
            t_amb += random.uniform(-0.2, 0.2)
        if self.scenario == "repeated_cycling":
            period = int(scenario_cfg.get("cycle_period_s", 120))
            phase = self.tick_count % max(10, period)
            current = 1800.0 if phase < period // 2 else 100.0
        if self.scenario == "spike" and self.tick_count % int(scenario_cfg.get("every_s", 30)) == 0:
            current = float(scenario_cfg["baseline_mA"]) + float(scenario_cfg["delta_mA"])

        if self.scenario == "flatline" and self.tick_count >= int(scenario_cfg.get("after_s", 60)):
            t_amb = float(scenario_cfg["value"])
        else:
            t_amb += random.uniform(-0.3, 0.3)

        thermal_factor = float(scenario_cfg.get("r_th_factor", 1.60)) if self.scenario == "restricted_airflow" else 1.0
        if self.scenario == "repeated_cycling":
            self.t_motor = 78.0 if current > 500.0 else 48.0
        else:
            self.t_motor = t_amb + random.uniform(8.0, 14.0) * thermal_factor

        if self.scenario == "sensor_unplugged" and self.tick_count >= 5:
            t_motor_override = -127.0

        voltage = random.uniform(228.0, 232.0)

        return IngestPayload(
            timestamp=self.sim_ts,
            run_id=self.run_id,
            source="DUMMY",
            motor_id=self.motor_id,
            t_amb=round(t_amb, 3),
            humidity=round(random.uniform(52.0, 56.0), 3),
            t_motor=round(t_motor_override if t_motor_override is not None else self.t_motor, 3),
            current_mA=round(current, 3),
            voltage_V=round(voltage, 3),
            power_W=round(voltage * current / 1000.0, 3),
            vibration_count=random.randint(2, 8),
            pwm_setting=5,
            motor_state="RUNNING",
            sensor_ok=t_motor_override is None,
            reason_code="OK",
            label=self.scenario,
        )


_ACTIVE_DUMMY: dict[str, dict[str, Any]] = {}
_dummy_lock = threading.Lock()


def start_dummy_scenario(
    motor_id: str,
    scenario: str,
    duration_s: float | None = None,
    speed_multiplier: float = 1.0,
) -> dict[str, Any]:
    if scenario not in DUMMY_SCENARIOS:
        raise ValueError(f"Unknown dummy scenario '{scenario}'")

    with _dummy_lock:
        for run_id, info in list(_ACTIVE_DUMMY.items()):
            if info["motor_id"] == motor_id:
                info["status"] = "stopped"

    baseline_store.seed_source(motor_id, "DUMMY", motor_config)
    feed = DummyFeed(
        motor_id=motor_id,
        scenario=scenario,
        cfg=motor_config,
        speed_multiplier=speed_multiplier,
        duration_s=duration_s,
    )
    run_id = feed.run_id

    state_record: dict[str, Any] = {
        "run_id": run_id,
        "motor_id": motor_id,
        "scenario": scenario,
        "duration_s": duration_s,
        "speed_multiplier": feed.speed_multiplier,
        "status": "running",
        "ticks": 0,
    }

    def worker() -> None:
        import time

        while True:
            with _dummy_lock:
                cur = _ACTIVE_DUMMY.get(run_id)
                if cur is None or cur["status"] == "stopped":
                    break
                paused = cur["status"] == "paused"
                speed = float(cur["speed_multiplier"])
            if paused:
                time.sleep(0.1)
                continue
            if duration_s is not None and feed.tick_count >= duration_s:
                break

            payload = feed.tick()
            db = SessionLocal()
            try:
                result = MotorService.process_ingest(payload, db, enforce_state_timers=False)
            finally:
                db.close()

            with _dummy_lock:
                if run_id in _ACTIVE_DUMMY:
                    _ACTIVE_DUMMY[run_id]["ticks"] = feed.tick_count
                    _ACTIVE_DUMMY[run_id]["latest"] = result

            schedule_broadcast(
                f"motor:{motor_id}:source:DUMMY",
                {"type": "motor_reading", **result},
                state_motor_id=motor_id if result.get("state_transitioned") else None,
                state_payload={"type": "motor_state", "motor_id": motor_id, "source": "DUMMY", "state": result["state"]},
            )
            time.sleep(max(0.05, 1.0 / max(0.1, speed)))

        db = SessionLocal()
        try:
            run_row = db.query(MotorRun).filter(MotorRun.run_id == run_id).first()
            if run_row is not None and run_row.status == "RUNNING":
                run_row.status = "COMPLETED"
                run_row.ended_at = feed.sim_ts
                db.commit()
        finally:
            db.close()
        with _dummy_lock:
            _ACTIVE_DUMMY.pop(run_id, None)

    with _dummy_lock:
        _ACTIVE_DUMMY[run_id] = state_record

    thread = threading.Thread(target=worker, daemon=True, name=f"motor-dummy-{run_id}")
    thread.start()
    return dict(state_record)


def stop_dummy_scenario(run_id: str) -> bool:
    with _dummy_lock:
        item = _ACTIVE_DUMMY.get(run_id)
        if item is None:
            return False
        item["status"] = "stopped"
        return True


def pause_dummy_scenario(run_id: str) -> bool:
    with _dummy_lock:
        item = _ACTIVE_DUMMY.get(run_id)
        if item is None or item["status"] != "running":
            return False
        item["status"] = "paused"
        return True


def resume_dummy_scenario(run_id: str) -> bool:
    with _dummy_lock:
        item = _ACTIVE_DUMMY.get(run_id)
        if item is None or item["status"] != "paused":
            return False
        item["status"] = "running"
        return True


def reset_dummy_state(motor_id: str = "motor-A") -> None:
    with _dummy_lock:
        for item in _ACTIVE_DUMMY.values():
            if item["motor_id"] == motor_id:
                item["status"] = "stopped"
    clear_sensor_histories(motor_id, "DUMMY")
    baseline_store.clear_source(motor_id, "DUMMY")
    db = SessionLocal()
    try:
        db.query(MotorRuntimeState).filter(
            MotorRuntimeState.motor_id == motor_id,
            MotorRuntimeState.source == "DUMMY",
        ).delete()
        db.commit()
    finally:
        db.close()


def list_active_dummy_scenarios() -> list[dict[str, Any]]:
    with _dummy_lock:
        return [
            {k: v for k, v in item.items() if k != "latest"}
            for item in _ACTIVE_DUMMY.values()
        ]
