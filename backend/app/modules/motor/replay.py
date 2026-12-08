from __future__ import annotations

import threading
import time
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.database.session import SessionLocal
from app.modules.motor.baseline import baseline_store
from app.modules.motor.config import motor_config
from app.modules.motor.models.motor_reading import MotorReading
from app.modules.motor.models.motor_rule_event import MotorRuleEvent
from app.modules.motor.models.motor_run import MotorRun
from app.modules.motor.models.motor_runtime_state import MotorRuntimeState
from app.modules.motor.schemas.ingest import IngestPayload
from app.modules.motor.service import MotorService
from app.modules.motor.validity import clear_sensor_histories
from app.modules.motor.ws import schedule_broadcast

ACTIVE_REPLAYS: dict[str, dict[str, Any]] = {}
_replay_lock = threading.Lock()


def create_replay_run_id() -> str:
    return f"replay_{uuid4().hex}"


def replay_payload(payload, replay_run_id: str):
    replay_data = payload.model_dump()
    replay_data["source"] = "REPLAY"
    replay_data["run_id"] = replay_run_id
    return IngestPayload(**replay_data)


def _reset_replay_runtime(motor_id: str) -> None:
    clear_sensor_histories(motor_id, "REPLAY")
    baseline_store.clear_source(motor_id, "REPLAY")
    db = SessionLocal()
    try:
        db.query(MotorRuntimeState).filter(
            MotorRuntimeState.motor_id == motor_id,
            MotorRuntimeState.source == "REPLAY",
        ).delete()
        db.commit()
    finally:
        db.close()


def _reading_to_ingest(reading: MotorReading, replay_run_id: str) -> IngestPayload:
    raw = reading.raw_value or {}
    return IngestPayload(
        timestamp=reading.ts,
        run_id=replay_run_id,
        source="REPLAY",
        motor_id=reading.motor_id,
        device_id=reading.device_id,
        t_amb=raw.get("t_amb", reading.t_amb),
        humidity=raw.get("humidity", reading.humidity),
        t_motor=raw.get("t_motor", reading.t_motor),
        current_mA=raw.get("current_mA", reading.current_mA),
        voltage_V=raw.get("voltage_V", reading.voltage_V),
        power_W=raw.get("power_W", reading.power_W),
        vibration_count=raw.get("vibration_count", reading.vibration_count),
        pwm_setting=reading.pwm_setting or 0,
        motor_state=reading.motor_state or "OFF",
        sensor_ok=reading.sensor_ok,
        reason_code=reading.reason_code or "OK",
        label=reading.label,
    )


def _compute_rule_match_pct(
    db: Session,
    original_run_id: str,
    replay_run_id: str,
) -> float:
    orig = (
        db.query(MotorRuleEvent)
        .filter(MotorRuleEvent.run_id == original_run_id)
        .order_by(MotorRuleEvent.ts.asc(), MotorRuleEvent.rule_id.asc())
        .all()
    )
    rep = (
        db.query(MotorRuleEvent)
        .filter(MotorRuleEvent.run_id == replay_run_id)
        .order_by(MotorRuleEvent.ts.asc(), MotorRuleEvent.rule_id.asc())
        .all()
    )
    if not orig or not rep:
        return 100.0 if not orig and not rep else 0.0
    total = min(len(orig), len(rep))
    matches = sum(
        1 for o, r in zip(orig[:total], rep[:total]) if (o.status == r.status and o.level == r.level)
    )
    return round(matches / max(len(orig), len(rep)) * 100.0, 2)


def _broadcast_tick(motor_id: str, step: int, total: int, result: Any) -> None:
    payload = {"type": "motor_replay_tick", "step": step, "total": total}
    if isinstance(result, dict):
        payload.update(result)
        state_transitioned = bool(result.get("state_transitioned"))
        state_payload = (
            {
                "type": "motor_state",
                "motor_id": motor_id,
                "source": "REPLAY",
                "state": result.get("state"),
            }
            if state_transitioned
            else None
        )
    else:
        state_transitioned = False
        state_payload = None
    schedule_broadcast(
        f"motor:{motor_id}:source:REPLAY",
        payload,
        state_motor_id=motor_id if state_transitioned else None,
        state_payload=state_payload,
    )


