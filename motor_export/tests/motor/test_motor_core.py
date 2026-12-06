from __future__ import annotations

import ast
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

from app.motor.alerting import process_rule_alerts, qualifying_trigger
from app.motor.baseline import BaselineStore
from app.motor.config import load_motor_config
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
from app.motor.models import (
    MotorAlert,
    MotorProtectiveTripEvent,
    MotorReading,
    MotorRuntimeState,
)
from app.motor.physics import (
    expected_steady_temp,
    expected_transient_temp,
    update_cusum,
    update_ewma,
)
from app.motor.protective import can_reset_protective_trip, evaluate_protective
from app.motor.rules.persistence import apply_rule_persistence
from app.motor.rules.r1_high_ambient import evaluate_r1
from app.motor.rules.r2_high_load_high_ambient import evaluate_r2
from app.motor.rules.r3_rise_rate import evaluate_r3
from app.motor.rules.r4_excess_temp_normal_load import evaluate_r4
from app.motor.rules.r5_slow_cooling import evaluate_r5
from app.motor.rules.r6_abnormal_cycles import evaluate_r6
from app.motor.rules.r7_cumulative_stress import evaluate_r7
from app.motor.schemas.ingest import IngestPayload
from app.motor.service import MotorService
from app.motor.state_machine import MotorState, evaluate_state
from app.motor.validity import check_reading, get_sensor_history


def _make_payload(ts: datetime, **overrides) -> IngestPayload:
    base = {
        "timestamp": ts,
        "run_id": "run-unit",
        "source": "LIVE",
        "motor_id": "motor-A",
        "t_amb": 30.0,
        "humidity": 52.0,
        "t_motor": 40.0,
        "current_mA": 1000.0,
        "voltage_V": 230.0,
        "power_W": 230.0,
        "vibration_count": 3,
        "pwm_setting": 5,
        "motor_state": "RUNNING",
        "sensor_ok": True,
        "reason_code": "OK",
    }
    base.update(overrides)
    return IngestPayload(**base)


def test_motor_isolation_from_transformer_modules():
    motor_dir = Path(__file__).resolve().parents[2] / "backend" / "app" / "motor"
    for path in motor_dir.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            module = getattr(node, "module", "") or ""
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [module]
            assert not any(
                n.startswith("app.layer")
                or n.startswith("app.model_service")
                or n.startswith("app.preprocessing")
                or n.startswith("app.replay_engine")
                for n in names
            ), f"Forbidden transformer import in {path}"
        text = path.read_text(encoding="utf-8")
        assert "SensorReading" not in text
        assert "replay_sessions" not in text


def test_sensor_validity_and_source_isolation():
    cfg = load_motor_config()
    now = datetime(2026, 12, 1, 10, 0, 0)

    # NAN / Inf
    for val in (None, float("nan"), float("inf")):
        ok, reason, _ = check_reading("t_motor", val, now, deque(), cfg)
        assert not ok and reason == "NAN"

    # Out of range & DS18B20 markers
    ok, reason, _ = check_reading("t_motor", 130.0, now, deque(), cfg)
    assert not ok and reason == "OUT_OF_RANGE"
    for marker in (-127.0, 85.0):
        ok, reason, _ = check_reading("ds18b20", marker, now, deque(), cfg)
        assert not ok and reason == "OUT_OF_RANGE"

    # Stable repeated temperature readings must be accepted (no FLATLINE rejection)
    hist = deque([(now - timedelta(seconds=i), 32.0) for i in range(5, 0, -1)], maxlen=32)
    ok, reason, _ = check_reading("dht22_temperature", 32.0, now, hist, cfg)
    assert ok and reason == "OK"

    # Spike detection works for ina219, ds18b20, dht22_temperature
    cur_hist = deque([(now - timedelta(seconds=1), 1000.0)], maxlen=32)
    ok, reason, _ = check_reading("ina219", 2500.0, now, cur_hist, cfg)
    assert not ok and reason == "SPIKE"

    temp_hist = deque([(now - timedelta(seconds=1), 40.0)], maxlen=32)
    ok, reason, _ = check_reading("ds18b20", 50.0, now, temp_hist, cfg)
    assert not ok and reason == "SPIKE"

    # Source isolation of validity histories
    live_h = get_sensor_history("motor-A", "ina219", "LIVE")
    sim_h = get_sensor_history("motor-A", "ina219", "SIMULATION")
    assert live_h is not sim_h


