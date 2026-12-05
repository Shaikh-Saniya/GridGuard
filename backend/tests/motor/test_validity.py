from collections import deque
from datetime import datetime, timedelta

from app.modules.motor.config import load_motor_config
from app.modules.motor.validity import check_reading


def test_nan_and_infinite_are_rejected():
    cfg = load_motor_config()
    now = datetime.utcnow()
    for value in (None, float("nan"), float("inf")):
        ok, reason, _ = check_reading("t_motor", value, now, deque(), cfg)
        assert not ok
        assert reason == "NAN"


def test_out_of_range_and_ds18_markers():
    cfg = load_motor_config()
    now = datetime.utcnow()
    ok, reason, _ = check_reading("t_motor", 126.0, now, deque(), cfg)
    assert not ok and reason == "OUT_OF_RANGE"
    for marker in (-127.0, 85.0):
        ok, reason, _ = check_reading("ds18b20", marker, now, deque(), cfg)
        assert not ok and reason == "OUT_OF_RANGE"


def test_flatline():
    cfg = load_motor_config()
    now = datetime.utcnow()
    history = deque([(now - timedelta(seconds=i), 32.0) for i in range(5, 0, -1)], maxlen=32)
    ok, reason, _ = check_reading("dht22_temperature", 32.0, now, history, cfg)
    assert not ok and reason == "FLATLINE"


def test_spike_inside_range():
    cfg = load_motor_config()
    now = datetime.utcnow()
    history = deque([(now - timedelta(seconds=1), 1000.0)], maxlen=32)
    ok, reason, _ = check_reading("current_mA", 2500.0, now, history, cfg)
    assert not ok and reason == "SPIKE"


def test_valid_passthrough_appends_history():
    cfg = load_motor_config()
    now = datetime.utcnow()
    history = deque(maxlen=32)
    ok, reason, _ = check_reading("t_motor", 58.6, now, history, cfg)
    assert ok and reason == "OK"
    assert list(history)[-1][1] == 58.6