def start_motor_replay(
    run_id: str,
    speed_multiplier: float = 1.0,
    sync: bool = False,
    db: Session | None = None,
) -> dict[str, Any]:
    if not 0.1 <= speed_multiplier <= 20.0:
        raise ValueError("speed_multiplier must be between 0.1 and 20.0")

    close_db = False
    if db is None:
        db = SessionLocal()
        close_db = True

    try:
        original = db.query(MotorRun).filter(MotorRun.run_id == run_id).first()
        readings = (
            db.query(MotorReading)
            .filter(
                MotorReading.run_id == run_id,
                MotorReading.source.in_(("DUMMY", "RECORDED", "SIMULATION", "LIVE")),
            )
            .order_by(MotorReading.ts.asc())
            .all()
        )
        if original is None or not readings:
            raise LookupError("Replay source run not found or empty")

        motor_id = original.motor_id
        orig_source = original.source
        replay_run_id = create_replay_run_id()

        with _replay_lock:
            for active in list(ACTIVE_REPLAYS.values()):
                if active["motor_id"] == motor_id:
                    active["running"] = False
                    active["status"] = "stopped"

        clear_sensor_histories(motor_id, "REPLAY")
        baseline_store.clear_source(motor_id, "REPLAY")
        db.query(MotorRuntimeState).filter(
            MotorRuntimeState.motor_id == motor_id,
            MotorRuntimeState.source == "REPLAY",
        ).delete()

        snap = original.baseline_snapshot or baseline_store.snapshot(motor_id, orig_source, db=db)
        if not snap and orig_source in ("DUMMY", "SIMULATION"):
            baseline_store.seed_source(motor_id, "SIMULATION", motor_config)
            snap = baseline_store.snapshot(motor_id, "SIMULATION")
        if snap:
            baseline_store.restore_snapshot(motor_id, "REPLAY", snap, db=db)

        replay = MotorRun(
            run_id=replay_run_id,
            original_run_id=run_id,
            motor_id=motor_id,
            source="REPLAY",
            started_at=readings[0].ts,
            scenario=original.scenario,
            speed_multiplier=speed_multiplier,
            status="RUNNING",
            baseline_snapshot=snap,
        )
        db.add(replay)
        db.commit()

        total_readings = len(readings)

        if sync:
            for idx, r in enumerate(readings):
                payload = _reading_to_ingest(r, replay_run_id)
                result = MotorService.process_ingest(payload, db)
                _broadcast_tick(motor_id, idx + 1, total_readings, result)
            replay.status = "COMPLETED"
            replay.ended_at = readings[-1].ts
            db.commit()
            match_pct = _compute_rule_match_pct(db, run_id, replay_run_id)
            return {
                "replay_run_id": replay_run_id,
                "original_run_id": run_id,
                "motor_id": motor_id,
                "status": "completed",
                "total": total_readings,
                "processed": total_readings,
                "matches_original_pct": match_pct,
            }

        state_info: dict[str, Any] = {
            "replay_run_id": replay_run_id,
            "original_run_id": run_id,
            "motor_id": motor_id,
            "scenario": original.scenario,
            "running": True,
            "paused": False,
            "status": "running",
            "speed_multiplier": float(speed_multiplier),
            "total": total_readings,
            "processed": 0,
            "matches_original_pct": None,
        }
        with _replay_lock:
            ACTIVE_REPLAYS[replay_run_id] = state_info

        def worker() -> None:
            worker_db = SessionLocal()
            try:
                rows = (
                    worker_db.query(MotorReading)
                    .filter(MotorReading.run_id == run_id)
                    .order_by(MotorReading.ts.asc())
                    .all()
                )
                prev_ts = None
                for idx, row in enumerate(rows):
                    while True:
                        with _replay_lock:
                            active = ACTIVE_REPLAYS.get(replay_run_id)
                            if active is None or not active.get("running"):
                                return
                            paused = active.get("paused", False)
                            speed = float(active.get("speed_multiplier", 1.0))
                        if not paused:
                            break
                        time.sleep(0.1)

                    if prev_ts is not None:
                        dt_s = max(0.05, min(5.0, (row.ts - prev_ts).total_seconds()))
                        time.sleep(max(0.02, dt_s / max(0.1, speed)))
                    prev_ts = row.ts

                    payload = _reading_to_ingest(row, replay_run_id)
                    result = MotorService.process_ingest(payload, worker_db)

                    with _replay_lock:
                        if replay_run_id in ACTIVE_REPLAYS:
                            ACTIVE_REPLAYS[replay_run_id]["processed"] = idx + 1

                    _broadcast_tick(motor_id, idx + 1, total_readings, result)

                rep_row = worker_db.query(MotorRun).filter(MotorRun.run_id == replay_run_id).first()
                if rep_row is not None:
                    rep_row.status = "COMPLETED"
                    rep_row.ended_at = rows[-1].ts if rows else None
                    worker_db.commit()
                match_pct = _compute_rule_match_pct(worker_db, run_id, replay_run_id)
                with _replay_lock:
                    if replay_run_id in ACTIVE_REPLAYS:
                        ACTIVE_REPLAYS[replay_run_id]["running"] = False
                        ACTIVE_REPLAYS[replay_run_id]["status"] = "completed"
                        ACTIVE_REPLAYS[replay_run_id]["matches_original_pct"] = match_pct
            finally:
                worker_db.close()

        thread = threading.Thread(target=worker, daemon=True, name=f"motor-replay-{replay_run_id}")
        thread.start()
        return dict(state_info)
    finally:
        if close_db:
            db.close()


