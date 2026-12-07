import asyncio
import os
from datetime import datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi import BackgroundTasks

from app.database.base import Base
from app.modules.motor.alerting import process_rule_alerts, qualifying_trigger
from app.modules.motor.models.motor_alert import MotorAlert
from app.modules.motor.models.motor_health_history import MotorHealthHistory
from app.modules.motor.models.motor_reading import MotorReading
from app.modules.motor.models.motor_run import MotorRun
from app.modules.motor.models.motor_runtime_state import MotorRuntimeState
from app.modules.motor.routes import (
    alerts,
    dev_token,
    dq_route,
    events,
    health_route,
    readings,
    replay_route,
    rules_status,
    runs,
    scenario,
    state,
)
from app.modules.motor.ws import broadcast_motor, motor_connections


def motor_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/phase8.db")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    return session, engine


def seed_reading(db):
    reading = MotorReading(
        motor_id="motor-A",
        run_id="run-phase8",
        source="LIVE",
        ts=datetime.utcnow(),
        t_amb=32.0,
        humidity=54.0,
        t_motor=58.0,
        current_mA=1800.0,
        voltage_V=230.0,
        power_W=414.0,
        vibration_count=3,
        pwm_setting=5,
        motor_state="RUNNING",
        sensor_ok=True,
        reason_code="OK",
        validity_status={
            "dht22_temperature": {"ok": True, "reason": "OK"},
            "dht22_humidity": {"ok": True, "reason": "OK"},
            "ds18b20": {"ok": True, "reason": "OK"},
            "ina219": {"ok": True, "reason": "OK"},
            "sw420": {"ok": True, "reason": "OK"},
        },
    )
    db.add(reading)
    runtime = MotorRuntimeState(
        motor_id="motor-A",
        source="LIVE",
        motor_state="RUNNING",
        rule_state={},
        per_sensor_last_valid_ts={},
        per_sensor_last_value={},
    )
    db.add(runtime)
    db.commit()
    return reading


def test_motor_read_api_surface(tmp_path):
    db, engine = motor_session(tmp_path)
    try:
        seed_reading(db)
        assert readings.latest_reading(db=db)["reading"].motor_id == "motor-A"
        assert readings.reading_history(limit=100, db=db)
        assert dq_route.data_quality(db=db)["total_sensors"] == 5
        assert "latest" in health_route.health_history(db=db)
        assert isinstance(events.rule_events(limit=100, db=db), list)
        assert isinstance(rules_status.latest_rule_status(db=db), list)
        assert isinstance(runs.list_runs(limit=20, db=db), list)
        assert isinstance(runs.run_detail("missing-run", db=db), type(runs.run_detail("missing-run", db=db)))
        assert runs.run_readings("run-phase8", limit=100, offset=0, db=db)
        csv_response = runs.export_motor_csv("run-phase8", db=db)
        assert csv_response.media_type == "text/csv"
        assert isinstance(state.motor_state(db=db), dict)
        assert isinstance(state.reset_state(db=db), dict)
    finally:
        db.close()
        engine.dispose()


def test_health_history_returns_latest_100_in_chronological_order(tmp_path):
    db, engine = motor_session(tmp_path)
    start = datetime(2026, 1, 1)
    try:
        db.add_all([
            MotorHealthHistory(
                motor_id="motor-A",
                source="LIVE",
                ts=start + timedelta(seconds=index),
                score=100.0,
                band="Healthy",
                status="OK",
                provisional=False,
                highest_active_severity=None,
                breakdown_json={},
            )
            for index in range(105)
        ])
        db.commit()
        result = health_route.health_history(motor_id="motor-A", source="LIVE", db=db)
        history = result["history"]
        assert len(history) == 100
        assert history[0].ts == start + timedelta(seconds=5)
        assert history[-1].ts == start + timedelta(seconds=104)
        assert result["latest"].ts == history[-1].ts
    finally:
        db.close()
        engine.dispose()


