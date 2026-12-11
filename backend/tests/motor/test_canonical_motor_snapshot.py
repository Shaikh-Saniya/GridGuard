from datetime import datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.base import Base
from app.modules.motor.models import MotorAlert, MotorReading, MotorRuleEvent, MotorRuntimeState
from app.modules.motor.replay import _reading_to_ingest
from app.modules.motor.routes.readings import latest_reading
from app.modules.motor.schemas.ingest import IngestPayload
from app.modules.motor.service import MotorService
from app.modules.motor.validity import clear_sensor_histories


def make_session(tmp_path, name):
    engine = create_engine(f"sqlite:///{tmp_path / name}")
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)(), engine


def make_payload(ts, run_id, **updates):
    values = {
        "timestamp": ts,
        "run_id": run_id,
        "source": "LIVE",
        "motor_id": "snapshot-test",
        "interval_s": 15,
        "t_amb": 30.0,
        "humidity": 50.0,
        "t_motor": 40.0,
        "current_mA": 1000.0,
        "voltage_V": 230.0,
        "power_W": 230.0,
        "vibration_count": 1,
        "sensor_status": {},
    }
    values.update(updates)
    return IngestPayload(**values)


def test_retained_inputs_use_original_observation_times_and_canonical_snapshot(tmp_path):
    db, engine = make_session(tmp_path, "retained.db")
    motor_id = "snapshot-test"
    start = datetime(2026, 1, 1)
    try:
        first = MotorService.process_ingest(make_payload(start, "retained-run"), db)
        second = MotorService.process_ingest(
            make_payload(
                start + timedelta(seconds=15),
                "retained-run",
                t_amb=None,
                humidity=None,
                t_motor=None,
                current_mA=None,
                voltage_V=None,
                power_W=None,
                vibration_count=None,
                sensor_status={
                    "dht22": "unavailable",
                    "ds18b20": "disconnected",
                    "ina219": "invalid",
                    "sw420": "unavailable",
                },
            ),
            db,
        )

        assert second["raw_value"]["sensor_sources"] == {
            "dht22_temperature": "RETAINED",
            "dht22_humidity": "RETAINED",
            "ds18b20": "RETAINED",
            "ina219_current": "RETAINED",
            "ina219": "RETAINED",
            "current_mA": "RETAINED",
            "voltage_V": "RETAINED",
            "power_W": "RETAINED",
            "sw420": "RETAINED",
        }
        assert second["raw_value"]["evaluation_values"]["current_mA"] == 1000.0
        assert second["validity"]["dht22_temperature"]["reason"] == "UNAVAILABLE"
        assert second["validity"]["ina219"]["reason"] == "NAN"
        # With sensors unavailable but retained values, rules use retained values
        # R2 and R4 evaluate as NORMAL with retained values
        assert second["motor_engine"]["rules"]["R2"]["state"] == "NORMAL"
        assert second["motor_engine"]["rules"]["R4"]["state"] == "NORMAL"
        # But health is None because essential sensors are down
        assert second["health"]["score"] is None

        runtime = db.query(MotorRuntimeState).filter_by(motor_id=motor_id, source="LIVE").one()
        assert runtime.per_sensor_last_valid_ts["ds18b20"] == start.isoformat()
        assert runtime.per_sensor_last_value["temperature_history"][-1][0] == start.isoformat()
        assert runtime.per_sensor_last_value["temperature_history"][-1][1] == 40.0

        persisted_rules = db.query(MotorRuleEvent).filter_by(
            motor_id=motor_id,
            source="LIVE",
            ts=start + timedelta(seconds=15),
        ).all()
        assert [item.rule_id for item in persisted_rules] == ["R1", "R2", "R3", "R4", "R5", "R6", "R7"]
        assert {item.rule_id: item.value for item in persisted_rules} == {
            rule["rule_id"]: rule["value"] for rule in second["rules"]
        }

        latest = latest_reading(motor_id=motor_id, source="LIVE", db=db)
        assert latest["rules"] == second["rules"]
        # When health is None, latest_reading may not have full breakdown from DB
        assert latest["health"]["score"] == second["health"]["score"]
        assert latest["data_quality"]["valid_sensors"] == 0
        assert latest["runtime"].motor_state == second["state"]
        assert first["health"]["score"] is not None
    finally:
        clear_sensor_histories(motor_id, "LIVE")
        db.close()
        engine.dispose()