def pause_motor_replay(replay_run_id: str) -> dict[str, Any] | None:
    with _replay_lock:
        item = ACTIVE_REPLAYS.get(replay_run_id)
        if item is None:
            return None
        item["paused"] = True
        item["status"] = "paused"
        return dict(item)


def resume_motor_replay(replay_run_id: str) -> dict[str, Any] | None:
    with _replay_lock:
        item = ACTIVE_REPLAYS.get(replay_run_id)
        if item is None or not item.get("running"):
            return None
        item["paused"] = False
        item["status"] = "running"
        return dict(item)


def stop_motor_replay(replay_run_id: str) -> dict[str, Any] | None:
    with _replay_lock:
        item = ACTIVE_REPLAYS.get(replay_run_id)
        if item is None:
            return None
        item["running"] = False
        item["paused"] = False
        item["status"] = "stopped"
        return dict(item)


def set_motor_replay_speed(replay_run_id: str, speed_multiplier: float) -> dict[str, Any] | None:
    with _replay_lock:
        item = ACTIVE_REPLAYS.get(replay_run_id)
        if item is None:
            return None
        item["speed_multiplier"] = max(0.1, min(20.0, float(speed_multiplier)))
        return dict(item)


def reset_motor_replay(motor_id: str = "motor-A") -> dict[str, Any]:
    with _replay_lock:
        for rid, item in list(ACTIVE_REPLAYS.items()):
            if item["motor_id"] == motor_id:
                item["running"] = False
                item["paused"] = False
                item["status"] = "stopped"
                ACTIVE_REPLAYS.pop(rid, None)
    _reset_replay_runtime(motor_id)
    return {"reset": True, "motor_id": motor_id, "source": "REPLAY"}


def get_replay_statuses(motor_id: str | None = None) -> list[dict[str, Any]]:
    with _replay_lock:
        return [
            dict(item)
            for item in ACTIVE_REPLAYS.values()
            if motor_id is None or item["motor_id"] == motor_id
        ]
