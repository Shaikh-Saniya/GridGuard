"""Phase 6: 25-case unified incident demo runner.

Runs the real Layer 1 ``SafetyEngine``, the real frozen Layer 2 ``Layer2Runtime``
and the backend ``Layer3DecisionEngine`` together over deterministic demo cases
and records the actual outputs.

Composition (25 cases):

- Cases 01-05: approved normal demo cases (real approved sources replayed through
  the real engines; expected clean).
- Cases 06-10: Layer 1 safety demo cases (real Layer 1 alerts from the real
  training-ready historical replay; Layer 1 authority over unified incidents).
- Cases 11-15: Layer 2 AI demo cases (real Layer 2 confirmed events and real
  Layer 2 source states; Layer 2-only incidents / state handling).
- Cases 16-20: Layer 3 incident management demo cases (association merge,
  close, critical-episode lifecycle, idempotency, Layer 2-close guard).
- Cases 21-25: Layer 3 data-quality / recovery demo cases (STALE, UNRELIABLE,
  UNAVAILABLE, recovery, WARMING_UP).

Run from the repository root:

    python ml/conditional_lstm_vae/scripts/run_25_case_demo.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[3]
PACKAGE_ROOT = REPO_ROOT / "ml" / "conditional_lstm_vae"
BACKEND_ROOT = REPO_ROOT / "backend"

for _p in (str(REPO_ROOT), str(PACKAGE_ROOT), str(BACKEND_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pandas as pd  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.database.base import Base, load_models  # noqa: E402
from app.modules.incidents.models.incident_critical_episode import (  # noqa: E402
    IncidentCriticalEpisode,
)
from app.modules.incidents.adapters import normalize_utc  # noqa: E402
from app.modules.incidents.engine import AssociationContext, Layer3DecisionEngine  # noqa: E402
from app.modules.incidents.schemas import SourceEventSnapshotIn  # noqa: E402

from gridguard_lstm_vae.layer2_runtime import Layer2Runtime  # noqa: E402
from layer1_safety.models.rule import RuleSet  # noqa: E402
from precheck_normal_baselines import CONFIG_DIR, SEGMENTS, load_segment, run_layer1, run_layer2  # noqa: E402

PHASE6_DEMO_VERSION = "phase6_25_case_demo_v1"
DEMO_SOURCE_TZ_KEY = "Asia/Kolkata"
DEMO_OUTPUT_PATH = Path(
    os.getenv(
        "GRIDGUARD_DEMO_OUTPUT_PATH",
        str(REPO_ROOT / "baseline_precheck" / "phase6_25_case_demo.json"),
    )
)
DEMO_DB_URL = os.getenv(
    "GRIDGUARD_DEMO_DB_URL",
    f"sqlite:///{(REPO_ROOT / 'baseline_precheck' / 'gridguard_l3_demo25.db').as_posix()}",
)


@dataclass
class DemoCaseResult:
    case_id: str
    group: str
    title: str
    expected: dict[str, Any]
    actual: dict[str, Any] = field(default_factory=dict)
    passed: bool = True
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "group": self.group,
            "title": self.title,
            "expected": self.expected,
            "actual": self.actual,
            "passed": self.passed,
            "notes": self.notes,
        }


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _l1_alert_snapshot(
    alert: dict[str, Any],
    *,
    demo_run_id: str,
    source_tz: ZoneInfo | str | None,
) -> SourceEventSnapshotIn:
    tz = source_tz if isinstance(source_tz, ZoneInfo) else ZoneInfo(str(source_tz or "UTC"))
    status = str(alert.get("status") or "ACTIVE")
    severity = str(alert.get("current_severity") or alert.get("max_severity") or "warning").lower()
    severity = {"warning": "WARNING", "critical": "CRITICAL"}.get(severity, "WARNING")
    started = alert.get("started_at")
    confirmed = alert.get("confirmed_at")
    closed = alert.get("closed_at")
    last_updated = alert.get("last_updated_at") or confirmed or started
    return SourceEventSnapshotIn(
        source_layer="LAYER1",
        device_id=str(alert.get("device_id") or ""),
        demo_run_id=demo_run_id,
        source_event_id=str(alert.get("alert_id") or ""),
        event_start_at_utc=normalize_utc(started, tz),
        source_status=status,
        source_severity=severity,
        severity_origin="LAYER1_AUTHORITY",
        confirmed_at_utc=normalize_utc(confirmed, tz),
        event_end_at_utc=normalize_utc(closed, tz) if status == "CLOSED" else None,
        close_reason=str(alert.get("closure_reason")) if status == "CLOSED" else None,
        original_start_timestamp_text=str(started) if started is not None else None,
        original_timezone_name=tz.key,
        snapshot_at_utc=normalize_utc(last_updated, tz) or _now(),
        payload=dict(alert or {}),
    )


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


def _l2_event_snapshot(
    event: dict[str, Any],
    *,
    demo_run_id: str,
    source_tz: ZoneInfo | str | None,
    device_id: str,
    source_status_override: str | None = None,
) -> SourceEventSnapshotIn:
    end_status = event.get("end_status")
    status = source_status_override or ("CLOSED" if end_status else "ACTIVE")
    tz = source_tz if isinstance(source_tz, ZoneInfo) else ZoneInfo(str(source_tz or "UTC"))
    start = event.get("event_start_timestamp")
    confirmed = event.get("confirmation_timestamp")
    end = event.get("event_end_timestamp")
    snapshot_at = normalize_utc(confirmed or end or start, tz) or _now()
    return SourceEventSnapshotIn(
        source_layer="LAYER2",
        device_id=device_id,
        demo_run_id=demo_run_id,
        source_event_id=str(event.get("event_id") or "L2-DEMO-EVENT"),
        event_start_at_utc=normalize_utc(start, tz),
        source_status=status,
        source_severity=None,
        severity_origin=None,
        confirmed_at_utc=normalize_utc(confirmed, tz),
        event_end_at_utc=normalize_utc(end, tz) if end else None,
        close_reason=end_status,
        original_start_timestamp_text=str(start) if start is not None else None,
        original_timezone_name=str(tz),
        snapshot_at_utc=snapshot_at,
        payload=_json_safe(event or {}),
    )


def _l2_state_snapshot(source_status: str, *, demo_run_id: str, source_tz: ZoneInfo | str | None, device_id: str, payload: dict[str, Any] | None = None) -> SourceEventSnapshotIn:
    return SourceEventSnapshotIn(
        source_layer="LAYER2",
        device_id=device_id,
        demo_run_id=demo_run_id,
        source_event_id=None,
        source_status=source_status,
        source_severity=None,
        severity_origin=None,
        event_start_at_utc=None,
        confirmed_at_utc=None,
        event_end_at_utc=None,
        close_reason=None,
        original_start_timestamp_text=None,
        original_timezone_name=str(source_tz) if source_tz else "UTC",
        snapshot_at_utc=_now(),
        payload=_json_safe(payload or {}),
    )


# ---------------------------------------------------------------------------
# Case groups
# ---------------------------------------------------------------------------


def _run_approved_normal_cases(
    *,
    engine: Layer3DecisionEngine,
    rule_set: RuleSet,
    source_tz: ZoneInfo,
    normal_cases_path: Path,
) -> list[DemoCaseResult]:
    results: list[DemoCaseResult] = []
    document = json.loads(normal_cases_path.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="gridguard_demo_normal_") as temp_dir:
        temp_root = Path(temp_dir)
        for case in document.get("cases") or []:
            case_id = str(case.get("case_id") or "")
            run_id = str(case.get("run_id") or "")
            device_id = str(case.get("device_id") or "")
            key = str(case.get("source_segment_key") or "A")
            spec = next((s for s in SEGMENTS if s["key"] == key), SEGMENTS[0])
            _manifest_row, segment, data_quality = load_segment(spec)
            l1, _rows = run_layer1(
                segment,
                rule_set=rule_set,
                db_path=temp_root / f"layer1_{case_id}.db",
                device_id=device_id,
                source_tz=source_tz,
            )
            l2, _rows2 = run_layer2(segment, device_id=device_id, source_tz=source_tz)
            created_keys: list[str] = []
            for event in l2.get("summary", {}).get("confirmed_events") or []:
                snapshot = _l2_event_snapshot(event, demo_run_id=run_id, source_tz=source_tz, device_id=device_id)
                res = engine.ingest(
                    snapshot,
                    association=AssociationContext(
                        association_rule=f"approved_case_{case_id.lower()}",
                        scenario_id=f"approved_{case_id.lower()}",
                    ),
                )
                if res.created_incident and res.unified_incident_key:
                    created_keys.append(str(res.unified_incident_key))

            actual = {
                "layer1_alerts": int(l1.get("summary", {}).get("alert_count") or 0),
                "layer2_confirmed_events": int(l2.get("summary", {}).get("confirmed_event_count") or 0),
                "unified_incidents_created": len(created_keys),
                "layer1_critical_episodes": int(l1.get("summary", {}).get("critical_episode_total") or 0),
            }
            expected = {
                "layer1_alerts": int(case.get("expected", {}).get("layer1_alerts") or 0),
                "layer2_confirmed_events": int(case.get("expected", {}).get("layer2_confirmed_events") or 0),
                "unified_incidents": int(case.get("expected", {}).get("unified_incidents") or 0),
            }
            passed = (
                actual["layer1_alerts"] == expected["layer1_alerts"]
                and actual["layer2_confirmed_events"] == expected["layer2_confirmed_events"]
                and actual["unified_incidents_created"] == expected["unified_incidents"]
            )
            results.append(
                DemoCaseResult(
                    case_id=case_id,
                    group="normal",
                    title=f"Approved normal case {case_id} ({case.get('source_segment_label')})",
                    expected=expected,
                    actual={**actual, "unified_incidents": actual["unified_incidents_created"]},
                    passed=passed,
                    notes=[
                        f"data_quality_passed={data_quality.get('passed')}",
                        f"source_reused={case.get('reused_source')}",
                        f"created_incident_keys={created_keys}",
                    ],
                )
            )
    return results


def _select_demo_safety_alerts(layer1_report: dict[str, Any], count: int = 5) -> list[dict[str, Any]]:
    alerts = [dict(a) for a in (layer1_report.get("alerts") or [])]

    def sort_key(alert: dict[str, Any]) -> tuple[int, str, str]:
        severity = str(alert.get("current_severity") or alert.get("max_severity") or "warning").lower()
        rank = {"critical": 0, "warning": 1}.get(severity, 2)
        return (rank, str(alert.get("started_at") or ""), str(alert.get("alert_id") or ""))

    alerts = sorted(alerts, key=sort_key)
    return alerts[:count]


def _run_layer1_safety_cases(
    *,
    engine: Layer3DecisionEngine,
    rule_set: RuleSet,
    source_tz: ZoneInfo,
) -> list[DemoCaseResult]:
    results: list[DemoCaseResult] = []
    training_path = (
        REPO_ROOT
        / "ml"
        / "conditional_lstm_vae"
        / "layer2"
        / "gridguard_layer2"
        / "backend"
        / "data"
        / "processed"
        / "model_ready"
        / "training_ready.csv"
    )
    with tempfile.TemporaryDirectory(prefix="gridguard_demo_safety_") as temp_dir:
        temp_root = Path(temp_dir)
        training = pd.read_csv(training_path)
        training["_ts"] = pd.to_datetime(training["DeviceTimeStamp"], errors="raise")
        layer1_report, _rows = run_layer1(
            training,
            rule_set=rule_set,
            db_path=temp_root / "layer1_safety.db",
            device_id="TX-DEMO-SAFETY",
            source_tz=source_tz,
        )
        alerts = _select_demo_safety_alerts(layer1_report, count=5)

        for index, alert in enumerate(alerts, start=1):
            case_id = f"CASE-{6 + index - 1:02d}"
            demo_run_id = f"demo_unified_case_{6 + index - 1:02d}"
            device_id = f"TX-DEMO-SAFETY-{6 + index - 1:02d}"
            snapshot = _l1_alert_snapshot(alert, demo_run_id=demo_run_id, source_tz=source_tz)
            result = engine.ingest(snapshot, association=None)
            expected = {
                "created_incident": True,
                "unified_status": str(alert.get("status") or "ACTIVE"),
                "severity_origin": "LAYER1_AUTHORITY",
            }
            actual = {
                "created_incident": result.created_incident,
                "unified_status": result.unified_status,
                "severity": result.unified_severity,
                "severity_origin": result.unified_severity_origin,
                "critical_episode_count": result.critical_episode_count,
                "data_quality_status": result.unified_data_quality_status,
                "source_status": result.source_status,
                "source_event_id": snapshot.source_event_id,
                "source_severity": snapshot.source_severity,
            }
            passed = bool(
                result.created_incident
                and result.unified_status == str(alert.get("status") or "ACTIVE")
                and result.unified_severity_origin == "LAYER1_AUTHORITY"
            )
            results.append(
                DemoCaseResult(
                    case_id=case_id,
                    group="safety",
                    title=(
                        f"Layer 1 safety case {case_id}: {alert.get('rule_id')} "
                        f"{alert.get('current_severity')}"
                    ),
                    expected=expected,
                    actual=actual,
                    passed=passed,
                    notes=[
                        f"alert_id={alert.get('alert_id')}",
                        f"alert_status={alert.get('status')}",
                        f"alert_started_at={alert.get('started_at')}",
                        f"layer1_critical_episodes_total={layer1_report.get('summary', {}).get('critical_episode_total')}",
                    ],
                )
            )
    return results


def _run_layer2_ai_cases(engine: Layer3DecisionEngine, source_tz: ZoneInfo) -> list[DemoCaseResult]:
    results: list[DemoCaseResult] = []

    for spec in SEGMENTS:
        key = str(spec["key"])
        _manifest_row, segment, data_quality = load_segment(spec)
        layer2, _rows = run_layer2(segment, device_id=f"TX-DEMO-AI-{key}", source_tz=source_tz)
        events = list(layer2.get("summary", {}).get("confirmed_events") or [])
        print(
            f"[demo] segment {key}: data_quality_passed={data_quality.get('passed')} "
            f"confirmed_events={len(events)} valid_windows={layer2.get('summary', {}).get('valid_scored_windows')}"
        )

        if key == "B" and events:
            result = engine.ingest(
                _l2_event_snapshot(
                    events[0],
                    demo_run_id="demo_unified_case_11",
                    source_tz=source_tz,
                    device_id="TX-DEMO-AI-B",
                ),
                association=None,
            )
            results.append(
                DemoCaseResult(
                    case_id="CASE-11",
                    group="ai",
                    title="Layer 2 AI case 11: confirmed event on rejected segment B creates L2-only incident",
                    expected={
                        "created_incident": True,
                        "unified_status": "ACTIVE",
                        "severity": "WARNING",
                        "severity_origin": "LAYER3_DEFAULT",
                    },
                    actual={
                        "created_incident": result.created_incident,
                        "unified_status": result.unified_status,
                        "severity": result.unified_severity,
                        "severity_origin": result.unified_severity_origin,
                        "data_quality_status": result.unified_data_quality_status,
                        "source_status": result.source_status,
                    },
                    passed=bool(
                        result.created_incident
                        and result.unified_status == "ACTIVE"
                        and result.unified_severity == "WARNING"
                        and result.unified_severity_origin == "LAYER3_DEFAULT"
                    ),
                    notes=[f"segment_key={key}", f"event_id={events[0].get('event_id')}"],
                )
            )

        if key == "C" and events:
            result = engine.ingest(
                _l2_event_snapshot(
                    events[0],
                    demo_run_id="demo_unified_case_12",
                    source_tz=source_tz,
                    device_id="TX-DEMO-AI-C",
                    source_status_override="CLOSED",
                ),
                association=None,
            )
            results.append(
                DemoCaseResult(
                    case_id="CASE-12",
                    group="ai",
                    title="Layer 2 AI case 12: confirmed event on rejected segment C (closed by exit rule)",
                    expected={
                        "created_incident": True,
                        "unified_status": "CLOSED",
                        "severity": "WARNING",
                        "severity_origin": "LAYER3_DEFAULT",
                    },
                    actual={
                        "created_incident": result.created_incident,
                        "unified_status": result.unified_status,
                        "severity": result.unified_severity,
                        "severity_origin": result.unified_severity_origin,
                        "source_status": result.source_status,
                    },
                    passed=bool(result.created_incident and result.unified_status == "CLOSED"),
                    notes=[f"segment_key={key}", f"event_id={events[0].get('event_id')}"],
                )
            )

    # CASE-13: candidate state (pending exceedance, no confirmation) -> no incident.
    result = engine.ingest(_l2_state_snapshot("CANDIDATE", demo_run_id="demo_unified_case_13", source_tz=source_tz, device_id="TX-DEMO-AI-B"), association=None)
    results.append(
        DemoCaseResult(
            case_id="CASE-13",
            group="ai",
            title="Layer 2 AI case 13: candidate state (pending exceedance) creates no incident",
            expected={"created_incident": False, "unified_status": None},
            actual={
                "created_incident": result.created_incident,
                "unified_status": result.unified_status,
                "ignored": result.ignored,
                "ignore_reason": result.ignore_reason,
                "source_status": result.source_status,
            },
            passed=bool(not result.created_incident and result.ignored),
            notes=["state-only snapshot never creates an incident"],
        )
    )

    # CASE-14: recovering state (exit counting) -> unified RECOVERING.
    result = engine.ingest(
        _l2_event_snapshot(
            {
                "event_id": "L2-DEMO-EVENT-014",
                "event_start_timestamp": "2020-01-01T05:30:00",
                "confirmation_timestamp": "2020-01-01T06:30:00",
                "event_end_timestamp": None,
                "end_status": None,
            },
            demo_run_id="demo_unified_case_14",
            source_tz=source_tz,
            device_id="TX-DEMO-AI-14",
            source_status_override="RECOVERING",
        ),
        association=None,
    )
    results.append(
        DemoCaseResult(
            case_id="CASE-14",
            group="ai",
            title="Layer 2 AI case 14: recovering state maps to unified RECOVERING",
            expected={"created_incident": True, "unified_status": "RECOVERING"},
            actual={
                "created_incident": result.created_incident,
                "unified_status": result.unified_status,
                "severity": result.unified_severity,
                "severity_origin": result.unified_severity_origin,
                "data_quality_status": result.unified_data_quality_status,
            },
            passed=bool(result.created_incident and result.unified_status == "RECOVERING"),
            notes=["source status RECOVERING with open event interval"],
        )
    )

    # CASE-15: unreliable state (confirmation suspended) -> DQ UNRELIABLE.
    result = engine.ingest_layer2_state("UNRELIABLE", device_id="TX-DEMO-AI-15", demo_run_id="demo_unified_case_15", snapshot_at_utc=_now(), payload={"reason": "confirmation_suspended"})
    results.append(
        DemoCaseResult(
            case_id="CASE-15",
            group="ai",
            title="Layer 2 AI case 15: unreliable state reported as data quality UNRELIABLE",
            expected={"ignored": True, "unified_data_quality_status": "UNRELIABLE"},
            actual={
                "ignored": result.ignored,
                "ignore_reason": result.ignore_reason,
                "unified_data_quality_status": result.unified_data_quality_status,
                "unified_data_quality_reason": result.unified_data_quality_reason,
            },
            passed=bool(result.ignored and result.unified_data_quality_status == "UNRELIABLE"),
            notes=["state-only snapshot never creates an incident"],
        )
    )

    return results


def _run_layer3_management_cases(engine: Layer3DecisionEngine) -> list[DemoCaseResult]:
    results: list[DemoCaseResult] = []

    l1_alert: dict[str, Any] = {
        "alert_id": "L1-DEMO-016",
        "device_id": "TX-DEMO-MGMT-16",
        "rule_id": "L1_ATI_HIGH",
        "rule_name": "Current-temperature anomaly",
        "parameter": "ATI",
        "status": "ACTIVE",
        "initial_severity": "critical",
        "current_severity": "critical",
        "max_severity": "critical",
        "critical_episode_count": 1,
        "severity_history": [
            {"severity": "critical", "timestamp_utc": "2020-01-01T00:00:00+00:00", "reason": "layer1_escalation"}
        ],
        "severity_changed_at": "2020-01-01T00:00:00+00:00",
        "started_at": "2020-01-01T05:30:00",
        "confirmed_at": "2020-01-01T06:30:00",
        "last_updated_at": "2020-01-01T06:30:00",
        "closed_at": None,
        "closure_reason": None,
        "stale_since": None,
        "stale_reason": None,
        "source": "layer1",
    }

    # CASE-16: Layer 1 CRITICAL + Layer 2 confirmed event -> association merge keeps L1 authority.
    demo_run_id = "demo_unified_case_16"
    device_id = "TX-DEMO-MGMT-16"
    first = engine.ingest(_l1_alert_snapshot(l1_alert, demo_run_id=demo_run_id, source_tz=DEMO_SOURCE_TZ_KEY), association=None)
    second = engine.ingest(
        _l2_event_snapshot(
            {
                "event_id": "L2-DEMO-EVENT-016",
                "event_start_timestamp": "2020-01-01T05:30:00",
                "confirmation_timestamp": "2020-01-01T06:30:00",
                "event_end_timestamp": None,
                "end_status": None,
            },
            demo_run_id=demo_run_id,
            source_tz=DEMO_SOURCE_TZ_KEY,
            device_id=device_id,
        ),
        association=AssociationContext(association_rule="demo_scenario_overlap_v1", scenario_id="demo16_overlap"),
    )
    results.append(
        DemoCaseResult(
            case_id="CASE-16",
            group="management",
            title="Layer 3 management: Layer 1 critical + Layer 2 event merge keeps Layer 1 authority",
            expected={
                "created_incident": True,
                "second_created": False,
                "second_linked": True,
                "second_association_used": "demo_scenario_overlap_v1",
                "severity": "CRITICAL",
                "severity_origin": "LAYER1_AUTHORITY",
                "status": "ACTIVE",
            },
            actual={
                "first_created": first.created_incident,
                "second_created": second.created_incident,
                "second_linked": second.linked_source,
                "second_association_used": second.association_used,
                "unified_status": second.unified_status,
                "unified_severity": second.unified_severity,
                "unified_severity_origin": second.unified_severity_origin,
                "critical_episode_count": second.critical_episode_count,
            },
            passed=bool(
                first.created_incident
                and not second.created_incident
                and second.linked_source
                and second.association_used == "demo_scenario_overlap_v1"
                and second.unified_severity == "CRITICAL"
                and second.unified_severity_origin == "LAYER1_AUTHORITY"
                and second.unified_status == "ACTIVE"
            ),
            notes=[f"first_incident={first.unified_incident_key}", f"second_incident={second.unified_incident_key}"],
        )
    )

    # CASE-17: Layer 2-only confirmed event -> close via closed event -> CLOSED.
    demo_run_id = "demo_unified_case_17"
    device_id = "TX-DEMO-MGMT-17"
    created = engine.ingest(
        _l2_event_snapshot(
            {
                "event_id": "L2-DEMO-EVENT-017",
                "event_start_timestamp": "2020-01-01T05:30:00",
                "confirmation_timestamp": "2020-01-01T06:30:00",
                "event_end_timestamp": "2020-01-01T08:00:00",
                "end_status": "closed_by_exit_rule",
            },
            demo_run_id=demo_run_id,
            source_tz=DEMO_SOURCE_TZ_KEY,
            device_id=device_id,
            source_status_override="CLOSED",
        ),
        association=None,
    )
    results.append(
        DemoCaseResult(
            case_id="CASE-17",
            group="management",
            title="Layer 3 management: Layer 2-only confirmed event closed by event close",
            expected={"created_incident": True, "unified_status": "CLOSED"},
            actual={
                "created_incident": created.created_incident,
                "unified_status": created.unified_status,
                "source_status": created.source_status,
            },
            passed=bool(created.created_incident and created.unified_status == "CLOSED"),
            notes=["closed source event closes the Layer 2-only unified incident"],
        )
    )

    # CASE-18: close the critical episode on downgrade while retaining its history count.
    demo_run_id = "demo_unified_case_18"
    device_id = "TX-DEMO-MGMT-18"
    escalation_alert: dict[str, Any] = dict(l1_alert)
    escalation_alert["alert_id"] = "L1-DEMO-018"
    escalation_alert["device_id"] = device_id
    escalation_alert["status"] = "ACTIVE"
    escalation_alert["current_severity"] = "critical"
    escalation_alert["max_severity"] = "critical"
    escalation_alert["initial_severity"] = "critical"
    escalation_alert["critical_episode_count"] = 1
    escalation = engine.ingest(_l1_alert_snapshot(escalation_alert, demo_run_id=demo_run_id, source_tz=DEMO_SOURCE_TZ_KEY), association=None)
    downgrade_alert = dict(escalation_alert)
    downgrade_alert["current_severity"] = "warning"
    downgrade_alert["max_severity"] = "warning"
    downgrade_alert["initial_severity"] = "warning"
    downgrade_alert["critical_episode_count"] = 0
    downgraded = engine.ingest(_l1_alert_snapshot(downgrade_alert, demo_run_id=demo_run_id, source_tz=DEMO_SOURCE_TZ_KEY), association=None)
    open_episode_count = (
        engine.db.query(IncidentCriticalEpisode)
        .filter(
            IncidentCriticalEpisode.incident_id == downgraded.unified_incident_id,
            IncidentCriticalEpisode.exited_at_utc.is_(None),
        )
        .count()
    )
    results.append(
        DemoCaseResult(
            case_id="CASE-18",
            group="management",
            title="Layer 3 management: downgrade closes the critical episode and preserves its history count",
            expected={
                "critical_episode_count_after_critical": 1,
                "critical_episode_count_after_downgrade": 1,
                "severity_after_downgrade": downgraded.unified_severity,
                "open_critical_episodes_after_downgrade": 0,
            },
            actual={
                "critical_episode_count_after_critical": escalation.critical_episode_count,
                "critical_episode_count_after_downgrade": downgraded.critical_episode_count,
                "severity_after_downgrade": downgraded.unified_severity,
                "open_critical_episodes_after_downgrade": open_episode_count,
            },
            passed=bool(
                escalation.critical_episode_count == 1
                and downgraded.critical_episode_count == 1
                and downgraded.unified_severity == "WARNING"
                and open_episode_count == 0
            ),
            notes=["episode rows record closed historical episodes; the incident count is cumulative"],
        )
    )

    # CASE-19: duplicate ingest of the same source event must not duplicate incidents.
    demo_run_id = "demo_unified_case_19"
    device_id = "TX-DEMO-MGMT-19"
    dup_alert: dict[str, Any] = dict(l1_alert)
    dup_alert["alert_id"] = "L1-DEMO-019"
    dup_alert["device_id"] = device_id
    dup_alert["status"] = "ACTIVE"
    dup_alert["current_severity"] = "critical"
    dup_alert["max_severity"] = "critical"
    dup_alert["initial_severity"] = "critical"
    dup_alert["critical_episode_count"] = 1
    first = engine.ingest(_l1_alert_snapshot(dup_alert, demo_run_id=demo_run_id, source_tz=DEMO_SOURCE_TZ_KEY), association=None)
    second = engine.ingest(_l1_alert_snapshot(dup_alert, demo_run_id=demo_run_id, source_tz=DEMO_SOURCE_TZ_KEY), association=None)
    results.append(
        DemoCaseResult(
            case_id="CASE-19",
            group="management",
            title="Layer 3 management: duplicate source-event ingest is idempotent",
            expected={
                "first_created": True,
                "second_created": False,
                "second_linked_source": True,
                "second_association_used": "existing_source",
                "critical_episode_count": 1,
            },
            actual={
                "first_created": first.created_incident,
                "second_created": second.created_incident,
                "second_linked_source": second.linked_source,
                "second_association_used": second.association_used,
                "critical_episode_count": second.critical_episode_count,
            },
            passed=bool(
                first.created_incident
                and not second.created_incident
                and second.linked_source
                and second.association_used == "existing_source"
                and second.critical_episode_count == 1
            ),
            notes=["second ingest refreshed the same source event, no duplicate incident"],
        )
    )

    # CASE-20: Layer 2 close while Layer 1 open keeps the unified incident ACTIVE (L1 authority).
    demo_run_id = "demo_unified_case_20"
    device_id = "TX-DEMO-MGMT-20"
    l1_open_alert: dict[str, Any] = dict(l1_alert)
    l1_open_alert["alert_id"] = "L1-DEMO-020"
    l1_open_alert["device_id"] = device_id
    l1_open_alert["status"] = "ACTIVE"
    l1_open_alert["current_severity"] = "critical"
    l1_open_alert["max_severity"] = "critical"
    l1_open_alert["initial_severity"] = "critical"
    l1_open_alert["critical_episode_count"] = 1
    first = engine.ingest(_l1_alert_snapshot(l1_open_alert, demo_run_id=demo_run_id, source_tz=DEMO_SOURCE_TZ_KEY), association=None)
    second = engine.ingest(
        _l2_event_snapshot(
            {
                "event_id": "L2-DEMO-EVENT-020",
                "event_start_timestamp": "2020-01-01T05:30:00",
                "confirmation_timestamp": "2020-01-01T06:30:00",
                "event_end_timestamp": "2020-01-01T08:00:00",
                "end_status": "closed_by_exit_rule",
            },
            demo_run_id=demo_run_id,
            source_tz=DEMO_SOURCE_TZ_KEY,
            device_id=device_id,
            source_status_override="CLOSED",
        ),
        association=AssociationContext(association_rule="demo_scenario_overlap_v1", scenario_id="demo20_overlap"),
    )
    results.append(
        DemoCaseResult(
            case_id="CASE-20",
            group="management",
            title="Layer 3 management: Layer 2 close cannot close a Layer 1-driven incident",
            expected={"status": "ACTIVE", "severity": "CRITICAL"},
            actual={
                "status": second.unified_status,
                "severity": second.unified_severity,
                "severity_origin": second.unified_severity_origin,
                "source_status": second.source_status,
            },
            passed=bool(second.unified_status == "ACTIVE" and second.unified_severity == "CRITICAL"),
            notes=["Layer 2 closed event ingested while Layer 1 source stayed open"],
        )
    )

    return results


def _run_layer3_dq_cases(engine: Layer3DecisionEngine) -> list[DemoCaseResult]:
    results: list[DemoCaseResult] = []

    # CASE-21: Layer 1 stale -> unified STALE + data quality STALE.
    stale_alert: dict[str, Any] = {
        "alert_id": "L1-DEMO-021",
        "device_id": "TX-DEMO-DQ-21",
        "rule_id": "L1_ATI_HIGH",
        "rule_name": "Current-temperature anomaly",
        "parameter": "ATI",
        "status": "STALE",
        "initial_severity": "critical",
        "current_severity": "critical",
        "max_severity": "critical",
        "critical_episode_count": 1,
        "severity_history": [],
        "severity_changed_at": "2020-01-01T00:00:00+00:00",
        "started_at": "2020-01-01T05:30:00",
        "confirmed_at": "2020-01-01T06:30:00",
        "last_updated_at": "2020-01-01T20:30:00",
        "closed_at": None,
        "closure_reason": "stale_timeout",
        "stale_since": "2020-01-01T10:30:00",
        "stale_reason": "missing_readings",
        "source": "layer1",
    }
    stale_result = engine.ingest(_l1_alert_snapshot(stale_alert, demo_run_id="demo_unified_case_21", source_tz=DEMO_SOURCE_TZ_KEY), association=None)
    results.append(
        DemoCaseResult(
            case_id="CASE-21",
            group="data_quality",
            title="Layer 3 data-quality case 21: Layer 1 stale maps to unified STALE + DQ STALE",
            expected={"unified_status": "STALE", "data_quality_status": "STALE"},
            actual={
                "created_incident": stale_result.created_incident,
                "unified_status": stale_result.unified_status,
                "unified_data_quality_status": stale_result.unified_data_quality_status,
                "unified_data_quality_reason": stale_result.unified_data_quality_reason,
                "source_status": stale_result.source_status,
            },
            passed=bool(
                stale_result.created_incident
                and stale_result.unified_status == "STALE"
                and stale_result.unified_data_quality_status == "STALE"
            ),
            notes=[f"closure_reason={stale_result.unified_data_quality_reason}"],
        )
    )

    # CASE-22: Layer 2 unreliable on open L2-only incident -> DQ UNRELIABLE, incident stays ACTIVE.
    demo_run_id = "demo_unified_case_22"
    device_id = "TX-DEMO-DQ-22"
    created = engine.ingest(
        _l2_event_snapshot(
            {
                "event_id": "L2-DEMO-EVENT-022",
                "event_start_timestamp": "2020-01-01T05:30:00",
                "confirmation_timestamp": "2020-01-01T06:30:00",
                "event_end_timestamp": None,
                "end_status": None,
            },
            demo_run_id=demo_run_id,
            source_tz=DEMO_SOURCE_TZ_KEY,
            device_id=device_id,
        ),
        association=None,
    )
    unreliable = engine.ingest_layer2_state("UNRELIABLE", device_id=device_id, demo_run_id=demo_run_id, snapshot_at_utc=_now(), payload={"reason": "confirmation_suspended"})
    results.append(
        DemoCaseResult(
            case_id="CASE-22",
            group="data_quality",
            title="Layer 3 data-quality case 22: Layer 2 unreliable keeps incident open and flags DQ UNRELIABLE",
            expected={"created_incident": True, "dq_status": "UNRELIABLE"},
            actual={
                "created_incident": created.created_incident,
                "unified_status": created.unified_status,
                "dq_status_after_unreliable": unreliable.unified_data_quality_status,
                "dq_reason_after_unreliable": unreliable.unified_data_quality_reason,
                "ignored": unreliable.ignored,
            },
            passed=bool(
                created.created_incident
                and created.unified_status == "ACTIVE"
                and unreliable.unified_data_quality_status == "UNRELIABLE"
            ),
            notes=["state-only UNRELIABLE snapshot never closes an open incident"],
        )
    )

    # CASE-23: Layer 2 unavailable -> DQ UNAVAILABLE, no incident.
    unavailable = engine.ingest_layer2_state("UNAVAILABLE", device_id="TX-DEMO-DQ-23", demo_run_id="demo_unified_case_23", snapshot_at_utc=_now(), payload={"reason": "backend_unavailable"})
    results.append(
        DemoCaseResult(
            case_id="CASE-23",
            group="data_quality",
            title="Layer 3 data-quality case 23: Layer 2 unavailable reported as DQ UNAVAILABLE, no incident",
            expected={"ignored": True, "dq_status": "UNAVAILABLE"},
            actual={
                "ignored": unavailable.ignored,
                "dq_status": unavailable.unified_data_quality_status,
                "dq_reason": unavailable.unified_data_quality_reason,
            },
            passed=bool(unavailable.ignored and unavailable.unified_data_quality_status == "UNAVAILABLE"),
            notes=["no source event -> no incident; DQ surfaced explicitly"],
        )
    )

    # CASE-24: recovery -> event close -> incident CLOSED, DQ back to NORMAL.
    demo_run_id = "demo_unified_case_24"
    device_id = "TX-DEMO-DQ-24"
    closed = engine.ingest(
        _l2_event_snapshot(
            {
                "event_id": "L2-DEMO-EVENT-024",
                "event_start_timestamp": "2020-01-01T05:30:00",
                "confirmation_timestamp": "2020-01-01T06:30:00",
                "event_end_timestamp": "2020-01-01T08:00:00",
                "end_status": "closed_by_exit_rule",
            },
            demo_run_id=demo_run_id,
            source_tz=DEMO_SOURCE_TZ_KEY,
            device_id=device_id,
            source_status_override="CLOSED",
        ),
        association=None,
    )
    recovered_state = engine.ingest_layer2_state("NORMAL", device_id=device_id, demo_run_id=demo_run_id, snapshot_at_utc=_now(), payload={"reason": "event_closed"})
    results.append(
        DemoCaseResult(
            case_id="CASE-24",
            group="data_quality",
            title="Layer 3 data-quality case 24: recovery closes incident and restores DQ NORMAL",
            expected={"incident_closed": closed.unified_status == "CLOSED", "dq_after_recovery": "NORMAL"},
            actual={
                "unified_status": closed.unified_status,
                "dq_after_recovery": recovered_state.unified_data_quality_status,
                "dq_reason_after_recovery": recovered_state.unified_data_quality_reason,
            },
            passed=bool(closed.unified_status == "CLOSED" and recovered_state.unified_data_quality_status == "NORMAL"),
            notes=["recovery path: event close -> incident CLOSED -> source state NORMAL -> DQ NORMAL"],
        )
    )

    # CASE-25: warming-up -> no score -> no incident.
    warming = engine.ingest_layer2_state("WARMING_UP", device_id="TX-DEMO-DQ-25", demo_run_id="demo_unified_case_25", snapshot_at_utc=_now(), payload={"reason": "buffer_not_full"})
    results.append(
        DemoCaseResult(
            case_id="CASE-25",
            group="data_quality",
            title="Layer 3 data-quality case 25: warming-up produces no incident",
            expected={"created_incident": False, "unified_status": None},
            actual={
                "created_incident": warming.created_incident,
                "unified_status": warming.unified_status,
                "ignored": warming.ignored,
                "source_status": warming.source_status,
            },
            passed=bool(not warming.created_incident and warming.ignored),
            notes=["warm-up state never creates an incident and is not treated as DQ abnormal"],
        )
    )

    return results


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def run_25_case_demo() -> int:
    load_models()
    engine = create_engine(DEMO_DB_URL)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    layer3 = Layer3DecisionEngine(db)

    rule_set = RuleSet.load(CONFIG_DIR)
    source_tz = ZoneInfo(str(rule_set.settings.source_timezone_name or DEMO_SOURCE_TZ_KEY))

    all_results: list[DemoCaseResult] = []
    all_results.extend(_run_approved_normal_cases(engine=layer3, rule_set=rule_set, source_tz=source_tz, normal_cases_path=REPO_ROOT / "baseline_precheck" / "normal_cases.json"))
    all_results.extend(_run_layer1_safety_cases(engine=layer3, rule_set=rule_set, source_tz=source_tz))
    all_results.extend(_run_layer2_ai_cases(engine=layer3, source_tz=source_tz))
    all_results.extend(_run_layer3_management_cases(layer3))
    all_results.extend(_run_layer3_dq_cases(layer3))

    ordered = sorted(all_results, key=lambda r: r.case_id)
    payload = {
        "report_version": PHASE6_DEMO_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "demo_version": PHASE6_DEMO_VERSION,
        "case_count": len(ordered),
        "cases": [r.to_dict() for r in ordered],
        "summary": {
            "total_cases": len(ordered),
            "passed_cases": sum(1 for r in ordered if r.passed),
            "failed_cases": sum(1 for r in ordered if not r.passed),
            "groups": {
                "normal": sum(1 for r in ordered if r.group == "normal"),
                "safety": sum(1 for r in ordered if r.group == "safety"),
                "ai": sum(1 for r in ordered if r.group == "ai"),
                "management": sum(1 for r in ordered if r.group == "management"),
                "data_quality": sum(1 for r in ordered if r.group == "data_quality"),
            },
        },
    }

    DEMO_OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    DEMO_OUTPUT_PATH.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")

    print(json.dumps(payload["summary"], indent=2))
    failed = [r for r in ordered if not r.passed]
    for r in ordered:
        flag = "PASS" if r.passed else "FAIL"
        print(f"{r.case_id} [{r.group}] {flag} {r.title}")
        if not r.passed:
            print("   expected:", json.dumps(r.expected, default=str))
            print("   actual:", json.dumps(r.actual, default=str))
            print("   notes:", r.notes)

    db.close()
    engine.dispose()

    return 0 if not failed else 1


def main() -> int:
    return run_25_case_demo()


if __name__ == "__main__":
    raise SystemExit(main())
