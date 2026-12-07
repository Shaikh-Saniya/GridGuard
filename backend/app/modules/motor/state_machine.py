from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class MotorState(str, Enum):
    OFF = "OFF"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    COOLING = "COOLING"
    SENSOR_ERROR = "SENSOR_ERROR"


@dataclass
class StateDecision:
    state: MotorState
    from_state: MotorState
    transitioned: bool
    reason: str
    watchdog_alert: bool = False


def evaluate_state(
    previous: MotorState,
    current_mA: float | None,
    valid_sensor_count: int,
    now: datetime,
    cfg,
    entered_at: datetime | None = None,
    bad_sensors_since: datetime | None = None,
    good_sensors_since: datetime | None = None,
    below_stop_since: datetime | None = None,
    below_off_since: datetime | None = None,
) -> StateDecision:
    state_cfg = cfg.state_machine
    rated = float(cfg.motor["rated_current_mA"])
    bad_sensors = 5 - valid_sensor_count

    if bad_sensors >= int(state_cfg["sensor_error_min_bad_sensors"]):
        if (
            previous != MotorState.SENSOR_ERROR
            and bad_sensors_since is not None
            and (now - bad_sensors_since).total_seconds() >= state_cfg["sensor_error_hold_s"]
        ):
            return StateDecision(MotorState.SENSOR_ERROR, previous, True, "SENSOR_ERROR_BAD_SENSORS")
    if previous == MotorState.SENSOR_ERROR:
        if (
            valid_sensor_count >= 3
            and good_sensors_since is not None
            and (now - good_sensors_since).total_seconds() >= state_cfg["sensor_error_clear_good_s"]
            and current_mA is not None
        ):
            if current_mA > state_cfg["running_current_fraction"] * rated:
                return StateDecision(MotorState.RUNNING, previous, True, "RECOVERED_RUNNING")
            if current_mA < state_cfg["off_current_fraction"] * rated:
                return StateDecision(MotorState.OFF, previous, True, "RECOVERED_OFF")
        return StateDecision(MotorState.SENSOR_ERROR, previous, False, "SENSOR_ERROR_REMAIN")

    if previous == MotorState.STARTING:
        if entered_at is not None and (now - entered_at).total_seconds() >= state_cfg["starting_watchdog_s"]:
            if current_mA is None or current_mA <= state_cfg["running_current_fraction"] * rated:
                return StateDecision(MotorState.SENSOR_ERROR, previous, True, "STARTING_TIMEOUT", True)
        if (
            current_mA is not None
            and current_mA > state_cfg["running_current_fraction"] * rated
            and entered_at is not None
            and (now - entered_at).total_seconds() >= state_cfg["starting_min_s"]
        ):
            return StateDecision(MotorState.RUNNING, previous, True, "RUNNING_THRESHOLD")

    if previous == MotorState.OFF and current_mA is not None:
        if current_mA > state_cfg["start_current_fraction"] * rated:
            return StateDecision(MotorState.STARTING, previous, True, "MOTOR_START_COMMAND")

    if previous == MotorState.RUNNING and current_mA is not None:
        if (
            current_mA < state_cfg["stop_current_fraction"] * rated
            and below_stop_since is not None
            and (now - below_stop_since).total_seconds() >= state_cfg["stop_s"]
        ):
            return StateDecision(MotorState.COOLING, previous, True, "STOP_CURRENT_THRESHOLD")

    if previous == MotorState.COOLING and current_mA is not None:
        if current_mA > state_cfg["running_current_fraction"] * rated:
            return StateDecision(MotorState.RUNNING, previous, True, "RESTART")
        if (
            current_mA < state_cfg["off_current_fraction"] * rated
            and below_off_since is not None
            and (now - below_off_since).total_seconds() >= state_cfg["off_s"]
        ):
            return StateDecision(MotorState.OFF, previous, True, "OFF_CURRENT_DWELL")

    if previous == MotorState.OFF:
        return StateDecision(MotorState.OFF, previous, False, "OFF")
    return StateDecision(previous, previous, False, "UNCHANGED")
