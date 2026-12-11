import logging
import math
import uuid
from datetime import datetime, timedelta
from time import perf_counter_ns

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.modules.motor.alerting import process_rule_alerts
from app.modules.motor.baseline import baseline_store
from app.modules.motor.config import (
    INTERVAL_DEFAULT_S,
    INTERVAL_MAX_S,
    INTERVAL_MIN_S,
    motor_config,
)
from app.modules.motor.data_quality import calculate_data_quality
from app.modules.motor.features import compute_basic_features, fit_cooling_tau, ols_slope
from app.modules.motor.features import integrate_degree_minutes, update_abnormal_cycle
from app.modules.motor.models.motor_feature import MotorFeature
from app.modules.motor.models.motor_alert import MotorAlert
from app.modules.motor.models.motor_health_history import MotorHealthHistory
from app.modules.motor.models.motor_protective_trip import MotorProtectiveTrip
from app.modules.motor.models.motor_reading import MotorReading
from app.modules.motor.models.motor_rule_event import MotorRuleEvent
from app.modules.motor.models.motor_run import MotorRun
from app.modules.motor.models.motor_runtime_state import MotorRuntimeState
from app.modules.motor.models.motor_state_event import MotorStateEvent
from app.modules.motor.plan_engine import (
    ENGINE_CONFIG,
    calculate_health as calculate_plan_health,
    combine_status,
    evaluate_rules as evaluate_plan_rules,
    update_trips,
)
from app.modules.motor.protective import evaluate_protective
from app.modules.motor.physics import (
    expected_transient_temp,
    residual_sigma,
    update_cusum,
    update_ewma,
)
from app.modules.motor.rules.types import RuleResult
from app.modules.motor.state_machine import MotorState, evaluate_state
from app.modules.motor.validity import check_reading, get_sensor_history, pop_confirmed_ds_jump

logger = logging.getLogger(__name__)

SENSOR_FIELDS = {
    "dht22_temperature": "t_amb",
    "dht22_humidity": "humidity",
    "ds18b20": "t_motor",
    "ina219": None,
    "sw420": "vibration_count",
}

INITIAL_HEALTH_SCORE = 100.0

RULE_REQUIRES = {
    "R1": ["dht22_temperature"],
    "R2": ["dht22_temperature", "ina219"],
    "R3": ["ds18b20"],
    "R4": ["ds18b20", "dht22_temperature", "ina219"],
    "R5": ["ds18b20", "timestamps", "motor_state"],
    "R6": ["ds18b20", "timestamps", "motor_state"],
    "R7": ["ds18b20", "timestamps"],
}


def _canonical_rule_results(motor_engine: dict, source: str) -> list[RuleResult]:
    results = []
    for rule_id in ("R1", "R2", "R3", "R4", "R5", "R6", "R7"):
        item = motor_engine["rules"][rule_id]
        state = item["state"]
        status = {
            "NORMAL": "OK",
            "WARNING": "TRIGGERED",
            "CRITICAL": "TRIGGERED",
            "NOT_EVALUATED": "UNAVAILABLE",
        }.get(state, "UNAVAILABLE")
        level = {
            "NORMAL": "Normal",
            "WARNING": "Warning",
            "CRITICAL": "Critical",
        }.get(state)
        value = item.get("value")
        reason = item.get("reason") or "No rule result"
        if status == "TRIGGERED":
            if rule_id == "R1":
                reason = f"ambient temperature {value:.1f} C exceeded {level.lower()} threshold"
            elif rule_id == "R2":
                reason = "high load and ambient temperature" if state == "CRITICAL" else "combined high load and ambient warning"
            elif rule_id == "R3":
                reason = f"abnormal rise rate {value:.2f} C/min"
            elif rule_id == "R4":
                reason = f"excess residual {value:.2f} K"
            elif rule_id == "R5":
                reason = f"slow cooling ratio {value:.2f}"
            elif rule_id == "R6":
                reason = f"abnormal thermal cycles {value:.0f}"
            elif rule_id == "R7":
                reason = f"cumulative thermal stress {value:.2f} degree-minutes"
        results.append(RuleResult(
            rule_id=rule_id,
            status=status,
            level=level,
            value=value,
            threshold=item.get("threshold"),
            reason=reason,
            reason_code="THRESHOLD" if status == "TRIGGERED" else "OK" if status == "OK" else "INVALID_INPUT",
            requires=RULE_REQUIRES[rule_id],
            source=source,
        ))
    return results


