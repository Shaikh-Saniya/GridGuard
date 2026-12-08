import math
import threading
from collections import deque
from datetime import datetime
from typing import Literal

ReasonCode = Literal["OK", "NAN", "OUT_OF_RANGE", "FLATLINE", "SPIKE", "TIMEOUT", "DISABLED"]

_histories: dict[tuple[str, str], deque[tuple[datetime, float]]] = {}
_history_lock = threading.Lock()


def _history(key: tuple[str, str]) -> deque[tuple[datetime, float]]:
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
) -> tuple[bool, ReasonCode, str]:
    if value is None:
        return False, "NAN", "value is null"
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return False, "NAN", "value is not numeric"
    if not math.isfinite(numeric):
        return False, "NAN", "value is NaN or infinite"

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

    sampling_s = cfg.motor["sampling"].get(
        {"dht22_temperature": "dht22_s", "dht22_humidity": "dht22_s",
         "ds18b20": "ds18b20_s", "ina219": "ina219_s", "sw420": "sw420_s"}.get(sensor),
        "dht22_s",
    )
    flatline_count = cfg.validity["flatline_n_1s"] if sampling_s == 1 else cfg.validity["flatline_n_2s"]
    if len(history) >= flatline_count:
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


def get_sensor_history(motor_id: str, sensor: str) -> deque[tuple[datetime, float]]:
    return _history((motor_id, sensor))


def clear_sensor_histories(motor_id: str, source: str | None = None) -> None:
    with _history_lock:
        keys = [
            k for k in _histories
            if k[0] == motor_id or (source is not None and k[0] == f"{motor_id}:{source}")
        ]
        for k in keys:
            _histories.pop(k, None)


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
