"""State-machine transition tests (Â§7, Â§18.1 counter resets)."""

from __future__ import annotations

from helpers import evaluation_for,  BASE_TS, feed, make_reading, open_alerts, ts_step, to_utc_iso


def _current_readings(timestamps, value):
    return [make_reading(ts, CURRENT_AGG=value) for ts in timestamps]


def test_candidate_resets_on_valid_non_activation(engine):
    timestamps = ts_step(BASE_TS, 3)
    feed(engine, _current_readings(timestamps[:2], 150.0))
    result = engine.process_reading(make_reading(timestamps[2], CURRENT_AGG=140.0))
    evaluation = evaluation_for(result, "L1_CURRENT_HIGH")
    assert evaluation.transition == "candidate_reset"
    assert evaluation.new_state == "NORMAL"
    assert engine.device_health("T1")["rule_states"]["L1_CURRENT_HIGH"]["candidate_count"] == 0


def test_recovery_interruption_returns_alert_to_active(engine):
    timestamps = ts_step(BASE_TS, 5)
    feed(engine, _current_readings(timestamps[:3], 150.0))
    feed(engine, [make_reading(timestamps[3], CURRENT_AGG=130.0)])  # recovery 1/2
    result = engine.process_reading(make_reading(timestamps[4], CURRENT_AGG=160.0))
    evaluation = evaluation_for(result, "L1_CURRENT_HIGH")
    assert evaluation.transition == "recovery_reset"
    assert evaluation.new_state == "ACTIVE"
    alerts = open_alerts(engine, "L1_CURRENT_HIGH")
    assert len(alerts) == 1 and alerts[0]["status"] == "ACTIVE"


def test_hysteresis_band_does_not_recover(engine):
    timestamps = ts_step(BASE_TS, 5)
    feed(engine, _current_readings(timestamps[:3], 150.0))
    result = engine.process_reading(make_reading(timestamps[3], CURRENT_AGG=140.0))
    assert evaluation_for(result, "L1_CURRENT_HIGH").transition == "hysteresis_hold"
    assert open_alerts(engine, "L1_CURRENT_HIGH")[0]["status"] == "ACTIVE"


def test_candidate_counters_never_carry_across_gap(engine):
    # ts_step with 2-hour spacing creates a 961s+ gap after the first block.
    block_one = ts_step(BASE_TS, 2)
    block_two = ts_step("2019-07-04T19:15:00", 3)
    feed(engine, _current_readings(block_one, 150.0))
    first_after_gap = engine.process_reading(make_reading(block_two[0], CURRENT_AGG=150.0))
    assert first_after_gap.gap_detected  # gap between blocks
    feed(engine, _current_readings(block_two[1:2], 150.0))
    assert open_alerts(engine, "L1_CURRENT_HIGH") == []
    engine.process_reading(make_reading(block_two[2], CURRENT_AGG=150.0))
    alerts = open_alerts(engine, "L1_CURRENT_HIGH")
    assert len(alerts) == 1
    # Candidate restarted after the gap: started_at is the first post-gap reading.
    assert alerts[0]["started_at"] == to_utc_iso(block_two[0])


def test_recovery_counter_does_not_carry_across_gap(engine):
    activation = ts_step(BASE_TS, 3)
    feed(engine, _current_readings(activation, 150.0))
    # 2-hour gap while the alert is ACTIVE.
    after_gap = ts_step("2019-07-04T19:45:00", 2)
    first = engine.process_reading(make_reading(after_gap[0], CURRENT_AGG=130.0))
    assert first.gap_detected
    assert evaluation_for(first, "L1_CURRENT_HIGH").transition == "recovery_progress"  # recovery count 1
    assert open_alerts(engine, "L1_CURRENT_HIGH")[0]["status"] == "ACTIVE"
    second = engine.process_reading(make_reading(after_gap[1], CURRENT_AGG=130.0))
    assert evaluation_for(second, "L1_CURRENT_HIGH").transition == "alert_closed"
    assert open_alerts(engine, "L1_CURRENT_HIGH") == []


def test_candidate_progress_transitions(engine):
    timestamps = ts_step(BASE_TS, 2)
    first = engine.process_reading(make_reading(timestamps[0], CURRENT_AGG=150.0))
    second = engine.process_reading(make_reading(timestamps[1], CURRENT_AGG=150.0))
    assert evaluation_for(first, "L1_CURRENT_HIGH").transition == "candidate_started"
    assert evaluation_for(second, "L1_CURRENT_HIGH").transition == "candidate_progress"
