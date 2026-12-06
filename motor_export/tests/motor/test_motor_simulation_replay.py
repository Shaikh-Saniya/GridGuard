from __future__ import annotations

import io
import time

from app.motor.baseline import baseline_store
from app.motor.config import motor_config
from app.motor.models import MotorReading, MotorRuleEvent, MotorRuntimeState
from app.motor.service import MotorService
from app.motor.simulation import SCENARIO_NAMES, SimulationFeed
from app.motor.validity import clear_sensor_histories


def test_all_six_motor_scenarios_generate_expected_behaviors(motor_db):
    db, _, _ = motor_db
    baseline_store.seed_source("motor-A", "SIMULATION", motor_config, db=db)

    seen_rules: dict[str, set[str]] = {}
    for scenario in SCENARIO_NAMES:
        # Reset simulation runtime & sensor histories between independent scenarios
        clear_sensor_histories("motor-A", "SIMULATION")
        db.query(MotorRuntimeState).filter_by(motor_id="motor-A", source="SIMULATION").delete()
        db.commit()

        feed = SimulationFeed("motor-A", scenario, duration_s=120.0, speed_multiplier=10.0)
        triggered: set[str] = set()
        states_seen: set[str] = set()

        for _ in range(90):
            payload = feed.tick()
            resp = MotorService.process_ingest(payload, db, enforce_state_timers=True)
            states_seen.add(resp["state"])
            for rule in resp["rules"]:
                if rule["level"] in ("Warning", "Critical"):
                    triggered.add(rule["rule_id"])

        seen_rules[scenario] = triggered
        if scenario == "NORMAL":
            assert triggered == set(), f"NORMAL triggered unexpected rules: {triggered}"
        elif scenario == "VERY_HIGH_TEMPERATURE":
            assert "R1" in triggered
        elif scenario == "HIGH_LOAD":
            assert "R2" in triggered
        elif scenario == "ABNORMAL_HEATING":
            assert "R3" in triggered
        elif scenario == "COOLING_PROBLEM":
            assert "COOLING" in states_seen
            assert "R5" in triggered

    assert set(seen_rules.keys()) == set(SCENARIO_NAMES)


def test_simulation_controls_replay_and_csv_roundtrip(motor_client):
    client, Session = motor_client

    # 1. List all 6 simulation scenarios
    sc_res = client.get("/api/v1/motor/simulation/scenarios")
    assert sc_res.status_code == 200
    assert len(sc_res.json()) == 6

    # 2. Start HIGH_LOAD simulation and test pause/resume/speed/stop/reset
    start_res = client.post(
        "/api/v1/motor/simulation/start",
        json={
            "scenario": "HIGH_LOAD",
            "motor_id": "motor-A",
            "duration_s": 30.0,
            "speed_multiplier": 20.0,
        },
    )
    assert start_res.status_code == 200
    sim_run_id = start_res.json()["sim_run_id"]

    # Wait briefly for readings to accumulate
    time.sleep(0.6)
    assert client.post("/api/v1/motor/simulation/pause", json={"sim_run_id": sim_run_id}).status_code == 200
    assert client.post("/api/v1/motor/simulation/speed", json={"sim_run_id": sim_run_id, "speed_multiplier": 10.0}).status_code == 200
    assert client.post("/api/v1/motor/simulation/resume", json={"sim_run_id": sim_run_id}).status_code == 200
    time.sleep(0.3)
    assert client.post("/api/v1/motor/simulation/stop", json={"sim_run_id": sim_run_id}).status_code == 200

    # Verify SIMULATION data did NOT contaminate LIVE
    live_latest = client.get("/api/v1/motor/readings/latest?motor_id=motor-A&source=LIVE")
    assert live_latest.status_code == 200
    assert live_latest.json()["reading"] is None

    sim_readings = client.get(f"/api/v1/motor/runs/{sim_run_id}/readings")
    assert sim_readings.status_code == 200
    assert len(sim_readings.json()) >= 2

    # 3. Synchronous replay of the simulation run into REPLAY source
    rep_res = client.post(
        f"/api/v1/motor/runs/{sim_run_id}/replay",
        json={"speed_multiplier": 10.0, "target_source": "REPLAY", "sync": True},
    )
    assert rep_res.status_code == 200
    rep_body = rep_res.json()
    assert rep_body["processed"] == len(sim_readings.json())
    assert rep_body["matches_original_pct"] >= 95.0

    # 4. CSV export & import round-trip into RECORDED source
    csv_res = client.get(f"/api/v1/motor/runs/{sim_run_id}/export.csv")
    assert csv_res.status_code == 200
    assert "t_amb,humidity,t_motor,current_mA,voltage_V" in csv_res.text

    imp_res = client.post(
        "/api/v1/motor/runs/import",
        files={"file": ("motor_export.csv", io.BytesIO(csv_res.text.encode("utf-8")), "text/csv")},
    )
    assert imp_res.status_code == 200
    assert imp_res.json()["imported"] == len(sim_readings.json())
    assert imp_res.json()["errors"] == []

    # 5. Simulation reset clears SIMULATION runtime cleanly
    rst_res = client.post("/api/v1/motor/simulation/reset?motor_id=motor-A")
    assert rst_res.status_code == 200

    # Verify database has isolated sources
    db = Session()
    try:
        sources = {r[0] for r in db.query(MotorReading.source).distinct().all()}
        assert "LIVE" not in sources
        assert {"SIMULATION", "REPLAY", "RECORDED"}.issubset(sources)
        assert db.query(MotorRuleEvent).count() > 0
    finally:
        db.close()