def test_state_machine_full_lifecycle_and_watchdog():
    cfg = load_motor_config()
    t0 = datetime(2026, 12, 1, 10, 0, 0)

    # OFF -> STARTING
    d1 = evaluate_state(MotorState.OFF, 200.0, 5, t0, cfg)
    assert d1.state == MotorState.STARTING and d1.transitioned

    # STARTING watchdog -> SENSOR_ERROR
    d_wd = evaluate_state(
        MotorState.STARTING,
        150.0,
        5,
        t0 + timedelta(seconds=cfg.state_machine["starting_watchdog_s"]),
        cfg,
        entered_at=t0,
    )
    assert d_wd.state == MotorState.SENSOR_ERROR and d_wd.watchdog_alert

    # SENSOR_ERROR recovery Path A & Path B
    assert evaluate_state(MotorState.SENSOR_ERROR, 1000.0, 5, t0, cfg).state == MotorState.RUNNING
    assert evaluate_state(MotorState.SENSOR_ERROR, 10.0, 5, t0, cfg).state == MotorState.OFF

    # RUNNING -> COOLING -> OFF with stop_s and off_s timers
    d_cool = evaluate_state(
        MotorState.RUNNING,
        100.0,
        5,
        t0 + timedelta(seconds=15),
        cfg,
        stop_pending_since=t0,
        enforce_timers=True,
    )
    assert d_cool.state == MotorState.COOLING and d_cool.transitioned

    d_off = evaluate_state(
        MotorState.COOLING,
        10.0,
        5,
        t0 + timedelta(seconds=80),
        cfg,
        off_pending_since=t0 + timedelta(seconds=15),
        enforce_timers=True,
    )
    assert d_off.state == MotorState.OFF and d_off.transitioned


def test_features_tau_cycles_degree_minutes_and_physics():
    cfg = load_motor_config()
    t0 = datetime(2026, 12, 1, 10, 0, 0)

    # Basic features + device power within 5%
    fb = compute_basic_features(
        t0,
        [30.0, 31.0, 32.0, 33.0, 34.0],
        [50.0, 52.0, 54.0, 56.0, 58.0],
        [58.0, 60.0],
        [1500.0, 1600.0, 1700.0],
        [220.0, 230.0, 240.0],
        previous_motor_ema=60.0,
        cfg=cfg,
        device_power_W=370.0,
    )
    assert fb.t_amb == 32.0
    assert fb.humidity == 54.0
    assert fb.power_source == "device"
    assert abs(fb.delta_t - (fb.t_motor - fb.t_amb)) < 1e-9

    # Vibration rate
    assert compute_vibration_rate_per_min(5, 1.0) == 300.0

    # Cooling tau fit with clean exponential decay vs noisy flat
    tau_true = 100.0
    decay_samples = [
        (t0 + timedelta(seconds=i * 2), 30.0 + 40.0 * (2.718281828 ** (-i * 2 / tau_true)))
        for i in range(12)
    ]
    tau_est = fit_cooling_tau(decay_samples, 30.0, min_points=8, min_delta_t=0.5, min_r2=0.80)
    assert tau_est is not None and abs(tau_est - tau_true) < 1.0

    bad_samples = [(t0 + timedelta(seconds=i * 2), 30.0 + (i % 2) * 2.0) for i in range(10)]
    assert fit_cooling_tau(bad_samples, 30.0, min_points=8, min_delta_t=0.5, min_r2=0.80) is None

    # Degree-minutes window & lifetime (with gap bound)
    dm_win, dm_life, entries = update_degree_minutes(
        t0 + timedelta(seconds=60),
        t0,
        65.0,  # 10 C above 55 C ref for 1 min -> 10.0 deg-min
        [],
        0.0,
        cfg,
    )
    assert abs(dm_win - 10.0) < 1e-6 and abs(dm_life - 10.0) < 1e-6
    # Large gap (> max_gap_reset_s) must NOT integrate
    dm_win2, dm_life2, _ = update_degree_minutes(
        t0 + timedelta(seconds=600),
        t0 + timedelta(seconds=60),
        65.0,
        entries,
        dm_life,
        cfg,
    )
    assert dm_life2 == dm_life

    # Abnormal cycle counting
    c1, flag1, last_ts = update_abnormal_cycles(t0, 76.0, None, False, None, 0, cfg)
    assert c1 == 1 and flag1 is True
    # Hysteresis clear below 55 C then next cycle after gap >= 60s
    c2, flag2, _ = update_abnormal_cycles(t0 + timedelta(seconds=30), 50.0, None, flag1, last_ts, c1, cfg)
    assert c2 == 1 and flag2 is False
    c3, flag3, _ = update_abnormal_cycles(t0 + timedelta(seconds=70), 78.0, None, flag2, last_ts, c2, cfg)
    assert c3 == 2 and flag3 is True

    # Physics helpers
    steady = expected_steady_temp(32.0, cfg.physics["r_th_K_per_W"], 428.8)
    assert abs(steady - 182.08) < 1e-9
    assert expected_transient_temp(32.0, 0.35, 0.05, 1870.0, 175.0, 175.0) > 32.0
    assert abs(update_ewma(5.0, 3.0, 0.10) - 3.2) < 1e-9
    assert update_cusum(5.0, 0.0, 0.0, 1.0) == (4.0, 0.0)
    assert ols_slope([(t0 + timedelta(seconds=i * 10), 40.0 + i * 0.5) for i in range(10)]) == 3.0


