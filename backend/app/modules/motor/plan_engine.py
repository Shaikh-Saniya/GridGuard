import math
from datetime import datetime

from app.modules.motor.config import (
    INTERVAL_DEFAULT_S,
    INTERVAL_MAX_S,
    INTERVAL_MIN_S,
    STALE_FACTOR,
    STALE_MIN_EXTRA_S,
)

ENGINE_CONFIG = {
    "rated_current_a": None,
    "ambient_assumed": 30.0,
    "baseline_rise": 5.0,
    "interval_default_s": INTERVAL_DEFAULT_S,
    "stale_factor": STALE_FACTOR,
    "stale_min_extra_s": STALE_MIN_EXTRA_S,
    "interval_min_s": INTERVAL_MIN_S,
    "interval_max_s": INTERVAL_MAX_S,
    "max_gap_factor": 2.5,
    "ds_jump": {"abs_c": 20.0, "rate_c_per_min": 10.0, "confirm_tol_c": 2.0},
    "r3": {"warn": 2.0, "crit": 6.0},
    "r4": {"warn": 10.0, "crit": 18.0},
    "r5": {"warn": 1.0, "crit": 0.5, "min_episode_s": 120},
    "r6": {"low": 5.0, "high": 10.0, "dwell_s": 60, "window_min": 40, "warn": 2, "crit": 4},
    "r7": {"limit_c": 45.0, "warn": 100.0, "crit": 300.0, "window_min": 60, "min_coverage": 0.5},
    "trip": {"temp_on": 80.0, "temp_off": 70.0, "cur_on_pct": 150.0, "cur_off_pct": 120.0},
    "weights": {"R1": 5, "R2": 18, "R3": 17, "R4": 20, "R5": 12, "R6": 10, "R7": 18},
    "multipliers": {"NORMAL": 0.0, "WARNING": 0.35, "CRITICAL": 1.0},
    "debounce_down_readings": 2,
    "min_rate_dt_s": 5,
}


def _finite(value):
    try:
        return value is not None and math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def validate_ds18b20(value, prev_valid_value, minutes_since_prev, last_was_gap):
    if not _finite(value) or float(value) in (-127.0, 85.0) or not -10 <= float(value) <= 120:
        return False, "INVALID_VALUE"
    if prev_valid_value is None or last_was_gap or minutes_since_prev is None:
        return True, "NEW_ANCHOR"
    if minutes_since_prev > ENGINE_CONFIG["max_gap_factor"] * ENGINE_CONFIG["interval_default_s"] / 60:
        return True, "NEW_ANCHOR"
    allowed = max(
        ENGINE_CONFIG["ds_jump"]["abs_c"],
        ENGINE_CONFIG["ds_jump"]["rate_c_per_min"] * max(0.0, minutes_since_prev),
    )
    if abs(float(value) - float(prev_valid_value)) > allowed:
        return False, "PENDING_JUMP"
    return True, "VALID"


def validate_dht22(temperature, humidity):
    return (
        _finite(temperature) and -10 <= float(temperature) <= 70
        and _finite(humidity) and 0 <= float(humidity) <= 100
    )


def validate_ina219(current_ma, voltage_v, i2c_failed=False):
    return not i2c_failed and _finite(current_ma) and _finite(voltage_v)


def _get(item, key, default=None):
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def _time(item):
    value = _get(item, "ts", _get(item, "timestamp"))
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            return None
    return value.replace(tzinfo=None) if isinstance(value, datetime) else None


def _rule(state, reason, value=None, threshold=None):
    return {"state": state, "reason": reason, "value": value, "threshold": threshold}


def _rate(current, history, seconds, config):
    now = _time(current)
    tm = _get(current, "t_motor")
    if now is None or not _finite(tm):
        return None, False
    points = []
    for row in history:
        ts = _time(row)
        value = _get(row, "t_motor")
        if ts is not None and _finite(value) and ts < now:
            points.append((ts, float(value)))
    points.append((now, float(tm)))
    points.sort(key=lambda point: point[0])
    max_gap = config["max_gap_factor"] * config["interval_default_s"]
    candidates = []
    for index, (ts, value) in enumerate(points[:-1]):
        dt = (now - ts).total_seconds()
        if dt < seconds or dt < config["min_rate_dt_s"]:
            continue
        interval_points = points[index:]
        if any(
            (right[0] - left[0]).total_seconds() > max_gap
            for left, right in zip(interval_points, interval_points[1:])
        ):
            continue
        candidates.append((dt, value))
    if not candidates:
        return None, False
    dt, old_value = min(candidates, key=lambda pair: pair[0])
    return (float(tm) - old_value) / (dt / 60.0), True


