from datetime import datetime, timedelta

from app.modules.motor.plan_engine import (
    ENGINE_CONFIG,
    calculate_health,
    combine_status,
    evaluate_rules,
    rate_short,
    stale_fields,
    update_trips,
)
from app.database.base import Base
from app.modules.motor.models import MotorAlert, MotorReading
from app.modules.motor.schemas.ingest import IngestPayload
from app.modules.motor.service import MotorService
from app.modules.motor.validity import (
    check_reading,
    clear_sensor_histories,
    get_sensor_history,
    pop_confirmed_ds_jump,
)
from app.modules.motor.config import motor_config
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient
from app.database.dependencies import get_db
from app.main import app


def test_plan_residual_and_r4_warning_at_45_over_30():
    reading = {
        "ts": datetime(2026, 1, 1),
        "t_motor": 45.0,
        "t_amb": 30.0,
        "humidity": 50.0,
        "current_mA": 1000.0,
        "voltage_V": 230.0,
    }
    config = dict(ENGINE_CONFIG)
    config["rated_current_a"] = 2.0  # 2000 mA / 1000
    result = evaluate_rules(reading, [], config)
    assert result["residual"] == 10.0
    assert result["rules"]["R4"]["state"] == "WARNING"


def test_health_uses_rounded_weighted_deductions():
    rules = {key: {"state": "NORMAL"} for key in ("R1", "R2", "R3", "R4", "R5", "R6", "R7")}
    rules["R3"]["state"] = "WARNING"
    rules["R4"]["state"] = "CRITICAL"
    result = calculate_health(rules, True)
    # R3 WARNING (17*0.35=5.95) + R4 CRITICAL (20*1.0=20) = 25.95 deduction
    # But 1 Critical rule caps health at 45
    assert result["health"] == 45.0
    assert result["category"] == "HIGH"  # 30-60 is HIGH
    assert result["critical_count"] == 1

    rules["R3"]["state"] = "CRITICAL"
    # 2 Critical rules (R3, R4) cap at 25
    result2 = calculate_health(rules, True)
    assert result2["health"] == 25.0
    assert result2["category"] == "CRITICAL"  # 20-30 is CRITICAL
    assert result2["critical_count"] == 2

    # Test all 7 CRITICAL caps at 20 (R1 suppressed by R2, so 6 counted Criticals)
    all_crit = {key: {"state": "CRITICAL"} for key in ("R1", "R2", "R3", "R4", "R5", "R6", "R7")}
    result_all = calculate_health(all_crit, True)
    assert result_all["health"] == 20.0
    assert result_all["category"] == "CRITICAL"
    assert result_all["critical_count"] == 6  # R1 suppressed by R2

    # Test R2 suppresses R1
    rules_r2 = {key: {"state": "NORMAL"} for key in ("R1", "R2", "R3", "R4", "R5", "R6", "R7")}
    rules_r2["R1"]["state"] = "CRITICAL"
    rules_r2["R2"]["state"] = "WARNING"
    result_r2 = calculate_health(rules_r2, True)
    # R1 CRITICAL but R2 WARNING -> R1 NOT suppressed (R2 severity < R1)
    # 1 Critical (R1) -> cap at 45
    assert result_r2["health"] == 45.0
    assert result_r2["category"] == "HIGH"
    assert result_r2["critical_count"] == 1
    assert result_r2["deductions"]["R1"] == 5.0  # R1 not suppressed

    # R1 CRITICAL + R2 CRITICAL -> R1 suppressed
    rules_r2c = {key: {"state": "NORMAL"} for key in ("R1", "R2", "R3", "R4", "R5", "R6", "R7")}
    rules_r2c["R1"]["state"] = "CRITICAL"
    rules_r2c["R2"]["state"] = "CRITICAL"
    result_r2c = calculate_health(rules_r2c, True)
    # R1 suppressed, R2 CRITICAL counts -> 1 Critical -> cap at 45
    assert result_r2c["health"] == 45.0
    assert result_r2c["category"] == "HIGH"
    assert result_r2c["critical_count"] == 1
    assert result_r2c["deductions"]["R1"] == 0.0  # R1 suppressed


def test_missing_rated_current_marks_r2_partial_without_penalty():
    reading = {
        "ts": datetime(2026, 1, 1),
        "t_motor": 40.0,
        "t_amb": 30.0,
        "humidity": 50.0,
        "current_mA": 1000.0,
        "voltage_V": 230.0,
    }
    config = dict(ENGINE_CONFIG)
    config["rated_current_a"] = None
    evaluated = evaluate_rules(reading, [], config)
    health = calculate_health(evaluated["rules"], True)
    assert evaluated["rules"]["R2"]["state"] == "NOT_EVALUATED"
    assert health["partial"] is True
    assert health["deductions"]["R2"] == 0


