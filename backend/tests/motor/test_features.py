from datetime import datetime, timedelta

from app.modules.motor.config import load_motor_config
from app.modules.motor.features import (
    compute_basic_features,
    integrate_degree_minutes,
    ols_slope,
    update_abnormal_cycle,
)


def test_basic_feature_medians_ema_and_power():
    cfg = load_motor_config()
    now = datetime.utcnow()
    result = compute_basic_features(
        now,
        [30.0, 31.0, 32.0, 33.0, 34.0],
        [50.0, 52.0, 54.0, 56.0, 58.0],
        [58.0, 60.0, 62.0],
        [1500.0, 1600.0, 1700.0],
        [220.0, 230.0, 240.0],
        previous_motor_ema=60.0,
        cfg=cfg,
        device_power_W=370.0,
    )
    assert result.t_amb == 32.0
    assert result.humidity == 54.0
    assert result.current_mA == 1600.0
    assert result.voltage_V == 230.0
    assert result.power_W == 370.0
    assert result.power_source == "device"
    assert abs(result.delta_t - (result.t_motor - result.t_amb)) < 1e-9


def test_ols_rise_rate():
    now = datetime.utcnow()
    samples = [(now + timedelta(seconds=i * 10), 40.0 + i * 0.5) for i in range(31)]
    slope = ols_slope(samples)
    assert slope is not None
    assert abs(slope - 3.0) < 0.001


def test_degree_minutes_integrates_only_temperature_above_reference():
    start = datetime(2026, 1, 1)
    samples = [(start, 50.0), (start + timedelta(minutes=1), 60.0)]
    assert integrate_degree_minutes(samples, 55.0) == 1.25


def test_abnormal_cycle_counts_a_complete_temperature_swing():
    start = datetime(2026, 1, 1)
    tracker = None
    completed = False
    for offset, temperature in enumerate((30.0, 40.0, 52.0, 40.0, 30.0)):
        tracker, completed = update_abnormal_cycle(
            tracker,
            temperature,
            start + timedelta(seconds=offset * 30),
            min_swing_C=20.0,
            min_gap_s=60.0,
        )
    assert completed
    tracker, completed = update_abnormal_cycle(
        tracker,
        52.0,
        start + timedelta(seconds=150),
        min_swing_C=20.0,
        min_gap_s=60.0,
    )
    assert not completed
    assert tracker["phase"] == "seek_peak"