def rate_short(motor_series, config=None):
    if not motor_series:
        return None, False
    return _rate(motor_series[-1], motor_series[:-1], 60, config or ENGINE_CONFIG)


def rate_long(motor_series, config=None):
    if not motor_series:
        return None, False
    return _rate(motor_series[-1], motor_series[:-1], 180, config or ENGINE_CONFIG)


def _degree_minutes(rows, current, config):
    points = list(rows) + [current]
    points.sort(key=lambda row: _time(row) or datetime.min)
    total = 0.0
    covered = 0.0
    max_gap = config["max_gap_factor"] * config["interval_default_s"]
    for left, right in zip(points, points[1:]):
        t0, t1 = _time(left), _time(right)
        v0, v1 = _get(left, "t_motor"), _get(right, "t_motor")
        if t0 is None or t1 is None or not _finite(v0) or not _finite(v1):
            continue
        dt = (t1 - t0).total_seconds()
        if dt <= 0 or dt > max_gap:
            continue
        covered += dt / 60
        total += max(0.0, (float(v0) + float(v1)) / 2 - config["r7"]["limit_c"]) * dt / 60
    return total, min(1.0, covered / config["r7"]["window_min"])


def _r6_cycles(rows, current, config):
    cutoff = _time(current)
    if cutoff is None:
        return 0
    window = config["r6"]["window_min"] * 60
    points = [
        row for row in rows
        if _time(row) is not None
        and 0 <= (cutoff - _time(row)).total_seconds() <= window
    ] + [current]
    points.sort(key=lambda row: _time(row) or datetime.min)
    armed = False
    armed_since = None
    high_since = None
    low_points = 0
    high_points = 0
    cycles = 0
    for row in points:
        residual = _get(row, "engine_residual")
        ts = _time(row)
        if ts is None or not _finite(residual):
            armed_since = high_since = None
            low_points = high_points = 0
            continue
        residual = float(residual)
        if residual <= config["r6"]["low"]:
            if armed_since is None:
                armed_since = ts
                low_points = 1
            else:
                low_points += 1
            high_since, high_points = None, 0
            if low_points >= 2 and (ts - armed_since).total_seconds() >= config["r6"]["dwell_s"]:
                armed = True
        elif residual >= config["r6"]["high"]:
            if armed and high_since is None:
                high_since, high_points = ts, 1
            elif armed:
                high_points += 1
            armed_since, low_points = None, 0
            if armed and high_since is not None and high_points >= 2 and (ts - high_since).total_seconds() >= config["r6"]["dwell_s"]:
                cycles += 1
                armed = False
                high_since, high_points = None, 0
        else:
            high_since, high_points = None, 0
            if not armed:
                armed_since, low_points = None, 0
    return cycles