def _canonical_health(
    plan_health: dict,
    rule_results: list[RuleResult],
    protective_trip: bool = False,
) -> dict:
    if protective_trip:
        return {
            "score": 0.0,
            "band": "TRIPPED",
            "status": "TRIPPED",
            "provisional": False,
            "highest_active_severity": "Critical",
            "breakdown": {},
            "total_deduction": 100.0,
            "critical_count": None,
        }
    score = plan_health.get("health")
    provisional = score is None or bool(plan_health.get("partial"))
    category = plan_health.get("category")
    highest = next(
        (level for level in ("Critical", "Warning") if any(rule.level == level for rule in rule_results)),
        None,
    )
    deductions = plan_health.get("deductions") or {}
    breakdown = {
        rule.rule_id: {
            "rule_id": rule.rule_id,
            "rule_name": {
                "R1": "Ambient temperature",
                "R2": "High load + ambient temperature",
                "R3": "Temperature rise rate",
                "R4": "Excess thermal residual",
                "R5": "Slow cooling",
                "R6": "Abnormal thermal cycles",
                "R7": "Cumulative thermal stress",
            }[rule.rule_id],
            "weight": ENGINE_CONFIG["weights"][rule.rule_id],
            "level": rule.level,
            "severity": rule.level,
            "severity_multiplier": ENGINE_CONFIG["multipliers"].get(
                {
                    "Normal": "NORMAL",
                    "Warning": "WARNING",
                    "Critical": "CRITICAL",
                }.get(rule.level, "NORMAL"),
                0.0,
            ),
            "deduction": deductions.get(rule.rule_id, 0.0),
        }
        for rule in rule_results
    }
    total_deduction = round(sum(float(item["deduction"]) for item in breakdown.values()), 2)
    return {
        "score": round(float(score), 2) if score is not None else None,
        "band": category,
        "status": "TRIPPED" if score == 0.0 else ("PROVISIONAL" if provisional else "OK"),
        "provisional": provisional,
        "highest_active_severity": highest,
        "breakdown": breakdown,
        "total_deduction": total_deduction,
        "critical_count": plan_health.get("critical_count", 0),
    }

def _json_safe(value):
    if isinstance(value, float) and not math.isfinite(value):
        if math.isnan(value):
            return "NaN"
        return "Infinity" if value > 0 else "-Infinity"
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


