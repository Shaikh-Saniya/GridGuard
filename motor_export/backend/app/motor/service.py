from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.motor.alerting import process_rule_alerts
from app.motor.baseline import baseline_store
from app.motor.config import motor_config
from app.motor.data_quality import calculate_data_quality
from app.motor.features import (
    compute_basic_features,
    compute_vibration_rate_per_min,
    fit_cooling_tau,
    ols_slope,
    update_abnormal_cycles,
    update_degree_minutes,
)
from app.motor.health import calculate_health
from app.motor.models.motor_device import MotorDevice
from app.motor.models.motor_feature import MotorFeature
from app.motor.models.motor_health_history import MotorHealthHistory
from app.motor.models.motor_protective_trip import MotorProtectiveTripEvent
from app.motor.models.motor_reading import MotorReading
from app.motor.models.motor_rule_event import MotorRuleEvent
from app.motor.models.motor_run import MotorRun
from app.motor.models.motor_runtime_state import MotorRuntimeState
from app.motor.models.motor_state_event import MotorStateEvent
from app.motor.physics import (
    calculate_residual,
    expected_steady_temp,
    update_cusum,
    update_ewma,
)
from app.motor.protective import evaluate_protective
from app.motor.rules.persistence import apply_rule_persistence
from app.motor.rules.r1_high_ambient import evaluate_r1
from app.motor.rules.r2_high_load_high_ambient import evaluate_r2
from app.motor.rules.r3_rise_rate import evaluate_r3
from app.motor.rules.r4_excess_temp_normal_load import evaluate_r4
from app.motor.rules.r5_slow_cooling import evaluate_r5
from app.motor.rules.r6_abnormal_cycles import evaluate_r6
from app.motor.rules.r7_cumulative_stress import evaluate_r7
from app.motor.state_machine import MotorState, evaluate_state
from app.motor.validity import check_reading, get_sensor_history

SENSOR_FIELDS = {
    "dht22_temperature": "t_amb",
    "dht22_humidity": "humidity",
    "ds18b20": "t_motor",
    "ina219": None,
    "sw420": "vibration_count",
}


def _to_utc_naive(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc).replace(tzinfo=None)
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _update_device_telemetry(
    db: Session,
    payload,
    ts: datetime,
    validity_status: dict[str, Any],
    *,
    client_ip: str | None = None,
    accepted: bool = True,
) -> None:
    if payload.source != "LIVE" and not payload.device_id:
        return
    device_id = payload.device_id or f"esp32-{payload.motor_id}"
    device = db.query(MotorDevice).filter(MotorDevice.device_id == device_id).first()
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    if device is None:
        device = MotorDevice(
            device_id=device_id,
            motor_id=payload.motor_id,
            name=f"ESP32 Node ({payload.motor_id})",
            hardware_profile=payload.hardware_profile or motor_config.iot["default_hardware_profile"],
            heartbeat_timeout_s=int(motor_config.iot["heartbeat_timeout_s"]),
        )
        db.add(device)
    device.motor_id = payload.motor_id
    device.last_seen_ts = now_utc
    if accepted:
        device.last_successful_ingest_ts = now_utc
        device.total_ingests = int(device.total_ingests or 0) + 1
    else:
        device.rejected_ingests = int(device.rejected_ingests or 0) + 1
    if payload.wifi_rssi is not None:
        device.wifi_rssi = int(payload.wifi_rssi)
    if payload.uptime_s is not None:
        device.uptime_s = int(payload.uptime_s)
    if payload.firmware_version is not None:
        device.firmware_version = payload.firmware_version
    if payload.hardware_profile is not None:
        device.hardware_profile = payload.hardware_profile
    if client_ip:
        device.ip_address = client_ip
    device.sensor_health_json = {
        sensor: {
            "ok": info["ok"],
            "reason": info["reason"],
            "last_checked": ts.isoformat(),
        }
        for sensor, info in validity_status.items()
    }