def evaluate_rules(current_reading, history, config=None):
    cfg = config or ENGINE_CONFIG
    history = list(history)
    tm = _get(current_reading, "t_motor")
    ta = _get(current_reading, "t_amb")
    current_ma = _get(current_reading, "current_mA")
    current_validity = _get(current_reading, "validity_status", {}) or {}
    dht_valid = _finite(ta) and _finite(_get(current_reading, "humidity")) and -10 <= float(ta) <= 70
    ds_valid = _finite(tm) and -10 <= float(tm) <= 120 and float(tm) not in (-127.0, 85.0)
    ina_valid = _finite(current_ma) and _finite(_get(current_reading, "voltage_V"))
    if isinstance(current_validity, dict):
        dht_valid = dht_valid and current_validity.get("dht22_temperature", {}).get("reason", "OK") == "OK"
        ds_valid = ds_valid and current_validity.get("ds18b20", {}).get("reason", "OK") == "OK"
        ina_valid = ina_valid and current_validity.get("ina219", {}).get("reason", "OK") == "OK"
    excess = float(tm) - float(ta) if ds_valid and dht_valid else None
    residual = excess - cfg["baseline_rise"] if excess is not None else None
    rate_s, rate_s_ok = _rate(current_reading, history, 60, cfg)
    rate_l, rate_l_ok = _rate(current_reading, history, 180, cfg)
    degree_minutes, coverage = _degree_minutes(history, current_reading, cfg)

    r1 = _rule("NOT_EVALUATED", "DHT22 invalid", ta) if not dht_valid else _rule(
        "CRITICAL" if ta >= 45 else "WARNING" if ta >= 38 else "NORMAL",
        "Ambient temperature threshold" if ta >= 38 else "Within limits",
        ta, 45 if ta >= 45 else 38 if ta >= 38 else None,
    )
    rated = cfg.get("rated_current_a")
    if rated is None or rated <= 0 or not ina_valid or not dht_valid:
        r2 = _rule("NOT_EVALUATED", "Rated current or INA219/DHT22 unavailable")
    else:
        load_pct = float(current_ma) / (float(rated) * 10)
        state = "CRITICAL" if load_pct >= 100 and ta >= 40 else "WARNING" if load_pct >= 80 and ta >= 35 else "NORMAL"
        r2 = _rule(state, "Load and ambient threshold" if state != "NORMAL" else "Within limits", load_pct, 100 if state == "CRITICAL" else 80 if state == "WARNING" else None)
    r3 = _rule("NOT_EVALUATED", "Insufficient valid rate history") if not rate_s_ok else _rule(
        "CRITICAL" if rate_s >= cfg["r3"]["crit"] else "WARNING" if rate_s >= cfg["r3"]["warn"] else "NORMAL",
        "Temperature rise rate" if rate_s >= cfg["r3"]["warn"] else "Within limits",
        rate_s, cfg["r3"]["crit"] if rate_s >= cfg["r3"]["crit"] else cfg["r3"]["warn"] if rate_s >= cfg["r3"]["warn"] else None,
    )
    r4 = _rule("NOT_EVALUATED", "Temperature residual unavailable", residual) if residual is None else _rule(
        "CRITICAL" if residual >= cfg["r4"]["crit"] else "WARNING" if residual >= cfg["r4"]["warn"] else "NORMAL",
        "Excess temperature above baseline" if residual >= cfg["r4"]["warn"] else "Within limits",
        residual, cfg["r4"]["crit"] if residual >= cfg["r4"]["crit"] else cfg["r4"]["warn"] if residual >= cfg["r4"]["warn"] else None,
    )
    r5_episode = False
    if not ds_valid or not dht_valid:
        r5 = _rule("NOT_EVALUATED", "DS18B20 or DHT22 invalid")
    elif not rate_l_ok:
        r5 = _rule("NOT_EVALUATED", "Insufficient valid cooling rate history")
    else:
        r5 = _rule("NORMAL", "No active slow-cooling episode", -rate_l)
    if ds_valid and residual is not None and rate_l_ok:
        ten_min_ago = _time(current_reading)
        prior = [row for row in history if _time(row) and ten_min_ago and 0 <= (ten_min_ago - _time(row)).total_seconds() <= 600 and _finite(_get(row, "t_motor"))]
        peak = max([float(_get(row, "t_motor")) for row in prior] + [float(tm)])
        last = history[-1] if history else None
        is_episode = float(tm) <= peak - 1 and residual >= 5 and not (
            last and _finite(_get(last, "t_motor")) and float(tm) - float(_get(last, "t_motor")) > 0.5
        )
        episode_points = [
            row for row in prior
            if _finite(_get(row, "t_motor"))
            and float(_get(row, "t_motor")) <= peak - 1
            and _finite(_get(row, "engine_residual"))
            and float(_get(row, "engine_residual")) >= 5
        ]
        episode_start = _time(episode_points[0]) if episode_points else _time(current_reading)
        elapsed = (ten_min_ago - episode_start).total_seconds() if ten_min_ago and episode_start else 0
        if is_episode and elapsed >= cfg["r5"]["min_episode_s"]:
            cooling = -rate_l
            r5_episode = True
            r5 = _rule("CRITICAL" if cooling < cfg["r5"]["crit"] else "WARNING" if cooling < cfg["r5"]["warn"] else "NORMAL", "Cooling rate during slow-cooling episode", cooling, cfg["r5"]["warn"])
    rules = {"R1": r1, "R2": r2, "R3": r3, "R4": r4, "R5": r5}
    cycles = _r6_cycles(history, {**current_reading, "engine_residual": residual} if isinstance(current_reading, dict) else current_reading, cfg)
    rules["R6"] = _rule("CRITICAL" if cycles >= cfg["r6"]["crit"] else "WARNING" if cycles >= cfg["r6"]["warn"] else "NORMAL", "Abnormal thermal cycles", cycles, cfg["r6"]["crit"] if cycles >= cfg["r6"]["crit"] else cfg["r6"]["warn"] if cycles >= cfg["r6"]["warn"] else None)
    if coverage < cfg["r7"]["min_coverage"] and degree_minutes < cfg["r7"]["warn"]:
        rules["R7"] = _rule("NOT_EVALUATED", "Insufficient valid thermal coverage", degree_minutes, cfg["r7"]["warn"])
    else:
        rules["R7"] = _rule("CRITICAL" if degree_minutes >= cfg["r7"]["crit"] else "WARNING" if degree_minutes >= cfg["r7"]["warn"] else "NORMAL", "Cumulative thermal stress", degree_minutes, cfg["r7"]["crit"] if degree_minutes >= cfg["r7"]["crit"] else cfg["r7"]["warn"] if degree_minutes >= cfg["r7"]["warn"] else None)
    return {"rules": rules, "residual": residual, "degree_minutes": degree_minutes, "coverage": coverage, "rate_short": rate_s, "rate_short_valid": rate_s_ok, "rate_long": rate_l, "rate_long_valid": rate_l_ok, "r5_episode": r5_episode}


