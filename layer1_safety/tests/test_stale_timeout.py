"""Gap, stale and six-hour timeout tests (Â§9, Â§18.4)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from helpers import ts_after,  evaluation_for,  BASE_TS, feed, make_reading, open_alerts, to_utc_iso, ts_step


def _activate_ati_alert(engine, start=BASE_TS):
    timestamps = ts_step(start, 3)
    feed(engine, [make_reading(ts, ATI=43.0) for ts in timestamps])
    return timestamps


def _utc(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def test_short_gap_marks_active_alert_stale(engine):
    timestamps = _activate_ati_alert(engine)
    later = [ts_after(timestamps[-1], 7200), ts_after(timestamps[-1], 9000)]  # 2-hour gap
    result = engine.process_reading(make_reading(later[0], ATI=None))
    assert result.gap_detected
    alert = open_alerts(engine, "L1_ATI_HIGH")[0]
    assert alert["status"] == "STALE"
    assert alert["stale_reason"] == "data_gap"
    assert alert["stale_since"] == to_utc_iso(timestamps[-1])


def test_short_gap_then_abnormal_reading_resumes_same_alert(engine):
    timestamps = _activate_ati_alert(engine)
    later = [ts_after(timestamps[-1], 7200), ts_after(timestamps[-1], 9000)]
    engine.process_reading(make_reading(later[0], ATI=43.0))
    alert = open_alerts(engine, "L1_ATI_HIGH")[0]
    assert alert["status"] == "ACTIVE"
    assert alert["stale_since"] is None  # stale episode ended
    assert alert["started_at"] == to_utc_iso(timestamps[0])  # original start preserved


def test_short_gap_then_hysteresis_reading_resumes_same_alert(engine):
    timestamps = _activate_ati_alert(engine)
    later = [ts_after(timestamps[-1], 7200), ts_after(timestamps[-1], 9000)]
    engine.process_reading(make_reading(later[0], ATI=40.5))  # hysteresis band 39-42
    alert = open_alerts(engine, "L1_ATI_HIGH")[0]
    assert alert["status"] == "ACTIVE"
    assert alert["started_at"] == to_utc_iso(timestamps[0])


def test_short_gap_then_recovery_readings_close_same_alert(engine):
    timestamps = _activate_ati_alert(engine)
    later = [ts_after(timestamps[-1], 7200), ts_after(timestamps[-1], 8100), ts_after(timestamps[-1], 9000)]
    first = engine.process_reading(make_reading(later[0], ATI=30.0))
    assert evaluation_for(first, "L1_ATI_HIGH").transition == "recovery_progress"  # recovery 1/2 after resume
    second = engine.process_reading(make_reading(later[1], ATI=30.0))
    assert evaluation_for(second, "L1_ATI_HIGH").transition == "alert_closed"
    closed = [a for a in engine.all_alerts() if a["rule_id"] == "L1_ATI_HIGH"]
    assert closed[0]["status"] == "CLOSED"
    assert closed[0]["closure_reason"] == "recovered"
    assert closed[0]["alert_id"].startswith("L1-")


def test_gap_of_exactly_six_hours_closes_with_stale_timeout(engine):
    timestamps = _activate_ati_alert(engine)
    later = [ts_after(timestamps[-1], 21600)]  # exactly 21600s
    engine.process_reading(make_reading(later[0], ATI=None))
    closed = [a for a in engine.all_alerts() if a["rule_id"] == "L1_ATI_HIGH"][0]
    assert closed["status"] == "CLOSED"
    assert closed["closure_reason"] == "stale_timeout"
    assert closed["closed_at"] == to_utc_iso(later[0])


def test_gap_longer_than_six_hours_closes_with_stale_timeout(engine):
    timestamps = _activate_ati_alert(engine)
    later = [ts_after(timestamps[-1], 21600 + 900)]
    engine.process_reading(make_reading(later[0], ATI=None))
    closed = [a for a in engine.all_alerts() if a["rule_id"] == "L1_ATI_HIGH"][0]
    assert closed["closure_reason"] == "stale_timeout"


def test_post_timeout_reading_begins_new_candidate(engine):
    timestamps = _activate_ati_alert(engine)
    first_alert_id = open_alerts(engine, "L1_ATI_HIGH")[0]["alert_id"]
    later = [ts_after(timestamps[-1], 21600)]
    engine.process_reading(make_reading(later[0], ATI=None))  # closes via timeout
    result = engine.process_reading(make_reading(ts_step(later[0], 2)[1], ATI=43.0))
    evaluation = evaluation_for(result, "L1_ATI_HIGH")
    assert evaluation.transition == "candidate_started"
    assert engine.list_alerts(status="ACTIVE") == []
    # A fresh alert needs two further consecutive activation readings.
    feed(engine, [make_reading(ts, ATI=43.0) for ts in ts_step(later[0], 4)[2:4]])
    alerts = open_alerts(engine, "L1_ATI_HIGH")
    assert len(alerts) == 1
    assert alerts[0]["alert_id"] != first_alert_id
    old = [a for a in engine.all_alerts() if a["alert_id"] == first_alert_id][0]
    assert old["closure_reason"] == "stale_timeout"


def test_stale_critical_alert_retains_severity_on_resume(engine):
    timestamps = ts_step(BASE_TS, 3)
    feed(engine, [make_reading(ts, OTI=50.0, OTI_ATI_DIFF=5.0) for ts in timestamps])
    alert = open_alerts(engine, "L1_OTI_WARNING")[0]
    assert alert["current_severity"] == "critical"
    later = [ts_after(timestamps[-1], 7200)]
    engine.process_reading(make_reading(later[0], OTI=None, OTI_ATI_DIFF=5.0))
    assert open_alerts(engine, "L1_OTI_WARNING")[0]["status"] == "STALE"
    engine.process_reading(make_reading(ts_step(later[0], 2)[1], OTI=51.0, OTI_ATI_DIFF=5.0))
    resumed = open_alerts(engine, "L1_OTI_WARNING")[0]
    assert resumed["status"] == "ACTIVE"
    assert resumed["alert_id"] == alert["alert_id"]
    assert resumed["current_severity"] == "critical"  # never silently downgraded
    assert resumed["initial_severity"] == "critical"


def test_additional_missing_readings_do_not_reset_stale_since(engine):
    timestamps = _activate_ati_alert(engine)
    later = [ts_after(timestamps[-1], 7200)]
    engine.process_reading(make_reading(later[0], ATI=None))
    stale_since = open_alerts(engine, "L1_ATI_HIGH")[0]["stale_since"]
    feed(engine, [make_reading(ts, ATI=None) for ts in ts_step(later[0], 2)[1:]])
    assert open_alerts(engine, "L1_ATI_HIGH")[0]["stale_since"] == stale_since


def test_background_sweeper_handles_silent_device(engine):
    timestamps = _activate_ati_alert(engine)
    last = _utc(timestamps[-1])
    actions = engine.run_stale_sweeper(now_utc=last + timedelta(hours=1))
    assert any(action["event_type"] == "marked_stale" for action in actions)
    alert = open_alerts(engine, "L1_ATI_HIGH")[0]
    assert alert["status"] == "STALE"
    assert alert["stale_since"] == to_utc_iso(timestamps[-1])
    actions = engine.run_stale_sweeper(now_utc=last + timedelta(hours=7))
    assert any(action.get("closure_reason") == "stale_timeout" for action in actions)
    assert open_alerts(engine, "L1_ATI_HIGH") == []


def test_replay_end_of_stream_does_not_invent_readings(engine):
    timestamps = _activate_ati_alert(engine)
    later = [ts_after(timestamps[-1], 7200)]
    engine.process_reading(make_reading(later[0], ATI=None))
    alert_before = open_alerts(engine, "L1_ATI_HIGH")[0]
    # Replay end before the timeout: alert must remain STALE.
    last_valid_utc = datetime.fromisoformat(to_utc_iso(timestamps[-1]))
    engine.finalize_replay(end_utc=last_valid_utc + timedelta(hours=1))
    assert open_alerts(engine, "L1_ATI_HIGH")[0]["status"] == "STALE"
    assert open_alerts(engine, "L1_ATI_HIGH")[0]["alert_id"] == alert_before["alert_id"]
    # Replay end after the timeout: deterministic closure from source timeline.
    engine.finalize_replay(end_utc=last_valid_utc + timedelta(hours=7))
    closed = [a for a in engine.all_alerts() if a["rule_id"] == "L1_ATI_HIGH"][0]
    assert closed["status"] == "CLOSED"
    assert closed["closure_reason"] == "stale_timeout"
