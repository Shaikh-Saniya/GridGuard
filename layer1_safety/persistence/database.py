"""SQLite connection management for Layer 1 (§11).

WAL mode, a finite busy_timeout, and explicit ``BEGIN IMMEDIATE`` write
transactions. Note (documented limitation, §11): SQLite serializes writes at
the database level even when application locks are per device.
"""

from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS reading_identity (
    device_id    TEXT NOT NULL,
    ts_utc       TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    accepted     INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (device_id, ts_utc)
);

CREATE TABLE IF NOT EXISTS rule_state (
    device_id            TEXT NOT NULL,
    rule_id              TEXT NOT NULL,
    state                TEXT NOT NULL,
    candidate_count      INTEGER NOT NULL DEFAULT 0,
    candidate_start_ts   TEXT,
    candidate_all_critical INTEGER NOT NULL DEFAULT 1,
    candidate_peak_value REAL,
    candidate_peak_at    TEXT,
    candidate_trough_value REAL,
    candidate_trough_at  TEXT,
    recovery_count       INTEGER NOT NULL DEFAULT 0,
    escalation_count     INTEGER NOT NULL DEFAULT 0,
    downgrade_count      INTEGER NOT NULL DEFAULT 0,
    current_severity     TEXT,
    last_valid_ts        TEXT,
    consecutive_missing  INTEGER NOT NULL DEFAULT 0,
    active_alert_id      TEXT,
    configuration_version TEXT NOT NULL,
    PRIMARY KEY (device_id, rule_id)
);

CREATE TABLE IF NOT EXISTS alerts (
    alert_id             TEXT PRIMARY KEY,
    device_id            TEXT NOT NULL,
    rule_id              TEXT NOT NULL,
    parameter            TEXT NOT NULL,
    status               TEXT NOT NULL,
    initial_severity     TEXT NOT NULL,
    current_severity     TEXT NOT NULL,
    started_at           TEXT,
    confirmed_at         TEXT,
    last_updated_at      TEXT,
    closed_at            TEXT,
    peak_value           REAL,
    peak_at              TEXT,
    trough_value         REAL,
    trough_at            TEXT,
    stale_since          TEXT,
    stale_reason         TEXT,
    closure_reason       TEXT,
    configuration_version TEXT NOT NULL,
    source               TEXT NOT NULL,
    history_json         TEXT NOT NULL,
    severity_history_json TEXT NOT NULL DEFAULT '[]',
    severity_changed_at  TEXT,
    max_severity         TEXT NOT NULL DEFAULT 'warning',
    critical_episode_count INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_alerts_device ON alerts(device_id);

CREATE TABLE IF NOT EXISTS pending_writes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id     TEXT NOT NULL,
    identity_key  TEXT NOT NULL,
    payload_hash  TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    resolved      INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS config_versions (
    configuration_version TEXT PRIMARY KEY,
    configuration_hash    TEXT NOT NULL,
    created_at            TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    event_timestamp TEXT NOT NULL,
    event           TEXT NOT NULL,
    device_id       TEXT,
    rule_id         TEXT,
    alert_id        TEXT,
    detail_json     TEXT NOT NULL
);
"""


class Database:
    """Thin SQLite wrapper with WAL, busy_timeout and immediate transactions."""

    def __init__(self, path: str | Path, *, busy_timeout_ms: int = 5000) -> None:
        self.path = str(path)
        self.busy_timeout_ms = int(busy_timeout_ms)
        self._connection: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        if self._connection is None:
            self._connection = sqlite3.connect(
                self.path,
                timeout=self.busy_timeout_ms / 1000.0,
                check_same_thread=False,
            )
            self._connection.row_factory = sqlite3.Row
            self._connection.execute(f"PRAGMA busy_timeout = {self.busy_timeout_ms};")
            self._connection.execute("PRAGMA journal_mode = WAL;")
            self._connection.execute("PRAGMA synchronous = NORMAL;")
            self._connection.executescript(SCHEMA)
            self._migrate(self._connection)
            self._connection.commit()
        return self._connection

    @staticmethod
    def _migrate(connection: sqlite3.Connection) -> None:
        """Add severity-history columns to alerts tables created by older versions."""

        existing = {row["name"] for row in connection.execute("PRAGMA table_info(alerts)")}
        migrations = {
            "severity_history_json": "ALTER TABLE alerts ADD COLUMN severity_history_json TEXT NOT NULL DEFAULT '[]'",
            "severity_changed_at": "ALTER TABLE alerts ADD COLUMN severity_changed_at TEXT",
            "max_severity": "ALTER TABLE alerts ADD COLUMN max_severity TEXT NOT NULL DEFAULT 'warning'",
            "critical_episode_count": "ALTER TABLE alerts ADD COLUMN critical_episode_count INTEGER NOT NULL DEFAULT 0",
        }
        for column, statement in migrations.items():
            if column not in existing:
                connection.execute(statement)

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Explicit write transaction (BEGIN IMMEDIATE)."""

        connection = self.connect()
        connection.execute("BEGIN IMMEDIATE")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise

    def execute(self, sql: str, parameters: tuple[Any, ...] = ()) -> sqlite3.Cursor:
        return self.connect().execute(sql, parameters)

    def query(self, sql: str, parameters: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        return self.connect().execute(sql, parameters).fetchall()
