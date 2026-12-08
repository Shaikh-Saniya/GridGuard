"""Verify replay worker heartbeat keeps runs alive across slow (>60s) processing."""

from __future__ import annotations

import time
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.database.base import Base, load_models
from app.database.session import SessionLocal, engine
from app.main import app
from app.modules.replay import worker as replay_worker
from app.modules.replay.models import ReplayRun


def test_heartbeat_keeps_run_alive_during_90s_stall(monkeypatch):
    load_models()
    Base.metadata.create_all(bind=engine)
    client = TestClient(app)

    original_process_row = replay_worker._process_row
    stalled = {"done": False}

    def slow_process_row(db, run, row, row_index, source_device_id):
        if row_index == 2 and not stalled["done"]:
            stalled["done"] = True
            time.sleep(90)
        return original_process_row(db, run, row, row_index, source_device_id)

    monkeypatch.setattr(replay_worker, "_process_row", slow_process_row)

    started = client.post(
        "/api/v1/replay/start",
        json={"case_id": "CASE-25", "device_id": "T_HB_TEST", "speed": "fast", "replace_active": True},
    )
    assert started.status_code == 200, started.text
    run_id = started.json()["run_id"]

    # Poll status during and after the 90s stall; heartbeat must keep it alive.
    saw_mid_run_status = False
    deadline = time.monotonic() + 180
    status = client.get(f"/api/v1/replay/{run_id}/status").json()
    while time.monotonic() < deadline and status["status"] in ("RUNNING", "PAUSED", "STEPPING"):
        saw_mid_run_status = True
        assert status["status"] != "FAILED(worker_lost)"
        time.sleep(5)
        status = client.get(f"/api/v1/replay/{run_id}/status").json()

    assert saw_mid_run_status
    assert status["status"] == "COMPLETED", status

    db = SessionLocal()
    try:
        run = db.query(ReplayRun).filter(ReplayRun.run_id == run_id).one()
        assert run.status == "COMPLETED"
        assert run.error_code is None
        assert run.last_heartbeat_at is not None
        hb = run.last_heartbeat_at
        if hb.tzinfo is None:
            hb = hb.replace(tzinfo=timezone.utc)
        assert (datetime.now(timezone.utc) - hb).total_seconds() < 180
    finally:
        db.close()
