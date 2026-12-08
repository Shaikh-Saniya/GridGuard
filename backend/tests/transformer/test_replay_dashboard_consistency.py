"""Verify complete 25-case replay-driven consistency across all 7 dashboard modules."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.database.base import Base, load_models
from app.database.session import SessionLocal, engine
from app.main import app
from app.modules.transformer.models import Transformer

CASE_IDS = tuple(f"CASE-{n:02d}" for n in range(1, 26))


def _ensure_tx101() -> None:
    load_models()
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if not db.query(Transformer).filter(Transformer.transformer_code == "TX-101").first():
            db.add(
                Transformer(
                    transformer_code="TX-101",
                    name="Main Substation Transformer",
                    location="North Substation - Bay 4",
                    capacity="100 MVA",
                    installation_date="2020-01-15",
                    status="Normal",
                )
            )
            db.commit()
    finally:
        db.close()


@pytest.mark.parametrize("case_id", CASE_IDS)
def test_replay_propagates_consistently_to_all_7_modules(case_id: str):
    _ensure_tx101()
    client = TestClient(app)

    started = client.post(
        "/api/v1/replay/start",
        json={"case_id": case_id, "device_id": "T1", "speed": "fast", "replace_active": True},
    )
    assert started.status_code == 200, started.text
    run_id = started.json()["run_id"]

    deadline = time.monotonic() + 180
    status = client.get(f"/api/v1/replay/{run_id}/status").json()
    while time.monotonic() < deadline and status["status"] in ("RUNNING", "PAUSED", "STEPPING"):
        time.sleep(0.05)
        status = client.get(f"/api/v1/replay/{run_id}/status").json()
    assert status["status"] == "COMPLETED", status

    active = client.get("/api/v1/replay/active?device_id=T1")
    assert active.status_code == 200
    assert active.json()["run"]["run_id"] == run_id

    # 1. Dashboard & Overview
    overview = client.get("/api/v1/transformer/overview").json()
    tx_overview = next(a for a in overview["assets"] if a["asset_id"] == "TX-101")
    assert tx_overview["case_id"] == case_id
    assert tx_overview["run_id"] == run_id

    dash = client.get("/api/v1/dashboard/summary?transformer_id=TX-101").json()

    # 2. Live Monitoring telemetry
    telem = client.get("/api/v1/transformers/TX-101/telemetry?limit=5").json()
    assert len(telem) > 0
    assert telem[0]["temperature"] == pytest.approx(dash["temperature"], abs=1e-4)

    # 3. Thermal & Climate
    thermal = client.get("/api/v1/thermal-stress?transformer_id=TX-101").json()
    assert thermal["case_id"] == case_id
    assert thermal["summary"]["transformer_temperature"] == pytest.approx(dash["temperature"], abs=1e-4)
    assert thermal["stress_index"] == pytest.approx(dash["thermal_stress_index"], abs=1e-4)

    # 4. AI Anomaly Detection
    anomaly = client.get("/api/v1/anomaly?transformer_id=TX-101").json()
    assert case_id in anomaly["model_status"]
    assert anomaly["current_result"]["threshold"] == pytest.approx(1.2132, abs=1e-3)
    assert anomaly["current_result"]["health_score"] == pytest.approx(dash["health_score"], abs=1e-4)

    model_status = client.get("/api/v1/transformer/model/status?transformer_id=TX-101").json()
    assert model_status["case_id"] == case_id

    # 5. Three-Layer Analysis
    t_health = client.get("/api/v1/transformer/health?transformer_id=TX-101").json()
    assert t_health["case_id"] == case_id
    assert t_health["detection_pipeline_status"] in ("CONNECTED", "UNAVAILABLE", "UNRELIABLE")

    rules = client.get("/api/v1/transformer/rules/status").json()
    assert rules["case_id"] == case_id
    assert len(rules["rule_results"]) == 6

    incidents = client.get("/api/v1/transformer/incidents").json()
    assert incidents["case_id"] == case_id

    # 6. Predictive Maintenance
    maint = client.get("/api/v1/maintenance?transformer_id=TX-101").json()
    assert maint["health_score"] == pytest.approx(dash["health_score"], abs=1e-4)
    assert maint["risk_score"] == pytest.approx(round(100.0 - dash["health_score"]), abs=1.0)
    assert "0.0800" not in " ".join(maint["reasons"])

    # 7. Alerts
    alerts = client.get("/api/v1/alerts?transformer_id=TX-101")
    assert alerts.status_code == 200