def test_startup_without_sensor_data_health_is_none(tmp_path):
    db, engine = make_session(tmp_path, "startup.db")
    motor_id = "startup-test"
    try:
        result = MotorService.process_ingest(
            make_payload(
                datetime(2026, 1, 1),
                "startup-run",
                motor_id=motor_id,
                t_amb=None,
                humidity=None,
                t_motor=None,
                current_mA=None,
                voltage_V=None,
                power_W=None,
                vibration_count=None,
            ),
            db,
        )
        # Essential sensors down, no rules firing -> health is None
        assert result["health"]["score"] is None
        assert result["health"]["provisional"] is True
        assert result["motor_engine"]["health"]["health"] is None
        # With no sensor data, R5, R6 evaluate based on available history
        # R5 needs cooling rate history -> NOT_EVALUATED
        # R6 has no valid cycle history -> NOT_EVALUATED (but engine returns NORMAL with 0 cycles)
        assert {rule["rule_id"]: rule["status"] for rule in result["rules"]} == {
            "R1": "UNAVAILABLE",
            "R2": "UNAVAILABLE",
            "R3": "UNAVAILABLE",
            "R4": "UNAVAILABLE",
            "R5": "UNAVAILABLE",
            "R6": "OK",  # 0 cycles -> NORMAL
            "R7": "UNAVAILABLE",
        }
    finally:
        clear_sensor_histories(motor_id, "LIVE")
        db.close()
        engine.dispose()


def test_rule_alert_uses_original_trigger_and_clears_when_rule_recovers(tmp_path):
    db, engine = make_session(tmp_path, "alerts.db")
    motor_id = "alert-test"
    start = datetime(2026, 1, 1)
    try:
        trigger = MotorService.process_ingest(
            make_payload(start, "alert-run", motor_id=motor_id, t_amb=65.0),
            db,
        )
        alert = db.query(MotorAlert).filter_by(motor_id=motor_id, rule_id="R1").one()
        assert alert.status == "ACTIVE"
        assert alert.reason == "ambient temperature 65.0 C exceeded critical threshold"
        assert alert.last_seen_ts == start

        recovery = MotorService.process_ingest(
            make_payload(start + timedelta(seconds=15), "alert-run", motor_id=motor_id, t_amb=30.0),
            db,
        )
        db.refresh(alert)
        assert trigger["rules"][0]["status"] == "TRIGGERED"
        assert trigger["health"]["breakdown"]["R1"]["severity_multiplier"] == 1.0
        assert recovery["rules"][0]["status"] == "OK"
        assert alert.status == "CLEARED"
        assert alert.cleared_ts == start + timedelta(seconds=15)
        assert alert.auto_cleared is True
        assert alert.reason == "ambient temperature 65.0 C exceeded critical threshold"
    finally:
        clear_sensor_histories(motor_id, "LIVE")
        db.close()
        engine.dispose()


def test_replay_payload_preserves_original_sensor_status_and_identity():
    reading = MotorReading(
        motor_id="motor-A",
        run_id="source-run",
        source="LIVE",
        boot_id="boot-1",
        seq=4,
        ts=datetime(2026, 1, 1),
        t_amb=30.0,
        humidity=50.0,
        t_motor=40.0,
        current_mA=None,
        voltage_V=None,
        power_W=None,
        vibration_count=1,
        pwm_setting=0,
        motor_state="RUNNING",
        sensor_ok=False,
        reason_code="NAN",
        raw_value={
            "t_amb": 30.0,
            "humidity": 50.0,
            "t_motor": 40.0,
            "current_mA": None,
            "voltage_V": None,
            "power_W": None,
            "vibration_count": 1,
            "sensor_status": {"ina219": "invalid"},
            "acquisition_timing_ms": {"ina219": 2.0},
        },
    )
    payload = _reading_to_ingest(reading, "replay-run")
    assert payload.source == "REPLAY"
    assert payload.run_id == "replay-run"
    assert payload.boot_id == "boot-1"
    assert payload.seq == 4
    assert payload.sensor_status == {"ina219": "invalid"}
    assert payload.acquisition_timing_ms == {"ina219": 2.0}
