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
    "r5": {"warn": 1.5, "crit": 2.0, "min_episode_s": 120},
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
        return 0, False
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
    cycles = 0

    for row in points:
        residual = _get(row, "engine_residual")
        ts = _time(row)
        if ts is None or not _finite(residual):
            armed_since = high_since = None
            armed = False
            continue
        residual = float(residual)
        if residual <= config["r6"]["low"]:
            if armed_since is None:
                armed_since = ts
            high_since = None
            armed = True
        elif residual >= config["r6"]["high"]:
            if armed and high_since is None:
                high_since = ts
            elif armed and high_since is not None and (ts - high_since).total_seconds() >= config["r6"]["dwell_s"]:
                cycles += 1
                armed = False
                armed_since = high_since = None
        else:
            high_since = None
            if not armed:
                armed_since = None

    return cycles, True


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

    # R1: Ambient temperature
    if not dht_valid:
        r1 = _rule("NOT_EVALUATED", "DHT22 temperature unavailable", ta)
    else:
        state = "CRITICAL" if ta >= 45 else "WARNING" if ta >= 38 else "NORMAL"
        r1 = _rule(
            state,
            "Ambient temperature threshold" if state != "NORMAL" else "Within limits",
            ta, 45 if state == "CRITICAL" else 38 if state == "WARNING" else None,
        )

    # R2: High load + ambient
    rated = cfg.get("rated_current_a")
    if rated is None or rated <= 0 or not ina_valid or not dht_valid:
        r2 = _rule("NOT_EVALUATED", "Rated current or INA219/DHT22 unavailable")
    else:
        load_pct = float(current_ma) / (float(rated) * 10)
        state = "CRITICAL" if load_pct >= 1.0 and ta >= 42 else "WARNING" if load_pct >= 0.9 and ta >= 38 else "NORMAL"
        r2 = _rule(
            state,
            "Load and ambient threshold" if state != "NORMAL" else "Within limits",
            load_pct, 1.0 if state == "CRITICAL" else 0.9 if state == "WARNING" else None,
        )

    # R3: Temperature rise rate
    if not rate_s_ok:
        r3 = _rule("NOT_EVALUATED", "Insufficient valid rate history")
    else:
        state = "CRITICAL" if rate_s >= cfg["r3"]["crit"] else "WARNING" if rate_s >= cfg["r3"]["warn"] else "NORMAL"
        r3 = _rule(
            state,
            "Temperature rise rate" if state != "NORMAL" else "Within limits",
            rate_s, cfg["r3"]["crit"] if state == "CRITICAL" else cfg["r3"]["warn"] if state == "WARNING" else None,
        )

    # R4: Thermal residual (excess temperature above baseline under normal load/ambient)
    if residual is None:
        r4 = _rule("NOT_EVALUATED", "Temperature residual unavailable", residual)
    else:
        # rated is in Amps (e.g., 2.0), current_ma is in mA (e.g., 1000)
        # load_fraction = current_ma / (rated * 1000)
        normal_load = ina_valid and current_ma is not None and rated is not None and rated > 0 and (float(current_ma) / (float(rated) * 1000.0)) < 1.0
        normal_ambient = dht_valid and ta is not None and float(ta) < 38
        if not normal_load or not normal_ambient:
            r4 = _rule("NORMAL", "Conditions not met for residual evaluation (load/ambient not normal)", residual)
        else:
            state = "CRITICAL" if residual >= cfg["r4"]["crit"] else "WARNING" if residual >= cfg["r4"]["warn"] else "NORMAL"
            r4 = _rule(
                state,
                "Excess temperature above baseline" if state != "NORMAL" else "Within limits",
                residual, cfg["r4"]["crit"] if state == "CRITICAL" else cfg["r4"]["warn"] if state == "WARNING" else None,
            )

    # R5: Cooling behaviour - evaluated only during cooling episode
    r5_episode = False
    if not ds_valid or not dht_valid:
        r5 = _rule("NOT_EVALUATED", "DS18B20 or DHT22 invalid")
    elif not rate_l_ok:
        r5 = _rule("NOT_EVALUATED", "Insufficient valid cooling rate history")
    else:
        ten_min_ago = _time(current_reading)
        prior = [
            row for row in history
            if _time(row) and ten_min_ago and 0 <= (ten_min_ago - _time(row)).total_seconds() <= 600 and _finite(_get(row, "t_motor"))
        ]
        peak = max([float(_get(row, "t_motor")) for row in prior] + [float(tm)]) if prior else float(tm)
        last = history[-1] if history else None
        is_episode = float(tm) <= peak - 1 and residual is not None and residual >= 5 and not (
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
            r5_episode = True
            # Use tau ratio for R5 evaluation (matching motor_config.yaml thresholds)
            tau_s = _get(current_reading, "tau_s")
            baseline_tau_s = _get(current_reading, "baseline_tau_s")
            if tau_s is not None and baseline_tau_s is not None and baseline_tau_s > 0:
                tau_ratio = tau_s / baseline_tau_s
                state = "CRITICAL" if tau_ratio >= cfg["r5"]["crit"] else "WARNING" if tau_ratio >= cfg["r5"]["warn"] else "NORMAL"
                r5 = _rule(
                    state,
                    "Slow cooling detected (tau ratio)" if state != "NORMAL" else "Cooling tau within bounds",
                    tau_ratio, cfg["r5"]["warn"] if state != "NORMAL" else None,
                )
            else:
                r5 = _rule("NOT_EVALUATED", "Tau unavailable for R5 evaluation")
        else:
            r5 = _rule("NORMAL", "No active slow-cooling episode", -rate_l)

    rules = {"R1": r1, "R2": r2, "R3": r3, "R4": r4, "R5": r5}

    # R6: Abnormal thermal cycles
    cycles, r6_ok = _r6_cycles(history, {**current_reading, "engine_residual": residual} if isinstance(current_reading, dict) else current_reading, cfg)
    if not r6_ok:
        rules["R6"] = _rule("NOT_EVALUATED", "Insufficient valid cycle history")
    else:
        state = "CRITICAL" if cycles >= cfg["r6"]["crit"] else "WARNING" if cycles >= cfg["r6"]["warn"] else "NORMAL"
        rules["R6"] = _rule(
            state,
            "Abnormal thermal cycles detected" if state != "NORMAL" else "Abnormal cycle count within bounds",
            float(cycles), cfg["r6"]["crit"] if state == "CRITICAL" else cfg["r6"]["warn"] if state == "WARNING" else None,
        )

    # R7: Cumulative thermal stress (degree-minutes)
    if coverage < cfg["r7"]["min_coverage"] and degree_minutes < cfg["r7"]["warn"]:
        rules["R7"] = _rule("NOT_EVALUATED", "Insufficient valid thermal coverage", degree_minutes, cfg["r7"]["warn"])
    else:
        state = "CRITICAL" if degree_minutes >= cfg["r7"]["crit"] else "WARNING" if degree_minutes >= cfg["r7"]["warn"] else "NORMAL"
        rules["R7"] = _rule(
            state,
            "Cumulative thermal stress detected" if state != "NORMAL" else "Degree-minutes within bounds",
            degree_minutes, cfg["r7"]["crit"] if state == "CRITICAL" else cfg["r7"]["warn"] if state == "WARNING" else None,
        )

    return {
        "rules": rules,
        "residual": residual,
        "degree_minutes": degree_minutes,
        "coverage": coverage,
        "rate_short": rate_s,
        "rate_short_valid": rate_s_ok,
        "rate_long": rate_l,
        "rate_long_valid": rate_l_ok,
        "r5_episode": r5_episode,
    }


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


def calculate_health(rules, monitoring_ok, protective_trip_active=False):
    partial = any(item["state"] == "NOT_EVALUATED" for item in rules.values())

    if protective_trip_active:
        return {
            "health": 0.0,
            "category": "TRIPPED",
            "deduction": None,
            "deductions": {rule_id: 0.0 for rule_id in rules.keys()},
            "monitoring_ok": monitoring_ok,
            "partial": True,
            "critical_count": None,
        }

    # Severity order for R2 suppresses R1 logic
    severity_order = {"NORMAL": 0, "WARNING": 1, "CRITICAL": 2}

    deductions = {}
    r2_state = rules["R2"]["state"]
    r1_state = rules["R1"]["state"]
    # R2 suppresses R1 only when R2 severity >= R1 severity
    r2_suppresses_r1 = (
        r2_state in ("WARNING", "CRITICAL")
        and severity_order.get(r2_state, 0) >= severity_order.get(r1_state, 0)
    )
    for rule_id, item in rules.items():
        state = item["state"]
        multiplier = ENGINE_CONFIG["multipliers"].get(state, 0.0)
        if rule_id == "R1" and r2_suppresses_r1:
            multiplier = 0.0
        deductions[rule_id] = round(ENGINE_CONFIG["weights"][rule_id] * multiplier, 2)

    any_firing = any(item["state"] in ("WARNING", "CRITICAL") for item in rules.values())
    if not monitoring_ok and not any_firing:
        return {
            "health": None,
            "category": None,
            "deduction": None,
            "deductions": deductions,
            "monitoring_ok": False,
            "partial": True,
            "critical_count": 0,
        }

    deduction_sum = round(sum(deductions.values()), 2)
    health = round(max(0.0, 100.0 - deduction_sum), 2)

    # Count Critical rules, excluding suppressed R1
    critical_count = sum(
        1 for rule_id, item in rules.items()
        if item["state"] == "CRITICAL" and not (rule_id == "R1" and r2_suppresses_r1)
    )
    caps = {1: 45.0, 2: 25.0, 3: 20.0}
    if critical_count > 0:
        health = min(health, caps[min(critical_count, 3)])

    health = round(max(20.0, health), 2)

    if health >= 80:
        category = "LOW"
    elif health >= 60:
        category = "MEDIUM"
    elif health >= 30:
        category = "HIGH"
    elif health >= 20:
        category = "CRITICAL"
    else:
        category = "TRIPPED"

    return {
        "health": health,
        "category": category,
        "deduction": deduction_sum,
        "deductions": deductions,
        "monitoring_ok": bool(monitoring_ok),
        "partial": partial or not monitoring_ok,
        "critical_count": critical_count,
    }


def combine_status(rules, trips, monitoring_ok, protective_trip_active=False, prev_status=None, prev_status_history=None):
    if protective_trip_active:
        return "TRIPPED", True, {"down_count": 0}

    severity = {"NORMAL": 0, "MONITORING_UNAVAILABLE": 1, "ANOMALY": 2, "CRITICAL": 3, "TRIPPED": 4}
    raw = "NORMAL"
    if trips.get("overall"):
        raw = "CRITICAL"
    elif any(rule["state"] == "CRITICAL" for rule in rules.values()):
        raw = "CRITICAL"
    elif any(rule["state"] == "WARNING" for rule in rules.values()):
        raw = "ANOMALY"
    elif not monitoring_ok:
        raw = "MONITORING_UNAVAILABLE"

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