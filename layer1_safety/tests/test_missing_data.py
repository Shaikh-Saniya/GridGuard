"""Missing and invalid parameter handling tests (Â§10, Â§18.5)."""

from __future__ import annotations

from helpers import evaluation_for,  BASE_TS, feed, make_reading, open_alerts, ts_step, to_utc_iso


def test_missing_parameter_does_not_block_other_rules(engine):
    timestamps = ts_step(BASE_TS, 3)
    results = feed(
        engine,
        [make_reading(ts, OTI=None, CURRENT_AGG=150.0) for ts in timestamps],
    )
    assert all(result.parameter_quality["OTI"] == "MISSING" for result in results)
    assert open_alerts(engine, "L1_CURRENT_HIGH")
    oti_evaluation = evaluation_for(results[-1], "L1_OTI_WARNING")
    assert oti_evaluation.rule_id == "L1_OTI_WARNING"
    assert oti_evaluation.transition == "missing_parameter"


def test_missing_values_never_become_zero(engine):
    result = engine.process_reading(make_reading(BASE_TS, OTI=None))
    oti_evaluation = [e for e in result.evaluations if e.rule_id == "L1_OTI_WARNING"][0]
    assert oti_evaluation.value is None
    assert oti_evaluation.quality == "MISSING"
    assert result.parameter_quality["OTI"] == "MISSING"


def test_missing_value_resets_candidate_counter(engine):
    timestamps = ts_step(BASE_TS, 6)
    feed(engine, [make_reading(ts, ATI=43.0) for ts in timestamps[:2]])
    feed(engine, [make_reading(timestamps[2], ATI=None)])
    feed(engine, [make_reading(ts, ATI=43.0) for ts in timestamps[3:5]])
    assert open_alerts(engine, "L1_ATI_HIGH") == []
    feed(engine, [make_reading(timestamps[5], ATI=43.0)])
    assert len(open_alerts(engine, "L1_ATI_HIGH")) == 1


def test_missing_value_does_not_increment_recovery_counter(engine):
    timestamps = ts_step(BASE_TS, 6)
    feed(engine, [make_reading(ts, ATI=43.0) for ts in timestamps[:3]])
    missing = engine.process_reading(make_reading(timestamps[3], ATI=None))
    evaluation = evaluation_for(missing, "L1_ATI_HIGH")
    assert evaluation.transition == "missing_parameter"
    assert evaluation.new_state == "ACTIVE"  # alert preserved, not recovering
    assert open_alerts(engine, "L1_ATI_HIGH")[0]["status"] == "ACTIVE"
    feed(engine, [make_reading(ts, ATI=30.0) for ts in timestamps[4:]])
    closed = [a for a in engine.all_alerts() if a["rule_id"] == "L1_ATI_HIGH" and a["status"] == "CLOSED"]
    assert len(closed) == 1 and closed[0]["closure_reason"] == "recovered"


def test_four_consecutive_missing_mark_alert_stale(engine):
    timestamps = ts_step(BASE_TS, 7)
    feed(engine, [make_reading(ts, ATI=43.0) for ts in timestamps[:3]])
    last_valid = timestamps[2]
    results = feed(engine, [make_reading(ts, ATI=None) for ts in timestamps[3:7]])
    alert = open_alerts(engine, "L1_ATI_HIGH")[0]
    assert alert["status"] == "STALE"
    assert alert["stale_reason"] == "parameter_unavailable"
    assert alert["stale_since"] == to_utc_iso(last_valid)
    # stale_since must be the last valid reading time, never the discovery time.
    assert alert["stale_since"] != to_utc_iso(timestamps[6])
    assert evaluation_for(results[-1], "L1_ATI_HIGH").quality == "MISSING"


def test_valid_reading_resets_missing_counter(engine):
    timestamps = ts_step(BASE_TS, 4)
    feed(engine, [make_reading(ts, ATI=None) for ts in timestamps[:2]])
    engine.process_reading(make_reading(timestamps[2], ATI=30.0))
    health = engine.device_health("T1")
    assert health["missing_counts"]["ATI"] == 0


def test_derived_difference_conflict_marks_parameter_invalid(engine):
    result = engine.process_reading(
        make_reading(BASE_TS, ATI=30.0, OTI=36.0, OTI_ATI_DIFF=10.0, keep_diff_consistent=False)
    )
    assert result.parameter_quality["OTI_ATI_DIFF"] == "INVALID"
    diff_evaluation = [e for e in result.evaluations if e.rule_id == "L1_DIFF_HIGH"][0]
    assert diff_evaluation.transition == "parameter_invalid"
    # Other valid parameters are still evaluated.
    assert any(e.rule_id == "L1_CURRENT_HIGH" for e in result.evaluations)


def test_missing_ati_or_oti_makes_difference_unknown(engine):
    result = engine.process_reading(
        make_reading(BASE_TS, ATI=None, OTI=36.0, OTI_ATI_DIFF=6.0, keep_diff_consistent=False)
    )
    assert result.parameter_quality["OTI_ATI_DIFF"] == "UNKNOWN"
    diff_evaluation = [e for e in result.evaluations if e.rule_id == "L1_DIFF_HIGH"][0]
    assert diff_evaluation.transition == "derived_diff_unknown"
