"""Phase 5: replay real Layer 1 / Layer 2 outputs into the Layer 3 engine.

This is the integration replay runner: it executes the actual historical
segments through the real ``layer1_safety`` ``SafetyEngine`` and the real frozen
``gridguard_lstm_vae`` ``Layer2Runtime`` (reusing the Phase 2 pre-check
orchestrator helpers), then sends normalized source-event snapshots into the
backend ``Layer3DecisionEngine`` and verifies persisted unified incidents.

Run from the repository root:

    python ml/conditional_lstm_vae/scripts/replay_layer3.py
"""

from __future__ import annotations

import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
PACKAGE_ROOT = REPO_ROOT / "ml" / "conditional_lstm_vae"
BACKEND_ROOT = REPO_ROOT / "backend"

for _path in (str(REPO_ROOT), str(PACKAGE_ROOT), str(BACKEND_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.database.base import Base, load_models  # noqa: E402
from app.modules.incidents.engine import AssociationContext, Layer3DecisionEngine  # noqa: E402
from app.modules.incidents.models.unified_incident import UnifiedIncident  # noqa: E402
from app.modules.incidents.schemas import SourceEventSnapshotIn  # noqa: E402

from gridguard_lstm_vae import config as C  # noqa: E402
from gridguard_lstm_vae.layer2_runtime import Layer2Runtime  # noqa: E402
from layer1_safety.models.rule import RuleSet  # noqa: E402
from layer1_safety.persistence.repositories import SQLitePersistence  # noqa: E402
from precheck_normal_baselines import (  # noqa: E402
    CONFIG_DIR,
    SEGMENTS,
    load_segment,
    run_layer1,
    run_layer2,
)

PHASE5_REPLAY_VERSION = "phase5_layer3_replay_v1"
REPLAY_ASSOCIATION_RULE_TEMPLATE = "replay_{segment_key}_overlap_v1"


def _norm(value: Any, source_tz: Any) -> datetime | None:
    from app.modules.incidents.adapters import normalize_utc

    return normalize_utc(value, source_tz if source_tz else None)


def _json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if hasattr(value, "to_pydatetime"):
        return value.to_pydatetime().isoformat()
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def build_layer2_snapshot(
    event: dict[str, Any],
    *,
    device_id: str,
    demo_run_id: str,
    source_tz: Any,
) -> SourceEventSnapshotIn:
    start = event.get("event_start_timestamp")
    confirmation = event.get("confirmation_timestamp")
    end = event.get("event_end_timestamp")
    end_status = event.get("end_status")
    status = "CLOSED" if end_status else "ACTIVE"
    snapshot_at = _norm(confirmation or end or start, source_tz) or datetime.now(timezone.utc)
    return SourceEventSnapshotIn(
        source_layer="LAYER2",
        device_id=device_id,
        demo_run_id=demo_run_id,
        source_event_id=str(event.get("event_id") or ""),
        event_start_at_utc=_norm(start, source_tz),
        source_status=status,
        source_severity=None,
        severity_origin=None,
        confirmed_at_utc=_norm(confirmation, source_tz),
        event_end_at_utc=_norm(end, source_tz) if end else None,
        close_reason=end_status,
        original_start_timestamp_text=str(start) if start else None,
        original_timezone_name=str(source_tz) if source_tz else "UTC",
        snapshot_at_utc=snapshot_at,
        payload=_json_safe(event),
    )


def run_replay() -> int:
    failures: list[str] = []
    results: dict[str, dict[str, Any]] = {}

    with tempfile.TemporaryDirectory(prefix="gridguard_phase5_replay_") as temp_dir:
        replay_db_path = Path(temp_dir) / "gridguard_layer3_replay.db"
        replay_engine = create_engine("sqlite:///" + str(replay_db_path))
        Base.metadata.create_all(replay_engine)
        ReplaySession = sessionmaker(bind=replay_engine)
        replay_db = ReplaySession()
        engine = Layer3DecisionEngine(replay_db)
        rule_set = RuleSet.load(CONFIG_DIR)
        source_tz = rule_set.settings.source_timezone

        for spec in SEGMENTS:
            key = spec["key"]
            manifest_row, segment, data_quality = load_segment(spec)
            if not data_quality["passed"]:
                failures.append(f"{key}: data quality failed")

            # Layer 1: real engine with isolated persistence; independence check.
            layer1_report, _layer1_rows = run_layer1(
                segment,
                rule_set=rule_set,
                db_path=Path(temp_dir) / f"layer1_{key}.db",
                device_id=spec["device_id"],
                source_tz=source_tz,
            )
            layer1_alerts = int(layer1_report["summary"]["alert_count"])

            # Layer 2: real frozen runtime; collect confirmed events.
            layer2_report, _layer2_rows = run_layer2(
                segment,
                device_id=spec["device_id"],
                source_tz=source_tz,
            )
            confirmed_events = list(layer2_report["summary"]["confirmed_events"] or [])

            # Layer 3: normalized source snapshots -> unified incidents.
            created_incident_keys: list[str] = []
            for event in confirmed_events:
                snapshot = build_layer2_snapshot(
                    event,
                    device_id=spec["device_id"],
                    demo_run_id=f"replay-{key.lower()}-unified",
                    source_tz=source_tz,
                )
                result = engine.ingest(
                    snapshot,
                    association=AssociationContext(
                        association_rule=REPLAY_ASSOCIATION_RULE_TEMPLATE.format(segment_key=key),
                        scenario_id=f"replay_{key.lower()}",
                    ),
                )
                if result.created_incident:
                    created_incident_keys.append(str(result.unified_incident_key or ""))

            replay_db.expire_all()
            open_incidents = (
                replay_db.query(UnifiedIncident)
                .filter(
                    UnifiedIncident.device_id == spec["device_id"],
                    UnifiedIncident.demo_run_id == f"replay-{key.lower()}-unified",
                )
                .all()
            )
            results[key] = {
                "layer1_alerts": layer1_alerts,
                "layer2_confirmed_events": len(confirmed_events),
                "layer3_incidents_created": len(created_incident_keys),
                "layer3_incident_keys": created_incident_keys,
                "layer3_incidents": [
                    {
                        "incident_key": incident.incident_key,
                        "status": incident.status,
                        "severity": incident.severity,
                        "severity_origin": incident.severity_origin,
                        "critical_episode_count": incident.critical_episode_count,
                        "closed_at_utc": str(incident.closed_at_utc),
                        "close_reason": incident.close_reason,
                    }
                    for incident in open_incidents
                ],
            }

        replay_db.close()
        replay_engine.dispose()

    for key, payload in results.items():
        print(key, payload)

    expected = {
        "A": (0, 0, 0),
        "B": (0, 1, 1),
        "C": (0, 1, 1),
    }
    for key, (expected_alerts, expected_confirmed, expected_created) in expected.items():
        payload = results.get(key)
        if payload is None:
            failures.append(f"{key}: no replay result")
            continue
        if int(payload["layer1_alerts"]) != expected_alerts:
            failures.append(f"{key}: layer1 alerts {payload['layer1_alerts']} != {expected_alerts}")
        if int(payload["layer2_confirmed_events"]) != expected_confirmed:
            failures.append(
                f"{key}: layer2 confirmed {payload['layer2_confirmed_events']} != {expected_confirmed}"
            )
        if int(payload["layer3_incidents_created"]) != expected_created:
            failures.append(
                f"{key}: layer3 incidents created {payload['layer3_incidents_created']} != {expected_created}"
            )

    return 0 if not failures else 1


def main() -> int:
    return run_replay()


if __name__ == "__main__":
    raise SystemExit(main())
