"""Persistence, retry, MONITORING_FAILED and reconciliation tests (§11, §18.6)."""

from __future__ import annotations

import sqlite3

import pytest

from helpers import BASE_TS, feed, make_reading, open_alerts, ts_step

from layer1_safety.engine.safety_engine import SafetyEngine
from layer1_safety.models.rule import RuleSet
from layer1_safety.persistence.retry_manager import RetryManager


class FlakyPersistence:
    """In-memory persistence stub that fails a configured number of times."""

    def __init__(self, fail_times: int = 0):
        self.fail_times = fail_times
        self.calls = 0
        self.persisted: list[str] = []
        self.pending: dict | None = None
        self.resolved: list[int] = []
        self.configurations: list[str] = []

    def persist_reading(self, reading, runtime, *, configuration_version):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise sqlite3.OperationalError("database is locked")
        self.persisted.append(reading.timestamp_utc.isoformat())

    def record_pending_write(self, *, device_id, identity_key, payload_hash, snapshot):
        self.pending = {
            "id": 1,
            "device_id": device_id,
            "identity_key": identity_key,
            "payload_hash": payload_hash,
            "snapshot": snapshot,
        }
        return 1

    def load_pending_write(self, device_id):
        return self.pending

    def resolve_pending_write(self, pending_id):
        self.resolved.append(pending_id)
        self.pending = None

    def load_runtime_snapshot(self, rule_set):
        return {"configuration_version": rule_set.configuration_version, "devices": {}}

    def record_configuration(self, rule_set):
        self.configurations.append(rule_set.configuration_version)

    def append_audit(self, entry):
        pass


def _fast_retry():
    return RetryManager(max_attempts=5, base_delay=0.001, max_delay=0.004)


def _engine(persistence):
    rule_set = RuleSet.load("layer1_safety/config")
    return SafetyEngine(rule_set, persistence=persistence, retry_manager=_fast_retry())


def test_successful_write_is_reported_persisted():
    persistence = FlakyPersistence(fail_times=0)
    engine = _engine(persistence)
    result = engine.process_reading(make_reading(BASE_TS))
    assert result.persisted is True
    assert result.monitoring_status == "HEALTHY"
    assert len(persistence.persisted) == 1


def test_failed_write_is_never_reported_persisted():
    persistence = FlakyPersistence(fail_times=5)
    engine = _engine(persistence)
    result = engine.process_reading(make_reading(BASE_TS, CURRENT_AGG=150.0))
    assert result.persisted is False
    assert result.http_status == 200  # evaluated, but not durably stored
    assert result.monitoring_status == "MONITORING_FAILED"
    assert engine.device_health("T1")["monitoring_status"] == "MONITORING_FAILED"
    assert any(entry["event"] == "persistence_failed" for entry in engine.audit)
    assert persistence.pending is not None


def test_reading_while_write_pending_returns_503():
    persistence = FlakyPersistence(fail_times=0)
    engine = _engine(persistence)
    engine.process_reading(make_reading(BASE_TS))
    engine.runtimes["T1"].status.pending_write = True  # simulate unresolved write
    result = engine.process_reading(make_reading(ts_step(BASE_TS, 1)[0]))
    assert result.http_status == 503
    assert result.error_code == "device_write_pending"
    assert result.status == "rejected"
    # The reading was not consumed: no duplicate-cache entry was created.
    assert (ts_step(BASE_TS, 1)[0]) not in [key[1] for key in engine.runtimes["T1"].duplicate_cache]


def test_reading_while_monitoring_failed_returns_503():
    persistence = FlakyPersistence(fail_times=5)
    engine = _engine(persistence)
    engine.process_reading(make_reading(BASE_TS))
    result = engine.process_reading(make_reading(ts_step(BASE_TS, 1)[0]))
    assert result.http_status == 503
    assert result.error_code == "device_monitoring_failed"


def test_recovery_after_retry_success():
    persistence = FlakyPersistence(fail_times=5)
    engine = _engine(persistence)
    engine.process_reading(make_reading(BASE_TS, CURRENT_AGG=150.0))
    assert engine.device_health("T1")["monitoring_status"] == "MONITORING_FAILED"
    recovery = engine.recover_device("T1")
    assert recovery["recovered"] is True
    assert engine.device_health("T1")["monitoring_status"] == "HEALTHY"
    assert persistence.pending is None
    # Reading was persisted exactly once (no double processing).
    assert len(persistence.persisted) == 1


