"""Work 1 — severity-history append-only behaviour and critical episode counting."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from helpers import BASE_TS, feed, make_reading, ts_step

from layer1_safety.engine.safety_engine import SafetyEngine
from layer1_safety.models.rule import RuleSet

CONFIG = "layer1_safety/config"


def _engine() -> SafetyEngine:
    return SafetyEngine(RuleSet.load(CONFIG))


def _oti(engine, values, start=BASE_TS, device="T1", diff=5.0):
    timestamps = ts_step(start, len(values))
    feed(engine, [make_reading(ts, device=device, OTI=v, OTI_ATI_DIFF=diff) for ts, v in zip(timestamps, values)])
    return timestamps


def test_direct_critical_creation_counts_one_episode():
    engine = _engine()
    _oti(engine, [50.0, 51.0, 50.0])
    alert = engine.list_alerts(status="ACTIVE")[0]
    assert alert["critical_episode_count"] == 1
    assert alert["max_severity"] == "critical"
    assert alert["severity_history"][0]["severity"] == "critical"
    assert len(alert["severity_history"]) == 1


def test_warning_to_critical_counts_one_episode():
    engine = _engine()
    _oti(engine, [46.0, 47.0, 46.0, 50.0, 51.0, 50.0])
    alert = engine.all_alerts()[0]
    assert alert["initial_severity"] == "warning"
    assert alert["critical_episode_count"] == 1
    assert [entry["severity"] for entry in alert["severity_history"]] == ["warning", "critical"]
    assert alert["max_severity"] == "critical"


def test_critical_warning_critical_counts_two_episodes():
    engine = _engine()
    # 3x>=50 CRITICAL; 2x<=47 downgrade; 3x>=50 escalate again.
    _oti(engine, [50.0, 51.0, 50.0, 47.0, 46.0, 50.0, 51.0, 50.0])
    alert = engine.all_alerts()[0]
    assert alert["critical_episode_count"] == 2
    assert [entry["severity"] for entry in alert["severity_history"]] == [
        "critical", "warning", "critical",
    ]
    assert alert["max_severity"] == "critical"


def test_severity_history_is_append_only():
    engine = _engine()
    _oti(engine, [50.0, 51.0, 50.0, 47.0, 46.0])
    alert = engine.all_alerts()[0]
    before = [dict(entry) for entry in alert["severity_history"]]
    engine.process_reading(make_reading(ts_step(BASE_TS, 20)[-1], OTI=48.0, OTI_ATI_DIFF=5.0))
    after = engine.all_alerts()[0]["severity_history"]
    assert after[: len(before)] == before  # earlier transitions never deleted/rewritten
    assert len(after) >= len(before)


def test_stale_resume_does_not_create_episode():
    engine = _engine()
    timestamps = _oti(engine, [50.0, 51.0, 50.0])
    from helpers import ts_after
    engine.process_reading(make_reading(ts_after(timestamps[-1], 7200), OTI=None, OTI_ATI_DIFF=5.0))
    alert = engine.list_alerts(status="STALE")[0]
    assert alert["status"] == "STALE"
    assert alert["critical_episode_count"] == 1  # unchanged by staleness
    history_len = len(alert["severity_history"])
    engine.process_reading(make_reading(ts_after(timestamps[-1], 8100), OTI=52.0, OTI_ATI_DIFF=5.0))
    resumed = engine.list_alerts(status="ACTIVE")[0]
    assert resumed["current_severity"] == "critical"
    assert resumed["critical_episode_count"] == 1  # resume is not a new episode
    assert len(resumed["severity_history"]) == history_len  # no new severity transition


def test_duplicate_reading_does_not_double_count():
    engine = _engine()
    timestamps = ts_step(BASE_TS, 6)
    readings = [make_reading(ts, OTI=v, OTI_ATI_DIFF=5.0) for ts, v in
                zip(timestamps, [46.0, 47.0, 46.0, 50.0, 51.0, 50.0])]
    feed(engine, readings)
    count = engine.all_alerts()[0]["critical_episode_count"]
    feed(engine, [readings[-1]])  # identical duplicate replay
    assert engine.all_alerts()[0]["critical_episode_count"] == count


def test_persistence_retry_does_not_double_count():
    """A persistence failure + retry re-stores state; it never re-evaluates rules."""

    class FailingThenOkPersistence:
        def __init__(self):
            self.calls = 0
            self.persisted = []

        def persist_reading(self, reading, runtime, *, configuration_version):
            import sqlite3

            self.calls += 1
            if self.calls == 1:
                raise sqlite3.OperationalError("simulated transient write failure")
            self.persisted.append(reading.timestamp_utc.isoformat())

        def record_pending_write(self, **kwargs):
            return 1

        def load_pending_write(self, device_id):
            return None

        def resolve_pending_write(self, pending_id):
            pass

        def load_runtime_snapshot(self, rule_set):
            return {"configuration_version": rule_set.configuration_version, "devices": {}}

        def record_configuration(self, rule_set):
            pass

        def append_audit(self, entry):
            pass

    persistence = FailingThenOkPersistence()
    engine = SafetyEngine(
        RuleSet.load(CONFIG),
        persistence=persistence,
        retry_manager=__import__("layer1_safety.persistence.retry_manager", fromlist=["RetryManager"]).RetryManager(
            max_attempts=2, base_delay=0.001, max_delay=0.002
        ),
    )
    timestamps = _oti(engine, [50.0, 51.0, 50.0, 47.0, 46.0, 50.0, 51.0, 50.0])
    alert = engine.all_alerts()[0]
    assert alert["critical_episode_count"] == 2  # C -> W -> C

    # A retried persist of the last reading (same identity) re-stores state
    # without re-evaluating: the episode count must not change.
    from helpers import make_reading
    raw = make_reading(timestamps[-1], OTI=50.0, OTI_ATI_DIFF=5.0)
    parsed = engine.__class__  # noqa: F841 - engine evaluates via process_reading only
    from layer1_safety.engine.validator import validate_payload
    reading = validate_payload(raw, engine.settings)
    assert engine._persist_reading(raw, reading, engine.runtimes["T1"]) is True
    assert persistence.calls >= 2
    assert engine.all_alerts()[0]["critical_episode_count"] == 2
    assert len(engine.all_alerts()[0]["severity_history"]) == 3  # append-only, unchanged count


def test_restart_restores_severity_history(tmp_path):
    rule_set = RuleSet.load(CONFIG)
    from layer1_safety.persistence.repositories import SQLitePersistence
    from layer1_safety.persistence.retry_manager import RetryManager

    db = tmp_path / "sev.db"
    engine = SafetyEngine(
        rule_set,
        persistence=SQLitePersistence(db),
        retry_manager=RetryManager(max_attempts=2, base_delay=0.001, max_delay=0.002),
    )
    _oti(engine, [46.0, 47.0, 46.0, 50.0, 51.0, 50.0])
    original = engine.all_alerts()[0]
    engine2 = SafetyEngine(
        rule_set,
        persistence=SQLitePersistence(db),
        retry_manager=RetryManager(max_attempts=2, base_delay=0.001, max_delay=0.002),
    )
    restored = engine2.all_alerts()[0]
    assert restored["critical_episode_count"] == original["critical_episode_count"] == 1
    assert restored["severity_history"] == original["severity_history"]
    assert restored["max_severity"] == original["max_severity"] == "critical"


def test_multi_device_independent_episode_counts():
    engine = _engine()
    timestamps = ts_step(BASE_TS, 12)
    values = [46.0, 47.0, 46.0, 50.0, 51.0, 50.0, 47.0, 46.0, 50.0, 51.0, 50.0, 47.0]
    for ts, v in zip(timestamps, values):
        engine.process_reading(make_reading(ts, device="A", OTI=v, OTI_ATI_DIFF=5.0))
    for ts, v in zip(timestamps[:3], [50.0, 51.0, 50.0]):
        engine.process_reading(make_reading(ts, device="B", OTI=v, OTI_ATI_DIFF=5.0))
    by_device = {alert["device_id"]: alert for alert in engine.all_alerts()}
    assert by_device["A"]["critical_episode_count"] == 2
    assert by_device["B"]["critical_episode_count"] == 1


def test_severity_changed_at_tracks_latest_transition():
    from helpers import to_utc_iso

    engine = _engine()
    timestamps = _oti(engine, [50.0, 51.0, 50.0, 47.0, 46.0])
    alert = engine.all_alerts()[0]
    assert alert["severity_changed_at"] is not None
    assert alert["severity_changed_at"] == to_utc_iso(timestamps[4])  # downgrade reading (UTC)
    assert alert["current_severity"] == "warning"
