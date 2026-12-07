"""Backend adapter for the standalone Layer 1 SafetyEngine."""

from __future__ import annotations

import threading
import sys
from contextlib import contextmanager
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator

from sqlalchemy.orm import Session

from app.modules.transformer.layer1_persistence import BackendLayer1Persistence

_REPO_ROOT = Path(__file__).resolve().parents[4]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
_DEVICE_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


@lru_cache(maxsize=1)
def _load_rule_set():
    from layer1_safety.models.rule import RuleSet

    return RuleSet.load(_REPO_ROOT / "layer1_safety" / "config")


@contextmanager
def device_processing_lock(device_id: str) -> Iterator[None]:
    with _LOCKS_GUARD:
        lock = _DEVICE_LOCKS.setdefault(device_id, threading.RLock())
    with lock:
        yield


def evaluate_layer1(
    *,
    db: Session,
    device_id: str,
    timestamp: datetime,
    ati: float | None,
    oti: float | None,
    current_agg: float | None,
    voltage_agg: float | None,
    oti_ati_diff: float | None = None,
    derive_difference: bool = True,
) -> dict[str, Any]:
    """Evaluate one reading with the configured six-rule engine and backend DB."""
    from layer1_safety.engine.safety_engine import SafetyEngine

    difference = (
        float(oti) - float(ati)
        if derive_difference and oti is not None and ati is not None
        else oti_ati_diff
    )
    with device_processing_lock(device_id):
        persistence = BackendLayer1Persistence(db, device_id)
        engine = SafetyEngine(_load_rule_set(), persistence=persistence)
        reading = {
            "device_id": device_id,
            "timestamp": timestamp.isoformat(),
            "ATI": ati,
            "OTI": oti,
            "OTI_ATI_DIFF": difference,
            "CURRENT_AGG": current_agg,
            "VOLTAGE_AGG": voltage_agg,
        }
        result = engine.process_reading(reading)

    result_payload = result.to_dict()
    transition_ids = {
        str(event.get("alert_id"))
        for event in result_payload["alert_events"]
        if event.get("alert_id")
    }
    transition_rule_ids = {
        evaluation["rule_id"]
        for evaluation in result_payload["evaluations"]
        if evaluation["transition"]
        in {
            "alert_confirmed",
            "alert_closed",
            "severity_escalated",
            "severity_downgraded",
        }
    }
    current_timestamp = result_payload["timestamp_utc"]
    alerts = engine.list_alerts(device_id=device_id)
    selected_alerts = []
    for alert in alerts:
        updated_at = alert.get("last_updated_at")
        transition_timestamp_matches = updated_at == current_timestamp or (
            alert.get("confirmed_at") == current_timestamp
        ) or alert.get("closed_at") == current_timestamp
        if (
            alert["alert_id"] in transition_ids
            or alert["status"] in ("ACTIVE", "STALE")
            or (
                alert["rule_id"] in transition_rule_ids
                and transition_timestamp_matches
            )
        ):
            selected_alerts.append(alert)
    return {
        **result_payload,
        "evaluations": result_payload["evaluations"],
        "alerts": selected_alerts,
    }
