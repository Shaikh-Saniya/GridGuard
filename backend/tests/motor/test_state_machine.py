from datetime import datetime, timedelta

from app.modules.motor.config import load_motor_config
from app.modules.motor.state_machine import MotorState, evaluate_state


def test_starting_watchdog_moves_to_sensor_error_once():
    cfg = load_motor_config()
    now = datetime.utcnow()
    entered = now - timedelta(seconds=cfg.state_machine["starting_watchdog_s"])
    result = evaluate_state(MotorState.STARTING, 100.0, 5, now, cfg, entered)
    assert result.state == MotorState.SENSOR_ERROR
    assert result.reason == "STARTING_TIMEOUT"
    assert result.watchdog_alert


def test_sensor_error_recovers_to_running():
    cfg = load_motor_config()
    now = datetime.utcnow()
    result = evaluate_state(MotorState.SENSOR_ERROR, 1000.0, 5, now, cfg)
    assert result.state == MotorState.RUNNING
    assert result.reason == "RECOVERED_RUNNING"


def test_sensor_error_recovers_to_off():
    cfg = load_motor_config()
    now = datetime.utcnow()
    result = evaluate_state(MotorState.SENSOR_ERROR, 10.0, 5, now, cfg)
    assert result.state == MotorState.OFF
    assert result.reason == "RECOVERED_OFF"


def test_sensor_error_remains_when_current_is_between_thresholds():
    cfg = load_motor_config()
    now = datetime.utcnow()
    result = evaluate_state(MotorState.SENSOR_ERROR, 200.0, 5, now, cfg)
    assert result.state == MotorState.SENSOR_ERROR
