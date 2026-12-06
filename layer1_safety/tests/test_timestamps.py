"""Timestamp, interval, duplicate and timezone tests (§8, §18.3)."""

from __future__ import annotations

import math

from helpers import BASE_TS, feed, make_reading, to_utc_iso, ts_step


def test_interval_839_seconds_rejected(engine):
    feed(engine, [make_reading("2019-07-04T17:15:00")])
    result = engine.process_reading(make_reading("2019-07-04T17:28:59"))
    assert result.http_status == 409
    assert result.error_code == "irregular_interval"


def test_interval_840_seconds_accepted(engine):
    feed(engine, [make_reading("2019-07-04T17:15:00")])
    result = engine.process_reading(make_reading("2019-07-04T17:29:00"))
    assert result.status == "accepted"
    assert not result.gap_detected


def test_interval_900_seconds_accepted(engine):
    feed(engine, [make_reading("2019-07-04T17:15:00")])
    result = engine.process_reading(make_reading("2019-07-04T17:30:00"))
    assert result.status == "accepted"
    assert not result.gap_detected


def test_interval_960_seconds_accepted(engine):
    feed(engine, [make_reading("2019-07-04T17:15:00")])
    result = engine.process_reading(make_reading("2019-07-04T17:31:00"))
    assert result.status == "accepted"
    assert not result.gap_detected


def test_interval_961_seconds_is_gap(engine):
    feed(engine, [make_reading("2019-07-04T17:15:00")])
    result = engine.process_reading(make_reading("2019-07-04T17:31:01"))
    assert result.status == "accepted"
    assert result.gap_detected
    assert result.gap_seconds == 961.0


def test_identical_duplicate_is_ignored(engine):
    timestamps = ts_step(BASE_TS, 4)
    feed(engine, [make_reading(ts, CURRENT_AGG=150.0) for ts in timestamps[:3]])
    before = len(engine.all_alerts())
    result = engine.process_reading(make_reading(timestamps[2], CURRENT_AGG=150.0))
    assert result.status == "duplicate_ignored"
    assert result.http_status == 200
    assert result.duplicate_ignored
    assert len(engine.all_alerts()) == before


def test_identical_duplicate_does_not_advance_alert_state(engine):
    timestamps = ts_step(BASE_TS, 3)
    feed(engine, [make_reading(ts, CURRENT_AGG=150.0) for ts in timestamps[:1]])
    duplicate = engine.process_reading(make_reading(timestamps[0], CURRENT_AGG=150.0))
    assert duplicate.status == "duplicate_ignored"
    feed(engine, [make_reading(ts, CURRENT_AGG=150.0) for ts in timestamps[1:]])
    alerts = engine.list_alerts(status="ACTIVE")
    assert len(alerts) == 1
    # The duplicate did not consume an activation slot: confirmation happened
    # on the third distinct reading, not earlier.
    assert alerts[0]["confirmed_at"] == to_utc_iso(timestamps[2])


def test_conflicting_duplicate_rejected(engine):
    timestamps = ts_step(BASE_TS, 3)
    feed(engine, [make_reading(ts, CURRENT_AGG=150.0) for ts in timestamps[:2]])
    result = engine.process_reading(make_reading(timestamps[1], CURRENT_AGG=180.0))
    assert result.http_status == 409
    assert result.error_code == "conflicting_duplicate"
    # State was not mutated: the candidate is still at count 2.
    health = engine.device_health("T1")
    assert health["rule_states"]["L1_CURRENT_HIGH"]["candidate_count"] == 2


def test_out_of_order_reading_rejected(engine):
    # An older timestamp that was never seen before (not a duplicate).
    feed(engine, [make_reading("2019-07-04T17:15:00"), make_reading("2019-07-04T17:45:00")])
    result = engine.process_reading(make_reading("2019-07-04T17:30:00"))
    assert result.http_status == 409
    assert result.error_code == "out_of_order_reading"


def test_naive_timestamp_uses_configured_timezone(engine):
    result = engine.process_reading(make_reading("2019-07-04T17:15:00"))
    assert result.timestamp_utc == to_utc_iso("2019-07-04T17:15:00")
    assert result.timestamp_utc == "2019-07-04T11:45:00+00:00"


def test_explicit_matching_offset_respected(engine):
    result = engine.process_reading(make_reading("2019-07-04T17:15:00+05:30"))
    assert result.status == "accepted"
    assert result.timestamp_utc == "2019-07-04T11:45:00+00:00"
    assert not result.timezone_offset_mismatch


def test_explicit_conflicting_offset_is_flagged_not_reinterpreted(engine):
    result = engine.process_reading(make_reading("2019-07-04T17:15:00+00:00"))
    assert result.status == "accepted"
    # The supplied offset is respected: UTC equals the supplied instant.
    assert result.timestamp_utc == "2019-07-04T17:15:00+00:00"
    assert result.timezone_offset_mismatch
    assert any("offset" in note for note in result.notes)


def test_invalid_timestamp_rejected(engine):
    result = engine.process_reading(make_reading("not-a-timestamp"))
    assert result.http_status == 422
    assert result.error_code == "invalid_timestamp"


def test_missing_device_id_rejected(engine):
    raw = make_reading(BASE_TS)
    raw["device_id"] = ""
    result = engine.process_reading(raw)
    assert result.http_status == 422
    assert result.error_code == "invalid_device_id"


def test_non_finite_value_rejected(engine):
    result = engine.process_reading(make_reading(BASE_TS, ATI=float("nan")))
    assert result.http_status == 422
    assert result.error_code == "non_finite_value"


def test_boolean_value_rejected(engine):
    result = engine.process_reading(make_reading(BASE_TS, ATI=True))
    assert result.http_status == 422
    assert result.error_code == "invalid_parameter_value"


def test_non_dict_payload_rejected(engine):
    result = engine.process_reading(["not", "a", "dict"])
    assert result.http_status == 422
    assert result.error_code == "invalid_payload"
