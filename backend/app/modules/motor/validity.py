import math
import threading
from collections import deque
from datetime import datetime
from typing import Literal

ReasonCode = Literal[
    "OK", "NAN", "OUT_OF_RANGE", "FLATLINE", "SPIKE", "TIMEOUT", "DISABLED",
    "UNAVAILABLE", "DISCONNECTED", "VALIDATION_ERROR",
]

_histories: dict[tuple[str, str, str], deque[tuple[datetime, float]]] = {}
_history_lock = threading.Lock()
_pending_ds_jumps: dict[int, tuple[datetime, float]] = {}
_confirmed_ds_jumps: dict[int, tuple[datetime, float]] = {}


def validate_ds18b20(value, prev_valid_value, minutes_since_prev, last_was_gap, interval_s=120):
    if value is None:
        return False, "NAN"
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return False, "NAN"
    if not math.isfinite(numeric):
        return False, "NAN"
    if numeric == -127.0 or not -55.0 <= numeric <= 125.0:
        return False, "OUT_OF_RANGE"
    return True, "OK"


def pop_confirmed_ds_jump(history):
    return _confirmed_ds_jumps.pop(id(history), None)


def _check_ds18b20(value, ts, history, interval_s):
    valid, reason = validate_ds18b20(value, None, None, False, interval_s)
    if not valid:
        return False, reason, "DS18B20 reading is invalid"
    history.append((ts, float(value)))
    return True, "OK", "OK"


def _history(key: tuple[str, str, str]) -> deque[tuple[datetime, float]]:
    with _history_lock:
        history = _histories.get(key)
        if history is None:
            history = deque(maxlen=32)
            _histories[key] = history
        return history


def check_reading(
    sensor: str,
    value: float | None,
    ts: datetime,
    history: deque[tuple[datetime, float]],
    cfg,
    interval_s: float = 120,
) -> tuple[bool, ReasonCode, str]:
    if value is None:
        return False, "NAN", "value is null"
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return False, "NAN", "value is not numeric"
    if not math.isfinite(numeric):
        return False, "NAN", "value is NaN or infinite"
    if sensor == "ds18b20":
        return _check_ds18b20(numeric, ts, history, interval_s)
    if sensor == "dht22_temperature" and not -40.0 <= numeric <= 80.0:
        return False, "OUT_OF_RANGE", "DHT22 temperature outside [-40, 80]"
    if sensor == "dht22_humidity" and not 0.0 <= numeric <= 100.0:
        return False, "OUT_OF_RANGE", "DHT22 humidity outside [0, 100]"

    range_key = {
        "dht22_temperature": "t_amb",
        "dht22_humidity": "humidity",
        "ds18b20": "t_motor",
        "ina219": "current_mA",
        "voltage_V": "voltage_V",
        "sw420": "vibration_count",
    }.get(sensor, sensor)
    sensor_range = cfg.validity["ranges"].get(range_key)
    if sensor_range is not None and not sensor_range[0] <= numeric <= sensor_range[1]:
        return False, "OUT_OF_RANGE", f"{sensor} outside inclusive range"
    if sensor == "ds18b20" and numeric in cfg.validity["ds18b20_forbidden"]:
        return False, "OUT_OF_RANGE", "DS18B20 unplugged marker"

    if sensor in ("dht22_temperature", "dht22_humidity", "ds18b20"):
        history.append((ts, numeric))
        return True, "OK", "OK"

    sampling_s = cfg.motor["sampling"].get(
        {"dht22_temperature": "dht22_s", "dht22_humidity": "dht22_s",
         "ds18b20": "ds18b20_s", "ina219": "ina219_s", "sw420": "sw420_s"}.get(sensor),
        "dht22_s",
    )
    flatline_count = cfg.validity["flatline_n_1s"] if sampling_s == 1 else cfg.validity["flatline_n_2s"]
    if sensor != "sw420" and numeric != 0 and len(history) >= flatline_count:
        recent = [sample[1] for sample in list(history)[-flatline_count:]]
        if all(abs(sample - numeric) <= 1e-9 for sample in recent):
            return False, "FLATLINE", f"{sensor} flatlined for {flatline_count} samples"

    if history:
        previous_ts, previous_value = history[-1]
        elapsed = max(0.0, (ts - previous_ts).total_seconds())
        if elapsed > 0:
            allowed = cfg.validity["spike_max_delta_per_s"].get(sensor, float("inf")) * elapsed
            if abs(numeric - previous_value) > allowed:
                return False, "SPIKE", f"{sensor} changed faster than allowed"

    history.append((ts, numeric))
    return True, "OK", "OK"


def get_sensor_history(
    motor_id: str,
    sensor: str,
    source: str | None = None,
) -> deque[tuple[datetime, float]]:
    return _history((motor_id, source or "", sensor))


def clear_sensor_histories(motor_id: str, source: str | None = None) -> None:
    with _history_lock:
        keys = [
            k for k in _histories
            if k[0] == motor_id and (source is None or k[1] == source)
        ]
        for k in keys:
            history = _histories.pop(k, None)
            if history is not None:
                _pending_ds_jumps.pop(id(history), None)
                _confirmed_ds_jumps.pop(id(history), None)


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
