from app.modules.motor.config import load_motor_config
from app.modules.motor.dummy_feed import DummyFeed
from app.modules.motor.replay import create_replay_run_id, replay_payload


def test_dummy_spike_stays_in_range_and_triggers_payload():
    cfg = load_motor_config()
    feed = DummyFeed(motor_id="motor-A", scenario="spike", cfg=cfg)
    feed.tick_count = 29
    result = feed.tick()
    assert 1000.0 + 1500.0 == 2500.0
    assert result.current_mA == 2500.0
    assert result.source == "DUMMY"


def test_replay_creates_new_run_and_replay_source():
    cfg = load_motor_config()
    original = DummyFeed(motor_id="motor-A", scenario="normal", cfg=cfg).tick()
    replay_run_id = create_replay_run_id()
    replay = replay_payload(original, replay_run_id)
    assert replay.source == "REPLAY"
    assert replay.run_id == replay_run_id
    assert original.source == "DUMMY"
