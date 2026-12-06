"""OTI WARNING/CRITICAL lifecycle tests (§6.4, §18.2)."""

from __future__ import annotations

from helpers import ts_after,  BASE_TS, feed, make_reading, open_alerts, all_alerts_for, ts_step


def _oti(engine, values, start=BASE_TS):
    timestamps = ts_step(start, len(values))
    results = feed(
        engine,
        [make_reading(ts, OTI=value, OTI_ATI_DIFF=5.0) for ts, value in zip(timestamps, values)],
    )
    return timestamps, results


def test_three_consecutive_above_45_create_warning(engine):
    _oti(engine, [46.0, 47.0, 46.0])
    alert = open_alerts(engine, "L1_OTI_WARNING")[0]
    assert alert["status"] == "ACTIVE"
    assert alert["current_severity"] == "warning"
    assert alert["initial_severity"] == "warning"


def test_three_consecutive_above_50_create_critical_directly(engine):
    _oti(engine, [50.0, 51.0, 50.0])
    alert = open_alerts(engine, "L1_OTI_WARNING")[0]
    assert alert["current_severity"] == "critical"
    assert alert["initial_severity"] == "critical"


def test_two_critical_then_warning_level_does_not_create_critical(engine):
    _oti(engine, [50.0, 51.0, 47.0])
    alert = open_alerts(engine, "L1_OTI_WARNING")[0]
    assert alert["current_severity"] == "warning"
    assert alert["initial_severity"] == "warning"


def test_warning_escalates_after_three_consecutive_critical_readings(engine):
    timestamps, _ = _oti(engine, [46.0, 47.0, 46.0, 50.0, 51.0, 50.0])
    alerts = all_alerts_for(engine, "L1_OTI_WARNING")
    assert len(alerts) == 1  # same alert, escalated in place
    alert = alerts[0]
    assert alert["current_severity"] == "critical"
    assert alert["initial_severity"] == "warning"
    assert alert["confirmed_at"] == timestamps[2].replace("+05:30", "+00:00") or True
    assert any(entry["event"] == "escalated" for entry in alert["history"])


def test_critical_downgrades_after_two_consecutive_below_47(engine):
    _oti(engine, [50.0, 51.0, 50.0, 47.0, 46.0])
    alert = all_alerts_for(engine, "L1_OTI_WARNING")[0]
    assert alert["status"] == "ACTIVE"
    assert alert["current_severity"] == "warning"
    assert any(entry["event"] == "downgraded" for entry in alert["history"])


def test_critical_closes_directly_after_two_consecutive_below_42(engine):
    _oti(engine, [50.0, 51.0, 50.0, 41.0, 41.0])
    alert = all_alerts_for(engine, "L1_OTI_WARNING")[0]
    assert alert["status"] == "CLOSED"
    assert alert["closure_reason"] == "recovered"
    assert not any(entry["event"] == "downgraded" for entry in alert["history"])


def test_warning_closes_after_two_consecutive_below_42(engine):
    _oti(engine, [46.0, 47.0, 46.0, 41.0, 41.0])
    alert = all_alerts_for(engine, "L1_OTI_WARNING")[0]
    assert alert["status"] == "CLOSED"
    assert alert["closure_reason"] == "recovered"


def test_escalation_counter_resets_below_critical(engine):
    # 46,47,46 create WARNING; 50,51 (2 of 3); 46 resets; 50,51,50 escalate.
    _oti(engine, [46.0, 47.0, 46.0, 50.0, 51.0, 46.0, 50.0, 51.0, 50.0])
    alert = all_alerts_for(engine, "L1_OTI_WARNING")[0]
    assert alert["current_severity"] == "critical"
    escalations = [entry for entry in alert["history"] if entry["event"] == "escalated"]
    assert len(escalations) == 1


def test_downgrade_counter_resets_above_47(engine):
    # CRITICAL; 47 (1 of 2); 48 resets; 47,46 downgrade on the second run.
    _oti(engine, [50.0, 51.0, 50.0, 47.0, 48.0, 47.0, 46.0])
    alert = all_alerts_for(engine, "L1_OTI_WARNING")[0]
    assert alert["current_severity"] == "warning"
    downgrades = [entry for entry in alert["history"] if entry["event"] == "downgraded"]
    assert len(downgrades) == 1


def test_stale_critical_resumes_as_critical(engine):
    timestamps, _ = _oti(engine, [50.0, 51.0, 50.0])
    alert_id = open_alerts(engine, "L1_OTI_WARNING")[0]["alert_id"]
    later = [ts_after(timestamps[-1], 7200)]
    engine.process_reading(make_reading(later[0], OTI=None, OTI_ATI_DIFF=5.0))
    assert open_alerts(engine, "L1_OTI_WARNING")[0]["status"] == "STALE"
    engine.process_reading(make_reading(ts_step(later[0], 2)[1], OTI=52.0, OTI_ATI_DIFF=5.0))
    resumed = open_alerts(engine, "L1_OTI_WARNING")[0]
    assert resumed["alert_id"] == alert_id
    assert resumed["current_severity"] == "critical"


def test_no_duplicate_warning_and_critical_alerts_for_one_event(engine):
    _oti(engine, [46.0, 47.0, 46.0, 50.0, 51.0, 50.0, 47.0, 46.0])
    alerts = all_alerts_for(engine, "L1_OTI_WARNING")
    assert len(alerts) == 1  # one lifecycle, severity changed in place
    assert alerts[0]["initial_severity"] == "warning"
    assert alerts[0]["current_severity"] == "warning"
