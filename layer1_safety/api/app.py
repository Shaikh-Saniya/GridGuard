"""Standalone Layer 1 FastAPI application (§14).

Completely independent from the existing backend: it neither imports nor
modifies ``backend/app``. The router can later be mounted by the main app with
two lines if that is ever approved; until then Layer 1 runs standalone.
"""

from __future__ import annotations

import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from ..config import CONFIG_DIR
from ..engine.safety_engine import SafetyEngine
from ..models.rule import RuleSet
from ..persistence.repositories import SQLitePersistence
from .routes import router

CONFIG_DIR = Path(CONFIG_DIR)


def build_default_engine(*, db_path: str | Path | None = None, persist_audit: bool = False) -> SafetyEngine:
    rule_set = RuleSet.load(CONFIG_DIR)
    persistence = None
    if db_path is not None:
        persistence = SQLitePersistence(
            db_path, busy_timeout_ms=int(rule_set.settings.persistence.get("busy_timeout_ms", 5000))
        )
    return SafetyEngine(rule_set, persistence=persistence, persist_audit=persist_audit)


class StaleSweeper:
    """Background live-mode sweeper, independent of API requests (§9.4)."""

    def __init__(self, engine: SafetyEngine, interval_seconds: float = 60.0) -> None:
        self.engine = engine
        self.interval_seconds = interval_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="layer1-stale-sweeper", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    def _run(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            try:
                self.engine.run_stale_sweeper()
            except Exception:  # noqa: BLE001 - the sweeper must never crash the app
                continue


def create_layer1_app(
    *,
    engine: SafetyEngine | None = None,
    db_path: str | Path | None = None,
    persist_audit: bool = False,
    enable_sweeper: bool = True,
) -> FastAPI:
    resolved_engine = engine or build_default_engine(db_path=db_path, persist_audit=persist_audit)
    sweeper_interval = float(
        resolved_engine.settings.persistence.get("stale_sweep_interval_seconds", 60.0)
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        sweeper = None
        if enable_sweeper:
            sweeper = StaleSweeper(resolved_engine, interval_seconds=sweeper_interval)
            sweeper.start()
        try:
            yield
        finally:
            if sweeper is not None:
                sweeper.stop()

    app = FastAPI(
        title="GridGuard AI - Layer 1 Safety Monitoring",
        description=(
            "Independent rule-based transformer safety monitoring. "
            "Simulation prototype: thresholds are demonstration settings, not "
            "certified engineering protection limits."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.engine = resolved_engine
    app.include_router(router)
    return app
