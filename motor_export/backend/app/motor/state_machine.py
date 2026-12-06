from __future__ import annotations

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
    gap_reset: bool = False


def evaluate_state(
    previous: MotorState,
    current_mA: float | None,
    valid_sensor_count: int,
    now: datetime,
    cfg,
    entered_at: datetime | None = None,
    *,
    last_ts: datetime | None = None,
    stop_pending_since: datetime | None = None,
    off_pending_since: datetime | None = None,
    sensor_error_clear_since: datetime | None = None,
    enforce_timers: bool = False,
) -> StateDecision:
    state_cfg = cfg.state_machine
    rated = float(cfg.motor["rated_current_mA"])
    bad_sensors = 5 - valid_sensor_count
    max_gap_s = float(cfg.iot.get("max_gap_reset_s", 120))
    gap_reset = last_ts is not None and (now - last_ts).total_seconds() > max_gap_s

    # Sensor fault detection
    if bad_sensors >= int(state_cfg["sensor_error_min_bad_sensors"]):
        if previous != MotorState.SENSOR_ERROR:
            return StateDecision(
                MotorState.SENSOR_ERROR,
                previous,
                True,
                "SENSOR_ERROR_BAD_SENSORS",
                gap_reset=gap_reset,
            )
        return StateDecision(
            MotorState.SENSOR_ERROR,
            previous,
            False,
            "SENSOR_ERROR_REMAIN",
            gap_reset=gap_reset,
        )

    # Sensor error recovery (Path A -> RUNNING, Path B -> OFF)
    if previous == MotorState.SENSOR_ERROR:
        min_good = 5 - int(state_cfg["sensor_error_min_bad_sensors"]) + 1
        if valid_sensor_count >= max(3, min_good) and current_mA is not None:
            clear_ready = True
            if enforce_timers and float(state_cfg.get("sensor_error_clear_good_s", 0)) > 0:
                if sensor_error_clear_since is None:
                    clear_ready = False
                else:
                    clear_ready = (
                        (now - sensor_error_clear_since).total_seconds()
                        >= float(state_cfg["sensor_error_clear_good_s"])
                    )
            if clear_ready:
                if current_mA > state_cfg["running_current_fraction"] * rated:
                    return StateDecision(
                        MotorState.RUNNING, previous, True, "RECOVERED_RUNNING", gap_reset=gap_reset
                    )
                if current_mA < state_cfg["off_current_fraction"] * rated:
                    return StateDecision(
                        MotorState.OFF, previous, True, "RECOVERED_OFF", gap_reset=gap_reset
                    )
        return StateDecision(
            MotorState.SENSOR_ERROR, previous, False, "SENSOR_ERROR_REMAIN", gap_reset=gap_reset
        )

    # STARTING transitions and watchdog
    if previous == MotorState.STARTING:
        if (
            entered_at is not None
            and not gap_reset
            and (now - entered_at).total_seconds() >= float(state_cfg["starting_watchdog_s"])
        ):
            if current_mA is None or current_mA <= state_cfg["running_current_fraction"] * rated:
                return StateDecision(
                    MotorState.SENSOR_ERROR,
                    previous,
                    True,
                    "STARTING_TIMEOUT",
                    watchdog_alert=True,
                    gap_reset=gap_reset,
                )
        if current_mA is not None:
            if current_mA < state_cfg["off_current_fraction"] * rated:
                return StateDecision(
                    MotorState.OFF, previous, True, "START_ABORTED", gap_reset=gap_reset
                )
            if current_mA > state_cfg["running_current_fraction"] * rated:
                if not enforce_timers or entered_at is None or gap_reset or (
                    (now - entered_at).total_seconds() >= float(state_cfg["starting_min_s"])
                ):
                    return StateDecision(
                        MotorState.RUNNING, previous, True, "RUNNING_THRESHOLD", gap_reset=gap_reset
                    )
        return StateDecision(
            MotorState.STARTING, previous, False, "STARTING_HOLD", gap_reset=gap_reset
        )

    # OFF -> STARTING
    if previous == MotorState.OFF and current_mA is not None:
        if current_mA > state_cfg["start_current_fraction"] * rated:
            return StateDecision(
                MotorState.STARTING, previous, True, "MOTOR_START_COMMAND", gap_reset=gap_reset
            )

    # RUNNING -> COOLING (with optional stop_s hysteresis)
    if previous == MotorState.RUNNING and current_mA is not None:
        if current_mA < state_cfg["stop_current_fraction"] * rated:
            if not enforce_timers or float(state_cfg.get("stop_s", 0)) <= 0:
                return StateDecision(
                    MotorState.COOLING, previous, True, "STOP_CURRENT_THRESHOLD", gap_reset=gap_reset
                )
            if stop_pending_since is not None and (
                (now - stop_pending_since).total_seconds() >= float(state_cfg["stop_s"])
            ):
                return StateDecision(
                    MotorState.COOLING, previous, True, "STOP_CURRENT_THRESHOLD", gap_reset=gap_reset
                )

    # COOLING -> RUNNING (restart) or COOLING -> OFF (after off_s below off_current_fraction)
    if previous == MotorState.COOLING and current_mA is not None:
        if current_mA > state_cfg["running_current_fraction"] * rated:
            return StateDecision(
                MotorState.RUNNING, previous, True, "RESTART", gap_reset=gap_reset
            )
        if current_mA < state_cfg["off_current_fraction"] * rated:
            if off_pending_since is not None and (
                (now - off_pending_since).total_seconds() >= float(state_cfg["off_s"])
            ):
                return StateDecision(
                    MotorState.OFF, previous, True, "COOLING_COMPLETE_OFF", gap_reset=gap_reset
                )

    if previous == MotorState.OFF:
        return StateDecision(MotorState.OFF, previous, False, "OFF", gap_reset=gap_reset)
    return StateDecision(previous, previous, False, "UNCHANGED", gap_reset=gap_reset)
