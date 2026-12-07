import math
from dataclasses import dataclass
from datetime import datetime
from statistics import median


@dataclass
class FeatureBundle:
    ts: datetime
    t_amb: float | None = None
    t_motor: float | None = None
    humidity: float | None = None
    current_mA: float | None = None
    voltage_V: float | None = None
    power_W: float | None = None
    power_source: str | None = None
    vibration_count: int | None = None
    vibration_rate_per_min: float | None = None
    delta_t: float | None = None
    rise_rate_c_per_min: float | None = None
    tau_s: float | None = None
    cycle_count_abnormal: int = 0
    degree_minutes_window: float = 0.0
    degree_minutes_lifetime: float = 0.0
    expected_temp_C: float | None = None
    residual_K: float | None = None
    ewma_residual_K: float | None = None
    cusum_pos: float | None = None
    cusum_neg: float | None = None
    cold_start: bool = True


def _positive_excess_area(temp_start: float, temp_end: float, t_ref: float, duration_s: float) -> float:
    excess_start = temp_start - t_ref
    excess_end = temp_end - t_ref
    if excess_start <= 0 and excess_end <= 0:
        return 0.0
    if excess_start >= 0 and excess_end >= 0:
        return (excess_start + excess_end) * 0.5 * duration_s
    fraction = -excess_start / (excess_end - excess_start)
    if excess_start > 0:
        return excess_start * fraction * duration_s * 0.5
    return excess_end * (1.0 - fraction) * duration_s * 0.5


def integrate_degree_minutes(
    samples: list[tuple[datetime, float]],
    reference_temp_C: float,
    start_at: datetime | None = None,
) -> float:
    ordered = sorted(samples, key=lambda sample: sample[0])
    total_degree_seconds = 0.0
    for (start_ts, start_temp), (end_ts, end_temp) in zip(ordered, ordered[1:]):
        if start_at is not None and end_ts <= start_at:
            continue
        duration_s = (end_ts - start_ts).total_seconds()
        if duration_s <= 0:
            continue
        if start_at is not None and start_ts < start_at:
            offset_s = (start_at - start_ts).total_seconds()
            fraction = offset_s / duration_s
            start_temp += (end_temp - start_temp) * fraction
            start_ts = start_at
            duration_s = (end_ts - start_ts).total_seconds()
        total_degree_seconds += _positive_excess_area(
            start_temp,
            end_temp,
            reference_temp_C,
            duration_s,
        )
    return total_degree_seconds / 60.0


def update_abnormal_cycle(
    tracker: dict | None,
    temperature_C: float,
    ts: datetime,
    min_swing_C: float,
    min_gap_s: float,
) -> tuple[dict, bool]:
    if tracker is None:
        return {
            "phase": "seek_peak",
            "extreme_C": temperature_C,
            "last_cycle_at": None,
        }, False

    phase = tracker["phase"]
    extreme = float(tracker["extreme_C"])
    next_tracker = dict(tracker)
    if phase == "seek_peak":
        if temperature_C > extreme:
            next_tracker["extreme_C"] = temperature_C
        elif extreme - temperature_C >= min_swing_C:
            last_cycle_at = tracker.get("last_cycle_at")
            if not last_cycle_at or (ts - datetime.fromisoformat(last_cycle_at)).total_seconds() >= min_gap_s:
                next_tracker["phase"] = "seek_rebound"
                next_tracker["extreme_C"] = temperature_C
                next_tracker["last_cycle_at"] = ts.isoformat()
                return next_tracker, True
        return next_tracker, False

    next_tracker["extreme_C"] = min(extreme, temperature_C)
    if temperature_C - float(next_tracker["extreme_C"]) >= min_swing_C:
        next_tracker["phase"] = "seek_peak"
        next_tracker["extreme_C"] = temperature_C
    return next_tracker, False


def ema(previous: float | None, value: float, alpha: float) -> float:
    return value if previous is None else alpha * value + (1.0 - alpha) * previous


def ols_slope(samples: list[tuple[datetime, float]]) -> float | None:
    if len(samples) < 2:
        return None
    origin = samples[0][0]
    xs = [(ts - origin).total_seconds() for ts, _ in samples]
    ys = [value for _, value in samples]
    x_mean = sum(xs) / len(xs)
    y_mean = sum(ys) / len(ys)
    denominator = sum((x - x_mean) ** 2 for x in xs)
    if denominator <= 0:
        return None
    slope_per_s = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys)) / denominator
    return slope_per_s * 60.0


def fit_cooling_tau(samples: list[tuple[datetime, float]], t_amb: float) -> float | None:
    if len(samples) < 8:
        return None
    usable = [(ts, temp) for ts, temp in samples if temp - t_amb > 0.5]
    if len(usable) < 8:
        return None
    origin = usable[0][0]
    xs = [(ts - origin).total_seconds() for ts, _ in usable]
    ys = [math.log(max(0.5, temp - t_amb)) for _, temp in usable]
    x_mean = sum(xs) / len(xs)
    y_mean = sum(ys) / len(ys)
    denominator = sum((x - x_mean) ** 2 for x in xs)
    if denominator <= 0:
        return None
    slope = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys)) / denominator
    if slope >= 0:
        return None
    return -1.0 / slope


def compute_basic_features(
    ts: datetime,
    ambient_samples: list[float],
    humidity_samples: list[float],
    motor_samples: list[float],
    current_samples: list[float],
    voltage_samples: list[float],
    previous_motor_ema: float | None,
    cfg,
    device_power_W: float | None = None,
) -> FeatureBundle:
    t_amb = median(ambient_samples[-cfg.features["t_amb_median_window"]:]) if ambient_samples else None
    humidity = median(humidity_samples[-cfg.features["humidity_median_window"]:]) if humidity_samples else None
    t_motor = ema(previous_motor_ema, motor_samples[-1], cfg.features["t_motor_ema_alpha"]) if motor_samples else None
    current = sum(current_samples[-cfg.features["current_mean_window"]:]) / len(current_samples[-cfg.features["current_mean_window"]:]) if current_samples else None
    voltage = sum(voltage_samples[-cfg.features["voltage_mean_window"]:]) / len(voltage_samples[-cfg.features["voltage_mean_window"]:]) if voltage_samples else None
    power = None
    power_source = None
    if current is not None and voltage is not None:
        derived = voltage * current / 1000.0
        power = derived
        power_source = "derived"
        if device_power_W is not None and derived != 0:
            if abs(device_power_W - derived) / abs(derived) <= 0.05:
                power = device_power_W
                power_source = "device"

    return FeatureBundle(
        ts=ts,
        t_amb=t_amb,
        t_motor=t_motor,
        humidity=humidity,
        current_mA=current,
        voltage_V=voltage,
        power_W=power,
        power_source=power_source,
        delta_t=(t_motor - t_amb) if t_motor is not None and t_amb is not None else None,
    )
