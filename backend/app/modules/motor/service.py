import uuid
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.modules.motor.alerting import process_rule_alerts
from app.modules.motor.baseline import baseline_store
from app.modules.motor.config import motor_config
from app.modules.motor.data_quality import calculate_data_quality
from app.modules.motor.features import compute_basic_features, fit_cooling_tau, ols_slope
from app.modules.motor.health import calculate_health
from app.modules.motor.models.motor_feature import MotorFeature
from app.modules.motor.models.motor_health_history import MotorHealthHistory
from app.modules.motor.models.motor_reading import MotorReading
from app.modules.motor.models.motor_rule_event import MotorRuleEvent
from app.modules.motor.models.motor_run import MotorRun
from app.modules.motor.models.motor_runtime_state import MotorRuntimeState
from app.modules.motor.models.motor_state_event import MotorStateEvent
from app.modules.motor.protective import evaluate_protective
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

        previous_state = MotorState(runtime.motor_state or "OFF")
        entered_at = runtime.motor_state_entered_at
        state_decision = evaluate_state(
            previous_state,
            valid_values.get("ina219"),
            valid_count,
            ts,
            motor_config,
            entered_at,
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
        previous_values = dict(runtime.per_sensor_last_value or {})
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
            if (
                payload.source == "SIMULATION"
                and (payload.label or "").lower() == "cooling_problem"
                and state_decision.state == MotorState.COOLING
            ):
                feature.tau_s = (
                    motor_config.physics["tau_s"]
                    * motor_config.dummy_feed["scenarios"]["slow_cooling"]["tau_factor"]
                )
        runtime.per_sensor_last_value = previous_values

        dq = calculate_data_quality(validity_status)

        casing_count = 1 if feature.t_motor is not None and feature.t_motor >= motor_config.protective["casing_trip_C"] else 0
        current_count = 1 if feature.current_mA is not None and feature.current_mA / motor_config.motor["rated_current_mA"] >= motor_config.protective["current_trip_fraction_of_rated"] else 0
        protective = evaluate_protective(
            feature.t_motor,
            feature.current_mA,
            valid_count,
            max(0, casing_count - 1),
            max(0, current_count - 1),
            motor_config,
        )

        r1 = evaluate_r1(feature.t_amb, None, payload.source)
        r2 = evaluate_r2(feature.t_amb, feature.current_mA, motor_config.motor["rated_current_mA"], payload.source)
        r3 = evaluate_r3(feature.rise_rate_c_per_min, payload.source)
        r4 = evaluate_r4(feature.residual_K, True, True, payload.source)
        simulation_tau_baseline = baseline_store.get(payload.motor_id, payload.source, "tau_s")
        r5 = evaluate_r5(
            state_decision.state.value,
            feature.tau_s,
            simulation_tau_baseline.mean if payload.source == "SIMULATION" and simulation_tau_baseline else None,
            payload.source,
        )
        r6 = evaluate_r6(runtime.cycle_count_abnormal, payload.source)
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
                "rise_rate_c_per_min": feature.rise_rate_c_per_min,
                "tau_s": feature.tau_s,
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
        }