def update_trips(prev_temp_trip, prev_current_trip, tm, current, rated):
    cfg = ENGINE_CONFIG["trip"]
    temp_trip = bool(prev_temp_trip)
    cur_trip = bool(prev_current_trip)
    if _finite(tm):
        temp_trip = True if tm >= cfg["temp_on"] else False if tm < cfg["temp_off"] else temp_trip
    if rated and rated > 0 and _finite(current):
        pct = 100 * float(current) / float(rated)
        cur_trip = True if pct >= cfg["cur_on_pct"] else False if pct < cfg["cur_off_pct"] else cur_trip
    return temp_trip, cur_trip, temp_trip or cur_trip


def calculate_health(rules, monitoring_ok):
    partial = any(item["state"] == "NOT_EVALUATED" for item in rules.values()) or rules["R2"]["state"] == "NOT_EVALUATED"
    deductions = {}
    r2_state = rules["R2"]["state"]
    r2_active = r2_state in ("WARNING", "CRITICAL")
    for rule_id, item in rules.items():
        state = item["state"]
        multiplier = ENGINE_CONFIG["multipliers"].get(state, 0.0)
        if rule_id == "R1" and (r2_active or r2_state == "NOT_EVALUATED"):
            multiplier = 0.0
        deductions[rule_id] = round(ENGINE_CONFIG["weights"][rule_id] * multiplier, 2)
    any_firing = any(item["state"] in ("WARNING", "CRITICAL") for item in rules.values())
    if not monitoring_ok and not any_firing:
        return {"health": None, "category": None, "deduction": None, "deductions": deductions, "monitoring_ok": False, "partial": True}
    deduction = round(sum(deductions.values()), 2)
    health = round(max(0.0, min(100.0, 100.0 - deduction)), 2)
    category = "Healthy" if health >= 85 else "Good" if health >= 70 else "Degraded" if health >= 50 else "Poor" if health >= 25 else "Critical"
    return {"health": health, "category": category, "deduction": deduction, "deductions": deductions, "monitoring_ok": bool(monitoring_ok), "partial": partial or not monitoring_ok}


def combine_status(rules, trips, monitoring_ok, prev_status, prev_status_history):
    if trips.get("overall") or any(rule["state"] == "CRITICAL" for rule in rules.values()):
        raw = "CRITICAL"
    elif any(rule["state"] == "WARNING" for rule in rules.values()):
        raw = "ANOMALY"
    elif not monitoring_ok:
        raw = "MONITORING_UNAVAILABLE"
    else:
        raw = "NORMAL"
    severity = {"NORMAL": 0, "MONITORING_UNAVAILABLE": 1, "ANOMALY": 2, "CRITICAL": 3}
    previous = prev_status or "NORMAL"
    count = int((prev_status_history or {}).get("down_count", 0))
    if severity[raw] >= severity[previous]:
        status, count = raw, 0
    elif previous == "CRITICAL" and trips.get("overall"):
        status = previous
    else:
        count += 1
        if count >= ENGINE_CONFIG["debounce_down_readings"]:
            status, count = raw, 0
        else:
            status = previous
    return status, status != previous, {"down_count": count}


def stale_fields(timestamp, interval_s, now=None):
    now = now or datetime.utcnow()
    interval = interval_s if interval_s is not None else ENGINE_CONFIG["interval_default_s"]
    if not INTERVAL_MIN_S <= interval <= INTERVAL_MAX_S:
        interval = ENGINE_CONFIG["interval_default_s"]
    stale_after = max(ENGINE_CONFIG["stale_factor"] * interval, interval + ENGINE_CONFIG["stale_min_extra_s"])
    ts = _time({"timestamp": timestamp})
    age = max(0.0, (now - ts).total_seconds()) if ts else None
    return {"interval_s": interval, "stale_after_s": stale_after, "age_s": age}
