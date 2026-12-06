from __future__ import annotations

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


def fit_cooling_tau(
    samples: list[tuple[datetime, float]],
    t_amb: float,
    min_points: int = 8,
    min_delta_t: float = 0.5,
    min_r2: float = 0.80,
) -> float | None:
    if len(samples) < min_points:
        return None
    usable = [(ts, temp) for ts, temp in samples if temp - t_amb > min_delta_t]
    if len(usable) < min_points:
        return None
    origin = usable[0][0]
    xs = [(ts - origin).total_seconds() for ts, _ in usable]
    ys = [math.log(max(min_delta_t, temp - t_amb)) for _, temp in usable]
    x_mean = sum(xs) / len(xs)
    y_mean = sum(ys) / len(ys)
    denominator = sum((x - x_mean) ** 2 for x in xs)
    if denominator <= 0:
        return None
    slope = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys)) / denominator
    if slope >= 0:
        return None
    intercept = y_mean - slope * x_mean
    ss_tot = sum((y - y_mean) ** 2 for y in ys)
    if ss_tot > 0:
        ss_res = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys))
        r2 = 1.0 - (ss_res / ss_tot)
        if r2 < min_r2:
            return None
    return -1.0 / slope


def compute_vibration_rate_per_min(
    vibration_count: int | None,
    dt_s: float | None,
    default_interval_s: float = 1.0,
) -> float | None:
    if vibration_count is None:
        return None
    interval = dt_s if dt_s is not None and 0 < dt_s <= 60.0 else default_interval_s
    if interval <= 0:
        return None
    return round(float(vibration_count) * (60.0 / interval), 3)


def update_degree_minutes(
    ts: datetime,
    previous_ts: datetime | None,
    t_motor: float | None,
    entries: list[list],
    lifetime_total: float,
    cfg,
) -> tuple[float, float, list[list]]:
    """Integrate rolling window and lifetime thermal stress in degree-minutes above t_ref_C."""
    t_ref = float(cfg.features["degree_minutes_t_ref_C"])
    window_s = float(cfg.features["degree_minutes_window_s"])
    max_gap_s = float(cfg.iot.get("max_gap_reset_s", 120))

    cutoff = ts.timestamp() - window_s
    pruned = [item for item in entries if datetime.fromisoformat(item[0]).timestamp() >= cutoff]

    if t_motor is not None and previous_ts is not None:
        dt_s = (ts - previous_ts).total_seconds()
        if 0 < dt_s <= max_gap_s:
            excess = max(0.0, float(t_motor) - t_ref)
            if excess > 0:
                increment = excess * (dt_s / 60.0)
                lifetime_total = float(lifetime_total) + increment
                pruned.append([ts.isoformat(), increment])

    window_total = sum(float(item[1]) for item in pruned)
    return round(window_total, 4), round(float(lifetime_total), 4), pruned


def update_abnormal_cycles(
    ts: datetime,
    t_motor: float | None,
    rise_rate_c_per_min: float | None,
    above_high_flag: bool,
    last_abnormal_cycle_ts: datetime | None,
    cycle_count: int,
    cfg,
) -> tuple[int, bool, datetime | None]:
    """Count abnormal thermal cycles with hysteresis and minimum inter-cycle gap."""
    if t_motor is None:
        return cycle_count, above_high_flag, last_abnormal_cycle_ts

    high_threshold = float(cfg.features["degree_minutes_t_ref_C"]) + float(
        cfg.features["abnormal_cycle_min_swing_C"]
    )
    clear_threshold = float(cfg.features["degree_minutes_t_ref_C"])
    min_gap_s = float(cfg.features["abnormal_cycle_min_gap_s"])
    fast_rise = (
        rise_rate_c_per_min is not None
        and rise_rate_c_per_min >= float(cfg.rules["R3"]["warn_C_per_min"])
        and t_motor > clear_threshold
    )

    is_abnormal_high = t_motor >= high_threshold or fast_rise

    if not above_high_flag and is_abnormal_high:
        gap_ok = (
            last_abnormal_cycle_ts is None
            or (ts - last_abnormal_cycle_ts).total_seconds() >= min_gap_s
        )
        if gap_ok:
            return cycle_count + 1, True, ts
        return cycle_count, True, last_abnormal_cycle_ts

    if above_high_flag and t_motor < clear_threshold and not fast_rise:
        return cycle_count, False, last_abnormal_cycle_ts

    return cycle_count, above_high_flag, last_abnormal_cycle_ts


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
    t_amb = (
        median(ambient_samples[-cfg.features["t_amb_median_window"] :])
        if ambient_samples
        else None
    )
    humidity = (
        median(humidity_samples[-cfg.features["humidity_median_window"] :])
        if humidity_samples
        else None
    )
    t_motor = (
        ema(previous_motor_ema, motor_samples[-1], cfg.features["t_motor_ema_alpha"])
        if motor_samples
        else None
    )
    cur_win = current_samples[-cfg.features["current_mean_window"] :]
    current = sum(cur_win) / len(cur_win) if cur_win else None
    volt_win = voltage_samples[-cfg.features["voltage_mean_window"] :]
    voltage = sum(volt_win) / len(volt_win) if volt_win else None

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