def test_rules_persistence_and_health_scores():
    cfg = load_motor_config()
    assert evaluate_r1(46.0, None, "LIVE", cfg).level == "Critical"
    assert evaluate_r2(42.0, 2100.0, 2000.0, "LIVE", cfg).level == "Critical"
    assert evaluate_r3(6.0, "LIVE", cfg).level == "Critical"
    assert evaluate_r4(9.0, True, True, "LIVE", cfg).level == "Critical"
    assert evaluate_r4(9.0, False, True, "LIVE", cfg).level == "Normal"
    assert evaluate_r5("STARTING", 300.0, 175.0, "LIVE", cfg).reason_code == "SKIPPED_STATE"
    assert evaluate_r6(220, "LIVE", cfg).level == "Critical"
    assert evaluate_r7(2100.0, "LIVE", cfg).level == "Critical"

    # Persistence: Warning requires 2 consecutive, clear requires 5 consecutive
    state = {}
    r1_warn = evaluate_r1(41.0, None, "LIVE", cfg)
    res1, state = apply_rule_persistence([r1_warn], state, cfg)
    assert res1[0].level == "Normal"  # 1/2 pending
    res2, state = apply_rule_persistence([r1_warn], state, cfg)
    assert res2[0].level == "Warning"  # 2/2 confirmed!

    # SKIPPED preserves counters untouched
    r1_skip = evaluate_r1(None, None, "LIVE", cfg)
    res_skip, state_after_skip = apply_rule_persistence([r1_skip], state, cfg)
    assert res_skip[0].status == "UNAVAILABLE"
    assert state_after_skip == state

    # Recovery takes 5 Normal readings
    r1_ok = evaluate_r1(28.0, None, "LIVE", cfg)
    for _ in range(4):
        res_hold, state = apply_rule_persistence([r1_ok], state, cfg)
        assert res_hold[0].level == "Warning"
    res_clear, state = apply_rule_persistence([r1_ok], state, cfg)
    assert res_clear[0].level == "Normal"

    # Health exact calculations
    def _rr(levels):
        return [
            {"rule_id": f"R{i}", "level": levels.get(f"R{i}", "Normal"), "status": "OK"}
            for i in range(1, 8)
        ]

    assert calculate_health(_rr({}), cfg)["score"] == 100.0
    assert calculate_health(_rr({"R1": "Warning"}), cfg)["score"] == 60.0
    assert calculate_health(_rr({"R3": "Warning"}), cfg)["score"] == 50.0
    assert calculate_health(_rr({"R3": "Critical"}), cfg)["score"] == 20.0
    assert calculate_health(_rr({"R1": "Warning", "R3": "Critical"}), cfg)["score"] == 20.0
    assert calculate_health(_rr({"R3": "Critical", "R4": "Critical"}), cfg)["score"] == 20.0
    assert calculate_health(_rr({f"R{i}": "Critical" for i in range(1, 8)}), cfg)["score"] == 20.0
    assert calculate_health(_rr({}), cfg, protective_trip=True)["status"] == "PROTECTIVE_TRIP"
    assert calculate_data_quality({"a": {"reason": "OK"}, "b": {"reason": "NAN"}})["score"] == 20.0


