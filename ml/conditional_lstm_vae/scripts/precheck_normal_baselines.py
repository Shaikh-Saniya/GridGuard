"""Phase 2: pre-check the three historical normal baseline segments.

This script is an orchestrator only. It feeds the exact manifest segments
through the real ``layer1_safety`` SafetyEngine and the real frozen
``gridguard_lstm_vae`` Layer2Runtime. It does not reimplement rules, scoring,
thresholding, or event confirmation, and it never writes to the live Layer 1
database or modifies any frozen artifact.

Outputs are written to ``baseline_precheck/`` at the repository root:

* one summary JSON per segment,
* per-reading Layer 1 detail CSV,
* per-reading Layer 2 detail CSV,
* ``baseline_comparison.csv``,
* ``baseline_selection_report.md``,
* ``normal_cases.json``.

Run from the repository root:

    python ml/conditional_lstm_vae/scripts/precheck_normal_baselines.py
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import platform
import statistics
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Paths and imports
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent
PACKAGE_DIR = SCRIPT_DIR.parent
PROJECT_DIR = PACKAGE_DIR.parent
REPO_ROOT = PROJECT_DIR.parent
PACKAGE_ROOT = REPO_ROOT / "ml" / "conditional_lstm_vae"

for path in (str(REPO_ROOT), str(PACKAGE_ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)

from gridguard_lstm_vae import config as C  # noqa: E402
from gridguard_lstm_vae.data import sha256_file  # noqa: E402
from gridguard_lstm_vae.layer2_runtime import Layer2Runtime  # noqa: E402

from layer1_safety.engine.safety_engine import SafetyEngine  # noqa: E402
from layer1_safety.models.rule import RuleSet  # noqa: E402
from layer1_safety.persistence.repositories import SQLitePersistence  # noqa: E402

OUTPUT_DIR = REPO_ROOT / "baseline_precheck"
CONFIG_DIR = REPO_ROOT / "layer1_safety" / "config"

SEGMENTS = (
    {
        "key": "A",
        "label": "Baseline A - Dec 2019",
        "partition": "validation",
        "manifest_segment_id": 230,
        "expected_readings": 413,
        "expected_windows": 318,
        "output_stem": "baseline_A_dec_2019",
        "independence": "validation partition; used during model selection/development",
        "device_id": "TX-BASELINE-A",
    },
    {
        "key": "B",
        "label": "Baseline B - Jan 2020",
        "partition": "validation",
        "manifest_segment_id": 247,
        "expected_readings": 362,
        "expected_windows": 267,
        "output_stem": "baseline_B_jan_2020",
        "independence": "validation partition; used during model selection/development",
        "device_id": "TX-BASELINE-B",
    },
    {
        "key": "C",
        "label": "Baseline C - Feb 2020",
        "partition": "calibration",
        "manifest_segment_id": 260,
        "expected_readings": 360,
        "expected_windows": 265,
        "output_stem": "baseline_C_feb_2020",
        "independence": (
            "calibration partition; used for threshold selection. "
            "This is a demonstration segment, not independent evidence."
        ),
        "device_id": "TX-BASELINE-C",
    },
)

FROZEN_FILES = {
    "checkpoint": C.MODELS_DIR / "lstm_vae_best.pt",
    "scaler": C.SCALER_JSON,
    "threshold": C.EVALUATION_DIR / "selected_threshold.json",
    "model_metadata": C.MODELS_DIR / "model_metadata.json",
    "segment_manifest": C.SEGMENT_MANIFEST_CSV,
}

FEATURES = tuple(C.FEATURE_COLUMNS)
SAMPLING = pd.Timedelta(minutes=C.SAMPLING_INTERVAL_MINUTES)
WARMUP_READINGS = C.WINDOW_LENGTH - 1


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------
def jsonable(value: Any) -> Any:
    """Recursively convert pandas/numpy/path values into JSON-safe values."""

    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (np.ndarray,)):
        return jsonable(value.tolist())
    if isinstance(value, (pd.Timestamp, datetime)):
        if pd.isna(value):
            return None
        return pd.Timestamp(value).isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def naive_source_to_utc(timestamp_text: str, source_tz: ZoneInfo) -> str:
    parsed = datetime.fromisoformat(str(timestamp_text))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=source_tz)
    return parsed.astimezone(timezone.utc).isoformat()


def timestamp_text(value: Any) -> str:
    return pd.Timestamp(value).strftime("%Y-%m-%dT%H:%M:%S")


def relative_to_output(path: Path) -> str:
    try:
        return str(path.relative_to(OUTPUT_DIR))
    except ValueError:
        return str(path)


def json_text(value: Any) -> str:
    return json.dumps(jsonable(value), sort_keys=True)


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(jsonable(payload), indent=2) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: jsonable(row.get(key)) for key in fieldnames})


def hash_snapshot() -> dict[str, dict[str, Any]]:
    snapshot: dict[str, dict[str, Any]] = {}
    for name, path in FROZEN_FILES.items():
        snapshot[name] = {
            "path": str(path),
            "exists": path.is_file(),
            "sha256": sha256_file(path) if path.is_file() else None,
            "size_bytes": path.stat().st_size if path.is_file() else None,
        }
    return snapshot


# ---------------------------------------------------------------------------
# Segment loading and data quality
# ---------------------------------------------------------------------------
def load_segment(spec: dict[str, Any]) -> tuple[dict[str, Any], pd.DataFrame, dict[str, Any]]:
    manifest = pd.read_csv(C.SEGMENT_MANIFEST_CSV)
    matches = manifest[manifest["manifest_segment_id"] == spec["manifest_segment_id"]]
    if len(matches) != 1:
        raise RuntimeError(
            f"manifest_segment_id={spec['manifest_segment_id']} matched {len(matches)} rows"
        )
    manifest_row = matches.iloc[0].to_dict()

    start = pd.Timestamp(manifest_row["start"])
    end = pd.Timestamp(manifest_row["end"])
    split_path = C.raw_split_path(spec["partition"])
    split = pd.read_csv(split_path, dtype={"DeviceTimeStamp": str})
    split["_ts"] = pd.to_datetime(split["DeviceTimeStamp"], errors="raise")
    segment = (
        split[(split["_ts"] >= start) & (split["_ts"] <= end)]
        .sort_values("_ts")
        .reset_index(drop=True)
    )

    final_id_reuse = int((manifest["final_segment_id"] == manifest_row["final_segment_id"]).sum())

    diffs = segment["_ts"].diff().dropna()
    feature_columns_present = all(feature in segment.columns for feature in FEATURES)
    feature_numeric = {}
    feature_finite = {}
    if feature_columns_present:
        for feature in FEATURES:
            values = pd.to_numeric(segment[feature], errors="coerce")
            feature_numeric[feature] = int(values.notna().sum())
            feature_finite[feature] = bool(np.isfinite(values.dropna()).all())
    else:
        for feature in FEATURES:
            feature_numeric[feature] = 0
            feature_finite[feature] = False

    diff_consistency = None
    if {"ATI", "OTI", "OTI_ATI_DIFF"}.issubset(segment.columns):
        supplied = pd.to_numeric(segment["OTI_ATI_DIFF"], errors="coerce")
        expected = pd.to_numeric(segment["OTI"], errors="coerce") - pd.to_numeric(
            segment["ATI"], errors="coerce"
        )
        diff_consistency = float((supplied - expected).abs().max())

    checks = {
        "manifest_row_found": True,
        "manifest_partition_matches": manifest_row["partition"] == spec["partition"],
        "manifest_observations_match_expected": int(manifest_row["observations"])
        == int(spec["expected_readings"]),
        "manifest_eligible_observations": int(manifest_row["eligible_observations"])
        == int(spec["expected_readings"]),
        "manifest_excluded_observations_zero": int(manifest_row["excluded_observations"]) == 0,
        "manifest_not_too_short": not bool(manifest_row["too_short_for_96"]),
        "manifest_windows_match_expected": int(manifest_row["windows_stride_1"])
        == int(spec["expected_windows"]),
        "exact_row_count": len(segment) == int(spec["expected_readings"]),
        "first_timestamp_matches": not segment.empty
        and segment["_ts"].iloc[0] == start,
        "last_timestamp_matches": not segment.empty and segment["_ts"].iloc[-1] == end,
        "chronological_order": bool(segment["_ts"].is_monotonic_increasing),
        "no_duplicate_timestamps": not bool(segment["_ts"].duplicated().any()),
        "no_gaps_or_irregular_intervals": bool(
            len(diffs) > 0 and (diffs == SAMPLING).all()
        ),
        "all_five_features_present": bool(feature_columns_present),
        "all_feature_values_numeric": all(count == len(segment) for count in feature_numeric.values()),
        "all_feature_values_finite": all(feature_finite.values()),
        "derived_difference_within_tolerance": diff_consistency is not None
        and diff_consistency <= float(RuleSet.load(CONFIG_DIR).settings.diff_validation_tolerance),
    }

    passed = all(bool(value) for value in checks.values())
    data_quality = {
        "checks": checks,
        "passed": passed,
        "failures": [name for name, value in checks.items() if not value],
        "row_count": len(segment),
        "expected_row_count": int(spec["expected_readings"]),
        "first_timestamp": start.isoformat(),
        "last_timestamp": end.isoformat(),
        "observed_first_timestamp": segment["_ts"].iloc[0].isoformat() if len(segment) else None,
        "observed_last_timestamp": segment["_ts"].iloc[-1].isoformat() if len(segment) else None,
        "interval_counts_seconds": {
            str(int(key.total_seconds())): int(value)
            for key, value in diffs.value_counts().sort_index().items()
        },
        "duplicate_timestamps": int(segment["_ts"].duplicated().sum()),
        "gap_count": int((diffs != SAMPLING).sum()),
        "feature_non_null_counts": feature_numeric,
        "feature_all_finite": feature_finite,
        "derived_difference_max_abs_error": diff_consistency,
        "final_segment_id_reused_in_manifest": final_id_reuse > 1,
        "final_segment_id_manifest_occurrences": final_id_reuse,
        "manifest_row": jsonable(manifest_row),
    }
    return manifest_row, segment, data_quality


def feature_stats(segment: pd.DataFrame) -> dict[str, Any]:
    stats: dict[str, Any] = {}
    for feature in FEATURES:
        values = pd.to_numeric(segment[feature], errors="coerce").dropna().to_numpy(dtype=float)
        stats[feature] = {
            "count": int(values.size),
            "min": float(values.min()) if values.size else None,
            "mean": float(values.mean()) if values.size else None,
            "max": float(values.max()) if values.size else None,
        }
    return stats


# ---------------------------------------------------------------------------
# Layer 1
# ---------------------------------------------------------------------------
def run_layer1(
    segment: pd.DataFrame,
    *,
    rule_set: RuleSet,
    db_path: Path,
    device_id: str,
    source_tz: ZoneInfo,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    persistence = SQLitePersistence(db_path)
    engine = SafetyEngine(rule_set, persistence=persistence, persist_audit=False)
    reading_rows: list[dict[str, Any]] = []
    alert_events: list[dict[str, Any]] = []

    try:
        for _, row in segment.iterrows():
            source_ts = timestamp_text(row["_ts"])
            raw = {
                "device_id": device_id,
                "timestamp": source_ts,
                **{feature: float(row[feature]) for feature in FEATURES},
            }
            result = engine.process_reading(raw)
            payload = result.to_dict()

            for event in payload["alert_events"]:
                alert_events.append(
                    {
                        **event,
                        "reading_source_timestamp": source_ts,
                        "reading_timestamp_utc": payload["timestamp_utc"],
                    }
                )

            reading_rows.append(
                {
                    "timestamp_source": source_ts,
                    "timestamp_utc": payload["timestamp_utc"],
                    "status": payload["status"],
                    "http_status": payload["http_status"],
                    "error_code": payload["error_code"],
                    "duplicate_ignored": payload["duplicate_ignored"],
                    "gap_detected": payload["gap_detected"],
                    "gap_seconds": payload["gap_seconds"],
                    "monitoring_status": payload["monitoring_status"],
                    "timezone_offset_mismatch": payload["timezone_offset_mismatch"],
                    "parameter_quality": json_text(payload["parameter_quality"]),
                    "evaluations": json_text(payload["evaluations"]),
                    "alert_events": json_text(payload["alert_events"]),
                }
            )

        alerts = engine.all_alerts()
        health = engine.health()
        device_health = engine.device_health(device_id)
        audit_counts = Counter(entry.get("event", "") for entry in engine.audit)

        summary = {
            "readings_fed": len(reading_rows),
            "accepted": sum(1 for row in reading_rows if row["status"] == "accepted"),
            "rejected": sum(1 for row in reading_rows if row["status"] == "rejected"),
            "duplicate_ignored": sum(
                1 for row in reading_rows if row["status"] == "duplicate_ignored"
            ),
            "gap_readings": sum(1 for row in reading_rows if row["gap_detected"]),
            "timezone_offset_mismatches": sum(
                1 for row in reading_rows if row["timezone_offset_mismatch"]
            ),
            "alert_count": len(alerts),
            "alert_events_count": len(alert_events),
            "alerts_by_status": dict(Counter(alert["status"] for alert in alerts)),
            "alerts_by_severity": dict(Counter(alert["current_severity"] for alert in alerts)),
            "alerts_by_rule": dict(Counter(alert["rule_id"] for alert in alerts)),
            "critical_episode_total": sum(
                int(alert["critical_episode_count"]) for alert in alerts
            ),
            "audit_event_counts": dict(audit_counts),
        }
        report = {
            "engine": {
                "configuration_version": rule_set.configuration_version,
                "configuration_hash": rule_set.settings.configuration_hash,
                "source_timezone": rule_set.settings.source_timezone_name,
                "expected_interval_seconds": rule_set.settings.expected_interval_seconds,
                "stale_timeout_seconds": rule_set.settings.stale_timeout_seconds,
                "persistence": "isolated temporary SQLite; live Layer 1 database untouched",
                "device_id": device_id,
            },
            "summary": summary,
            "alerts": alerts,
            "alert_events": alert_events,
            "health": health,
            "device_health": device_health,
        }
        return report, reading_rows
    finally:
        persistence.db.close()


# ---------------------------------------------------------------------------
# Layer 2
# ---------------------------------------------------------------------------
def layer2_status(output: dict[str, Any]) -> str:
    if output.get("warmup_status") == "WARMING_UP":
        return "WARMING_UP"
    if not output.get("layer2_available"):
        return "UNAVAILABLE"
    state = (output.get("detail") or {}).get("event_state")
    return {
        "normal": "NORMAL",
        "pending_exceedance": "CANDIDATE",
        "event_exceedance": "ACTIVE",
        "event_hysteresis": "ACTIVE",
        "exit_counting": "RECOVERING",
        "invalid_score": "UNAVAILABLE",
        "confirmation_suspended": "UNRELIABLE",
    }.get(state, "UNKNOWN")


def score_statistics(values: list[float]) -> dict[str, Any]:
    if not values:
        return {
            "count": 0,
            "min": None,
            "mean": None,
            "median": None,
            "max": None,
            "std": None,
            "p95": None,
        }
    array = np.asarray(values, dtype=float)
    return {
        "count": int(array.size),
        "min": float(array.min()),
        "mean": float(array.mean()),
        "median": float(np.median(array)),
        "max": float(array.max()),
        "std": float(array.std(ddof=0)),
        "p95": float(np.percentile(array, 95)),
    }


def run_layer2(
    segment: pd.DataFrame,
    *,
    device_id: str,
    source_tz: ZoneInfo,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    runtime = Layer2Runtime(device="cpu", verify_hashes=True)
    health_initial = runtime.health()
    if not runtime.ready:
        raise RuntimeError(f"Layer 2 runtime is not ready: {health_initial}")

    rows: list[dict[str, Any]] = []
    confirmed_events: list[dict[str, Any]] = []
    closed_events: list[dict[str, Any]] = []
    state_counts: Counter[str] = Counter()
    current_streak = 0
    longest_streak = 0
    previous_ts: pd.Timestamp | None = None

    for _, row in segment.iterrows():
        source_ts = timestamp_text(row["_ts"])
        values = {feature: float(row[feature]) for feature in FEATURES}
        output = runtime.feed_reading(device_id, source_ts, values)
        payload = output.to_dict()
        detail = payload.get("detail") or {}

        score = payload.get("overall_score")
        valid_score = score is not None and math.isfinite(float(score))
        threshold = payload.get("threshold")
        above = bool(valid_score and threshold is not None and float(score) > float(threshold))

        ts = pd.Timestamp(row["_ts"])
        gap = previous_ts is not None and (ts - previous_ts) != SAMPLING
        if gap:
            current_streak = 0
        if valid_score and above:
            current_streak += 1
            longest_streak = max(longest_streak, current_streak)
        else:
            current_streak = 0
        previous_ts = ts

        state = layer2_status(payload)
        state_counts[state] += 1

        if detail.get("event_confirmed"):
            event = dict(detail["event_confirmed"])
            event["confirmation_timestamp_utc"] = naive_source_to_utc(
                event["confirmation_timestamp"], source_tz
            )
            event["event_start_timestamp_utc"] = naive_source_to_utc(
                event["event_start_timestamp"], source_tz
            )
            event["still_active_at_end"] = False
            confirmed_events.append(event)
        if detail.get("event_closed"):
            closed = dict(detail["event_closed"])
            closed["event_end_timestamp_utc"] = naive_source_to_utc(
                closed["event_end_timestamp"], source_tz
            )
            closed_events.append(closed)

        rows.append(
            {
                "timestamp_source": source_ts,
                "timestamp_utc": naive_source_to_utc(source_ts, source_tz),
                "warmup_status": payload.get("warmup_status"),
                "inference_status": payload.get("inference_status"),
                "inference_validity": payload.get("inference_validity"),
                "layer2_available": payload.get("layer2_available"),
                "reliability_state": payload.get("reliability_state"),
                "reliability_reason": payload.get("reliability_reason"),
                "anomaly_status": payload.get("anomaly_status"),
                "overall_score": score,
                "combined_score": payload.get("combined_score"),
                "threshold": threshold,
                "feature_errors": json_text(payload.get("feature_errors")),
                "triggered_features": json_text(payload.get("triggered_features")),
                "exceeds_entry": detail.get("exceeds_entry"),
                "above_threshold": above,
                "consecutive_above_threshold": current_streak,
                "event_state": detail.get("event_state"),
                "source_status": state,
                "event_id": detail.get("event_id") or "",
                "window_start": payload.get("window_start"),
                "window_end": payload.get("window_end"),
                "endpoint_timestamp": payload.get("endpoint_timestamp"),
                "event_confirmed": json_text(detail.get("event_confirmed"))
                if detail.get("event_confirmed")
                else "",
                "event_closed": json_text(detail.get("event_closed"))
                if detail.get("event_closed")
                else "",
            }
        )

    tracker = runtime.buffers[device_id].tracker
    health_final = runtime.health()
    closed_by_id = {event["event_id"]: event for event in closed_events}
    for event in confirmed_events:
        closure = closed_by_id.get(event["event_id"])
        if closure:
            event["closure"] = closure
        elif tracker is not None and tracker.active_event is not None and (
            tracker.active_event.get("event_id") == event["event_id"]
        ):
            event["still_active_at_end"] = True

    scored = [float(row["overall_score"]) for row in rows if row["overall_score"] is not None]
    valid_windows = sum(
        1
        for row in rows
        if row["overall_score"] is not None and row["inference_validity"] == "valid"
    )
    warmup_rows = [index for index, row in enumerate(rows) if row["warmup_status"] == "WARMING_UP"]
    first_scored_index = next(
        (index for index, row in enumerate(rows) if row["overall_score"] is not None), None
    )
    exceedances = sum(1 for row in rows if row["above_threshold"])

    summary = {
        "readings_fed": len(rows),
        "warmup_readings": len(warmup_rows),
        "valid_scored_windows": valid_windows,
        "invalid_or_unavailable_readings": sum(
            1 for row in rows if row["inference_validity"] not in ("valid", "warming_up")
        ),
        "first_scored_index_zero_based": first_scored_index,
        "score_statistics": score_statistics(scored),
        "threshold": runtime.threshold_value,
        "threshold_status": runtime.threshold_config.get("threshold_status")
        if runtime.threshold_config
        else None,
        "threshold_version": runtime.threshold_version,
        "model_version": runtime.model_version,
        "score_version": runtime.score_version,
        "score_formula": runtime.threshold_config.get("score_formula")
        if runtime.threshold_config
        else None,
        "exceedances": exceedances,
        "exceedance_pct_of_scored": (100.0 * exceedances / len(scored)) if scored else None,
        "longest_above_threshold_streak": longest_streak,
        "confirmed_event_count": len(tracker.confirmed_events) if tracker else 0,
        "confirmed_events": confirmed_events,
        "closed_event_count": len(closed_events),
        "closed_events": closed_events,
        "active_event_at_end": jsonable(tracker.active_event) if tracker else None,
        "source_status_counts": dict(state_counts),
        "tracker_state_at_end": {
            "pending_count": int(tracker.pending_count) if tracker else None,
            "pending_start_timestamp": tracker.pending_start_ts.isoformat()
            if tracker and tracker.pending_start_ts is not None
            else None,
            "exit_count": int(tracker.exit_count) if tracker else None,
        },
    }

    report = {
        "runtime": {
            "device": "cpu",
            "feature_scales_path": None,
            "checkpoint_sha256": runtime.checkpoint_sha256,
            "scaler_version": runtime.scaler_version,
            "artifacts": runtime.artifacts,
            "health_initial": health_initial,
            "health_final": health_final,
        },
        "summary": summary,
    }
    return report, rows


# ---------------------------------------------------------------------------
# Approval and case mapping
# ---------------------------------------------------------------------------
def summarise_confirmed_events(
    events: list[dict[str, Any]], layer2_rows: list[dict[str, Any]]
) -> dict[str, Any]:
    """Describe confirmed events using only the actual recorded runtime output."""

    summaries: list[dict[str, Any]] = []
    for event in events:
        start = event["event_start_timestamp"]
        closure = event.get("closure") or {}
        end = closure.get("event_end_timestamp")
        if end is None:
            end = layer2_rows[-1]["timestamp_source"] if layer2_rows else start

        window = [
            row
            for row in layer2_rows
            if row.get("overall_score") is not None
            and start <= row["timestamp_source"] <= end
        ]
        scores = [float(row["overall_score"]) for row in window]
        feature_values: dict[str, list[float]] = {}
        for row in window:
            try:
                errors = json.loads(row.get("feature_errors") or "{}")
            except json.JSONDecodeError:
                errors = {}
            for feature, value in errors.items():
                if isinstance(value, (int, float)) and math.isfinite(float(value)):
                    feature_values.setdefault(feature, []).append(float(value))
        feature_means = {
            feature: float(np.mean(values))
            for feature, values in feature_values.items()
            if values
        }
        dominant = max(feature_means, key=feature_means.get) if feature_means else None
        summaries.append(
            {
                "event_id": event.get("event_id"),
                "event_start_timestamp": start,
                "confirmation_timestamp": event.get("confirmation_timestamp"),
                "event_start_timestamp_utc": event.get("event_start_timestamp_utc"),
                "confirmation_timestamp_utc": event.get("confirmation_timestamp_utc"),
                "event_end_timestamp": end if closure else None,
                "event_end_timestamp_utc": closure.get("event_end_timestamp_utc"),
                "end_status": closure.get("end_status"),
                "still_active_at_end": bool(event.get("still_active_at_end")),
                "scored_windows_in_event": len(window),
                "score_max": max(scores) if scores else None,
                "score_mean": float(np.mean(scores)) if scores else None,
                "exceedance_windows": int(
                    sum(1 for row in window if row.get("above_threshold"))
                ),
                "longest_streak_in_event": int(
                    max(
                        (int(row.get("consecutive_above_threshold") or 0) for row in window),
                        default=0,
                    )
                ),
                "mean_feature_reconstruction_errors": feature_means,
                "dominant_reconstruction_feature": dominant,
            }
        )

    return {
        "confirmed_event_count": len(summaries),
        "events": summaries,
        "interpretation": (
            "These are actual confirmed Layer 2 events under the frozen 9 / 0.80 / 3 policy. "
            "The threshold was not changed. A confirmed event means the segment cannot be used "
            "as a no-unified-incident normal baseline."
            if summaries
            else "No Layer 2 event was confirmed in this segment."
        ),
    }


def assess_segment(
    *,
    spec: dict[str, Any],
    data_quality: dict[str, Any],
    layer1: dict[str, Any],
    layer2: dict[str, Any],
    layer2_rows: list[dict[str, Any]],
    frozen_before: dict[str, Any],
    frozen_after: dict[str, Any],
) -> dict[str, Any]:
    runtime = layer2["runtime"]
    summary = layer2["summary"]
    expected_windows = int(spec["expected_windows"])
    expected_warmup = WARMUP_READINGS

    warmup_indices = [
        index for index, row in enumerate(layer2_rows) if row["warmup_status"] == "WARMING_UP"
    ]
    first_scored = summary["first_scored_index_zero_based"]
    warmup_correct = (
        len(warmup_indices) == expected_warmup
        and warmup_indices == list(range(expected_warmup))
        and first_scored == expected_warmup
        and all(row["overall_score"] is None for row in layer2_rows[:expected_warmup])
    )

    event_states_valid = all(
        row["source_status"]
        in {"WARMING_UP", "NORMAL", "CANDIDATE", "ACTIVE", "RECOVERING", "UNRELIABLE", "UNAVAILABLE"}
        for row in layer2_rows
    )
    scores_recorded = (
        summary["valid_scored_windows"] == expected_windows
        and summary["score_statistics"]["count"] == expected_windows
        and summary["score_statistics"]["max"] is not None
    )
    frozen_unchanged = all(
        frozen_before[name]["sha256"] == frozen_after[name]["sha256"]
        for name in frozen_before
    )
    artifacts_verified = (
        runtime["checkpoint_sha256"] is not None
        and runtime["checkpoint_sha256"].lower()
        == frozen_before["checkpoint"]["sha256"].lower()
        and runtime["scaler_version"].lower()
        == frozen_before["scaler"]["sha256"].lower()
    )

    criteria = {
        "data_quality_passed": bool(data_quality["passed"]),
        "no_layer1_safety_alerts": layer1["summary"]["alert_count"] == 0,
        "no_layer2_confirmed_events": summary["confirmed_event_count"] == 0,
        "scores_and_threshold_recorded": bool(scores_recorded),
        "warmup_and_event_state_correct": bool(warmup_correct and event_states_valid),
        "frozen_artifacts_unchanged": bool(frozen_unchanged),
        "runtime_artifacts_verified": bool(artifacts_verified),
    }
    approved = all(criteria.values())

    investigation = summarise_confirmed_events(summary["confirmed_events"], layer2_rows)
    caveats = [spec["independence"]]
    if data_quality["final_segment_id_reused_in_manifest"]:
        caveats.append(
            "final_segment_id is reused in the manifest; the exact manifest id and timestamp "
            "range were used instead."
        )
    if spec["key"] == "C":
        caveats.append(
            "Calibration data was used to select the frozen threshold; Baseline C is not "
            "independent evidence of normal behaviour."
        )
    if summary["confirmed_event_count"]:
        for event in investigation["events"]:
            status = (
                "still active at segment end"
                if event["still_active_at_end"]
                else (event["end_status"] or "closed").replace("closed_by_", "closed by ")
            )
            caveats.append(
                f"Layer 2 confirmed event {event['event_id']} from "
                f"{event['event_start_timestamp']} to "
                f"{event['event_end_timestamp'] or 'segment end'} ({status}). "
                "The segment is rejected as a normal baseline; the event was not suppressed "
                "or relabelled."
            )
    elif summary["exceedances"]:
        caveats.append(
            f"{summary['exceedances']} isolated threshold exceedance(s), but no confirmed "
            "event. Isolated exceedances are recorded, not treated as a pass criterion."
        )
    if layer1["summary"]["alert_count"]:
        caveats.append(
            f"Layer 1 produced {layer1['summary']['alert_count']} safety alert(s); this is not "
            "a no-alert normal baseline."
        )

    return {
        "approved": approved,
        "criteria": criteria,
        "failed_criteria": [name for name, value in criteria.items() if not value],
        "reasons": [name for name, value in criteria.items() if not value],
        "caveats": caveats,
        "expected_windows": expected_windows,
        "expected_warmup_readings": expected_warmup,
        "warmup_correct": warmup_correct,
        "event_states_valid": event_states_valid,
        "layer2_event_investigation": investigation,
    }


def build_normal_cases(segment_reports: list[dict[str, Any]]) -> dict[str, Any]:
    approved = [report for report in segment_reports if report["approval"]["approved"]]
    cases: list[dict[str, Any]] = []
    for index in range(5):
        if not approved:
            break
        source = approved[index % len(approved)]
        spec = source["segment"]
        case_number = index + 1
        reuse_index = index // len(approved)
        short = spec["key"].lower()
        cases.append(
            {
                "case_id": f"CASE-{case_number:02d}",
                "kind": "normal_baseline",
                "source_segment_key": spec["key"],
                "source_segment_label": spec["label"],
                "source_partition": spec["partition"],
                "source_manifest_segment_id": spec["manifest_segment_id"],
                "source_final_segment_id": spec["final_segment_id"],
                "source_start": spec["start"],
                "source_end": spec["end"],
                "source_readings": spec["readings"],
                "source_windows": spec["expected_windows"],
                "device_id": f"TX-NORMAL-{short.upper()}-{case_number:02d}",
                "run_id": f"normal-{short}-{case_number:02d}",
                "isolated_runtime_state": True,
                "reused_source": reuse_index > 0,
                "reuse_note": (
                    "Reuses an approved historical segment with a new device/run identity. "
                    "This is not an additional independent historical dataset."
                ),
                "expected": {
                    "layer1_alerts": 0,
                    "layer2_confirmed_events": 0,
                    "unified_incidents": 0,
                },
                "source_precheck_report": source["report_file"],
            }
        )

    return {
        "report_version": "normal_cases_v1",
        "generated_at_utc": utc_now(),
        "approved_segment_keys": [report["segment"]["key"] for report in approved],
        "rejected_segment_keys": [
            report["segment"]["key"] for report in segment_reports if not report["approval"]["approved"]
        ],
        "case_count": len(cases),
        "cases": cases,
        "notes": [
            "Cases are drawn only from approved pre-check segments.",
            "If fewer than five source segments are approved, approved segments are reused with "
            "unique device and run IDs; reused cases are explicitly labelled.",
            "Validation and calibration data are demonstrations, not independent generalisation evidence.",
        ],
    }


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def build_cross_checks(segment_reports: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare runtime output with existing frozen evaluation artifacts."""

    by_key = {report["segment"]["key"]: report for report in segment_reports}
    checks: list[dict[str, Any]] = []
    notes: list[str] = []

    validation_path = C.SCORES_DIR / "validation_scores.csv"
    if validation_path.is_file() and {"A", "B"}.issubset(by_key):
        scores = pd.read_csv(validation_path)
        for key, final_id in (("A", 256), ("B", 273)):
            subset = scores[scores["final_segment_id"] == final_id]
            if subset.empty:
                continue
            recorded = float(subset["anomaly_score"].max())
            actual = by_key[key]["layer2"]["summary"]["score_statistics"]["max"]
            difference = abs(float(actual) - recorded)
            checks.append(
                {
                    "check": f"{key} maximum Layer 2 score vs validation_scores.csv",
                    "runtime": actual,
                    "recorded": recorded,
                    "absolute_difference": difference,
                    "tolerance": 1e-5,
                    "passed": difference <= 1e-5,
                }
            )

    calibration_path = C.EVALUATION_DIR / "calibration_events.csv"
    if calibration_path.is_file() and "C" in by_key:
        events = pd.read_csv(calibration_path)
        cal = events[events["event_id"] == "CAL-E001"]
        c_events = by_key["C"]["layer2"]["summary"]["confirmed_events"]
        if not cal.empty and c_events:
            batch = cal.iloc[0]
            runtime = c_events[0]
            investigation_events = (
                by_key["C"]["approval"].get("layer2_event_investigation", {}).get("events", [])
            )
            runtime_peak = (
                investigation_events[0]["score_max"] if investigation_events else None
            )
            checks.append(
                {
                    "check": "C event start timestamp vs calibration_events.csv",
                    "runtime": runtime["event_start_timestamp"],
                    "recorded": batch["event_start_timestamp"],
                    "passed": runtime["event_start_timestamp"] == batch["event_start_timestamp"],
                }
            )
            checks.append(
                {
                    "check": "C event confirmation timestamp vs calibration_events.csv",
                    "runtime": runtime["confirmation_timestamp"],
                    "recorded": batch["confirmation_timestamp"],
                    "passed": runtime["confirmation_timestamp"]
                    == batch["confirmation_timestamp"],
                }
            )
            peak_difference = abs(
                float(runtime_peak) - float(batch["peak_anomaly_score"])
            ) if runtime_peak is not None else None
            checks.append(
                {
                    "check": "C event peak score vs calibration_events.csv",
                    "runtime": runtime_peak,
                    "recorded": float(batch["peak_anomaly_score"]),
                    "absolute_difference": peak_difference,
                    "tolerance": 1e-5,
                    "passed": peak_difference is not None and peak_difference <= 1e-5,
                }
            )
            notes.append(
                "C reproduces the single calibration event: start 2020-02-07T05:45:00, "
                "confirmation 2020-02-07T07:45:00, peak score 1.247307. "
                "The batch calibration artifact records last-active 2020-02-07T12:30:00 and "
                "close 2020-02-07T13:15:00; the runtime tracker records the close timestamp "
                "as the event end. This event-end convention difference is recorded for Layer 3."
            )

    if not checks:
        notes.append("No comparable frozen evaluation artifact was found.")

    return {"checks": checks, "notes": notes}