class MotorService:
    @staticmethod
    def process_ingest(
        payload,
        db: Session,
        *,
        client_ip: str | None = None,
        enforce_state_timers: bool = True,
    ) -> dict[str, Any]:
        ts = _to_utc_naive(payload.timestamp)

        # Reject future-skewed LIVE timestamps
        if payload.source == "LIVE":
            now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
            skew = (ts - now_utc).total_seconds()
            max_skew = float(motor_config.iot.get("max_future_skew_s", 60))
            if skew > max_skew:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "detail": "FUTURE_TIMESTAMP",
                        "skew_seconds": round(skew, 2),
                        "max_future_skew_s": max_skew,
                    },
                )

        # Check duplicate / out-of-order timestamps isolated by (motor_id, source, run_id)
        last_reading = (
            db.query(MotorReading)
            .filter(
                MotorReading.motor_id == payload.motor_id,
                MotorReading.source == payload.source,
                MotorReading.run_id == payload.run_id,
            )
            .order_by(MotorReading.ts.desc())
            .first()
        )
        if last_reading is not None:
            if ts == last_reading.ts:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "detail": "DUPLICATE_TIMESTAMP",
                        "last_ts": last_reading.ts.isoformat(),
                        "new_ts": ts.isoformat(),
                    },
                )
            if ts < last_reading.ts:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "detail": "OUT_OF_ORDER_TIMESTAMP",
                        "last_ts": last_reading.ts.isoformat(),
                        "new_ts": ts.isoformat(),
                    },
                )

        runtime = (
            db.query(MotorRuntimeState)
            .filter(
                MotorRuntimeState.motor_id == payload.motor_id,
                MotorRuntimeState.source == payload.source,
            )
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

        if payload.source in ("SIMULATION", "DUMMY"):
            baseline_store.seed_source(payload.motor_id, payload.source, motor_config, db=db)

        # 1. Sensor validation (source-isolated history!)
        raw_values = {
            "dht22_temperature": payload.t_amb,
            "dht22_humidity": payload.humidity,
            "ds18b20": payload.t_motor,
            "ina219": payload.current_mA,
            "sw420": payload.vibration_count,
        }
        validity_status: dict[str, dict[str, Any]] = {}
        valid_values: dict[str, float] = {}
        aggregate_reason = "OK"

        for sensor, value in raw_values.items():
            if sensor == "ina219":
                ok_c, reason_c, detail_c = check_reading(
                    "ina219",
                    value,
                    ts,
                    get_sensor_history(payload.motor_id, "ina219", payload.source),
                    motor_config,
                )
                ok_v, reason_v, detail_v = check_reading(
                    "voltage_V",
                    payload.voltage_V,
                    ts,
                    get_sensor_history(payload.motor_id, "voltage_V", payload.source),
                    motor_config,
                )
                ok = ok_c and ok_v
                reason = reason_c if not ok_c else (reason_v if not ok_v else "OK")
                detail = detail_c if not ok_c else (detail_v if not ok_v else "OK")
                validity_status[sensor] = {"ok": ok, "reason": reason, "detail": detail}
                if ok_c and value is not None:
                    valid_values["ina219"] = float(value)
                if ok_v and payload.voltage_V is not None:
                    valid_values["voltage_V"] = float(payload.voltage_V)
            else:
                ok, reason, detail = check_reading(
                    sensor,
                    value,
                    ts,
                    get_sensor_history(payload.motor_id, sensor, payload.source),
                    motor_config,
                )
                validity_status[sensor] = {"ok": ok, "reason": reason, "detail": detail}
                if ok and value is not None:
                    valid_values[sensor] = float(value)
            if not ok and aggregate_reason == "OK":
                aggregate_reason = reason

        valid_count = sum(1 for item in validity_status.values() if item["reason"] == "OK")
        sensor_ok = valid_count == len(validity_status)

        # Update per-sensor last valid timestamps
        last_valid_ts_map = dict(runtime.per_sensor_last_valid_ts or {})
        previous_sw420_ts_iso = last_valid_ts_map.get("sw420")
        sw420_dt_s = (
            (ts - datetime.fromisoformat(previous_sw420_ts_iso)).total_seconds()
            if previous_sw420_ts_iso
            else None
        )
        for sensor, info in validity_status.items():
            if info["ok"]:
                last_valid_ts_map[sensor] = ts.isoformat()
        runtime.per_sensor_last_valid_ts = last_valid_ts_map

        # 2. State machine with hysteresis timers & timestamp-gap handling
        previous_state = MotorState(runtime.motor_state or "OFF")
        rated = float(motor_config.motor["rated_current_mA"])
        state_cfg = motor_config.state_machine
        current_valid_val = valid_values.get("ina219")

        if previous_state == MotorState.RUNNING and current_valid_val is not None:
            if current_valid_val < state_cfg["stop_current_fraction"] * rated:
                if runtime.stop_pending_since is None:
                    runtime.stop_pending_since = ts
            else:
                runtime.stop_pending_since = None
        else:
            runtime.stop_pending_since = None

        if previous_state == MotorState.COOLING and current_valid_val is not None:
            if current_valid_val < state_cfg["off_current_fraction"] * rated:
                if runtime.off_pending_since is None:
                    runtime.off_pending_since = ts
            else:
                runtime.off_pending_since = None
        else:
            runtime.off_pending_since = None

        if previous_state == MotorState.SENSOR_ERROR and valid_count >= 3 and current_valid_val is not None:
            if runtime.sensor_error_clear_since is None:
                runtime.sensor_error_clear_since = ts
        else:
            runtime.sensor_error_clear_since = None

        entered_at = (
            runtime.starting_entered_at
            if previous_state == MotorState.STARTING
            else runtime.motor_state_entered_at
        )
        state_decision = evaluate_state(
            previous_state,
            current_valid_val,
            valid_count,
            ts,
            motor_config,
            entered_at,
            last_ts=runtime.last_ts,
            stop_pending_since=runtime.stop_pending_since,
            off_pending_since=runtime.off_pending_since,
            sensor_error_clear_since=runtime.sensor_error_clear_since,
            enforce_timers=enforce_state_timers,
        )

        if state_decision.gap_reset:
            # Clear stale short-term pending timers across large disconnects
            runtime.stop_pending_since = None
            runtime.off_pending_since = None

        watchdog_alert_emit = False
        if state_decision.transitioned:
            db.add(
                MotorStateEvent(
                    motor_id=payload.motor_id,
                    source=payload.source,
                    ts=ts,
                    from_state=previous_state.value,
                    to_state=state_decision.state.value,
                    reason=state_decision.reason,
                )
            )
            runtime.motor_state_entered_at = ts
            if state_decision.state == MotorState.STARTING:
                runtime.starting_entered_at = ts
                runtime.watchdog_fired_episode = False
            else:
                runtime.starting_entered_at = None
                if state_decision.watchdog_alert and not runtime.watchdog_fired_episode:
                    watchdog_alert_emit = True
                    runtime.watchdog_fired_episode = True
            if state_decision.state == MotorState.COOLING:
                runtime.cooling_started_at = ts
            else:
                runtime.cooling_started_at = None

        runtime.motor_state = state_decision.state.value

        # 3. Feature engineering (sliding windows persisted in runtime.per_sensor_last_value)
        previous_values = dict(runtime.per_sensor_last_value or {})
        if state_decision.gap_reset:
            previous_values.pop("temperature_history", None)
            previous_values.pop("cooling_history", None)

        amb_hist = list(previous_values.get("ambient_window", []))
        if valid_values.get("dht22_temperature") is not None:
            amb_hist.append(valid_values["dht22_temperature"])
            amb_hist = amb_hist[-int(motor_config.features["t_amb_median_window"]) :]
        previous_values["ambient_window"] = amb_hist

        hum_hist = list(previous_values.get("humidity_window", []))
        if valid_values.get("dht22_humidity") is not None:
            hum_hist.append(valid_values["dht22_humidity"])
            hum_hist = hum_hist[-int(motor_config.features["humidity_median_window"]) :]
        previous_values["humidity_window"] = hum_hist

        mot_hist = [valid_values["ds18b20"]] if valid_values.get("ds18b20") is not None else []
        cur_hist = list(previous_values.get("current_window", []))
        if valid_values.get("ina219") is not None:
            cur_hist.append(valid_values["ina219"])
            cur_hist = cur_hist[-int(motor_config.features["current_mean_window"]) :]
        previous_values["current_window"] = cur_hist

        volt_hist = list(previous_values.get("voltage_window", []))
        if valid_values.get("voltage_V") is not None:
            volt_hist.append(valid_values["voltage_V"])
            volt_hist = volt_hist[-int(motor_config.features["voltage_mean_window"]) :]
        previous_values["voltage_window"] = volt_hist

        prev_ema = None if state_decision.gap_reset else previous_values.get("t_motor_ema")
        feature = compute_basic_features(
            ts=ts,
            ambient_samples=amb_hist if valid_values.get("dht22_temperature") is not None else [],
            humidity_samples=hum_hist if valid_values.get("dht22_humidity") is not None else [],
            motor_samples=mot_hist,
            current_samples=cur_hist if valid_values.get("ina219") is not None else [],
            voltage_samples=volt_hist if valid_values.get("voltage_V") is not None else [],
            previous_motor_ema=prev_ema,
            cfg=motor_config,
            device_power_W=payload.power_W,
        )

        if valid_values.get("sw420") is not None:
            feature.vibration_count = int(valid_values["sw420"])
            feature.vibration_rate_per_min = compute_vibration_rate_per_min(
                feature.vibration_count,
                sw420_dt_s,
                default_interval_s=float(motor_config.motor["sampling"]["sw420_s"]),
            )

        if feature.t_motor is not None:
            previous_values["t_motor_ema"] = feature.t_motor
            temperature_history = list(previous_values.get("temperature_history", []))
            temperature_history.append([ts.isoformat(), feature.t_motor])
            cutoff = ts.timestamp() - float(motor_config.features["rise_rate_window_s"])
            temperature_history = [
                item
                for item in temperature_history
                if datetime.fromisoformat(item[0]).timestamp() >= cutoff
            ]
            previous_values["temperature_history"] = temperature_history
            if len(temperature_history) >= int(motor_config.features["rise_rate_min_samples"]):
                rise_samples = [
                    (datetime.fromisoformat(item[0]), float(item[1]))
                    for item in temperature_history
                ]
                feature.rise_rate_c_per_min = ols_slope(rise_samples)

            if state_decision.state == MotorState.COOLING:
                cooling_history = list(previous_values.get("cooling_history", []))
                cooling_history.append([ts.isoformat(), feature.t_motor])
                previous_values["cooling_history"] = cooling_history[-128:]
                if feature.t_amb is not None:
                    feature.tau_s = fit_cooling_tau(
                        [
                            (datetime.fromisoformat(item[0]), float(item[1]))
                            for item in previous_values["cooling_history"]
                        ],
                        feature.t_amb,
                        min_points=int(motor_config.features["tau_fit_min_points"]),
                        min_delta_t=float(motor_config.features["tau_fit_min_delta_t"]),
                        min_r2=float(motor_config.features["tau_fit_min_r2"]),
                    )
            else:
                previous_values.pop("cooling_history", None)

        # R7: Cumulative & rolling window thermal stress (degree-minutes)
        dm_entries = list(previous_values.get("degree_minutes_entries", []))
        dm_win, dm_life, dm_pruned = update_degree_minutes(
            ts,
            runtime.last_ts,
            feature.t_motor,
            dm_entries,
            float(runtime.degree_minutes_lifetime or 0.0),
            motor_config,
        )
        previous_values["degree_minutes_entries"] = dm_pruned
        feature.degree_minutes_window = dm_win
        feature.degree_minutes_lifetime = dm_life
        runtime.degree_minutes_window = dm_win
        runtime.degree_minutes_lifetime = dm_life

        # R6: Abnormal thermal cycles
        cycles, above_flag, last_cyc_ts = update_abnormal_cycles(
            ts,
            feature.t_motor,
            feature.rise_rate_c_per_min,
            bool(runtime.above_high_flag),
            runtime.last_abnormal_cycle_ts,
            int(runtime.cycle_count_abnormal or 0),
            motor_config,
        )
        runtime.cycle_count_abnormal = cycles
        runtime.above_high_flag = above_flag
        runtime.last_abnormal_cycle_ts = last_cyc_ts
        feature.cycle_count_abnormal = cycles

        # 4. Physics residual, EWMA, and CUSUM (never fabricate if inputs missing or OFF/SENSOR_ERROR)
        if (
            feature.t_amb is not None
            and feature.t_motor is not None
            and feature.power_W is not None
            and state_decision.state in (MotorState.RUNNING, MotorState.COOLING)
        ):
            loss_fraction = float(motor_config.physics.get("thermal_loss_fraction", 0.075))
            thermal_power_W = feature.power_W * loss_fraction
            r_th = float(motor_config.physics["r_th_K_per_W"])
            if (
                payload.source in ("DUMMY", "SIMULATION")
                and (payload.label or "").lower() == "restricted_airflow"
            ):
                # Under restricted airflow, physical r_th increases; expected uses nominal r_th so residual flags fault!
                pass
            feature.expected_temp_C = round(
                expected_steady_temp(feature.t_amb, r_th, thermal_power_W), 4
            )
            feature.residual_K = round(
                calculate_residual(feature.t_motor, feature.expected_temp_C), 4
            )
            feature.ewma_residual_K = round(
                update_ewma(
                    feature.residual_K,
                    runtime.ewma_residual_K,
                    float(motor_config.physics["residual_ewma_lambda"]),
                ),
                4,
            )
            sigma_win = list(previous_values.get("residual_sigma_window", []))
            sigma_win.append(feature.residual_K)
            sigma_win = sigma_win[-int(motor_config.physics["residual_sigma_window"]) :]
            previous_values["residual_sigma_window"] = sigma_win
            k_sigma = float(motor_config.physics["cusum_k_sigma"])
            c_pos, c_neg = update_cusum(
                feature.residual_K,
                float(runtime.cusum_pos or 0.0),
                float(runtime.cusum_neg or 0.0),
                k_sigma,
            )
            feature.cusum_pos = round(c_pos, 4)
            feature.cusum_neg = round(c_neg, 4)
            runtime.ewma_residual_K = feature.ewma_residual_K
            runtime.cusum_pos = feature.cusum_pos
            runtime.cusum_neg = feature.cusum_neg

        runtime.per_sensor_last_value = previous_values
        runtime.last_ts = ts

        # 5. Rolling baselines (LIVE/RECORDED collect real observations; no fabricated baselines)
        if payload.source in ("LIVE", "RECORDED"):
            baseline_store.observe(payload.motor_id, payload.source, "t_amb", feature.t_amb, motor_config, db=db)
            baseline_store.observe(payload.motor_id, payload.source, "t_motor", feature.t_motor, motor_config, db=db)
            baseline_store.observe(payload.motor_id, payload.source, "current_mA", feature.current_mA, motor_config, db=db)
            baseline_store.observe(payload.motor_id, payload.source, "voltage_V", feature.voltage_V, motor_config, db=db)
            baseline_store.observe(payload.motor_id, payload.source, "vibration_count_per_min", feature.vibration_rate_per_min, motor_config, db=db)
            baseline_store.observe(payload.motor_id, payload.source, "residual_K", feature.residual_K, motor_config, db=db)
            baseline_store.observe(payload.motor_id, payload.source, "rise_rate_c_per_min", feature.rise_rate_c_per_min, motor_config, db=db)
            if state_decision.state == MotorState.COOLING:
                baseline_store.observe(payload.motor_id, payload.source, "tau_s", feature.tau_s, motor_config, db=db)

        t_amb_baseline = baseline_store.get_ready(payload.motor_id, payload.source, "t_amb", motor_config, db=db)
        tau_baseline = baseline_store.get_ready(payload.motor_id, payload.source, "tau_s", motor_config, db=db)
        feature.cold_start = t_amb_baseline is None
        runtime.calibration_status = "calibrated" if t_amb_baseline is not None and not t_amb_baseline.seeded else "default"

        dq = calculate_data_quality(validity_status)

        # 6. Protective trip evaluation with persisted consecutive counters & latching
        protective = evaluate_protective(
            feature.t_motor,
            feature.current_mA,
            valid_count,
            int(runtime.casing_trip_count or 0),
            int(runtime.current_trip_count or 0),
            motor_config,
            already_latched=bool(runtime.protective_trip_latched),
            latched_rule=runtime.protective_trip_rule,
        )
        runtime.casing_trip_count = protective.casing_count
        runtime.current_trip_count = protective.current_count
        if protective.newly_latched:
            runtime.protective_trip_latched = True
            runtime.protective_trip_rule = protective.trip_rule
            runtime.protective_clear_since = None
            db.add(
                MotorProtectiveTripEvent(
                    motor_id=payload.motor_id,
                    source=payload.source,
                    run_id=payload.run_id,
                    trip_rule=protective.trip_rule or "UNKNOWN",
                    reason=protective.reason or "PROTECTIVE_TRIP",
                    trigger_value=protective.trigger_value,
                    threshold=protective.threshold,
                    latched_at=ts,
                    active=True,
                )
            )
        elif runtime.protective_trip_latched:
            if protective.below_all_thresholds:
                if runtime.protective_clear_since is None:
                    runtime.protective_clear_since = ts
            else:
                runtime.protective_clear_since = None

        # 7. Rules R1-R7 evaluation + persistence
        r4_cfg = motor_config.rules["R4"]
        r2_cfg = motor_config.rules["R2"]
        r1_cfg = motor_config.rules["R1"]
        normal_load = (
            feature.current_mA is not None
            and feature.current_mA >= state_cfg["running_current_fraction"] * rated
            and feature.current_mA <= rated * (1.0 + float(r4_cfg["load_band_pct"]) / 100.0)
        )
        if feature.t_amb is None:
            normal_ambient = False
        elif t_amb_baseline is not None:
            band = max(3.0, abs(t_amb_baseline.mean) * float(r4_cfg["ambient_band_pct"]) / 100.0)
            normal_ambient = (
                abs(feature.t_amb - t_amb_baseline.mean) <= band
                and feature.t_amb < float(r2_cfg["ambient_warn_C"])
            )
        else:
            normal_ambient = feature.t_amb < float(r1_cfg["warn_abs_C"])

        r1 = evaluate_r1(feature.t_amb, t_amb_baseline, payload.source, motor_config)
        r2 = evaluate_r2(feature.t_amb, feature.current_mA, rated, payload.source, motor_config)
        r3 = evaluate_r3(feature.rise_rate_c_per_min, payload.source, motor_config)
        r4 = evaluate_r4(feature.residual_K, normal_load, normal_ambient, payload.source, motor_config)
        r5 = evaluate_r5(
            state_decision.state.value,
            feature.tau_s,
            tau_baseline.mean if tau_baseline else None,
            payload.source,
            motor_config,
        )
        r6 = evaluate_r6(runtime.cycle_count_abnormal, payload.source, motor_config)
        r7 = evaluate_r7(feature.degree_minutes_window, payload.source, motor_config)
        raw_rules = [r1, r2, r3, r4, r5, r6, r7]

        for rule in raw_rules:
            if state_decision.state == MotorState.STARTING and rule.rule_id in ("R2", "R3", "R4"):
                rule.status = "SKIPPED"
                rule.level = None
                rule.reason = "starting current transient"
                rule.reason_code = "STARTING"

        rule_results, next_rule_state = apply_rule_persistence(
            raw_rules,
            runtime.rule_state,
            motor_config,
        )
        runtime.rule_state = next_rule_state

        health = calculate_health(
            [
                {"rule_id": r.rule_id, "status": r.status, "level": r.level}
                for r in rule_results
            ],
            motor_config,
            protective_trip=protective.latched,
        )

        motor_run = db.query(MotorRun).filter(MotorRun.run_id == payload.run_id).first()
        if motor_run is None:
            motor_run = MotorRun(
                run_id=payload.run_id,
                motor_id=payload.motor_id,
                source=payload.source,
                started_at=ts,
                scenario=payload.label,
                status="RUNNING",
            )
            db.add(motor_run)
            db.flush()

        reading_id = str(uuid.uuid4())
        reading = MotorReading(
            id=reading_id,
            motor_id=payload.motor_id,
            device_id=payload.device_id,
            run_id=payload.run_id,
            source=payload.source,
            ts=ts,
            t_amb=valid_values.get("dht22_temperature"),
            humidity=valid_values.get("dht22_humidity"),
            t_motor=valid_values.get("ds18b20"),
            current_mA=valid_values.get("ina219"),
            voltage_V=valid_values.get("voltage_V"),
            power_W=feature.power_W,
            vibration_count=int(valid_values["sw420"]) if "sw420" in valid_values else None,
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

        db.add(
            MotorFeature(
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
            )
        )

        for rule in rule_results:
            db.add(
                MotorRuleEvent(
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
                )
            )

        db.add(
            MotorHealthHistory(
                motor_id=payload.motor_id,
                source=payload.source,
                ts=ts,
                score=health["score"],
                band=health["band"],
                status=health["status"],
                provisional=health["provisional"],
                highest_active_severity=health["highest_active_severity"],
                breakdown_json=health["breakdown"],
            )
        )

        _update_device_telemetry(db, payload, ts, validity_status, client_ip=client_ip, accepted=True)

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
                "degree_minutes_window": feature.degree_minutes_window,
            },
            ts=ts,
            watchdog_alert=watchdog_alert_emit,
            protective_result=protective,
            cfg=motor_config,
        )

        return {
            "reading_id": reading.id,
            "accepted": True,
            "source": payload.source,
            "motor_id": payload.motor_id,
            "device_id": payload.device_id,
            "run_id": payload.run_id,
            "timestamp": ts.isoformat() + "Z",
            "state_transitioned": state_decision.transitioned,
            "state_reason": state_decision.reason,
            "power_W_derived": feature.power_W,
            "validity": {
                sensor: {
                    "ok": item["reason"] == "OK",
                    "reason": item["reason"],
                    "detail": item.get("detail"),
                }
                for sensor, item in validity_status.items()
            },
            "state": state_decision.state.value,
            "features": {
                "t_amb": feature.t_amb,
                "t_motor": feature.t_motor,
                "humidity": feature.humidity,
                "current_mA": feature.current_mA,
                "voltage_V": feature.voltage_V,
                "power_W": feature.power_W,
                "power_source": feature.power_source,
                "vibration_count": feature.vibration_count,
                "vibration_rate_per_min": feature.vibration_rate_per_min,
                "delta_t": feature.delta_t,
                "rise_rate_c_per_min": feature.rise_rate_c_per_min,
                "tau_s": feature.tau_s,
                "cycle_count_abnormal": runtime.cycle_count_abnormal,
                "degree_minutes_window": feature.degree_minutes_window,
                "degree_minutes_lifetime": feature.degree_minutes_lifetime,
                "expected_temp_C": feature.expected_temp_C,
                "residual_K": feature.residual_K,
                "ewma_residual_K": feature.ewma_residual_K,
                "cusum_pos": feature.cusum_pos,
                "cusum_neg": feature.cusum_neg,
                "cold_start": feature.cold_start,
            },
            "rules": [
                {
                    "rule_id": r.rule_id,
                    "status": r.status,
                    "level": r.level,
                    "raw_level": r.raw_level,
                    "value": r.value,
                    "threshold": r.threshold,
                    "reason": r.reason,
                    "reason_code": r.reason_code,
                    "requires": r.requires,
                }
                for r in rule_results
            ],
            "health": health,
            "data_quality": dq,
            "alarm": protective.alarm,
            "protective_trip": {
                "latched": bool(runtime.protective_trip_latched),
                "trip_rule": runtime.protective_trip_rule,
                "reason": protective.reason,
                "casing_count": protective.casing_count,
                "current_count": protective.current_count,
            },
        }
