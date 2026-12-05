from app.modules.motor.baseline import BaselineStore
from app.modules.motor.config import load_motor_config


def test_live_cold_and_dummy_seeded_are_isolated():
    cfg = load_motor_config()
    store = BaselineStore()
    store.seed_dummy("motor-A", cfg)
    dummy = store.get("motor-A", "DUMMY", "t_motor")
    live = store.get("motor-A", "LIVE", "t_motor")
    assert dummy.seeded is True
    assert dummy.sample_count == cfg.baseline["min_samples"]
    assert live is None


def test_cross_source_baseline_read_is_forbidden():
    cfg = load_motor_config()
    store = BaselineStore()
    store.seed_dummy("motor-A", cfg)
    assert store.get("motor-A", "LIVE", "t_motor") is None
    assert store.get("motor-A", "DUMMY", "t_motor") is not None
