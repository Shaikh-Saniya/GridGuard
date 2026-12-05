from app.modules.motor.config import load_motor_config
from app.modules.motor.protective import evaluate_protective


def test_casing_trip_after_three_samples():
    cfg = load_motor_config()
    count = 0
    result = None
    for _ in range(3):
        result = evaluate_protective(86.0, 1000.0, 5, count, 0, cfg)
        count = 3 if result.trip_rule == "CASING" else count + 1
    assert result.latched
    assert result.trip_rule == "CASING"


def test_current_trip_after_two_samples():
    cfg = load_motor_config()
    first = evaluate_protective(60.0, 3100.0, 5, 0, 0, cfg)
    assert not first.latched
    second = evaluate_protective(60.0, 3100.0, 5, 0, 1, cfg)
    assert second.latched
    assert second.trip_rule == "CURRENT"