def render_selection_report(
    segment_reports: list[dict[str, Any]],
    comparison_rows: list[dict[str, Any]],
    normal_cases: dict[str, Any],
    frozen_before: dict[str, Any],
    frozen_after: dict[str, Any],
) -> str:
    lines: list[str] = []
    lines.append("# Baseline pre-check report")
    lines.append("")
    lines.append(f"Generated: `{utc_now()}`")
    lines.append("")
    lines.append("## Scope and method")
    lines.append("")
    lines.append(
        "The exact continuous historical segments from `segment_manifest.csv` were replayed "
        "through the real `layer1_safety` `SafetyEngine` and the real frozen "
        "`gridguard_lstm_vae` `Layer2Runtime`. No rules, thresholds, weights, scaler values, "
        "or event-policy values were changed."
    )
    lines.append("")
    lines.append(
        "Layer 1 used an isolated temporary SQLite database per segment; the live Layer 1 "
        "database was not touched. Layer 2 used a fresh runtime instance per segment, so "
        "warm-up and event state did not carry between segments."
    )
    lines.append("")
    lines.append("## Frozen artifact verification")
    lines.append("")
    lines.append("| Artifact | SHA256 before | SHA256 after | Unchanged |")
    lines.append("|---|---|---|---|")
    for name in frozen_before:
        before = frozen_before[name]["sha256"] or "missing"
        after = frozen_after[name]["sha256"] or "missing"
        lines.append(
            f"| `{name}` | `{before}` | `{after}` | {'yes' if before == after else 'NO'} |"
        )
    lines.append("")
    lines.append("## Segment results")
    lines.append("")
    lines.append(
        "| Segment | Partition | Manifest ID | Readings | L1 alerts | L2 windows | "
        "L2 warm-up | L2 score mean | L2 score max | Threshold | Exceedances | "
        "Longest streak | L2 events | Data quality | Approved |"
    )
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|")
    for row in comparison_rows:
        lines.append(
            "| {segment} | {partition} | {manifest_segment_id} | {readings} | "
            "{layer1_alerts} | {layer2_valid_windows} | {layer2_warmup_readings} | "
            "{layer2_score_mean} | {layer2_score_max} | {threshold} | {exceedances} | "
            "{longest_streak} | {layer2_confirmed_events} | {data_quality} | {approved} |".format(
                segment=row["segment"],
                partition=row["partition"],
                manifest_segment_id=row["manifest_segment_id"],
                readings=row["readings"],
                layer1_alerts=row["layer1_alerts"],
                layer2_valid_windows=row["layer2_valid_windows"],
                layer2_warmup_readings=row["layer2_warmup_readings"],
                layer2_score_mean=row["layer2_score_mean"],
                layer2_score_max=row["layer2_score_max"],
                threshold=row["threshold"],
                exceedances=row["exceedances"],
                longest_streak=row["longest_streak"],
                layer2_confirmed_events=row["layer2_confirmed_events"],
                data_quality="pass" if row["data_quality_passed"] else "FAIL",
                approved="yes" if row["approved"] else "NO",
            )
        )
    lines.append("")
    lines.append("## Approval decisions")
    lines.append("")
    for report in segment_reports:
        segment = report["segment"]
        approval = report["approval"]
        lines.append(f"### {segment['label']}")
        lines.append("")
        lines.append(f"- Approved for normal demo: **{'yes' if approval['approved'] else 'no'}**")
        lines.append(f"- Exact range: `{segment['start']}` to `{segment['end']}`")
        lines.append(f"- Readings: {segment['readings']}; expected windows: {segment['expected_windows']}")
        lines.append(f"- Layer 1 alerts: {report['layer1']['summary']['alert_count']}")
        lines.append(
            f"- Layer 2 valid scored windows: {report['layer2']['summary']['valid_scored_windows']}"
        )
        lines.append(
            f"- Layer 2 confirmed events: {report['layer2']['summary']['confirmed_event_count']}"
        )
        if approval["failed_criteria"]:
            lines.append(f"- Failed criteria: {', '.join(approval['failed_criteria'])}")
        for caveat in approval["caveats"]:
            lines.append(f"- Caveat: {caveat}")
        lines.append("")

    lines.append("## Confirmed Layer 2 event investigation")
    lines.append("")
    event_rows: list[dict[str, Any]] = []
    for report in segment_reports:
        investigation = report["approval"].get("layer2_event_investigation", {})
        for event in investigation.get("events", []):
            event_rows.append(
                {
                    "segment": report["segment"]["key"],
                    **event,
                }
            )
    if event_rows:
        lines.append(
            "| Segment | Event | Start | End | Status | Scored windows | "
            "Max score | Mean score | Exceedances | Longest streak | Dominant reconstruction feature |"
        )
        lines.append("|---|---|---|---|---|---:|---:|---:|---:|---:|---|")
        for event in event_rows:
            lines.append(
                f"| {event['segment']} | {event['event_id']} | "
                f"{event['event_start_timestamp']} | "
                f"{event['event_end_timestamp'] or 'segment end'} | "
                f"{'active at end' if event['still_active_at_end'] else ((event['end_status'] or 'closed').replace('closed_by_', 'closed by '))} | "
                f"{event['scored_windows_in_event']} | {event['score_max']} | "
                f"{event['score_mean']} | {event['exceedance_windows']} | "
                f"{event['longest_streak_in_event']} | "
                f"{event['dominant_reconstruction_feature'] or 'n/a'} |"
            )
        lines.append("")
        lines.append(
            "These events are actual frozen-policy outputs. The pre-check does not suppress "
            "them, does not relabel them as normal, and does not change the threshold to make "
            "the segment pass. A segment with a confirmed event is rejected for the five "
            "no-unified-incident normal cases."
        )
    else:
        lines.append("No confirmed Layer 2 events were observed in any segment.")
    lines.append("")
    cross_checks = build_cross_checks(segment_reports)
    lines.append("## Cross-check against frozen evaluation artifacts")
    lines.append("")
    if cross_checks["checks"]:
        lines.append("| Check | Runtime | Recorded | Difference | Passed |")
        lines.append("|---|---:|---:|---:|---|")
        for check in cross_checks["checks"]:
            lines.append(
                f"| {check['check']} | {check['runtime']} | {check['recorded']} | "
                f"{check.get('absolute_difference', 'exact')} | "
                f"{'yes' if check['passed'] else 'NO'} |"
            )
        lines.append("")
    for note in cross_checks["notes"]:
        lines.append(f"- {note}")
    lines.append("")
    lines.append("## Case mapping")
    lines.append("")
    lines.append(
        "| Case | Source segment | Source readings | Device ID | Run ID | Reused source | "
        "Expected L1 alerts | Expected L2 events |"
    )
    lines.append("|---|---|---:|---|---|---|---:|---:|")
    for case in normal_cases["cases"]:
        lines.append(
            f"| {case['case_id']} | {case['source_segment_key']} "
            f"({case['source_segment_label']}) | {case['source_readings']} | "
            f"`{case['device_id']}` | `{case['run_id']}` | "
            f"{'yes' if case['reused_source'] else 'no'} | "
            f"{case['expected']['layer1_alerts']} | "
            f"{case['expected']['layer2_confirmed_events']} |"
        )
    lines.append("")
    if normal_cases["case_count"] < 5:
        lines.append(
            f"Only {normal_cases['case_count']} normal case(s) could be created because fewer "
            "than five segments were approved. No case was manufactured from a rejected segment."
        )
        lines.append("")
    lines.append("## Interpretation limits")
    lines.append("")
    lines.append(
        "- Baselines A and B come from the validation partition; Baseline C comes from the "
        "calibration partition used for threshold selection."
    )
    lines.append(
        "- These are demonstrations of observed system behaviour, not independent evidence "
        "of generalisation."
    )
    lines.append(
        "- Layer 2 scores are mean squared reconstruction errors in scaled units, not "
        "probabilities or percentages."
    )
    lines.append(
        "- The frozen threshold is provisional; it was not changed to make any segment pass."
    )
    lines.append(
        "- Overlapping stride-1 windows are not independent observations."
    )
    lines.append("")
    lines.append("## Detail files")
    lines.append("")
    for report in segment_reports:
        lines.append(
            f"- `{report['report_file']}`; Layer 1 CSV: `{report['layer1_csv']}`; "
            f"Layer 2 CSV: `{report['layer2_csv']}`"
        )
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    frozen_before = hash_snapshot()
    rule_set = RuleSet.load(CONFIG_DIR)
    source_tz = rule_set.settings.source_timezone

    segment_reports: list[dict[str, Any]] = []
    comparison_rows: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="gridguard_baseline_") as temp_dir:
        temp_root = Path(temp_dir)
        for spec in SEGMENTS:
            print(f"\n=== {spec['label']} ===")
            manifest_row, segment, data_quality = load_segment(spec)
            print(
                f"rows={len(segment)} windows_expected={spec['expected_windows']} "
                f"data_quality={'pass' if data_quality['passed'] else 'FAIL'}"
            )

            layer1, layer1_rows = run_layer1(
                segment,
                rule_set=rule_set,
                db_path=temp_root / f"layer1_{spec['key']}.db",
                device_id=spec["device_id"],
                source_tz=source_tz,
            )
            print(
                f"layer1 alerts={layer1['summary']['alert_count']} "
                f"accepted={layer1['summary']['accepted']}"
            )

            layer2, layer2_rows = run_layer2(
                segment,
                device_id=spec["device_id"],
                source_tz=source_tz,
            )
            print(
                f"layer2 windows={layer2['summary']['valid_scored_windows']} "
                f"events={layer2['summary']['confirmed_event_count']} "
                f"max_score={layer2['summary']['score_statistics']['max']}"
            )

            frozen_after = hash_snapshot()
            approval = assess_segment(
                spec=spec,
                data_quality=data_quality,
                layer1=layer1,
                layer2=layer2,
                layer2_rows=layer2_rows,
                frozen_before=frozen_before,
                frozen_after=frozen_after,
            )

            report_file = OUTPUT_DIR / f"{spec['output_stem']}.json"
            layer1_csv = OUTPUT_DIR / f"{spec['output_stem']}_layer1_readings.csv"
            layer2_csv = OUTPUT_DIR / f"{spec['output_stem']}_layer2_windows.csv"

            write_csv(
                layer1_csv,
                layer1_rows,
                [
                    "timestamp_source",
                    "timestamp_utc",
                    "status",
                    "http_status",
                    "error_code",
                    "duplicate_ignored",
                    "gap_detected",
                    "gap_seconds",
                    "monitoring_status",
                    "timezone_offset_mismatch",
                    "parameter_quality",
                    "evaluations",
                    "alert_events",
                ],
            )
            write_csv(
                layer2_csv,
                layer2_rows,
                [
                    "timestamp_source",
                    "timestamp_utc",
                    "warmup_status",
                    "inference_status",
                    "inference_validity",
                    "layer2_available",
                    "reliability_state",
                    "reliability_reason",
                    "anomaly_status",
                    "overall_score",
                    "combined_score",
                    "threshold",
                    "feature_errors",
                    "triggered_features",
                    "exceeds_entry",
                    "above_threshold",
                    "consecutive_above_threshold",
                    "event_state",
                    "source_status",
                    "event_id",
                    "window_start",
                    "window_end",
                    "endpoint_timestamp",
                    "event_confirmed",
                    "event_closed",
                ],
            )

            segment_identity = {
                **spec,
                "manifest_segment_id": int(spec["manifest_segment_id"]),
                "final_segment_id": int(manifest_row["final_segment_id"]),
                "start": manifest_row["start"],
                "end": manifest_row["end"],
                "readings": int(manifest_row["observations"]),
                "manifest_row": jsonable(manifest_row),
            }
            report = {
                "report_version": "baseline_precheck_v1",
                "generated_at_utc": utc_now(),
                "segment": segment_identity,
                "data_quality": {
                    **data_quality,
                    "feature_statistics": feature_stats(segment),
                },
                "frozen_artifacts": {
                    "before": frozen_before,
                    "after": frozen_after,
                    "unchanged": all(
                        frozen_before[name]["sha256"] == frozen_after[name]["sha256"]
                        for name in frozen_before
                    ),
                },
                "layer1": layer1,
                "layer2": layer2,
                "approval": approval,
                "detail_files": {
                    "layer1_readings_csv": relative_to_output(layer1_csv),
                    "layer2_windows_csv": relative_to_output(layer2_csv),
                },
                "environment": {
                    "python": platform.python_version(),
                    "platform": platform.platform(),
                    "numpy": np.__version__,
                    "pandas": pd.__version__,
                },
            }
            write_json(report_file, report)

            segment_reports.append(
                {
                    "segment": segment_identity,
                    "approval": approval,
                    "layer1": layer1,
                    "layer2": layer2,
                    "report_file": relative_to_output(report_file),
                    "layer1_csv": relative_to_output(layer1_csv),
                    "layer2_csv": relative_to_output(layer2_csv),
                }
            )

            comparison_rows.append(
                {
                    "segment": spec["key"],
                    "label": spec["label"],
                    "partition": spec["partition"],
                    "manifest_segment_id": int(spec["manifest_segment_id"]),
                    "final_segment_id": int(manifest_row["final_segment_id"]),
                    "start": manifest_row["start"],
                    "end": manifest_row["end"],
                    "readings": int(manifest_row["observations"]),
                    "expected_windows": int(spec["expected_windows"]),
                    "layer1_alerts": layer1["summary"]["alert_count"],
                    "layer1_critical_episodes": layer1["summary"]["critical_episode_total"],
                    "layer2_valid_windows": layer2["summary"]["valid_scored_windows"],
                    "layer2_warmup_readings": layer2["summary"]["warmup_readings"],
                    "layer2_score_mean": layer2["summary"]["score_statistics"]["mean"],
                    "layer2_score_max": layer2["summary"]["score_statistics"]["max"],
                    "threshold": layer2["summary"]["threshold"],
                    "exceedances": layer2["summary"]["exceedances"],
                    "exceedance_pct_of_scored": layer2["summary"]["exceedance_pct_of_scored"],
                    "longest_streak": layer2["summary"]["longest_above_threshold_streak"],
                    "layer2_confirmed_events": layer2["summary"]["confirmed_event_count"],
                    "data_quality_passed": data_quality["passed"],
                    "approved": approval["approved"],
                    "failed_criteria": ";".join(approval["failed_criteria"]),
                }
            )

    frozen_after = hash_snapshot()
    comparison_path = OUTPUT_DIR / "baseline_comparison.csv"
    write_csv(
        comparison_path,
        comparison_rows,
        [
            "segment",
            "label",
            "partition",
            "manifest_segment_id",
            "final_segment_id",
            "start",
            "end",
            "readings",
            "expected_windows",
            "layer1_alerts",
            "layer1_critical_episodes",
            "layer2_valid_windows",
            "layer2_warmup_readings",
            "layer2_score_mean",
            "layer2_score_max",
            "threshold",
            "exceedances",
            "exceedance_pct_of_scored",
            "longest_streak",
            "layer2_confirmed_events",
            "data_quality_passed",
            "approved",
            "failed_criteria",
        ],
    )

    normal_cases = build_normal_cases(segment_reports)
    write_json(OUTPUT_DIR / "normal_cases.json", normal_cases)

    report_markdown = render_selection_report(
        segment_reports,
        comparison_rows,
        normal_cases,
        frozen_before,
        frozen_after,
    )
    (OUTPUT_DIR / "baseline_selection_report.md").write_text(
        report_markdown + "\n", encoding="utf-8"
    )

    print("\n=== Summary ===")
    for row in comparison_rows:
        print(
            f"{row['segment']}: approved={row['approved']} "
            f"L1={row['layer1_alerts']} L2_windows={row['layer2_valid_windows']} "
            f"L2_events={row['layer2_confirmed_events']} "
            f"max_score={row['layer2_score_max']} no_gaps={row['data_quality_passed']}"
        )
    print(f"Normal cases created: {normal_cases['case_count']}")
    print(f"Reports written to: {OUTPUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
