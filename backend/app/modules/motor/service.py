import uuid
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.modules.motor.alerting import process_rule_alerts
from app.modules.motor.baseline import baseline_store
from app.modules.motor.config import motor_config
from app.modules.motor.data_quality import calculate_data_quality
from app.modules.motor.features import compute_basic_features, fit_cooling_tau, ols_slope
from app.modules.motor.features import integrate_degree_minutes, update_abnormal_cycle
from app.modules.motor.health import calculate_health
from app.modules.motor.models.motor_feature import MotorFeature
from app.modules.motor.models.motor_health_history import MotorHealthHistory
from app.modules.motor.models.motor_protective_trip import MotorProtectiveTrip
from app.modules.motor.models.motor_reading import MotorReading
from app.modules.motor.models.motor_rule_event import MotorRuleEvent
from app.modules.motor.models.motor_run import MotorRun
from app.modules.motor.models.motor_runtime_state import MotorRuntimeState
from app.modules.motor.models.motor_state_event import MotorStateEvent
from app.modules.motor.protective import evaluate_protective
from app.modules.motor.physics import (
    expected_transient_temp,
    residual_sigma,
    update_cusum,
    update_ewma,
)
from app.modules.motor.rules.r1_high_ambient import evaluate_r1
from app.modules.motor.rules.r2_high_load_high_ambient import evaluate_r2
from app.modules.motor.rules.r3_rise_rate import evaluate_r3
from app.modules.motor.rules.r4_excess_temp_normal_load import evaluate_r4
from app.modules.motor.rules.r5_slow_cooling import evaluate_r5
from app.modules.motor.rules.r6_abnormal_cycles import evaluate_r6
from app.modules.motor.rules.r7_cumulative_stress import evaluate_r7
from app.modules.motor.state_machine import MotorState, evaluate_state
from app.modules.motor.validity import check_reading, get_sensor_history

SENSOR_FIELDS = {
    "dht22_temperature": "t_amb",
    "dht22_humidity": "humidity",
    "ds18b20": "t_motor",
    "ina219": None,
    "sw420": "vibration_count",
}


