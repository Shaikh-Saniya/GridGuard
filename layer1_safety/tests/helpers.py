"""Shared helpers for Layer 1 engine tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

KOLKATA = ZoneInfo("Asia/Kolkata")
BASE_TS = "2019-07-04T17:15:00"

# Baseline values that activate no rule:
# ATI 30 (<42), OTI 36 (<45), DIFF 6 (<=6 recovery boundary, no alert in NORMAL),
# CURRENT 100 (<150), VOLTAGE 240 (not <=220, not >=260).
BASE_VALUES: dict[str, float] = {
    "ATI": 30.0,
    "OTI": 36.0,
    "OTI_ATI_DIFF": 6.0,
    "CURRENT_AGG": 100.0,
    "VOLTAGE_AGG": 240.0,
}


def make_reading(
    ts: str = BASE_TS,
    device: str = "T1",
    *,
    keep_diff_consistent: bool = True,
    **overrides: Any,
) -> dict[str, Any]:
    """Build a raw reading dict; ``None`` values produce missing parameters.

    By default OTI_ATI_DIFF is kept consistent with OTI - ATI so tests only
    need to override the parameter they exercise. Pass ``OTI_ATI_DIFF``
    explicitly (or ``keep_diff_consistent=False``) to test conflicts.
    """

    ati = overrides.get("ATI", BASE_VALUES["ATI"])
    oti = overrides.get("OTI", BASE_VALUES["OTI"])
    if "OTI_ATI_DIFF" in overrides:
        diff = overrides["OTI_ATI_DIFF"]
    elif (
        keep_diff_consistent
        and isinstance(ati, (int, float))
        and isinstance(oti, (int, float))
    ):
        diff = oti - ati
    else:
        diff = BASE_VALUES["OTI_ATI_DIFF"]
    reading: dict[str, Any] = {
        "device_id": device,
        "timestamp": ts,
        "ATI": ati,
        "OTI": oti,
        "OTI_ATI_DIFF": diff,
        "CURRENT_AGG": overrides.get("CURRENT_AGG", BASE_VALUES["CURRENT_AGG"]),
        "VOLTAGE_AGG": overrides.get("VOLTAGE_AGG", BASE_VALUES["VOLTAGE_AGG"]),
    }
    for key, value in overrides.items():
        reading[key] = value
    return reading


def evaluation_for(result, rule_id: str):
    """Return the evaluation recorded for ``rule_id`` (rules evaluate in order)."""

    for evaluation in result.evaluations:
        if evaluation.rule_id == rule_id:
            return evaluation
    raise AssertionError(f"No evaluation for {rule_id}; got {[e.rule_id for e in result.evaluations]}")


def ts_step(start: str, steps: int, seconds: int = 900) -> list[str]:
    """Generate ``steps`` timestamps spaced ``seconds`` apart from ``start``."""

    current = datetime.fromisoformat(start)
    return [(current + timedelta(seconds=seconds * index)).isoformat() for index in range(steps)]


def ts_after(start: str, seconds: int) -> str:
    """A single timestamp ``seconds`` after ``start`` (a true future reading)."""

    return (datetime.fromisoformat(start) + timedelta(seconds=seconds)).isoformat()


def to_utc_iso(naive_text: str) -> str:
    """Convert a naive source timestamp (Asia/Kolkata) to its UTC ISO string."""

    source = datetime.fromisoformat(naive_text).replace(tzinfo=KOLKATA)
    return source.astimezone(timezone.utc).isoformat()


def feed(engine, readings: list[dict[str, Any]]) -> list[Any]:
    return [engine.process_reading(reading) for reading in readings]


def utc(datetime_text: str) -> datetime:
    return datetime.fromisoformat(datetime_text).replace(tzinfo=timezone.utc)


def open_alerts(engine, rule_id: str | None = None, device: str | None = None) -> list[dict[str, Any]]:
    alerts = engine.list_alerts(status="ACTIVE") + engine.list_alerts(status="STALE")
    if rule_id:
        alerts = [alert for alert in alerts if alert["rule_id"] == rule_id]
    if device:
        alerts = [alert for alert in alerts if alert["device_id"] == device]
    return alerts


def all_alerts_for(engine, rule_id: str) -> list[dict[str, Any]]:
    return [alert for alert in engine.all_alerts() if alert["rule_id"] == rule_id]
