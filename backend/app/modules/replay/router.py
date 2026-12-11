"""Replay lifecycle API for Transformer telemetry."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
import time
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.replay.active_state import build_replay_snapshot, get_active_replay_run
from app.modules.replay.cases import (
    CaseSourceError,
    case_inventory_with_sources,
    load_case_rows,
    resolve_case_source,
)
from app.modules.replay.models import ReplayEvent, ReplayRun
from app.modules.replay.worker import (
    is_worker_running,
    replay_database_write_lock,
    start_replay_worker,
    wake_replay_worker,
)

router = APIRouter(prefix="/replay", tags=["Replay"])

SPEED_OPTIONS = ("0.5x", "1x", "2x", "5x", "fast")
_ACTIVE_STATUSES = ("RUNNING", "PAUSED", "STEPPING")
_WORKER_STALE_SECONDS = 180


class ReplayStartRequest(BaseModel):
    case_id: str
    device_id: str = "T1"
    speed: Literal["0.5x", "1x", "2x", "5x", "fast"] = "1x"
    replace_active: bool = False


class ReplaySpeedRequest(BaseModel):
    speed: Literal["0.5x", "1x", "2x", "5x", "fast"]


def _get_run_or_404(db: Session, run_id: str) -> ReplayRun:
    run = db.query(ReplayRun).filter(ReplayRun.run_id == run_id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Replay run not found")
    return run


def _commit(db: Session) -> None:
    with replay_database_write_lock(db):
        db.commit()


def _mark_worker_lost_if_needed(db: Session, run: ReplayRun) -> None:
    if run.status not in _ACTIVE_STATUSES:
        return
    heartbeat = run.last_heartbeat_at
    if heartbeat is None:
        heartbeat = run.started_at
    if heartbeat is not None and heartbeat.tzinfo is None:
        heartbeat = heartbeat.replace(tzinfo=timezone.utc)
    elapsed = (
        (datetime.now(timezone.utc) - heartbeat).total_seconds()
        if heartbeat is not None
        else _WORKER_STALE_SECONDS + 1
    )
    worker_running = is_worker_running(run.run_id)
    worker_missing = (bool(run.worker_id) and not worker_running) or (
        not run.worker_id and not worker_running and elapsed > _WORKER_STALE_SECONDS
    )
    if worker_missing or elapsed > _WORKER_STALE_SECONDS:
        run.status = "FAILED(worker_lost)"
        run.error_code = "worker_lost"
        run.error_message = (
            "Replay worker is no longer available"
            if not worker_running
            else f"Replay worker heartbeat is older than {_WORKER_STALE_SECONDS} seconds"
        )
        run.completed_at = datetime.now(timezone.utc)
        _commit(db)
        db.refresh(run)


def _source_error(exc: CaseSourceError) -> HTTPException:
    status_code = 404 if exc.code == "unknown_case" else 409 if exc.code == "case_source_unavailable" else 422
    return HTTPException(status_code=status_code, detail={"code": exc.code, "message": str(exc)})


@router.get("/cases")
def list_replay_cases():
    """Return configured cases and whether each has an actual source dataset."""
    try:
        return {"cases": case_inventory_with_sources(), "speed_options": list(SPEED_OPTIONS)}
    except CaseSourceError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc


@router.post("/cases/upload")
async def upload_replay_case_csv(file: UploadFile = File(...)):
    """Validate a 96-reading telemetry CSV and register it as CASE-26.

    The original CASE-01..CASE-25 inventory is never modified. An invalid CSV
    is rejected with fielded errors and never registered.
    """
    from app.modules.replay.uploads import UploadValidationError, register_upload

    raw = await file.read()
    if len(raw) > 2 * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail={"code": "upload_too_large", "message": "CSV exceeds the 2 MB limit for a 96-reading dataset", "errors": []},
        )
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=422,
            detail={"code": "upload_invalid_encoding", "message": "File must be UTF-8 encoded CSV", "errors": []},
        ) from None
    try:
        entry = register_upload(file.filename or "upload.csv", content)
    except UploadValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "upload_validation_failed", "message": "CSV validation failed", "errors": exc.errors},
        ) from exc
    return {"registered": True, "case": {k: v for k, v in entry.items() if k != "stored_path"}}


@router.get("/active")
def get_active_replay(
    device_id: str = Query(default="T1"),
    db: Session = Depends(get_db),
):
    """Return the active or most recent replay run and its summary snapshot."""
    run = get_active_replay_run(db, device_id=device_id)
    if run is None:
        return {"active": False, "run": None, "snapshot": None}
    _mark_worker_lost_if_needed(db, run)
    snap = build_replay_snapshot(db, run)
    return {
        "active": run.status in _ACTIVE_STATUSES,
        "run": {
            "run_id": run.run_id,
            "case_id": run.case_id,
            "device_id": run.device_id,
            "status": run.status,
            "speed": run.speed,
            "current_index": run.current_index,
            "total_readings": run.total_readings,
            "processed_readings": run.processed_readings,
            "valid_readings": run.valid_readings,
            "invalid_readings": run.invalid_readings,
            "last_seq": run.last_seq,
            "source_file": run.source_file,
            "current_source_timestamp": run.current_source_timestamp,
            "attempt": run.attempt,
        },
        "snapshot": {
            "case_id": snap["case_id"],
            "run_id": snap["run_id"],
            "replay_status": snap["replay_status"],
            "health_score": snap["health_score"],
            "risk_score": snap["risk_score"],
            "risk_category": snap["risk_category"],
            "status": snap["status"],
            "thermal_stress_index": snap["thermal_stress_index"],
            "thermal_stress_level": snap["thermal_stress_level"],
            "layer2_score": snap["layer2_score"],
            "layer2_threshold": snap["layer2_threshold"],
            "layer2_status": snap["layer2_status"],
            "oti": snap["oti"],
            "ati": snap["ati"],
            "current": snap["current"],
            "voltage": snap["voltage"],
            "timestamp": snap["timestamp"].isoformat(),
        },
    }


@router.post("/start")
def start_replay(req: ReplayStartRequest, db: Session = Depends(get_db)):
    try:
        source = resolve_case_source(req.case_id)
        readings = load_case_rows(source)
    except CaseSourceError as exc:
        raise _source_error(exc) from exc

    active = (
        db.query(ReplayRun)
        .filter(
            ReplayRun.device_id == req.device_id,
            ReplayRun.status.in_(("RUNNING", "PAUSED", "STEPPING")),
        )
        .first()
    )
    if active is not None:
        _mark_worker_lost_if_needed(db, active)
        if active.status in ("RUNNING", "PAUSED", "STEPPING"):
            if req.replace_active:
                active.status = "STOPPED"
                active.completed_at = datetime.now(timezone.utc)
                _commit(db)
                wake_replay_worker(active.run_id)
            else:
                raise HTTPException(
                    status_code=409,
                    detail=f"Active replay already exists for device {req.device_id} (run_id={active.run_id})",
                )

    run = ReplayRun(
        run_id=f"tr_replay_{uuid.uuid4().hex[:12]}",
        case_id=req.case_id,
        device_id=req.device_id,
        status="RUNNING",
        speed=req.speed,
        total_readings=len(readings),
        source_file=source.source_file,
        started_at=datetime.now(timezone.utc),
        last_heartbeat_at=datetime.now(timezone.utc),
    )
    db.add(run)
    _commit(db)
    db.refresh(run)
    start_replay_worker(run.run_id, run.case_id, run.device_id)
    return {
        "run_id": run.run_id,
        "status": run.status,
        "speed": run.speed,
        "case_id": run.case_id,
        "source_file": run.source_file,
        "total_readings": run.total_readings,
    }


@router.post("/{run_id}/pause")
def pause_replay(run_id: str, db: Session = Depends(get_db)):
    run = _get_run_or_404(db, run_id)
    _mark_worker_lost_if_needed(db, run)
    if run.status != "RUNNING":
        raise HTTPException(status_code=409, detail=f"Cannot pause run in state {run.status}")
    run.status = "PAUSED"
    run.paused_at = datetime.now(timezone.utc)
    _commit(db)
    wake_replay_worker(run_id)
    return {"run_id": run.run_id, "status": run.status}


@router.post("/{run_id}/resume")
def resume_replay(run_id: str, db: Session = Depends(get_db)):
    run = _get_run_or_404(db, run_id)
    _mark_worker_lost_if_needed(db, run)
    recovering_worker = run.status == "FAILED(worker_lost)"
    if run.status != "PAUSED" and not recovering_worker:
        raise HTTPException(status_code=409, detail=f"Cannot resume run in state {run.status}")
    run.status = "RUNNING"
    run.paused_at = None
    run.completed_at = None
    if recovering_worker:
        run.error_code = None
        run.error_message = None
    _commit(db)
    start_replay_worker(run.run_id, run.case_id, run.device_id)
    return {
        "run_id": run.run_id,
        "status": run.status,
        "recovered": recovering_worker,
        "current_index": run.current_index,
    }


@router.post("/{run_id}/step")
def step_replay(run_id: str, db: Session = Depends(get_db)):
    run = _get_run_or_404(db, run_id)
    _mark_worker_lost_if_needed(db, run)
    if run.status not in ("PAUSED", "IDLE"):
        raise HTTPException(status_code=409, detail=f"Cannot step run in state {run.status}")
    if run.current_index >= run.total_readings:
        raise HTTPException(status_code=409, detail="Replay has no remaining readings to process")
    previous_seq = run.last_seq
    run.status = "STEPPING"
    _commit(db)
    start_replay_worker(run.run_id, run.case_id, run.device_id)
    deadline = time.monotonic() + 30
    while run.status == "STEPPING" and run.last_seq == previous_seq:
        if time.monotonic() >= deadline:
            raise HTTPException(status_code=504, detail="Replay step did not complete before timeout")
        time.sleep(0.02)
        db.refresh(run)
    if run.last_seq == previous_seq:
        raise HTTPException(
            status_code=503,
            detail={
                "code": run.error_code or "step_not_processed",
                "message": run.error_message or f"Replay step ended in state {run.status}",
            },
        )
    return {
        "run_id": run.run_id,
        "status": run.status,
        "current_index": run.current_index,
        "last_seq": run.last_seq,
    }


@router.post("/{run_id}/stop")
def stop_replay(run_id: str, db: Session = Depends(get_db)):
    run = _get_run_or_404(db, run_id)
    if run.status in ("COMPLETED", "FAILED", "FAILED(worker_lost)"):
        raise HTTPException(status_code=409, detail=f"Cannot stop run in state {run.status}")
    run.status = "STOPPED"
    run.completed_at = datetime.now(timezone.utc)
    _commit(db)
    wake_replay_worker(run_id)
    deadline = time.monotonic() + 30
    while is_worker_running(run_id):
        if time.monotonic() >= deadline:
            raise HTTPException(status_code=504, detail="Replay worker did not stop before timeout")
        time.sleep(0.02)
    return {"run_id": run.run_id, "status": run.status}


@router.post("/{run_id}/reset")
def reset_replay(run_id: str, db: Session = Depends(get_db)):
    run = _get_run_or_404(db, run_id)
    if run.status in ("RUNNING", "PAUSED", "STEPPING"):
        raise HTTPException(status_code=409, detail=f"Cannot reset run in state {run.status}")
    if is_worker_running(run_id):
        raise HTTPException(status_code=409, detail="Replay worker is still shutting down")
    db.query(ReplayEvent).filter(ReplayEvent.run_id == run_id).delete(synchronize_session=False)
    run.status = "IDLE"
    run.current_index = 0
    run.processed_readings = 0
    run.valid_readings = 0
    run.invalid_readings = 0
    run.last_seq = 0
    run.current_source_timestamp = None
    run.attempt += 1
    run.worker_id = None
    run.started_at = None
    run.paused_at = None
    run.completed_at = None
    run.last_heartbeat_at = None
    run.error_code = None
    run.error_message = None
    _commit(db)
    return {"run_id": run.run_id, "status": run.status, "attempt": run.attempt}


@router.post("/{run_id}/speed")
def set_replay_speed(run_id: str, req: ReplaySpeedRequest, db: Session = Depends(get_db)):
    run = _get_run_or_404(db, run_id)
    _mark_worker_lost_if_needed(db, run)
    if run.status in ("COMPLETED", "STOPPED", "FAILED", "FAILED(worker_lost)"):
        raise HTTPException(status_code=409, detail=f"Cannot change speed in state {run.status}")
    run.speed = req.speed
    _commit(db)
    wake_replay_worker(run_id)
    return {"run_id": run.run_id, "speed": run.speed}


@router.get("/{run_id}/status")
def get_replay_status(run_id: str, db: Session = Depends(get_db)):
    run = _get_run_or_404(db, run_id)
    _mark_worker_lost_if_needed(db, run)
    if run.case_id.startswith("CASE-"):
        from app.modules.replay.uploads import mark_replay_status

        mark_replay_status(run.case_id, run.status)
    return {
        "run_id": run.run_id,
        "case_id": run.case_id,
        "device_id": run.device_id,
        "status": run.status,
        "speed": run.speed,
        "current_index": run.current_index,
        "total_readings": run.total_readings,
        "processed_readings": run.processed_readings,
        "valid_readings": run.valid_readings,
        "invalid_readings": run.invalid_readings,
        "last_seq": run.last_seq,
        "current_source_timestamp": run.current_source_timestamp,
        "source_file": run.source_file,
        "attempt": run.attempt,
        "worker_id": run.worker_id,
        "last_heartbeat_at": run.last_heartbeat_at,
        "error_code": run.error_code,
        "error_message": run.error_message,
    }


@router.get("/{run_id}/events")
def get_replay_events(
    run_id: str,
    after_seq: int = Query(0, ge=0),
    limit: int = Query(1000, ge=1, le=5000),
    db: Session = Depends(get_db),
):
    _get_run_or_404(db, run_id)
    events = (
        db.query(ReplayEvent)
        .filter(ReplayEvent.run_id == run_id, ReplayEvent.seq > after_seq)
        .order_by(ReplayEvent.seq.asc())
        .limit(limit)
        .all()
    )
    return {
        "run_id": run_id,
        "events": [
            {
                "seq": event.seq,
                "case_id": event.case_id,
                "device_id": event.device_id,
                "source_row_index": event.source_row_index,
                "event_type": event.event_type,
                "source_timestamp": event.source_timestamp,
                "processed_at": event.processed_at,
                "layer_source": event.layer_source,
                "rule_id": event.rule_id,
                "severity": event.severity,
                "payload": event.payload,
            }
            for event in events
        ],
    }
