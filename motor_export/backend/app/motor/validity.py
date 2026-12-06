from __future__ import annotations

import math
import threading
from collections import deque
from datetime import datetime
from typing import Literal

ReasonCode = Literal["OK", "NAN", "OUT_OF_RANGE", "FLATLINE", "SPIKE", "TIMEOUT", "DISABLED"]

# Keyed by (motor_id, source, sensor) so SIMULATION/DUMMY/REPLAY never leak into LIVE
_histories: dict[tuple[str, str, str], deque[tuple[datetime, float]]] = {}
_history_lock = threading.Lock()

_RANGE_KEY_MAP = {
    "dht22_temperature": "t_amb",
    "dht22_humidity": "humidity",
    "ds18b20": "t_motor",
    "ina219": "current_mA",
    "voltage_V": "voltage_V",
    "power_W": "power_W",
    "sw420": "vibration_count",
}

_SAMPLING_KEY_MAP = {
    "dht22_temperature": "dht22_s",
    "dht22_humidity": "dht22_s",
    "ds18b20": "ds18b20_s",
    "ina219": "ina219_s",
    "voltage_V": "ina219_s",
    "sw420": "sw420_s",
}


def _history(key: tuple[str, str, str]) -> deque[tuple[datetime, float]]:
    with _history_lock:
        history = _histories.get(key)
        if history is None:
            history = deque(maxlen=32)
            _histories[key] = history
        return history


def get_sensor_history(motor_id: str, sensor: str, source: str = "LIVE") -> deque[tuple[datetime, float]]:
    return _history((motor_id, source, sensor))


def clear_sensor_histories(motor_id: str, source: str) -> None:
    with _history_lock:
        keys = [k for k in _histories if k[0] == motor_id and k[1] == source]
        for k in keys:
            _histories.pop(k, None)


def check_reading(
    sensor: str,
    value: float | None,
    ts: datetime,
    history: deque[tuple[datetime, float]],
    cfg,
) -> tuple[bool, ReasonCode, str]:
    if value is None or isinstance(value, bool):
        return False, "NAN", "value is null"
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return False, "NAN", "value is not numeric"
    if not math.isfinite(numeric):
        return False, "NAN", "value is NaN or infinite"

    range_key = _RANGE_KEY_MAP.get(sensor, sensor)
    sensor_range = cfg.validity["ranges"].get(range_key)
    if sensor_range is not None and not sensor_range[0] <= numeric <= sensor_range[1]:
        return False, "OUT_OF_RANGE", f"{sensor} outside inclusive range [{sensor_range[0]}, {sensor_range[1]}]"

    if sensor == "ds18b20" and numeric in cfg.validity["ds18b20_forbidden"]:
        return False, "OUT_OF_RANGE", f"DS18B20 disconnected or reset marker ({numeric})"

    if history:
        previous_ts, previous_value = history[-1]
        elapsed = max(0.0, (ts - previous_ts).total_seconds())
        if elapsed > 0:
            max_delta = cfg.validity["spike_max_delta_per_s"].get(
                range_key,
                cfg.validity["spike_max_delta_per_s"].get(sensor, float("inf")),
            )
            allowed = max_delta * elapsed
            if abs(numeric - previous_value) > allowed:
                return False, "SPIKE", f"{sensor} delta {abs(numeric - previous_value):.2f} exceeded {allowed:.2f}"

    history.append((ts, numeric))
    return True, "OK", "OK"


def tick_timeouts(
    motor_id: str,
    now: datetime,
    last_seen: dict[str, datetime],
    cfg,
) -> dict[str, ReasonCode]:
    result: dict[str, ReasonCode] = {}
    sampling_map = {
        "dht22_temperature": cfg.motor["sampling"]["dht22_s"],
        "dht22_humidity": cfg.motor["sampling"]["dht22_s"],
        "ds18b20": cfg.motor["sampling"]["ds18b20_s"],
        "ina219": cfg.motor["sampling"]["ina219_s"],
        "sw420": cfg.motor["sampling"]["sw420_s"],
    }
    for sensor, sampling_s in sampling_map.items():
        last_ts = last_seen.get(sensor)
        if last_ts is not None:
            timeout_s = cfg.validity["timeout_factor"] * sampling_s
            if (now - last_ts).total_seconds() > timeout_s:
                result[sensor] = "TIMEOUT"
    return result