def test_recovery_without_reconcilable_pending_stays_failed():
    persistence = FlakyPersistence(fail_times=5)
    engine = _engine(persistence)
    engine.process_reading(make_reading(BASE_TS))
    persistence.pending = None  # pending write could not be stored either
    recovery = engine.recover_device("T1")
    assert recovery["recovered"] is False
    assert engine.device_health("T1")["monitoring_status"] == "MONITORING_FAILED"


def test_restart_restores_state_and_never_reports_uncertain_as_normal(tmp_path):
    rule_set = RuleSet.load("layer1_safety/config")
    db_path = tmp_path / "layer1.db"
    from layer1_safety.persistence.repositories import SQLitePersistence

    persistence = SQLitePersistence(db_path)
    engine = SafetyEngine(
        rule_set, persistence=persistence, retry_manager=_fast_retry()
    )
    timestamps = ts_step(BASE_TS, 3)
    feed(engine, [make_reading(ts, CURRENT_AGG=150.0) for ts in timestamps])
    assert len(open_alerts(engine, "L1_CURRENT_HIGH")) == 1

    # Process restart with the same database.
    persistence2 = SQLitePersistence(db_path)
    engine2 = SafetyEngine(
        rule_set, persistence=persistence2, retry_manager=_fast_retry()
    )
    restored = open_alerts(engine2, "L1_CURRENT_HIGH")
    assert len(restored) == 1
    assert restored[0]["status"] == "ACTIVE"
    health = engine2.device_health("T1")
    assert health["monitoring_status"] == "HEALTHY"  # no pending write existed

    # Durable identity prevents duplicate evaluation after restart.
    duplicate = engine2.process_reading(make_reading(timestamps[-1], CURRENT_AGG=150.0))
    assert duplicate.status == "duplicate_ignored"
    assert len(open_alerts(engine2, "L1_CURRENT_HIGH")) == 1


def test_restart_with_unresolved_pending_is_degraded(tmp_path):
    rule_set = RuleSet.load("layer1_safety/config")
    db_path = tmp_path / "layer1_pending.db"
    from layer1_safety.persistence.repositories import SQLitePersistence

    failing = SQLitePersistence.__new__(SQLitePersistence)  # bypass real DB
    engine1 = SafetyEngine(
        rule_set, persistence=FlakyPersistence(fail_times=5), retry_manager=_fast_retry()
    )
    engine1.process_reading(make_reading(BASE_TS, CURRENT_AGG=150.0))
    assert engine1.device_health("T1")["monitoring_status"] == "MONITORING_FAILED"

    # Simulate the pending-write record surviving the crash in the DB layer.
    class PendingBackedPersistence(FlakyPersistence):
        def __init__(self, pending):
            super().__init__(fail_times=0)
            self.pending = pending

        def load_runtime_snapshot(self, rule_set):
            devices = {}
            if self.pending is not None:
                devices[self.pending["device_id"]] = {
                    "rule_states": [],
                    "alerts": [],
                    "identities": [],
                }
            return {"configuration_version": rule_set.configuration_version, "devices": devices}

    pending_record = engine1.persistence.pending
    persistence2 = PendingBackedPersistence(pending_record)
    engine2 = SafetyEngine(
        rule_set, persistence=persistence2, retry_manager=_fast_retry()
    )
    assert engine2.device_health("T1")["pending_write"] is True
    assert engine2.device_health("T1")["monitoring_status"] == "DEGRADED"

    # Blocked until reconciliation succeeds.
    blocked = engine2.process_reading(make_reading(ts_step(BASE_TS, 1)[0]))
    assert blocked.http_status == 503

    recovery = engine2.recover_device("T1")
    assert recovery["recovered"] is True
    assert engine2.device_health("T1")["monitoring_status"] == "HEALTHY"
    accepted = engine2.process_reading(make_reading(ts_step(BASE_TS, 1)[0]))
    assert accepted.status == "accepted"
    assert accepted.persisted is True


def test_retry_attempts_are_bounded():
    persistence = FlakyPersistence(fail_times=10_000)
    engine = _engine(persistence)
    engine.process_reading(make_reading(BASE_TS))
    assert persistence.calls == 5  # max attempts, never unbounded
    assert engine.device_health("T1")["monitoring_status"] == "MONITORING_FAILED"
