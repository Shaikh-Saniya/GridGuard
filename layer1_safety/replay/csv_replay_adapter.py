"""Layer 1-only CSV replay adapter (§16, §17).

Feeds the supplied cleaned/historical CSV through the exact same
:class:`SafetyEngine` used by the API - no separate simplified evaluator,
no bypassing of persistence, state transitions or timestamp validation.

Source timestamps are preserved; naive timestamps are interpreted in the
configured source timezone (Asia/Kolkata). The replay is deterministic: the
machine's wall clock is never used, and end-of-stream timeouts are evaluated
only against an explicit ``end_utc`` if the caller supplies one (§9.5).
"""

from __future__ import annotations

import csv
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..engine.safety_engine import SafetyEngine


def _parse_value(text: str | None) -> float | None:
    if text is None:
        return None
    stripped = text.strip()
    if not stripped:
        return None
    try:
        value = float(stripped)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return value


def load_readings_from_csv(
    csv_path: str | Path,
    *,
    device_id: str = "T1",
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Read and sort readings from the cleaned dataset (§16 items 1-5)."""

    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Replay dataset not found: {path}")

    readings: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            timestamp = (row.get("DeviceTimeStamp") or "").strip()
            readings.append(
                {
                    "device_id": device_id,
                    "timestamp": timestamp,
                    "ATI": _parse_value(row.get("ATI")),
                    "OTI": _parse_value(row.get("OTI")),
                    "OTI_ATI_DIFF": _parse_value(row.get("OTI_ATI_DIFF")),
                    "CURRENT_AGG": _parse_value(row.get("CURRENT_AGG")),
                    "VOLTAGE_AGG": _parse_value(row.get("VOLTAGE_AGG")),
                }
            )
            if limit is not None and len(readings) >= limit:
                break

    # Sort chronologically per device; preserve source timestamps (§16 item 5).
    readings.sort(key=lambda reading: reading["timestamp"])
    return readings


def replay_csv(
    engine: SafetyEngine,
    csv_path: str | Path,
    *,
    device_id: str = "T1",
    limit: int | None = None,
    end_utc: datetime | None = None,
) -> dict[str, Any]:
    """Replay a dataset through the engine and produce a machine-readable report."""

    readings = load_readings_from_csv(csv_path, device_id=device_id, limit=limit)

    counts = {
        "rows_read": len(readings),
        "accepted": 0,
        "duplicate_ignored": 0,
        "rejected": 0,
        "gaps": 0,
        "rejected_by_code": {},
        "gap_durations_seconds": [],
        "missing_parameter_observations": 0,
        "invalid_parameter_observations": 0,
    }

    for reading in readings:
        result = engine.process_reading(reading)
        if result.status == "accepted":
            counts["accepted"] += 1
            if result.gap_detected:
                counts["gaps"] += 1
                counts["gap_durations_seconds"].append(result.gap_seconds)
            counts["missing_parameter_observations"] += sum(
                1 for evaluation in result.evaluations if evaluation.quality == "MISSING"
            )
            counts["invalid_parameter_observations"] += sum(
                1 for evaluation in result.evaluations if evaluation.quality == "INVALID"
            )
        elif result.status == "duplicate_ignored":
            counts["duplicate_ignored"] += 1
        else:
            counts["rejected"] += 1
            code = result.error_code or "unknown"
            counts["rejected_by_code"][code] = counts["rejected_by_code"].get(code, 0) + 1

    # Deterministic end-of-replay timeout evaluation (§9.5): only if the
    # caller supplies an explicit end timestamp. Wall clock is never used.
    stale_timeout_closures = []
    if end_utc is not None:
        stale_timeout_closures = engine.finalize_replay(end_utc=end_utc)

    alerts = engine.all_alerts()
    by_rule: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    by_status: dict[str, int] = {}
    by_closure: dict[str, int] = {}
    by_month: dict[str, int] = {}
    durations_minutes: list[float] = []

    for alert in alerts:
        by_rule[alert["rule_id"]] = by_rule.get(alert["rule_id"], 0) + 1
        by_severity[alert["current_severity"]] = by_severity.get(alert["current_severity"], 0) + 1
        by_status[alert["status"]] = by_status.get(alert["status"], 0) + 1
        if alert["closure_reason"]:
            by_closure[alert["closure_reason"]] = by_closure.get(alert["closure_reason"], 0) + 1
        if alert["started_at"]:
            month = alert["started_at"][:7]
            by_month[month] = by_month.get(month, 0) + 1
        if alert["started_at"] and alert["closed_at"]:
            start = datetime.fromisoformat(alert["started_at"])
            end = datetime.fromisoformat(alert["closed_at"])
            durations_minutes.append((end - start).total_seconds() / 60.0)

    durations_minutes.sort()
    persistence_failures = sum(
        1 for entry in engine.audit if entry.get("event") == "persistence_failed"
    )
    retry_attempts = sum(1 for entry in engine.audit if entry.get("event") == "retry_attempt")

    return {
        "report_type": "layer1_replay_report",
        "dataset_path": str(Path(csv_path).resolve()),
        "row_count": counts["rows_read"],
        "device_id": device_id,
        "configuration_version": engine.rule_set.configuration_version,
        "configuration_hash": engine.rule_set.settings.configuration_hash,
        "source_timezone": engine.rule_set.settings.source_timezone_name,
        "sampling_interval_seconds": engine.rule_set.settings.expected_interval_seconds,
        "accepted": counts["accepted"],
        "rejected": counts["rejected"],
        "rejected_by_code": counts["rejected_by_code"],
        "duplicate_ignored": counts["duplicate_ignored"],
        "gap_count": counts["gaps"],
        "gap_durations_seconds": {
            "count": len(counts["gap_durations_seconds"]),
            "max": max(counts["gap_durations_seconds"]) if counts["gap_durations_seconds"] else 0.0,
            "total": sum(counts["gap_durations_seconds"]),
        },
        "missing_parameter_observations": counts["missing_parameter_observations"],
        "invalid_parameter_observations": counts["invalid_parameter_observations"],
        "alert_counts_by_rule": by_rule,
        "alert_counts_by_severity": by_severity,
        "alert_counts_by_status": by_status,
        "alert_counts_by_closure_reason": by_closure,
        "stale_timeout_closures": len(stale_timeout_closures),
        "alert_count_by_month": dict(sorted(by_month.items())),
        "alert_durations_minutes": {
            "count": len(durations_minutes),
            "mean": sum(durations_minutes) / len(durations_minutes) if durations_minutes else 0.0,
            "max": durations_minutes[-1] if durations_minutes else 0.0,
        },
        "persistence_failures": persistence_failures,
        "persistence_retry_attempts": retry_attempts,
        "end_of_stream_policy": (
            "explicit_end_timestamp_evaluated" if end_utc is not None else "unresolved_stale_events_left_stale"
        ),
    }
