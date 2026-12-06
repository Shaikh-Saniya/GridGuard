"""SQLAlchemy database engine, session management, and non-destructive schema init for Motor module."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import DB_PATH


class Base(DeclarativeBase):
    pass


def _configure_sqlite_engine(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA busy_timeout=30000;")
        cursor.close()


def create_motor_engine(db_path: Path | str = DB_PATH) -> Engine:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{path}",
        connect_args={"check_same_thread": False, "timeout": 30.0},
    )
    _configure_sqlite_engine(engine)
    return engine


_default_engine: Engine | None = None
_default_session_factory: sessionmaker | None = None
_override_session_factory: sessionmaker | None = None


def set_session_factory_override(factory: sessionmaker | None) -> None:
    global _override_session_factory
    _override_session_factory = factory


def get_motor_engine() -> Engine:
    global _default_engine, _default_session_factory
    if _default_engine is None:
        _default_engine = create_motor_engine(DB_PATH)
        _default_session_factory = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=_default_engine,
        )
    return _default_engine


def get_session_factory() -> sessionmaker:
    global _default_session_factory
    if _override_session_factory is not None:
        return _override_session_factory
    if _default_session_factory is None:
        get_motor_engine()
    assert _default_session_factory is not None
    return _default_session_factory


def SessionLocal() -> Session:
    return get_session_factory()()


def ensure_motor_schema(engine: Engine | None = None) -> None:
    """Create motor_* tables if absent and apply additive column migrations without touching transformer tables."""
    target_engine = engine or get_motor_engine()
    # Import all motor models so Base.metadata knows about them
    import app.motor.models  # noqa: F401

    Base.metadata.create_all(bind=target_engine)

    # Non-destructive additive columns for existing motor_runtime_state if upgraded from an earlier schema
    additive_runtime_cols = {
        "casing_trip_count": "INTEGER NOT NULL DEFAULT 0",
        "current_trip_count": "INTEGER NOT NULL DEFAULT 0",
        "watchdog_fired_episode": "BOOLEAN NOT NULL DEFAULT 0",
        "cooling_started_at": "DATETIME",
        "stop_pending_since": "DATETIME",
        "off_pending_since": "DATETIME",
        "sensor_error_clear_since": "DATETIME",
    }
    with target_engine.begin() as conn:
        existing_cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(motor_runtime_state)")).fetchall()
        }
        for col_name, col_def in additive_runtime_cols.items():
            if col_name not in existing_cols:
                conn.execute(
                    text(f"ALTER TABLE motor_runtime_state ADD COLUMN {col_name} {col_def}")
                )


def get_motor_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