def test_trips_latch_until_below_clear_threshold():
    temp_trip, current_trip, overall = update_trips(False, False, 81, 1000, 2000)
    assert (temp_trip, current_trip, overall) == (True, False, True)
    temp_trip, _, _ = update_trips(temp_trip, current_trip, 75, 1000, 2000)
    assert temp_trip is True
    temp_trip, _, _ = update_trips(temp_trip, current_trip, 69, 1000, 2000)
    assert temp_trip is False


def test_status_debounce_requires_two_lower_severity_readings():
    rules = {key: {"state": "NORMAL"} for key in ("R1", "R2", "R3", "R4", "R5", "R6", "R7")}
    status, alert, history = combine_status(rules, {"overall": False}, True, False, "ANOMALY", {"down_count": 0})
    assert (status, alert, history["down_count"]) == ("ANOMALY", False, 1)
    status, alert, history = combine_status(rules, {"overall": False}, True, False, status, history)
    assert (status, alert, history["down_count"]) == ("NORMAL", True, 0)


def test_rate_and_stale_thresholds():
    current = {"ts": datetime(2026, 1, 1, 0, 0, 2), "t_motor": 30.0}
    old = {"ts": datetime(2026, 1, 1), "t_motor": 29.0}
    assert rate_short([old, current])[1] is False
    assert stale_fields(datetime(2026, 1, 1), 15)["stale_after_s"] == 25
    assert stale_fields(datetime(2026, 1, 1), 120)["stale_after_s"] == 180


def test_ds18b20_jump_is_confirmed_and_ingest_deduplicates(tmp_path):
    start = datetime(2026, 1, 1)
    history = get_sensor_history("plan-engine-test", "ds18b20", "LIVE")
    history.clear()
    history.append((start, 40.0))
    assert check_reading("ds18b20", 70.0, start + timedelta(minutes=1), history, motor_config)[0] is True
    assert check_reading("ds18b20", 71.0, start + timedelta(minutes=2), history, motor_config)[0] is True
    assert pop_confirmed_ds_jump(history) is None
    clear_sensor_histories("plan-engine-test", "LIVE")

    engine = create_engine(f"sqlite:///{tmp_path / 'plan_engine.db'}")
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    try:
        reading = IngestPayload(
            timestamp=start,
            run_id="dedupe-run",
            source="LIVE",
            motor_id="plan-engine-test",
            boot_id="boot-1",
            seq=1,
            interval_s=120,
            t_amb=30,
            humidity=50,
            t_motor=45,
            current_mA=1000,
            voltage_V=230,
            power_W=230,
            vibration_count=1,
        )
        response = MotorService.process_ingest(reading, db)
        duplicate = MotorService.process_ingest(reading, db)
        assert response["motor_engine"]["rules"]["R4"]["state"] == "WARNING"
        assert response["motor_engine"]["residual"] == 10
        assert response["status"] == "ANOMALY"
        assert response["alert_needed"] is True
        assert db.query(MotorAlert).filter_by(reason_code="ENGINE_STATUS_TRANSITION:LIVE:LIVE").count() == 1
        assert duplicate["deduplicated"] is True
        assert db.query(MotorReading).filter_by(motor_id="plan-engine-test").count() == 1
    finally:
        clear_sensor_histories("plan-engine-test", "LIVE")
        db.close()
        engine.dispose()


def test_demo_simulation_route_isolated_from_live_state(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'plan_simulation.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    test_sessions = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = test_sessions()
        try:
            yield db
        finally:
            db.close()

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setenv("DEMO_MODE", "true")
    clear_sensor_histories("motor-A", "SIMULATION")
    try:
        with TestClient(app) as client:
            response = client.post("/api/v1/motor/simulate", json={"scenario": "temp_trip"})
            live = client.get(
                "/api/v1/motor/readings/latest",
                params={"motor_id": "motor-A", "source": "LIVE"},
            ).json()
        assert response.status_code == 200
        simulation = response.json()
        assert simulation["source"] == "SIMULATION"
        assert simulation["n_readings"] == 7
        assert simulation["latest"]["source"] == "SIMULATION"
        assert live["reading"] is None
    finally:
        clear_sensor_histories("motor-A", "SIMULATION")
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        engine.dispose()