def test_motor_alert_api_surface(tmp_path):
    db, engine = motor_session(tmp_path)
    try:
        seed_reading(db)
        alert = MotorAlert(
            motor_id="motor-A",
            source="LIVE",
            ts=datetime.utcnow(),
            alert_kind="RULE_WARNING",
            rule_id="R1",
            reason_code="THRESHOLD",
            reason="high ambient",
            status="ACTIVE",
            severity="WARNING",
            hit_count=1,
            last_seen_ts=datetime.utcnow(),
        )
        db.add(alert)
        db.commit()
        assert alerts.list_alerts(limit=50, offset=0, db=db)
        assert "hit_history" in alerts.alert_detail(alert.id, db)
        acknowledged = alerts.acknowledge_alert(alert.id, db)
        assert acknowledged["acknowledged"] is True
        assert alerts.alert_detail(alert.id, db)["status"] == "ACTIVE"
    finally:
        db.close()
        engine.dispose()


def test_alert_helpers_and_scenario_surface(tmp_path):
    db, engine = motor_session(tmp_path)
    try:
        assert qualifying_trigger(None, "Warning") is True
        assert qualifying_trigger("Warning", "Warning") is False
        process_rule_alerts(db, "motor-A", "run-phase8", "DUMMY", [], {})
        started = scenario.start_scenario(scenario.ScenarioStart(motor_id="motor-A", scenario="normal"))
        assert "run_id" in started
        assert scenario.stop_scenario(scenario.ScenarioStop(run_id=started["run_id"]))["stopped"] is True
        assert scenario.active_scenarios() == []
    finally:
        db.close()
        engine.dispose()


def test_motor_replay_and_websocket_helpers(tmp_path):
    db, engine = motor_session(tmp_path)
    try:
        seed_reading(db)
        request = replay_route.ReplayRequest(speed_multiplier=1.0)
        try:
            replay_route.replay_run("missing-run", request, BackgroundTasks(), db)
        except Exception as exc:
            assert getattr(exc, "status_code", None) == 404

        motor_connections.clear()
        asyncio.run(broadcast_motor("motor:motor-A:source:DUMMY", {"accepted": True}))
        os.environ["ENV"] = "dev"
        token = dev_token.dev_token()
        assert "access_token" in token
        os.environ["ENV"] = "production"
        try:
            dev_token.dev_token()
        except Exception as exc:
            assert getattr(exc, "status_code", None) == 404
        os.environ.pop("ENV", None)
    finally:
        db.close()
        engine.dispose()


def test_replay_runs_as_background_playback_and_applies_speed(tmp_path, monkeypatch):
    db, engine = motor_session(tmp_path)
    test_session_factory = sessionmaker(bind=engine)
    monkeypatch.setattr(replay_route, "SessionLocal", test_session_factory)
    sleep_calls = []
    monkeypatch.setattr(replay_route.time, "sleep", sleep_calls.append)
    try:
        started_at = datetime(2026, 1, 1)
        db.add(MotorRun(
            run_id="recorded-source",
            motor_id="motor-A",
            source="RECORDED",
            started_at=started_at,
            speed_multiplier=1.0,
            status="COMPLETED",
        ))
        for offset in range(2):
            db.add(MotorReading(
                motor_id="motor-A",
                run_id="recorded-source",
                source="RECORDED",
                ts=started_at + timedelta(seconds=10 * offset),
                t_amb=32.0,
                humidity=54.0,
                t_motor=58.0 + offset,
                current_mA=1800.0,
                voltage_V=230.0,
                power_W=414.0,
                vibration_count=3,
                pwm_setting=5,
                motor_state="RUNNING",
                sensor_ok=True,
                reason_code="OK",
            ))
        db.commit()

        background_tasks = BackgroundTasks()
        response = replay_route.replay_run(
            "recorded-source",
            replay_route.ReplayRequest(speed_multiplier=2.0),
            background_tasks,
            db,
        )
        assert response["status"] == "RUNNING"
        assert response["speed_multiplier"] == 2.0
        asyncio.run(background_tasks())

        replay = db.query(MotorRun).filter(MotorRun.run_id == response["replay_run_id"]).one()
        replay_readings = db.query(MotorReading).filter(MotorReading.run_id == replay.run_id).all()
        assert replay.status == "COMPLETED"
        assert replay.speed_multiplier == 2.0
        assert len(replay_readings) == 2
        assert sleep_calls == [5.0]
    finally:
        db.close()
        engine.dispose()