def test_protective_trip_latch_and_safe_reset(motor_db):
    db, _, _ = motor_db
    cfg = load_motor_config()
    t0 = datetime(2026, 12, 1, 10, 0, 0)

    # Send 3 consecutive high casing temps (>= 85 C) with realistic jitter -> must latch on 3rd
    for i in range(3):
        resp = MotorService.process_ingest(
            _make_payload(
                t0 + timedelta(seconds=i * 2),
                t_amb=30.0 + i * 0.05,
                humidity=52.0 + i * 0.1,
                t_motor=87.0 + i * 0.2,
                current_mA=1000.0 + i * 2.0,
            ),
            db,
            enforce_state_timers=False,
        )
        if i < 2:
            assert resp["protective_trip"]["latched"] is False
        else:
            assert resp["protective_trip"]["latched"] is True
            assert resp["protective_trip"]["trip_rule"] == "CASING"
            assert resp["health"]["status"] == "PROTECTIVE_TRIP"
            assert resp["health"]["score"] == 0.0

    # Subsequent gradual cooling readings below 85 C (within spike limit <=1 C/s) MUST stay latched!
    for step, temp_val in enumerate((83.5, 80.5, 77.5), start=1):
        resp_norm = MotorService.process_ingest(
            _make_payload(
                t0 + timedelta(seconds=4 + step * 5),
                t_amb=30.2 + step * 0.05,
                humidity=52.3 + step * 0.1,
                t_motor=temp_val,
                current_mA=900.0 + step * 3.0,
            ),
            db,
            enforce_state_timers=False,
        )
        assert resp_norm["protective_trip"]["latched"] is True
        assert resp_norm["health"]["score"] == 0.0
    assert db.query(MotorProtectiveTripEvent).count() == 1

    # Reset before 30s clear window must fail
    rt = db.query(MotorRuntimeState).filter_by(motor_id="motor-A", source="LIVE").first()
    assert rt.protective_clear_since is not None
    ok, _ = can_reset_protective_trip(rt, rt.protective_clear_since + timedelta(seconds=15), cfg, valid_sensor_count=5)
    assert ok is False

    # Reset after 30s below thresholds succeeds
    ok, _ = can_reset_protective_trip(rt, rt.protective_clear_since + timedelta(seconds=35), cfg, valid_sensor_count=5)
    assert ok is True

    # Protective unit helper check
    p = evaluate_protective(60.0, 3100.0, 5, 0, 1, cfg)
    assert p.latched and p.trip_rule == "CURRENT"


def test_service_duplicate_out_of_order_and_live_baseline(motor_db):
    db, _, _ = motor_db
    t0 = datetime(2026, 12, 1, 10, 0, 0)
    MotorService.process_ingest(_make_payload(t0), db)

    # Duplicate timestamp rejected with 422
    try:
        MotorService.process_ingest(_make_payload(t0), db)
        assert False, "Duplicate timestamp must raise 422"
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 422
        assert exc.detail["detail"] == "DUPLICATE_TIMESTAMP"

    # Out-of-order timestamp rejected with 422
    try:
        MotorService.process_ingest(_make_payload(t0 - timedelta(seconds=1)), db)
        assert False, "Out-of-order timestamp must raise 422"
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 422
        assert exc.detail["detail"] == "OUT_OF_ORDER_TIMESTAMP"

    # LIVE baseline stays cold until 30 samples, never fabricated
    store = BaselineStore()
    cfg = load_motor_config()
    for i in range(5):
        store.observe("motor-A", "LIVE", "t_amb", 30.0 + i * 0.1, cfg, db=db)
    assert store.get_ready("motor-A", "LIVE", "t_amb", cfg, db=db) is None
    for i in range(5, 30):
        store.observe("motor-A", "LIVE", "t_amb", 30.0 + (i % 3) * 0.1, cfg, db=db)
    ready = store.get_ready("motor-A", "LIVE", "t_amb", cfg, db=db)
    assert ready is not None and ready.seeded is False and ready.sample_count == 30


def test_alert_dedup_escalation_and_auto_clear(motor_db):
    db, _, _ = motor_db
    cfg = load_motor_config()
    t0 = datetime(2026, 12, 1, 10, 0, 0)
    assert qualifying_trigger(None, "Warning") is True
    assert qualifying_trigger("Warning", "Warning") is False

    r1_crit = evaluate_r1(46.0, None, "LIVE", cfg)
    r2_crit = evaluate_r2(43.0, 2200.0, 2000.0, "LIVE", cfg)
    process_rule_alerts(db, "motor-A", "run-1", "LIVE", [r1_crit, r2_crit], {}, ts=t0, cfg=cfg)
    assert db.query(MotorAlert).filter_by(alert_kind="ESCALATION", status="ACTIVE").count() == 1

    # Return both rules to Normal -> alerts auto-clear
    r1_ok = evaluate_r1(28.0, None, "LIVE", cfg)
    r2_ok = evaluate_r2(28.0, 1000.0, 2000.0, "LIVE", cfg)
    process_rule_alerts(
        db, "motor-A", "run-1", "LIVE", [r1_ok, r2_ok], {}, ts=t0 + timedelta(seconds=10), cfg=cfg
    )
    assert db.query(MotorAlert).filter_by(status="ACTIVE").count() == 0
    assert db.query(MotorReading).count() == 0