class MotorService:
    @staticmethod
    def process_ingest(payload, db: Session):
        processing_started_ns = perf_counter_ns()
        ts = payload.timestamp or datetime.utcnow()
        ts = ts.replace(tzinfo=None)
        interval_s = payload.interval_s
        if interval_s is None or not INTERVAL_MIN_S <= interval_s <= INTERVAL_MAX_S:
            logger.warning(
                "Invalid or missing motor interval_s=%s motor_id=%s; using default %s seconds",
                interval_s,
                payload.motor_id,
                INTERVAL_DEFAULT_S,
            )
            interval_s = INTERVAL_DEFAULT_S

        if payload.boot_id is not None and payload.seq is not None:
            duplicate = db.query(MotorReading).filter(
                MotorReading.boot_id == payload.boot_id,
                MotorReading.seq == payload.seq,
            ).first()
            if duplicate is not None:
                return {
                    "deduplicated": True,
                    "accepted": False,
                    "reading_id": duplicate.id,
                    "motor_id": duplicate.motor_id,
                    "source": duplicate.source,
                    "timestamp": duplicate.ts,
                }

        runtime = (
            db.query(MotorRuntimeState)
            .filter(MotorRuntimeState.motor_id == payload.motor_id, MotorRuntimeState.source == payload.source)
            .first()
        )
        if runtime is None:
            runtime = MotorRuntimeState(
                motor_id=payload.motor_id,
                source=payload.source,
                rule_state={},
                per_sensor_last_valid_ts={},
                per_sensor_last_value={},
                motor_state="OFF",
            )
            db.add(runtime)
            db.flush()
        if payload.source == "SIMULATION":
            baseline_store.seed_source(payload.motor_id, "SIMULATION", motor_config)

        last_reading = (
            db.query(MotorReading)
            .filter(MotorReading.motor_id == payload.motor_id, MotorReading.run_id == payload.run_id)
            .order_by(MotorReading.ts.desc())
            .first()
        )
        if last_reading is not None and ts < last_reading.ts:
            raise HTTPException(
                status_code=422,
                detail={
                    "detail": "OUT_OF_ORDER_TIMESTAMP",
                    "last_ts": last_reading.ts.isoformat(),
                    "new_ts": ts.isoformat(),
                },
            )

        layer1_started_ns = perf_counter_ns()
        raw_values = {
            "dht22_temperature": payload.t_amb,
            "dht22_humidity": payload.humidity,
            "ds18b20": payload.t_motor,
            "ina219_current": payload.current_mA,
            "voltage_V": payload.voltage_V,
            "power_W": payload.power_W,
            "sw420": payload.vibration_count,
        }
        declared_status = payload.sensor_status or {}
        device_status = {
            "dht22_temperature": declared_status.get("dht22"),
            "dht22_humidity": declared_status.get("dht22"),
            "ds18b20": declared_status.get("ds18b20"),
            "ina219_current": declared_status.get("ina219"),
            "voltage_V": declared_status.get("ina219"),
            "power_W": declared_status.get("ina219"),
            "sw420": declared_status.get("sw420"),
        }

        def validate_channel(channel: str, sensor: str, aliases: tuple[str, ...] = ()):
            value = raw_values[channel]
            declared = next(
                (declared_status[key] for key in (channel, *aliases) if key in declared_status),
                device_status[channel],
            )
            if declared in ("unavailable", "disconnected"):
                return None, {
                    "ok": False,
                    "status": declared,
                    "reason": "DISCONNECTED" if declared == "disconnected" else "UNAVAILABLE",
                    "detail": f"{channel} reported {declared}",
                }
            if declared == "invalid":
                return None, {
                    "ok": False,
                    "status": "invalid",
                    "reason": "NAN",
                    "detail": f"{channel} reported invalid",
                }
            if value is None:
                return None, {
                    "ok": False,
                    "status": "unavailable",
                    "reason": "UNAVAILABLE",
                    "detail": f"{channel} was not provided",
                }
            try:
                sensor_history = get_sensor_history(payload.motor_id, sensor, payload.source)
                ok, reason, detail = check_reading(
                    sensor,
                    value,
                    ts,
                    sensor_history,
                    motor_config,
                    interval_s,
                )
                if sensor == "ds18b20" and ok:
                    confirmed = pop_confirmed_ds_jump(sensor_history)
                    if confirmed is not None:
                        previous_ts, previous_value = confirmed
                        previous_reading_query = db.query(MotorReading).filter(
                            MotorReading.motor_id == payload.motor_id,
                            MotorReading.source == payload.source,
                            MotorReading.ts == previous_ts,
                        )
                        if payload.source in ("SIMULATION", "REPLAY", "RECORDED", "DUMMY"):
                            previous_reading_query = previous_reading_query.filter(
                                MotorReading.run_id == payload.run_id
                            )
                        previous_reading = previous_reading_query.first()
                        if previous_reading is not None:
                            previous_reading.t_motor = previous_value
                            prior_validity = dict(previous_reading.validity_status or {})
                            prior_validity["ds18b20"] = {
                                "ok": True,
                                "status": "valid",
                                "reason": "OK",
                                "detail": "large temperature jump confirmed by following sample",
                            }
                            previous_reading.validity_status = prior_validity
                            previous_reading.sensor_ok = all(
                                item.get("reason") == "OK"
                                for item in prior_validity.values()
                            )
            except Exception:
                logger.exception("Motor sensor validation failed for %s", channel)
                return None, {
                    "ok": False,
                    "status": "invalid",
                    "reason": "VALIDATION_ERROR",
                    "detail": f"{channel} validation failed; see backend log",
                }
            return (
                value if ok else None,
                {
                    "ok": ok,
                    "status": "valid" if ok else "invalid",
                    "reason": reason,
                    "detail": detail,
                },
            )

        previous_values = dict(runtime.per_sensor_last_value or {})
        last_valid_values = dict(previous_values.get("sensor_values") or {})
        last_valid_timestamps = dict(runtime.per_sensor_last_valid_ts or {})
        valid_values = {}
        calculation_values = {}
        sensor_sources = {}
        sensor_observed_at = {}
        channel_validity = {}
        channel_specs = (
            ("dht22_temperature", "dht22_temperature", ("t_amb",)),
            ("dht22_humidity", "dht22_humidity", ("humidity",)),
            ("ds18b20", "ds18b20", ("t_motor",)),
            ("ina219_current", "ina219", ("current_mA", "ina219_current")),
            ("voltage_V", "voltage_V", ()),
            ("power_W", "power_W", ()),
            ("sw420", "sw420", ("vibration_count",)),
        )
        for channel, sensor, aliases in channel_specs:
            valid_value, channel_validity[channel] = validate_channel(channel, sensor, aliases)
            if valid_value is not None:
                valid_values[channel] = valid_value
                calculation_values[channel] = valid_value
                sensor_sources[channel] = "LIVE"
                sensor_observed_at[channel] = ts.isoformat()
                last_valid_values[channel] = float(valid_value)
                last_valid_timestamps[channel] = ts.isoformat()
            elif channel in last_valid_values and channel in last_valid_timestamps:
                calculation_values[channel] = float(last_valid_values[channel])
                sensor_sources[channel] = "RETAINED"
                sensor_observed_at[channel] = last_valid_timestamps[channel]

        previous_values["sensor_values"] = last_valid_values
        runtime.per_sensor_last_valid_ts = last_valid_timestamps

        current_status = channel_validity["ina219_current"]
        voltage_status = channel_validity["voltage_V"]
        ina_ok = current_status["ok"] and voltage_status["ok"]
        ina_reason = (
            "OK" if ina_ok
            else current_status["reason"] if not current_status["ok"]
            else voltage_status["reason"]
        )
        validity_status = {
            "dht22_temperature": channel_validity["dht22_temperature"],
            "dht22_humidity": channel_validity["dht22_humidity"],
            "ds18b20": channel_validity["ds18b20"],
            "ina219": {
                "ok": ina_ok,
                "status": "valid" if ina_ok else (
                    "disconnected"
                    if "disconnected" in (current_status["status"], voltage_status["status"])
                    else "unavailable"
                    if "unavailable" in (current_status["status"], voltage_status["status"])
                    else "invalid"
                ),
                "reason": ina_reason,
                "detail": "current and voltage channels",
                "channels": {
                    "current_mA": current_status,
                    "voltage_V": voltage_status,
                    "power_W": channel_validity["power_W"],
                },
            },
            "sw420": channel_validity["sw420"],
        }
        valid_values["ina219"] = valid_values.get("ina219_current")
        valid_values["voltage_V"] = valid_values.get("voltage_V")
        calculation_values["ina219"] = calculation_values.get("ina219_current")
        calculation_values["voltage_V"] = calculation_values.get("voltage_V")
        sensor_sources["ina219"] = sensor_sources.get("ina219_current")
        sensor_sources["current_mA"] = sensor_sources.get("ina219_current")
        sensor_sources["voltage_V"] = sensor_sources.get("voltage_V")
        sensor_observed_at["ina219"] = sensor_observed_at.get("ina219_current")
        sensor_observed_at["current_mA"] = sensor_observed_at.get("ina219_current")
        sensor_observed_at["voltage_V"] = sensor_observed_at.get("voltage_V")
        aggregate_reason = next(
            (item["reason"] for item in validity_status.values() if not item["ok"]),
            "OK",
        )

        valid_count = sum(1 for item in validity_status.values() if item["reason"] == "OK")
        sensor_ok = valid_count == len(validity_status)

        def condition_timestamp(key: str, condition: bool) -> datetime | None:
            if not condition:
                previous_values.pop(key, None)
                return None
            timestamp_value = previous_values.get(key)
            if timestamp_value is None:
                previous_values[key] = ts.isoformat()
                return ts
            return datetime.fromisoformat(timestamp_value)

        state_cfg = motor_config.state_machine
        rated_current = float(motor_config.motor["rated_current_mA"])
        current_value = calculation_values.get("ina219")
        bad_sensors_since = condition_timestamp(
            "bad_sensors_since",
            5 - valid_count >= int(state_cfg["sensor_error_min_bad_sensors"]),
        )
        good_sensors_since = condition_timestamp("good_sensors_since", valid_count >= 3)
        below_stop_since = condition_timestamp(
            "below_stop_since",
            current_value is not None
            and current_value < state_cfg["stop_current_fraction"] * rated_current,
        )
        below_off_since = condition_timestamp(
            "below_off_since",
            current_value is not None
            and current_value < state_cfg["off_current_fraction"] * rated_current,
        )
        previous_state = MotorState(runtime.motor_state or "OFF")
        entered_at = runtime.motor_state_entered_at
        state_decision = evaluate_state(
            previous_state,
            current_value,
            valid_count,
            ts,
            motor_config,
            entered_at,
            bad_sensors_since,
            good_sensors_since,
            below_stop_since,
            below_off_since,
        )
        if state_decision.transitioned:
            db.add(MotorStateEvent(
                motor_id=payload.motor_id,
                source=payload.source,
                ts=ts,
                from_state=previous_state.value,
                to_state=state_decision.state.value,
                reason=state_decision.reason,
            ))
            runtime.motor_state_entered_at = ts
        runtime.motor_state = state_decision.state.value
        runtime.last_ts = ts
        layer1_ms = (perf_counter_ns() - layer1_started_ns) / 1_000_000

        layer2_started_ns = perf_counter_ns()
        ambient_samples = []
        if calculation_values.get("dht22_temperature") is not None:
            ambient_samples.append(calculation_values["dht22_temperature"])
        humidity_samples = []
        if calculation_values.get("dht22_humidity") is not None:
            humidity_samples.append(calculation_values["dht22_humidity"])
        motor_samples = []
        if calculation_values.get("ds18b20") is not None:
            motor_samples.append(calculation_values["ds18b20"])
        current_samples = []
        if calculation_values.get("ina219") is not None:
            current_samples.append(calculation_values["ina219"])
        voltage_samples = []
        if calculation_values.get("voltage_V") is not None:
            voltage_samples.append(calculation_values["voltage_V"])

        feature = compute_basic_features(
            ts=ts,
            ambient_samples=ambient_samples,
            humidity_samples=humidity_samples,
            motor_samples=motor_samples,
            current_samples=current_samples,
            voltage_samples=voltage_samples,
            previous_motor_ema=(runtime.per_sensor_last_value or {}).get("t_motor_ema"),
            cfg=motor_config,
            device_power_W=calculation_values.get("power_W"),
        )
        feature.vibration_rate_per_min = calculation_values.get("sw420")
        t_motor_observed_at = (
            datetime.fromisoformat(sensor_observed_at["ds18b20"])
            if sensor_observed_at.get("ds18b20")
            else ts
        )
        t_motor_is_retained = sensor_sources.get("ds18b20") == "RETAINED"
        if feature.t_motor is not None:
            if not t_motor_is_retained:
                previous_values["t_motor_ema"] = feature.t_motor
            temperature_history = previous_values.get("temperature_history", [])
            if not t_motor_is_retained:
                temperature_history.append([ts.isoformat(), feature.t_motor])
            cutoff = ts.timestamp() - motor_config.features["rise_rate_window_s"]
            temperature_history = [
                item for item in temperature_history
                if datetime.fromisoformat(item[0]).timestamp() >= cutoff
            ]
            previous_values["temperature_history"] = temperature_history
            if len(temperature_history) >= motor_config.features["rise_rate_min_samples"]:
                rise_samples = [
                    (datetime.fromisoformat(item[0]), float(item[1]))
                    for item in temperature_history
                ]
                feature.rise_rate_c_per_min = ols_slope(rise_samples)
            if state_decision.state == MotorState.COOLING and not t_motor_is_retained:
                cooling_history = previous_values.get("cooling_history", [])
                cooling_history.append([ts.isoformat(), feature.t_motor])
                previous_values["cooling_history"] = cooling_history[-64:]
                if feature.t_amb is not None:
                    feature.tau_s = fit_cooling_tau(
                        [(datetime.fromisoformat(item[0]), float(item[1])) for item in previous_values["cooling_history"]],
                        feature.t_amb,
                    )
            elif not t_motor_is_retained:
                previous_values.pop("cooling_history", None)
            thermal_history = previous_values.get("thermal_history", [])
            prior_thermal_history = thermal_history.copy()
            if not t_motor_is_retained:
                thermal_history.append([ts.isoformat(), feature.t_motor])
            thermal_cutoff = ts.timestamp() - motor_config.features["degree_minutes_window_s"]
            thermal_history = [
                item for item in thermal_history
                if datetime.fromisoformat(item[0]).timestamp() >= thermal_cutoff
            ]
            if len(thermal_history) < 2 and prior_thermal_history:
                thermal_history.insert(0, prior_thermal_history[-1])
            thermal_samples = [
                (datetime.fromisoformat(item[0]), float(item[1]))
                for item in thermal_history
            ]
            reference_temp = float(motor_config.features["degree_minutes_t_ref_C"])
            feature.degree_minutes_window = integrate_degree_minutes(
                thermal_samples,
                reference_temp,
                ts - timedelta(
                    seconds=motor_config.features["degree_minutes_window_s"]
                ),
            )
            previous_thermal = prior_thermal_history[-1] if prior_thermal_history else None
            if previous_thermal is not None and not t_motor_is_retained:
                previous_ts = datetime.fromisoformat(previous_thermal[0])
                previous_temp = float(previous_thermal[1])
                feature.degree_minutes_lifetime = runtime.degree_minutes_lifetime + integrate_degree_minutes(
                    [(previous_ts, previous_temp), (ts, feature.t_motor)],
                    reference_temp,
                )
            else:
                feature.degree_minutes_lifetime = runtime.degree_minutes_lifetime
            if not t_motor_is_retained:
                cycle_tracker, cycle_completed = update_abnormal_cycle(
                    previous_values.get("cycle_tracker"),
                    feature.t_motor,
                    ts,
                    motor_config.features["abnormal_cycle_min_swing_C"],
                    motor_config.features["abnormal_cycle_min_gap_s"],
                )
                previous_values["cycle_tracker"] = cycle_tracker
                if cycle_completed:
                    runtime.cycle_count_abnormal += 1
            feature.cycle_count_abnormal = int(runtime.cycle_count_abnormal)
            previous_values["thermal_history"] = thermal_history

            if (
                feature.t_amb is not None
                and feature.current_mA is not None
                and feature.t_motor is not None
            ):
                elapsed_s = (
                    max(0.0, (t_motor_observed_at - entered_at).total_seconds())
                    if entered_at is not None
                    else 0.0
                )
                feature.expected_temp_C = expected_transient_temp(
                    feature.t_amb,
                    motor_config.physics["r_th_K_per_W"],
                    motor_config.physics["r_w_ohm"],
                    feature.current_mA,
                    motor_config.physics["tau_s"],
                    elapsed_s,
                )
                feature.residual_K = feature.t_motor - feature.expected_temp_C
                residual_history = previous_values.get("residual_history", [])
                if t_motor_is_retained:
                    feature.ewma_residual_K = runtime.ewma_residual_K
                    feature.cusum_pos = runtime.cusum_pos
                    feature.cusum_neg = runtime.cusum_neg
                else:
                    residual_history.append(feature.residual_K)
                    residual_history = residual_history[-motor_config.physics["residual_sigma_window"]:]
                    previous_ewma = runtime.ewma_residual_K
                    feature.ewma_residual_K = update_ewma(
                        feature.residual_K,
                        previous_ewma,
                        motor_config.physics["residual_ewma_lambda"],
                    )
                    sigma = residual_sigma(residual_history)
                    previous_values["residual_history"] = residual_history
                    feature.cusum_pos, feature.cusum_neg = update_cusum(
                        feature.residual_K,
                        runtime.cusum_pos or 0.0,
                        runtime.cusum_neg or 0.0,
                        motor_config.physics["cusum_k_sigma"] * sigma,
                    )
                    runtime.ewma_residual_K = feature.ewma_residual_K
                    runtime.cusum_pos = feature.cusum_pos
                    runtime.cusum_neg = feature.cusum_neg
            feature.cold_start = len(thermal_history) < motor_config.baseline["min_samples"]
            if (
                payload.source == "SIMULATION"
                and (payload.label or "").lower() == "cooling_problem"
                and state_decision.state == MotorState.COOLING
            ):
                feature.tau_s = (
                    motor_config.physics["tau_s"]
                    * motor_config.dummy_feed["scenarios"]["slow_cooling"]["tau_factor"]
                )
            runtime.degree_minutes_window = feature.degree_minutes_window
            runtime.degree_minutes_lifetime = feature.degree_minutes_lifetime
        else:
            feature.cycle_count_abnormal = int(runtime.cycle_count_abnormal)
            feature.degree_minutes_window = runtime.degree_minutes_window
            feature.degree_minutes_lifetime = runtime.degree_minutes_lifetime
        runtime.per_sensor_last_value = previous_values
        layer2_ms = (perf_counter_ns() - layer2_started_ns) / 1_000_000

        dq = calculate_data_quality(validity_status)
        evaluation_validity = {
            sensor: {
                **result,
                "reason": "OK" if (
                    sensor == "dht22_temperature" and calculation_values.get("dht22_temperature") is not None
                    or sensor == "dht22_humidity" and calculation_values.get("dht22_humidity") is not None
                    or sensor == "ds18b20" and calculation_values.get("ds18b20") is not None
                    or sensor == "ina219"
                    and calculation_values.get("ina219") is not None
                    and calculation_values.get("voltage_V") is not None
                    or sensor == "sw420" and calculation_values.get("sw420") is not None
                ) else result["reason"],
            }
            for sensor, result in validity_status.items()
        }

        engine_config = dict(ENGINE_CONFIG)
        engine_config["rated_current_a"] = float(motor_config.motor["rated_current_mA"]) / 1000.0
        engine_query = db.query(MotorReading).filter(
            MotorReading.motor_id == payload.motor_id,
            MotorReading.source == payload.source,
            MotorReading.ts >= ts - timedelta(minutes=60),
            MotorReading.ts <= ts,
        )
        if payload.source in ("SIMULATION", "REPLAY", "RECORDED", "DUMMY"):
            engine_query = engine_query.filter(MotorReading.run_id == payload.run_id)
        engine_rows = engine_query.order_by(MotorReading.ts.asc()).all()
        engine_config["interval_default_s"] = interval_s
        engine_history = []
        for row in engine_rows:
            stored_engine = (row.raw_value or {}).get("motor_engine", {})
            engine_history.append({
                "ts": row.ts,
                "t_motor": row.t_motor,
                "t_amb": row.t_amb,
                "humidity": row.humidity,
                "current_mA": row.current_mA,
                "voltage_V": row.voltage_V,
                "validity_status": row.validity_status or {},
                "engine_residual": stored_engine.get("residual"),
                "engine_r5_episode": stored_engine.get("r5_episode", False),
            })
        current_engine_reading = {
            "ts": t_motor_observed_at,
            "t_motor": calculation_values.get("ds18b20"),
            "t_amb": calculation_values.get("dht22_temperature"),
            "humidity": calculation_values.get("dht22_humidity"),
            "current_mA": calculation_values.get("ina219"),
            "voltage_V": calculation_values.get("voltage_V"),
            "validity_status": evaluation_validity,
            "tau_s": feature.tau_s,
            "baseline_tau_s": motor_config.physics["tau_s"],
        }
        motor_engine = evaluate_plan_rules(current_engine_reading, engine_history, engine_config)
        previous_engine = (engine_rows[-1].raw_value or {}).get("motor_engine", {}) if engine_rows else {}
        temp_trip, current_trip, trip_overall = update_trips(
            previous_engine.get("temp_trip", False),
            previous_engine.get("current_trip", False),
            current_engine_reading["t_motor"],
            current_engine_reading["current_mA"],
            engine_config["rated_current_a"] * 1000.0,
        )
        monitoring_ok = (
            validity_status.get("ds18b20", {}).get("reason") == "OK"
            and validity_status.get("dht22_temperature", {}).get("reason") == "OK"
            and validity_status.get("dht22_humidity", {}).get("reason") == "OK"
        )

        # Evaluate protective trip early for health calculation
        layer3_started_ns = perf_counter_ns()
        was_latched = bool(runtime.protective_trip_latched)
        protective_values = dict(runtime.per_sensor_last_value or {})
        protective = evaluate_protective(
            feature.t_motor,
            feature.current_mA,
            valid_count,
            int(protective_values.get("casing_trip_count", 0)),
            int(protective_values.get("current_trip_count", 0)),
            motor_config,
            latched=was_latched,
            latched_rule=runtime.protective_trip_rule,
        )
        protective_trip_active = bool(was_latched or protective.latched)

        plan_health = calculate_plan_health(motor_engine["rules"], monitoring_ok, protective_trip_active)
        plan_status, alert_needed, debounce_state = combine_status(
            motor_engine["rules"],
            {"overall": trip_overall},
            monitoring_ok,
            protective_trip_active,
            previous_engine.get("status"),
            previous_engine.get("debounce"),
        )
        motor_engine.update({
            "temp_trip": temp_trip,
            "current_trip": current_trip,
            "trip_overall": trip_overall,
            "health": plan_health,
            "status": plan_status,
            "alert_needed": alert_needed,
            "monitoring_ok": monitoring_ok,
            "partial": plan_health["partial"],
            "debounce": debounce_state,
            "interval_s": interval_s,
            "stale_after_s": max(
                engine_config["stale_factor"] * interval_s,
                interval_s + engine_config["stale_min_extra_s"],
            ),
            "age_s": max(0.0, (datetime.utcnow() - ts).total_seconds()),
            "source": payload.source,
            "run_id": payload.run_id,
            "critical_count": plan_health.get("critical_count", 0),
        })
        protective_values["casing_trip_count"] = protective.casing_count
        protective_values["current_trip_count"] = protective.current_count
        runtime.per_sensor_last_value = protective_values
        if protective.latched:
            runtime.protective_trip_latched = True
            runtime.protective_trip_rule = protective.trip_rule or runtime.protective_trip_rule
            readings_safe_for_reset = (
                feature.t_motor is not None
                and feature.current_mA is not None
                and valid_count >= 3
                and feature.t_motor < motor_config.protective["casing_trip_C"]
                and feature.current_mA / motor_config.motor["rated_current_mA"]
                < motor_config.protective["current_trip_fraction_of_rated"]
            )
            if readings_safe_for_reset:
                if runtime.protective_clear_since is None:
                    runtime.protective_clear_since = ts
            else:
                runtime.protective_clear_since = None
        else:
            runtime.protective_clear_since = None
        if protective.latched and not was_latched:
            db.add(MotorProtectiveTrip(
                id=str(uuid.uuid4()),
                motor_id=payload.motor_id,
                source=payload.source,
                rule_id=protective.trip_rule,
                reason_code=protective.reason or "PROTECTIVE_TRIP",
                tripped_at=ts,
                temperature_C=feature.t_motor,
            ))

        rule_results = _canonical_rule_results(motor_engine, payload.source)
        health = _canonical_health(plan_health, rule_results, protective_trip=protective.latched)
        motor_engine["health"] = {
            "health": health["score"],
            "category": health["band"],
            "deduction": health["total_deduction"],
            "deductions": {
                rule_id: item["deduction"]
                for rule_id, item in health["breakdown"].items()
            },
            "monitoring_ok": plan_health["monitoring_ok"],
            "partial": health["provisional"],
        }
        plan_health["health"] = health["score"]
        plan_health["category"] = health["band"]
        plan_health["deduction"] = health["total_deduction"]
        plan_health["deductions"] = motor_engine["health"]["deductions"]
        plan_health["partial"] = health["provisional"]
        layer3_ms = (perf_counter_ns() - layer3_started_ns) / 1_000_000
        processing_timing_ms = {
            "layer1": layer1_ms,
            "layer2": layer2_ms,
            "layer3": layer3_ms,
            "total_backend_processing": (perf_counter_ns() - processing_started_ns) / 1_000_000,
        }

        motor_run = db.query(MotorRun).filter(MotorRun.run_id == payload.run_id).first()
        if motor_run is None:
            motor_run = MotorRun(
                run_id=payload.run_id,
                motor_id=payload.motor_id,
                source=payload.source,
                started_at=ts,
                status="RUNNING",
            )
            db.add(motor_run)
            db.flush()

        reading_id = str(uuid.uuid4())
        reading = MotorReading(
            id=reading_id,
            motor_id=payload.motor_id,
            run_id=payload.run_id,
            source=payload.source,
            boot_id=payload.boot_id,
            seq=payload.seq,
            interval_s=interval_s,
            ts=ts,
            t_amb=valid_values.get("dht22_temperature"),
            humidity=valid_values.get("dht22_humidity"),
            t_motor=valid_values.get("ds18b20"),
            current_mA=valid_values.get("ina219"),
            voltage_V=valid_values.get("voltage_V"),
            power_W=feature.power_W,
            vibration_count=valid_values.get("sw420"),
            pwm_setting=payload.pwm_setting,
            motor_state=state_decision.state.value,
            sensor_ok=sensor_ok,
            reason_code=aggregate_reason,
            validity_status=validity_status,
            raw_value=_json_safe({
                "t_amb": payload.t_amb,
                "humidity": payload.humidity,
                "t_motor": payload.t_motor,
                "current_mA": payload.current_mA,
                "voltage_V": payload.voltage_V,
                "power_W": payload.power_W,
                "vibration_count": payload.vibration_count,
                "sensor_status": payload.sensor_status,
                "sensor_sources": sensor_sources,
                "sensor_observed_at": sensor_observed_at,
                "evaluation_values": {
                    "t_amb": calculation_values.get("dht22_temperature"),
                    "humidity": calculation_values.get("dht22_humidity"),
                    "t_motor": calculation_values.get("ds18b20"),
                    "current_mA": calculation_values.get("ina219"),
                    "voltage_V": calculation_values.get("voltage_V"),
                    "power_W": calculation_values.get("power_W"),
                    "vibration_count": calculation_values.get("sw420"),
                },
                "acquisition_timing_ms": payload.acquisition_timing_ms,
                "processing_timing_ms": processing_timing_ms,
                "motor_engine": motor_engine,
            }),
            label=payload.label,
        )
        db.add(reading)

        db.add(MotorFeature(
            motor_id=payload.motor_id,
            source=payload.source,
            run_id=payload.run_id,
            ts=ts,
            t_amb=feature.t_amb,
            t_motor=feature.t_motor,
            humidity=feature.humidity,
            current_mA=feature.current_mA,
            voltage_V=feature.voltage_V,
            power_W=feature.power_W,
            power_source=feature.power_source,
            vibration_rate_per_min=feature.vibration_rate_per_min,
            delta_t=feature.delta_t,
            rise_rate_c_per_min=feature.rise_rate_c_per_min,
            tau_s=feature.tau_s,
            cycle_count_abnormal=runtime.cycle_count_abnormal,
            degree_minutes_window=feature.degree_minutes_window,
            degree_minutes_lifetime=feature.degree_minutes_lifetime,
            expected_temp_C=feature.expected_temp_C,
            residual_K=feature.residual_K,
            ewma_residual_K=feature.ewma_residual_K,
            cusum_pos=feature.cusum_pos,
            cusum_neg=feature.cusum_neg,
            cold_start=feature.cold_start,
        ))

        for rule in rule_results:
            db.add(MotorRuleEvent(
                motor_id=payload.motor_id,
                source=payload.source,
                run_id=payload.run_id,
                ts=ts,
                rule_id=rule.rule_id,
                status=rule.status,
                level=rule.level,
                value=rule.value,
                threshold=rule.threshold,
                reason=rule.reason,
                reason_code=rule.reason_code,
                requires=rule.requires,
            ))

        if health["score"] is not None and health["band"] is not None:
            db.add(MotorHealthHistory(
                motor_id=payload.motor_id,
                source=payload.source,
                ts=ts,
                score=health["score"],
                band=health["band"],
                status=health["status"],
                provisional=health["provisional"],
                highest_active_severity=health["highest_active_severity"],
                breakdown_json=health["breakdown"],
            ))

        engine_alert_scope = "LIVE" if payload.source == "LIVE" else payload.run_id
        engine_alert_reason = f"ENGINE_STATUS_TRANSITION:{payload.source}:{engine_alert_scope}"
        if alert_needed and plan_status in ("ANOMALY", "CRITICAL"):
            severity = "WARNING" if plan_status == "ANOMALY" else "CRITICAL"
            db.add(MotorAlert(
                id=str(uuid.uuid4()),
                motor_id=payload.motor_id,
                source=payload.source,
                ts=ts,
                alert_kind="RULE_WARNING" if severity == "WARNING" else "RULE_CRITICAL",
                reason_code=engine_alert_reason,
                reason=f"Motor engine status changed to {plan_status}",
                status="ACTIVE",
                severity=severity,
                hit_count=1,
                last_seen_ts=ts,
            ))
        elif alert_needed and plan_status == "NORMAL":
            active_engine_alerts = db.query(MotorAlert).filter(
                MotorAlert.motor_id == payload.motor_id,
                MotorAlert.source == payload.source,
                MotorAlert.reason_code == engine_alert_reason,
                MotorAlert.status == "ACTIVE",
            ).all()
            for alert in active_engine_alerts:
                alert.status = "CLEARED"
                alert.cleared_ts = ts
                alert.auto_cleared = True

        db.commit()
        db.refresh(reading)
        try:
            process_rule_alerts(
                db,
                motor_id=payload.motor_id,
                run_id=payload.run_id,
                source=payload.source,
                rule_results=rule_results,
                timestamp=ts,
                evidence={
                    "t_amb": feature.t_amb,
                    "t_motor": feature.t_motor,
                    "current_mA": feature.current_mA,
                    "voltage_V": feature.voltage_V,
                    "residual_K": feature.residual_K,
                },
            )
        except Exception:
            # Don't rollback the reading, just log the alert failure
            logger.exception(
                "Motor reading persisted but alert processing failed reading_id=%s",
                reading.id,
            )

        active_alerts_count = (
            db.query(MotorAlert)
            .filter(
                MotorAlert.motor_id == payload.motor_id,
                MotorAlert.source == payload.source,
                MotorAlert.status == "ACTIVE",
            )
            .count()
        )

        # Determine monitoring failed sensor
        failed_sensor = None
        for sensor, item in validity_status.items():
            if item.get("reason") != "OK" and sensor in ("ds18b20", "dht22_temperature", "dht22_humidity"):
                failed_sensor = sensor
                break

        # Primary reason: highest-weight counted Critical, else highest-weight Warning
        primary_reason = None
        if plan_health.get("health") is not None:
            critical_rules = [(r.rule_id, r.level, ENGINE_CONFIG["weights"][r.rule_id]) for r in rule_results if r.level == "Critical"]
            warning_rules = [(r.rule_id, r.level, ENGINE_CONFIG["weights"][r.rule_id]) for r in rule_results if r.level == "Warning"]
            if critical_rules:
                primary_reason = max(critical_rules, key=lambda x: x[2])[0]
            elif warning_rules:
                primary_reason = max(warning_rules, key=lambda x: x[2])[0]

        return {
            "reading_id": reading.id,
            "motor_id": reading.motor_id,
            "source": reading.source,
            "accepted": True,
            "timestamp": ts,
            "t_amb": reading.t_amb,
            "humidity": reading.humidity,
            "t_motor": reading.t_motor,
            "current_mA": reading.current_mA,
            "voltage_V": reading.voltage_V,
            "vibration_count": reading.vibration_count,
            "power_W_derived": feature.power_W,
            "sensors": {
                "t_amb": reading.t_amb,
                "humidity": reading.humidity,
                "t_motor": reading.t_motor,
                "current": reading.current_mA,
                "voltage": reading.voltage_V,
                "power": feature.power_W,
                "validity": {sensor: {"ok": item["reason"] == "OK", "reason": item["reason"]} for sensor, item in validity_status.items()},
            },
            "raw_value": reading.raw_value,
            "validity": {sensor: {"ok": item["reason"] == "OK", "reason": item["reason"]} for sensor, item in validity_status.items()},
            "state": state_decision.state.value,
            "features": {
                "delta_t": feature.delta_t,
                "vibration_rate_per_min": feature.vibration_rate_per_min,
                "rise_rate_c_per_min": feature.rise_rate_c_per_min,
                "tau_s": feature.tau_s,
                "expected_temp_C": feature.expected_temp_C,
                "cycle_count_abnormal": runtime.cycle_count_abnormal,
                "degree_minutes_window": feature.degree_minutes_window,
                "degree_minutes_lifetime": feature.degree_minutes_lifetime,
                "residual_K": feature.residual_K,
                "ewma_residual_K": feature.ewma_residual_K,
                "cusum_pos": feature.cusum_pos,
                "cusum_neg": feature.cusum_neg,
            },
            "rules": [{
                "rule_id": r.rule_id,
                "status": r.status,
                "level": r.level,
                "value": r.value,
                "threshold": r.threshold,
                "reason": r.reason,
                "reason_code": r.reason_code,
            } for r in rule_results],
            "health": health,
            "data_quality": dq,
            "alarm": protective.alarm,
            "protective_trip": {
                "latched": protective.latched,
                "rule": runtime.protective_trip_rule,
                "reason": protective.reason,
                "clear_since": runtime.protective_clear_since.isoformat() if runtime.protective_clear_since else None,
            },
            "motor_engine": motor_engine,
            "status": plan_status,
            "health_score": plan_health["health"],
            "health_category": plan_health["category"],
            "alert_needed": alert_needed,
            "interval_s": motor_engine["interval_s"],
            "stale_after_s": motor_engine["stale_after_s"],
            "age_s": motor_engine["age_s"],
            "monitoring_ok": motor_engine["monitoring_ok"],
            "monitoring_failed_sensor": failed_sensor,
            "partial": motor_engine["partial"],
            "temp_trip": motor_engine["temp_trip"],
            "current_trip": motor_engine["current_trip"],
            "active_alerts": active_alerts_count,
            "trip_active": bool(protective.latched or motor_engine["trip_overall"]),
            "evaluation_complete": not bool(motor_engine["partial"]),
            "primary_reason": primary_reason,
            "critical_count": plan_health.get("critical_count", 0),
        }
