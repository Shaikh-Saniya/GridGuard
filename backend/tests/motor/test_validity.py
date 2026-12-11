import random
from collections import deque
from datetime import datetime, timedelta

import pytest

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
    ok, reason, _ = check_reading("ds18b20", -127.0, now, deque(), cfg)
    assert not ok and reason == "OUT_OF_RANGE"
    ok, reason, _ = check_reading("ds18b20", 85.0, now, deque(), cfg)
    assert ok and reason == "OK"


def test_flatline():
    cfg = load_motor_config()
    now = datetime.utcnow()
    history = deque([(now - timedelta(seconds=i), 32.0) for i in range(5, 0, -1)], maxlen=32)
    ok, reason, _ = check_reading("dht22_temperature", 32.0, now, history, cfg)
    assert ok and reason == "OK"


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


@pytest.mark.parametrize(
    ("dht22", "ds18b20", "dht_ok", "ds_ok"),
    [
        (25.0, 30.0, True, True),
        (25.0, 30.0, True, True),
        (5.0, 10.0, True, True),
        (60.0, 90.0, True, True),
        (26.0, 31.0, True, True),
        (30.0, 35.0, True, True),
        (None, 30.0, False, True),
        (25.0, -127.0, True, False),
        (25.0, 200.0, True, False),
        (-40.0, -55.0, True, True),
        (80.0, 125.0, True, True),
    ],
)
def test_temperature_physical_range_table(dht22, ds18b20, dht_ok, ds_ok):
    cfg = load_motor_config()
    now = datetime.utcnow()
    dht_history = deque(maxlen=32)
    ds_history = deque(maxlen=32)

    dht_result = check_reading("dht22_temperature", dht22, now, dht_history, cfg)
    ds_result = check_reading("ds18b20", ds18b20, now, ds_history, cfg)

    assert dht_result[0] is dht_ok
    assert ds_result[0] is ds_ok


def test_one_hundred_random_in_range_temperature_readings():
    cfg = load_motor_config()
    now = datetime.utcnow()
    dht_history = deque(maxlen=32)
    ds_history = deque(maxlen=32)

    rng = random.Random(20261210)
    for index in range(100):
        dht22 = rng.uniform(-40.0, 80.0)
        ds18b20 = rng.uniform(-55.0, 125.0)
        timestamp = now + timedelta(seconds=index)

        dht_result = check_reading("dht22_temperature", dht22, timestamp, dht_history, cfg)
        ds_result = check_reading("ds18b20", ds18b20, timestamp, ds_history, cfg)

        assert dht_result[0] is True
        assert ds_result[0] is True


def test_repeated_in_range_temperature_readings_remain_valid():
    cfg = load_motor_config()
    now = datetime.utcnow()
    dht_history = deque(maxlen=32)
    ds_history = deque(maxlen=32)

    for index in range(6):
        timestamp = now + timedelta(seconds=index)
        assert check_reading("dht22_temperature", 25.0, timestamp, dht_history, cfg)[0] is True
        assert check_reading("ds18b20", 30.0, timestamp, ds_history, cfg)[0] is True
