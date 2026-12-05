from app.modules.motor.config import load_motor_config
from app.modules.motor.physics import (
    expected_steady_temp,
    expected_transient_temp,
    update_cusum,
    update_ewma,
)


def test_steady_and_transient_physics_use_milliamp_conversion():
    cfg = load_motor_config()
    steady = expected_steady_temp(32.0, cfg.physics["r_th_K_per_W"], 428.8)
    transient = expected_transient_temp(32.0, cfg.physics["r_th_K_per_W"], cfg.physics["r_w_ohm"], 1870.0, cfg.physics["tau_s"], 175.0)
    assert abs(steady - 182.08) < 1e-9
    assert transient > 32.0


def test_ewma_and_cusum_update():
    ewma = update_ewma(5.0, 3.0, 0.10)
    pos, neg = update_cusum(5.0, 0.0, 0.0, 1.0)
    assert abs(ewma - 3.2) < 1e-9
    assert pos == 4.0
    assert neg == 0.0
