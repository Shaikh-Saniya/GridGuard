"""Multi-device isolation and duplicate-handling tests (§4, §7, §18.7)."""

from __future__ import annotations

from helpers import ts_after,  BASE_TS, feed, make_reading, open_alerts, ts_step


def test_two_devices_have_independent_counters(engine):
    timestamps = ts_step(BASE_TS, 3)
    feed(engine, [make_reading(ts, device="A", CURRENT_AGG=150.0) for ts in timestamps[:2]])
    feed(engine, [make_reading(ts, device="B", CURRENT_AGG=150.0) for ts in timestamps])
    assert open_alerts(engine, "L1_CURRENT_HIGH", device="A") == []
    assert len(open_alerts(engine, "L1_CURRENT_HIGH", device="B")) == 1


def test_gap_on_one_device_does_not_affect_another(engine):
    timestamps = ts_step(BASE_TS, 3)
    feed(engine, [make_reading(ts, device="A", CURRENT_AGG=150.0) for ts in timestamps])
    feed(engine, [make_reading(ts, device="B", CURRENT_AGG=150.0) for ts in timestamps])
    # 2-hour gap on device A only.
    later = [ts_after(timestamps[-1], 7200)]
    result = engine.process_reading(make_reading(later[0], device="A", CURRENT_AGG=None))
    assert result.gap_detected
    assert open_alerts(engine, "L1_CURRENT_HIGH", device="A")[0]["status"] == "STALE"
    assert open_alerts(engine, "L1_CURRENT_HIGH", device="B")[0]["status"] == "ACTIVE"


def test_identical_retries_never_create_duplicate_alerts(engine):
    timestamps = ts_step(BASE_TS, 3)
    feed(engine, [make_reading(ts, device="A", CURRENT_AGG=150.0) for ts in timestamps])
    duplicate = engine.process_reading(make_reading(timestamps[-1], device="A", CURRENT_AGG=150.0))
    assert duplicate.status == "duplicate_ignored"
    assert len(open_alerts(engine, "L1_CURRENT_HIGH", device="A")) == 1


def test_conflicting_duplicate_does_not_mutate_state(engine):
    timestamps = ts_step(BASE_TS, 3)
    feed(engine, [make_reading(ts, device="A", CURRENT_AGG=150.0) for ts in timestamps])
    alerts_before = len(engine.all_alerts())
    conflict = engine.process_reading(make_reading(timestamps[-1], device="A", CURRENT_AGG=999.0))
    assert conflict.http_status == 409
    assert len(engine.all_alerts()) == alerts_before


def test_device_health_is_reported_per_device(engine):
    feed(engine, [make_reading(ts, device="A") for ts in ts_step(BASE_TS, 2)])
    feed(engine, [make_reading(ts, device="B", CURRENT_AGG=150.0) for ts in ts_step(BASE_TS, 1)])
    assert engine.device_health("A") is not None
    assert engine.device_health("B") is not None
    assert engine.device_health("UNKNOWN") is None
    health = engine.health()
    assert set(health["devices"]) == {"A", "B"}
    assert health["status"] == "HEALTHY"