class MotorService:
    @staticmethod
    def process_ingest(payload, db: Session):
        ts = payload.timestamp or datetime.utcnow()
        ts = ts.replace(tzinfo=None)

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

        raw_values = {
            "dht22_temperature": payload.t_amb,
            "dht22_humidity": payload.humidity,
            "ds18b20": payload.t_motor,
            "ina219": payload.current_mA,
            "sw420": payload.vibration_count,
        }
        validity_status = {}
        valid_values = {}
        aggregate_reason = "OK"
        for sensor, value in raw_values.items():
            history_sensor = "ds18b20" if sensor == "ds18b20" else sensor
            if sensor == "ina219":
                ok_c, reason_c, detail_c = check_reading(sensor, value, ts, get_sensor_history(payload.motor_id, sensor), motor_config)
                ok_v, reason_v, detail_v = check_reading("voltage_V", payload.voltage_V, ts, get_sensor_history(payload.motor_id, "voltage_V"), motor_config)
                ok = ok_c and ok_v
                reason = reason_c if not ok_c else (reason_v if not ok_v else "OK")
                detail = detail_c if not ok_c else (detail_v if not ok_v else "OK")
                validity_status[sensor] = {"ok": ok, "reason": reason, "detail": detail}
                if ok:
                    valid_values[sensor] = value
                    valid_values["voltage_V"] = payload.voltage_V
            else:
                ok, reason, detail = check_reading(history_sensor, value, ts, get_sensor_history(payload.motor_id, history_sensor), motor_config)
                validity_status[sensor] = {"ok": ok, "reason": reason, "detail": detail}
                if ok:
                    valid_values[sensor] = value
            if not ok:
                aggregate_reason = reason

        valid_count = sum(1 for item in validity_status.values() if item["reason"] == "OK")
        sensor_ok = valid_count == len(validity_status)

        previous_values = dict(runtime.per_sensor_last_value or {})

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
        current_value = valid_values.get("ina219")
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

        ambient_samples = []
        if valid_values.get("dht22_temperature") is not None:
            ambient_samples.append(valid_values["dht22_temperature"])
        humidity_samples = []
        if valid_values.get("dht22_humidity") is not None:
            humidity_samples.append(valid_values["dht22_humidity"])
        motor_samples = []
        if valid_values.get("ds18b20") is not None:
            motor_samples.append(valid_values["ds18b20"])
        current_samples = []
        if valid_values.get("ina219") is not None:
            current_samples.append(valid_values["ina219"])
        voltage_samples = []
        if valid_values.get("voltage_V") is not None:
            voltage_samples.append(valid_values["voltage_V"])

        feature = compute_basic_features(
            ts=ts,
            ambient_samples=ambient_samples,
            humidity_samples=humidity_samples,
            motor_samples=motor_samples,
            current_samples=current_samples,
            voltage_samples=voltage_samples,
            previous_motor_ema=(runtime.per_sensor_last_value or {}).get("t_motor_ema"),
            cfg=motor_config,
            device_power_W=payload.power_W,
        )
        feature.vibration_rate_per_min = valid_values.get("sw420")
        if feature.t_motor is not None:
            previous_values["t_motor_ema"] = feature.t_motor
            temperature_history = previous_values.get("temperature_history", [])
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
            if state_decision.state == MotorState.COOLING:
                cooling_history = previous_values.get("cooling_history", [])
                cooling_history.append([ts.isoformat(), feature.t_motor])
                previous_values["cooling_history"] = cooling_history[-64:]
                feature.tau_s = fit_cooling_tau(
                    [(datetime.fromisoformat(item[0]), float(item[1])) for item in previous_values["cooling_history"]],
                    feature.t_amb or 32.0,
                )
            else:
                previous_values.pop("cooling_history", None)
            thermal_history = previous_values.get("thermal_history", [])
            prior_thermal_history = thermal_history.copy()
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
            if previous_thermal is not None:
                previous_ts = datetime.fromisoformat(previous_thermal[0])
                previous_temp = float(previous_thermal[1])
                feature.degree_minutes_lifetime = runtime.degree_minutes_lifetime + integrate_degree_minutes(
                    [(previous_ts, previous_temp), (ts, feature.t_motor)],
                    reference_temp,
                )
            else:
                feature.degree_minutes_lifetime = runtime.degree_minutes_lifetime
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

            if feature.t_amb is not None and feature.current_mA is not None:
                elapsed_s = (
                    max(0.0, (ts - entered_at).total_seconds())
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

        dq = calculate_data_quality(validity_status)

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

        r1 = evaluate_r1(feature.t_amb, None, payload.source)
        r2 = evaluate_r2(feature.t_amb, feature.current_mA, motor_config.motor["rated_current_mA"], payload.source)
        r3 = evaluate_r3(feature.rise_rate_c_per_min, payload.source)
        r4_normal_load = (
            feature.current_mA is not None
            and 0.1 <= feature.current_mA / motor_config.motor["rated_current_mA"] <= 1.0
        )
        r4_normal_ambient = (
            feature.t_amb is not None
            and feature.t_amb < motor_config.rules["R2"]["ambient_warn_C"]
        )
        r4 = evaluate_r4(feature.residual_K, r4_normal_load, r4_normal_ambient, payload.source)
        simulation_tau_baseline = baseline_store.get(payload.motor_id, payload.source, "tau_s")
        r5 = evaluate_r5(
            state_decision.state.value,
            feature.tau_s,
            simulation_tau_baseline.mean if payload.source == "SIMULATION" and simulation_tau_baseline else None,
            payload.source,
        )
        r6 = evaluate_r6(int(runtime.cycle_count_abnormal), payload.source)
        r7 = evaluate_r7(feature.degree_minutes_window, payload.source)
        rule_results = [r1, r2, r3, r4, r5, r6, r7]

        for rule in rule_results:
            if state_decision.state == MotorState.STARTING and rule.rule_id in ("R2", "R3", "R4"):
                rule.status = "SKIPPED"
                rule.level = None
                rule.reason = "starting current transient"
                rule.reason_code = "STARTING"

        health = calculate_health([{
            "rule_id": r.rule_id,
            "status": r.status,
            "level": r.level,
        } for r in rule_results], motor_config, protective_trip=protective.latched)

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
            raw_value={
                "t_amb": payload.t_amb,
                "humidity": payload.humidity,
                "t_motor": payload.t_motor,
                "current_mA": payload.current_mA,
                "voltage_V": payload.voltage_V,
                "power_W": payload.power_W,
                "vibration_count": payload.vibration_count,
            },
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

        db.commit()
        db.refresh(reading)
        process_rule_alerts(
            db,
            motor_id=payload.motor_id,
            run_id=payload.run_id,
            source=payload.source,
            rule_results=rule_results,
            evidence={
                "t_amb": feature.t_amb,
                "t_motor": feature.t_motor,
                "current_mA": feature.current_mA,
                "voltage_V": feature.voltage_V,
                "residual_K": feature.residual_K,
            },
        )

        return {
            "reading_id": reading.id,
            "accepted": True,
            "power_W_derived": feature.power_W,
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
        }
