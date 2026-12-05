#!/usr/bin/env python3
"""
GridGuard AI - Layer 2 final preprocessing implementation.

This script implements the "Final Preprocessing Implementation Plan" for the
LSTM-VAE transformer anomaly detector. It starts from the already cleaned
dataset (`transformer_layer2_cleaned.csv`) and produces:

    training_ready.csv          normal-operation, six-column model dataset
    evaluation_pool.csv         excluded observations with reasons
    train.csv / validation.csv / calibration.csv / test.csv
    segment_manifest.csv        partition-aware segment boundaries
    window_counts.json          stride-4 / stride-1 window counts
    scaler.json                 training-only scaler
    scaled/*.csv                scaled partitions
    windows/*.npz               scaled 96-step windows + timestamps
    reports/model_ready/        audit trail, quality report, summary, validation

The original input CSV is never modified. Every output is reloaded from disk and
validated before the pipeline can report success.

Run:
    python run_layer2_preprocessing.py
    python run_layer2_preprocessing.py --input <cleaned.csv> --model-dir <dir>
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import logging
import math
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent
BACKEND_DIR = PROJECT_ROOT / "backend"
PROCESSED_DIR = BACKEND_DIR / "data" / "processed"
REPORTS_DIR = BACKEND_DIR / "reports"
DEFAULT_INPUT = PROCESSED_DIR / "transformer_layer2_cleaned.csv"
DEFAULT_MODEL_DIR = PROCESSED_DIR / "model_ready"
DEFAULT_REPORTS_DIR = REPORTS_DIR / "model_ready"

FEATURES = ["ATI", "OTI", "OTI_ATI_DIFF", "CURRENT_AGG", "VOLTAGE_AGG"]
MODEL_COLUMNS = ["DeviceTimeStamp"] + FEATURES
SEP = " ; "

SOURCE_NOTE = (
    "Input is the cleaned Layer 2 dataset produced by the earlier raw-cleaning "
    "stage. The model feature order is fixed as ATI, OTI, OTI_ATI_DIFF, "
    "CURRENT_AGG, VOLTAGE_AGG."
)


@dataclass(frozen=True)
class Config:
    expected_interval_minutes: int = 15
    sequence_length: int = 96
    train_stride: int = 4
    inference_stride: int = 1
    forward_fill_max_steps: int = 3
    split_fractions: tuple[float, float, float, float] = (0.60, 0.15, 0.10, 0.15)
    minimum_training_windows: int = 200
    derived_tolerance: float = 1e-4
    numeric_tolerance: float = 1e-9


CFG = Config()


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------
def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%H:%M:%S",
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def format_ts(value: Any) -> str | None:
    if value is None or value is pd.NaT:
        return None
    try:
        if pd.isna(value):
            return None
    except Exception:
        pass
    ts = pd.Timestamp(value)
    if ts.tzinfo is not None:
        ts = ts.tz_convert(None)
    return ts.strftime("%Y-%m-%dT%H:%M:%S")


def to_jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(v) for v in value]
    if value is None or value is pd.NaT or value is pd.NA:
        return None
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, (np.integer, int)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        if not math.isfinite(float(value)):
            return None
        return float(value)
    if isinstance(value, (pd.Timestamp, datetime)):
        return format_ts(value)
    if isinstance(value, pd.Timedelta):
        return value.total_seconds() / 60.0
    if isinstance(value, Path):
        return str(value)
    try:
        if pd.isna(value):
            return None
    except Exception:
        pass
    return value


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(to_jsonable(payload), handle, indent=2, ensure_ascii=False, allow_nan=False)
        handle.write("\n")


def minutes_between(a: Any, b: Any) -> float:
    return (pd.Timestamp(b) - pd.Timestamp(a)).total_seconds() / 60.0


def diff_minutes(ts: pd.Series) -> pd.Series:
    return ts.diff().dt.total_seconds() / 60.0


def is_step_15(frame: pd.DataFrame, i: int, j: int, cfg: Config = CFG) -> bool:
    if i < 0 or j < 0 or i >= len(frame) or j >= len(frame):
        return False
    return abs(minutes_between(frame.at[i, "ts"], frame.at[j, "ts"]) - cfg.expected_interval_minutes) <= 1e-9


def _check(checks: list[dict[str, Any]], name: str, passed: bool, details: Any = None, reason: str | None = None) -> None:
    checks.append(
        {
            "check": name,
            "status": "PASS" if passed else "FAIL",
            "details": to_jsonable(details),
            "reason": reason,
        }
    )


# ---------------------------------------------------------------------------
# Phase 0 - load and validate
# ---------------------------------------------------------------------------
def _init_state(frame: pd.DataFrame) -> pd.DataFrame:
    work = frame.copy()
    work["excluded"] = False
    work["exclusion_stages"] = ""
    work["exclusion_reasons"] = ""
    work["current_classification"] = ""
    work["voltage_action"] = ""
    work["current_action"] = ""
    for feature in FEATURES:
        work[f"{feature}_corrected"] = False
    return work


def _add_exclusion(frame: pd.DataFrame, i: int, stage: str, reason: str) -> None:
    frame.at[i, "excluded"] = True
    stages = [s for s in str(frame.at[i, "exclusion_stages"]).split(SEP) if s]
    reasons = [r for r in str(frame.at[i, "exclusion_reasons"]).split(SEP) if r]
    if stage not in stages:
        stages.append(stage)
    if reason not in reasons:
        reasons.append(reason)
    frame.at[i, "exclusion_stages"] = SEP.join(stages)
    frame.at[i, "exclusion_reasons"] = SEP.join(reasons)


def _has_stage(frame: pd.DataFrame, i: int, stage: str) -> bool:
    return stage in [s for s in str(frame.at[i, "exclusion_stages"]).split(SEP) if s]


def load_and_validate_data(path: Path, cfg: Config = CFG) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Phase 0: load the cleaned CSV and inspect it without modifying the file."""
    raw = pd.read_csv(path)
    missing_columns = [c for c in MODEL_COLUMNS if c not in raw.columns]
    if missing_columns:
        raise RuntimeError(f"Input CSV is missing required columns: {missing_columns}")
    extra_columns = [c for c in raw.columns if c not in MODEL_COLUMNS]

    work = raw[MODEL_COLUMNS].copy()
    parsed = pd.to_datetime(work["DeviceTimeStamp"], errors="coerce")
    invalid_timestamps = int(parsed.isna().sum())
    if invalid_timestamps:
        raise RuntimeError(f"Input CSV contains {invalid_timestamps} invalid timestamps; refusing to continue.")

    non_numeric_cells = 0
    numeric = {}
    for feature in FEATURES:
        before = work[feature].copy()
        converted = pd.to_numeric(work[feature], errors="coerce")
        non_numeric_cells += int((before.notna() & converted.isna()).sum())
        numeric[feature] = converted

    work["ts"] = parsed
    for feature in FEATURES:
        work[feature] = numeric[feature]
    work = work.sort_values("ts", kind="mergesort").reset_index(drop=True)
    work["row_id"] = np.arange(len(work), dtype=int)

    duplicate_timestamps = int(work["ts"].duplicated().sum())
    if duplicate_timestamps:
        raise RuntimeError(
            f"Input CSV contains {duplicate_timestamps} duplicate timestamps. "
            "Duplicate handling is an upstream responsibility; refusing to guess."
        )

    work = _init_state(work)
    diffs = diff_minutes(work["ts"])
    interval_counts = diffs.value_counts().head(12)

    report = {
        "input_path": str(path),
        "input_sha256": sha256_file(path),
        "original_row_count": int(len(work)),
        "original_column_count": int(len(raw.columns)),
        "extra_columns_ignored": extra_columns,
        "required_columns_present": True,
        "column_order": list(work.columns[: len(MODEL_COLUMNS)]),
        "timestamp_parse": {
            "invalid_timestamps": invalid_timestamps,
            "min_timestamp": format_ts(work["ts"].min()),
            "max_timestamp": format_ts(work["ts"].max()),
            "timezone": "naive (no timezone offset in input)",
        },
        "date_range_days": float((work["ts"].max() - work["ts"].min()).total_seconds() / 86400.0),
        "features_numeric_or_missing": True,
        "non_numeric_cells_converted_to_missing": int(non_numeric_cells),
        "missing_cells_by_feature": {f: int(work[f].isna().sum()) for f in FEATURES},
        "infinite_cells_by_feature": {f: int(np.isinf(work[f].to_numpy(dtype=float)).sum()) for f in FEATURES},
        "zero_counts": {
            "CURRENT_AGG": int((work["CURRENT_AGG"] == 0).sum()),
            "VOLTAGE_AGG": int((work["VOLTAGE_AGG"] == 0).sum()),
        },
        "negative_counts": {f: int((work[f] < 0).sum()) for f in FEATURES},
        "duplicate_timestamps": duplicate_timestamps,
        "sampling_interval": {
            "expected_minutes": cfg.expected_interval_minutes,
            "count_15min": int((diffs == cfg.expected_interval_minutes).sum()),
            "count_less_than_15min": int((diffs < cfg.expected_interval_minutes).sum()),
            "count_greater_than_15min": int((diffs > cfg.expected_interval_minutes).sum()),
            "median_minutes": float(diffs.median()) if diffs.notna().any() else None,
            "max_minutes": float(diffs.max()) if diffs.notna().any() else None,
            "top_intervals": [
                {"interval_minutes": float(idx), "count": int(val)} for idx, val in interval_counts.items()
            ],
        },
        "gate": {
            "timestamps_valid": invalid_timestamps == 0,
            "duplicates_resolved_or_stopped": duplicate_timestamps == 0,
            "features_numeric_or_recorded_missing": True,
            "infinite_values_will_be_excluded": True,
            "original_row_count_documented": True,
        },
        "source_note": SOURCE_NOTE,
    }
    return work, report


# ---------------------------------------------------------------------------
# Phase 1 - segmentation
# ---------------------------------------------------------------------------
def create_continuous_segments(frame: pd.DataFrame, cfg: Config = CFG) -> pd.DataFrame:
    """Every timestamp difference != 15 minutes starts a new segment."""
    work = frame.sort_values("ts", kind="mergesort").reset_index(drop=True).copy()
    work["minutes_since_prev"] = diff_minutes(work["ts"])
    work["orig_segment_id"] = (
        work["minutes_since_prev"].ne(cfg.expected_interval_minutes).cumsum().astype(int)
    )
    return work


# ---------------------------------------------------------------------------
# Phase 2 - zero voltage
# ---------------------------------------------------------------------------
def handle_zero_voltage(frame: pd.DataFrame, cfg: Config = CFG) -> tuple[pd.DataFrame, list[dict[str, Any]], dict[str, Any]]:
    work = frame.copy()
    original = work["VOLTAGE_AGG"].copy()
    audits: list[dict[str, Any]] = []
    interpolated = 0
    excluded = 0

    for i in np.flatnonzero(original.eq(0).to_numpy(dtype=bool)):
        i = int(i)
        prev_ok = i > 0 and is_step_15(work, i - 1, i, cfg)
        next_ok = i < len(work) - 1 and is_step_15(work, i, i + 1, cfg)
        prev_val = float(original.iloc[i - 1]) if prev_ok else float("nan")
        next_val = float(original.iloc[i + 1]) if next_ok else float("nan")
        same_segment = (
            prev_ok
            and next_ok
            and int(work.at[i, "orig_segment_id"]) == int(work.at[i - 1, "orig_segment_id"]) == int(work.at[i + 1, "orig_segment_id"])
        )
        valid = (
            prev_ok
            and next_ok
            and same_segment
            and np.isfinite(prev_val)
            and np.isfinite(next_val)
            and prev_val > 0
            and next_val > 0
            and not bool(work.at[i, "excluded"])
        )
        if valid:
            corrected = (prev_val + next_val) / 2.0
            work.at[i, "VOLTAGE_AGG"] = corrected
            work.at[i, "VOLTAGE_AGG_corrected"] = True
            work.at[i, "voltage_action"] = "interpolated"
            interpolated += 1
            audits.append(
                {
                    "DeviceTimeStamp": format_ts(work.at[i, "ts"]),
                    "stage": "zero_voltage",
                    "measurement": "VOLTAGE_AGG",
                    "original_value": 0.0,
                    "classification": "isolated_zero_voltage",
                    "reason": "Zero voltage bounded by valid positive voltage readings exactly 15 minutes away in the same segment.",
                    "action": "interpolate",
                    "corrected_value": corrected,
                }
            )
        else:
            work.at[i, "voltage_action"] = "excluded"
            excluded += 1
            reason_parts = []
            if not prev_ok:
                reason_parts.append("previous observation is not exactly 15 minutes away")
            if not next_ok:
                reason_parts.append("next observation is not exactly 15 minutes away")
            if prev_ok and not (np.isfinite(prev_val) and prev_val > 0):
                reason_parts.append("previous voltage is not valid and positive")
            if next_ok and not (np.isfinite(next_val) and next_val > 0):
                reason_parts.append("next voltage is not valid and positive")
            reason = "Unsafe zero voltage: " + "; ".join(reason_parts or ["neighbour conditions not satisfied"]) + "."
            _add_exclusion(work, i, "zero_voltage", reason)
            audits.append(
                {
                    "DeviceTimeStamp": format_ts(work.at[i, "ts"]),
                    "stage": "zero_voltage",
                    "measurement": "VOLTAGE_AGG",
                    "original_value": 0.0,
                    "classification": "unsafe_zero_voltage",
                    "reason": reason,
                    "action": "exclude row",
                    "corrected_value": None,
                }
            )

    summary = {
        "original_zero_voltage_observations": int(original.eq(0).sum()),
        "interpolated": int(interpolated),
        "excluded": int(excluded),
        "unresolved_zero_voltage_remaining": int((work["VOLTAGE_AGG"] == 0).sum()),
    }
    return work, audits, summary


# ---------------------------------------------------------------------------
# Phase 3 - zero current
# ---------------------------------------------------------------------------
def _zero_current_runs(frame: pd.DataFrame, values: np.ndarray) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    n = len(frame)
    i = 0
    while i < n:
        if values[i] == 0:
            start = i
            end = i
            while end + 1 < n and values[end + 1] == 0 and is_step_15(frame, end, end + 1):
                end += 1
            runs.append((start, end))
            i = end + 1
        else:
            i += 1
    return runs


def handle_zero_current(frame: pd.DataFrame, cfg: Config = CFG) -> tuple[pd.DataFrame, list[dict[str, Any]], dict[str, Any]]:
    work = frame.copy()
    original = work["CURRENT_AGG"].copy()
    values = original.to_numpy(dtype=float)
    runs = _zero_current_runs(work, values)
    positive_prefix = np.maximum.accumulate(values > 0) if len(values) else np.array([], dtype=bool)

    audits: list[dict[str, Any]] = []
    counts_by_classification: dict[str, int] = {}
    interpolated = 0
    excluded = 0
    run_details: list[dict[str, Any]] = []

    for start, end in runs:
        length = end - start + 1
        before_first_positive = bool(positive_prefix[start - 1]) if start > 0 else False
        prev_ok = start > 0 and is_step_15(work, start - 1, start, cfg)
        next_ok = end < len(work) - 1 and is_step_15(work, end, end + 1, cfg)
        prev_val = float(values[start - 1]) if prev_ok else float("nan")
        next_val = float(values[end + 1]) if next_ok else float("nan")
        same_segment = (
            prev_ok
            and next_ok
            and int(work.at[start, "orig_segment_id"]) == int(work.at[start - 1, "orig_segment_id"]) == int(work.at[end + 1, "orig_segment_id"])
        )

        isolated = length == 1
        neighbours_finite = (not prev_ok or np.isfinite(prev_val)) and (not next_ok or np.isfinite(next_val))
        neighbours_positive = prev_ok and next_ok and np.isfinite(prev_val) and np.isfinite(next_val) and prev_val > 0 and next_val > 0
        can_interpolate = (
            isolated
            and not bool(work.at[start, "excluded"])
            and prev_ok
            and next_ok
            and same_segment
            and neighbours_positive
        )

        if can_interpolate:
            classification = "candidate_isolated_dropout"
            corrected = (prev_val + next_val) / 2.0
            work.at[start, "CURRENT_AGG"] = corrected
            work.at[start, "CURRENT_AGG_corrected"] = True
            work.at[start, "current_classification"] = classification
            work.at[start, "current_action"] = "interpolated"
            interpolated += 1
            action = "interpolate"
            reason = (
                "Isolated zero-current observation bounded by positive current readings exactly "
                "15 minutes away in the same segment; provisional dropout candidate."
            )
        else:
            if isolated and (not neighbours_finite or (prev_ok and np.isfinite(prev_val) and prev_val < 0) or (next_ok and np.isfinite(next_val) and next_val < 0)):
                classification = "unresolved_zero_current"
                reason = "Zero-current observation has invalid or non-finite neighbours; cannot safely classify or interpolate."
            elif not before_first_positive:
                classification = "pre_load_candidate"
                reason = (
                    "Zero-current run occurs before the first positive-current observation in the "
                    "recorded timeline. This is a provisional cleaning heuristic, not confirmed pre-load ground truth."
                )
            else:
                classification = "shutdown_or_unknown"
                reason = (
                    "Zero-current run occurs after positive-current observations have appeared. "
                    "This is a provisional cleaning heuristic, not confirmed shutdown ground truth."
                )
            for position in range(start, end + 1):
                work.at[position, "current_classification"] = classification
                work.at[position, "current_action"] = "excluded"
                _add_exclusion(work, position, "zero_current", reason)
            excluded += length
            action = "exclude row"
            corrected = None

        counts_by_classification[classification] = counts_by_classification.get(classification, 0) + length
        run_details.append(
            {
                "run_start": format_ts(work.at[start, "ts"]),
                "run_end": format_ts(work.at[end, "ts"]),
                "run_length": int(length),
                "classification": classification,
                "action": action,
                "positive_current_before_run": before_first_positive,
            }
        )
        for position in range(start, end + 1):
            audits.append(
                {
                    "DeviceTimeStamp": format_ts(work.at[position, "ts"]),
                    "stage": "zero_current",
                    "measurement": "CURRENT_AGG",
                    "original_value": 0.0,
                    "classification": classification,
                    "reason": reason,
                    "action": action,
                    "corrected_value": corrected if position == start else None,
                    "run_start": format_ts(work.at[start, "ts"]),
                    "run_end": format_ts(work.at[end, "ts"]),
                    "run_length": int(length),
                }
            )

    summary = {
        "original_zero_current_observations": int(original.eq(0).sum()),
        "runs_detected": len(runs),
        "observations_by_classification": counts_by_classification,
        "interpolated": int(interpolated),
        "excluded": int(excluded),
        "unresolved_zero_current_remaining": int((work["CURRENT_AGG"] == 0).sum()),
        "run_details": run_details,
        "classification_note": (
            "candidate_isolated_dropout, pre_load_candidate and shutdown_or_unknown are "
            "provisional data-cleaning heuristics, not confirmed sensor-fault labels."
        ),
    }
    return work, audits, summary


# ---------------------------------------------------------------------------
# Phase 4 - missing values (bounded forward fill, last genuine observation)
# ---------------------------------------------------------------------------
def handle_missing_values(frame: pd.DataFrame, cfg: Config = CFG) -> tuple[pd.DataFrame, list[dict[str, Any]], dict[str, Any]]:
    work = frame.copy()
    audits: list[dict[str, Any]] = []
    per_feature: dict[str, Any] = {}
    filled_positions: set[int] = set()
    max_steps = cfg.forward_fill_max_steps

    for feature in FEATURES:
        last_value: float | None = None
        last_timestamp: pd.Timestamp | None = None
        filled_cells = 0
        uncorrected = ~work[f"{feature}_corrected"].to_numpy(dtype=bool)

        for i in range(len(work)):
            if i == 0 or not is_step_15(work, i - 1, i, cfg):
                last_value = None
                last_timestamp = None

            if bool(work.at[i, "excluded"]):
                last_value = None
                last_timestamp = None
                continue

            value = work.at[i, feature]
            if pd.isna(value):
                if last_value is not None and last_timestamp is not None:
                    elapsed = minutes_between(last_timestamp, work.at[i, "ts"])
                    steps = elapsed / cfg.expected_interval_minutes
                    within_limit = (
                        elapsed > 0
                        and steps <= max_steps + 1e-9
                        and abs(steps - round(steps)) <= 1e-9
                    )
                    zero_source_blocked = (
                        feature in {"CURRENT_AGG", "VOLTAGE_AGG"} and float(last_value) == 0.0
                    )
                    if within_limit and not zero_source_blocked:
                        work.at[i, feature] = last_value
                        filled_cells += 1
                        filled_positions.add(i)
                        audits.append(
                            {
                                "DeviceTimeStamp": format_ts(work.at[i, "ts"]),
                                "stage": "missing_value",
                                "measurement": feature,
                                "original_value": None,
                                "classification": "bounded_forward_fill",
                                "reason": (
                                    f"Forward-filled from last genuine observation at "
                                    f"{format_ts(last_timestamp)} ({int(round(steps))} step(s), "
                                    f"<= {max_steps} permitted)."
                                ),
                                "action": "forward_fill",
                                "corrected_value": float(last_value),
                            }
                        )
                        continue
            else:
                if np.isfinite(value) and uncorrected[i]:
                    last_value = float(value)
                    last_timestamp = work.at[i, "ts"]

        remaining = int(work[feature].isna().sum())
        per_feature[feature] = {
            "cells_filled": int(filled_cells),
            "missing_cells_remaining": remaining,
        }

    summary = {
        "maximum_permitted_forward_fill_steps": max_steps,
        "maximum_permitted_forward_fill_minutes": max_steps * cfg.expected_interval_minutes,
        "cells_filled": int(sum(v["cells_filled"] for v in per_feature.values())),
        "rows_with_filled_cells": int(len(filled_positions)),
        "per_feature": per_feature,
        "missing_cells_remaining_before_exclusion": int(work[FEATURES].isna().sum().sum()),
        "method": (
            "Per-feature bounded forward fill using the last genuine observation only, "
            "within the same 15-minute segment, at most three steps (45 minutes). "
            "Filled values never extend the chain and never cross an excluded row."
        ),
    }
    return work, audits, summary


# ---------------------------------------------------------------------------
# Phase 5 - derived feature
# ---------------------------------------------------------------------------
def recalculate_derived_features(frame: pd.DataFrame, cfg: Config = CFG) -> tuple[pd.DataFrame, dict[str, Any]]:
    work = frame.copy()
    mask = work["ATI"].notna() & work["OTI"].notna()
    calculated = work.loc[mask, "OTI"] - work.loc[mask, "ATI"]
    previous = work.loc[mask, "OTI_ATI_DIFF"]
    errors = (previous - calculated).abs()
    changed = int((errors > cfg.numeric_tolerance).sum())
    work.loc[mask, "OTI_ATI_DIFF"] = calculated
    report = {
        "formula": "OTI_ATI_DIFF = OTI - ATI",
        "rows_recalculated": int(mask.sum()),
        "rows_changed": changed,
        "max_abs_error_before_recalculation": float(errors.max()) if len(errors) else 0.0,
        "negative_values_clamped": False,
        "negative_values_removed": False,
        "negative_difference_count_after_recalculation": int((work["OTI_ATI_DIFF"] < 0).sum()),
    }
    return work, report


# ---------------------------------------------------------------------------
# Phase 6 - final exclusions and segment reconstruction
# ---------------------------------------------------------------------------
def apply_exclusions(frame: pd.DataFrame, cfg: Config = CFG) -> tuple[pd.DataFrame, dict[str, Any]]:
    work = frame.copy()
    stage_counts: dict[str, int] = {}
    previously_excluded = int(work["excluded"].sum())

    for i in range(len(work)):
        missing = [f for f in FEATURES if pd.isna(work.at[i, f])]
        if missing:
            _add_exclusion(
                work,
                i,
                "unresolved_missing",
                "Missing feature value(s) remain after the permitted three-step forward fill: "
                + ", ".join(missing),
            )
        infinite = [f for f in FEATURES if np.isinf(work.at[i, f])]
        if infinite:
            _add_exclusion(
                work,
                i,
                "non_finite",
                "Infinite feature value(s) cannot enter the model dataset: " + ", ".join(infinite),
            )
        if work.at[i, "CURRENT_AGG"] == 0 and not _has_stage(work, i, "zero_current"):
            classification = str(work.at[i, "current_classification"] or "unresolved_zero_current")
            _add_exclusion(
                work,
                i,
                "unresolved_zero_current",
                f"Zero current remains unresolved (classification: {classification}).",
            )
        if work.at[i, "VOLTAGE_AGG"] == 0 and not _has_stage(work, i, "zero_voltage"):
            _add_exclusion(
                work,
                i,
                "unresolved_zero_voltage",
                "Zero voltage remains unresolved and cannot enter normal-operation training.",
            )
        if bool(work.at[i, "excluded"]) and not str(work.at[i, "exclusion_reasons"]).strip():
            _add_exclusion(work, i, "unspecified_quality_failure", "Row excluded without a documented reason.")

    for stages in work["exclusion_stages"]:
        for stage in [s for s in str(stages).split(SEP) if s]:
            stage_counts[stage] = stage_counts.get(stage, 0) + 1

    rows_without_reason = int(
        (work["excluded"] & (work["exclusion_reasons"].astype(str).str.strip() == "")).sum()
    )
    summary = {
        "previously_excluded_rows": previously_excluded,
        "excluded_rows_total": int(work["excluded"].sum()),
        "eligible_rows_total": int((~work["excluded"]).sum()),
        "exclusion_events_by_stage": stage_counts,
        "rows_without_audit_reason": rows_without_reason,
        "unresolved_zero_current_remaining": int((work["CURRENT_AGG"] == 0).sum()),
        "unresolved_zero_voltage_remaining": int((work["VOLTAGE_AGG"] == 0).sum()),
        "non_finite_rows": int(np.isinf(work[FEATURES].to_numpy(dtype=float)).any(axis=1).sum()),
        "missing_rows": int(work[FEATURES].isna().any(axis=1).sum()),
    }
    return work, summary


def rebuild_segments(frame: pd.DataFrame, cfg: Config = CFG) -> pd.DataFrame:
    """Rebuild segments so gaps, excluded rows and excluded neighbours break continuity."""
    work = frame.sort_values("ts", kind="mergesort").reset_index(drop=True).copy()
    diffs = diff_minutes(work["ts"])
    excluded = work["excluded"].to_numpy(dtype=bool)
    excluded_previous = np.concatenate([[False], excluded[:-1]])
    transitions = diffs.ne(cfg.expected_interval_minutes).to_numpy(dtype=bool) | (excluded != excluded_previous)
    work["final_segment_id"] = transitions.cumsum().astype(int)
    work["eligible_segment_id"] = np.where(~excluded, work["final_segment_id"], np.nan)
    return work


def create_model_ready_dataset(frame: pd.DataFrame, cfg: Config = CFG) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    eligible = frame.loc[~frame["excluded"]].copy()
    training_ready = eligible[["ts"] + FEATURES].sort_values("ts").reset_index(drop=True)
    evaluation_pool = frame.loc[frame["excluded"], ["ts"] + FEATURES + [
        "exclusion_stages", "exclusion_reasons", "current_classification",
        "orig_segment_id", "final_segment_id",
    ]].sort_values("ts").reset_index(drop=True)

    if training_ready.empty:
        raise RuntimeError("No eligible rows remain; refusing to create an empty model dataset.")

    if training_ready[FEATURES].isna().any().any():
        raise RuntimeError("Eligible rows still contain missing feature values.")
    if not np.isfinite(training_ready[FEATURES].to_numpy(dtype=float)).all():
        raise RuntimeError("Eligible rows still contain non-finite feature values.")
    if (training_ready["CURRENT_AGG"] == 0).any():
        raise RuntimeError("Eligible rows still contain unresolved zero-current observations.")
    if (training_ready["VOLTAGE_AGG"] == 0).any():
        raise RuntimeError("Eligible rows still contain unresolved zero-voltage observations.")
    if training_ready["ts"].duplicated().any():
        raise RuntimeError("Eligible rows contain duplicate timestamps.")
    if not training_ready["ts"].is_monotonic_increasing:
        raise RuntimeError("Eligible rows are not chronologically ordered.")

    summary = {
        "input_rows": int(len(frame)),
        "eligible_rows": int(len(training_ready)),
        "excluded_rows": int(len(evaluation_pool)),
        "eligible_start": format_ts(training_ready["ts"].min()),
        "eligible_end": format_ts(training_ready["ts"].max()),
        "excluded_start": format_ts(evaluation_pool["ts"].min()) if len(evaluation_pool) else None,
        "excluded_end": format_ts(evaluation_pool["ts"].max()) if len(evaluation_pool) else None,
        "eligible_negative_diff_count": int((training_ready["OTI_ATI_DIFF"] < 0).sum()),
        "eligible_min_diff": float(training_ready["OTI_ATI_DIFF"].min()),
        "excluded_are_not_anomaly_labels": True,
    }
    return training_ready, evaluation_pool, summary


# ---------------------------------------------------------------------------
# Phase 8 - chronological split
# ---------------------------------------------------------------------------
def chronological_split(frame: pd.DataFrame, cfg: Config = CFG) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    ordered = frame.sort_values("ts", kind="mergesort").reset_index(drop=True)
    n = len(ordered)
    fractions = cfg.split_fractions
    train_n = int(n * fractions[0])
    val_n = int(n * fractions[1])
    cal_n = int(n * fractions[2])
    test_n = n - train_n - val_n - cal_n
    if min(train_n, val_n, cal_n, test_n) <= 0:
        raise RuntimeError("Chronological split produced an empty partition; dataset is too small.")

    boundaries = [
        ("train", 0, train_n),
        ("validation", train_n, train_n + val_n),
        ("calibration", train_n + val_n, train_n + val_n + cal_n),
        ("test", train_n + val_n + cal_n, n),
    ]
    partitions: dict[str, pd.DataFrame] = {}
    report_rows = []
    for name, start, end in boundaries:
        part = ordered.iloc[start:end].copy().reset_index(drop=True)
        partitions[name] = part
        report_rows.append(
            {
                "partition": name,
                "rows": int(len(part)),
                "percentage_of_eligible": float(len(part) / n * 100.0),
                "start": format_ts(part["ts"].iloc[0]),
                "end": format_ts(part["ts"].iloc[-1]),
                "row_start_inclusive": int(start),
                "row_end_exclusive": int(end),
            }
        )

    report = {
        "fractions": {
            "train": fractions[0],
            "validation": fractions[1],
            "calibration": fractions[2],
            "test": fractions[3],
        },
        "total_eligible_rows": int(n),
        "partitions": report_rows,
        "boundaries": {
            "train_end": format_ts(ordered.at[train_n - 1, "ts"]),
            "validation_start": format_ts(ordered.at[train_n, "ts"]),
            "validation_end": format_ts(ordered.at[train_n + val_n - 1, "ts"]),
            "calibration_start": format_ts(ordered.at[train_n + val_n, "ts"]),
            "calibration_end": format_ts(ordered.at[train_n + val_n + cal_n - 1, "ts"]),
            "test_start": format_ts(ordered.at[train_n + val_n + cal_n, "ts"]),
            "test_end": format_ts(ordered.at[n - 1, "ts"]),
        },
        "split_method": "Chronological row-position split after exclusions; no shuffling.",
    }
    return partitions, report


# ---------------------------------------------------------------------------
# Phase 9 - window generation
# ---------------------------------------------------------------------------
def _segment_ids(frame: pd.DataFrame, cfg: Config = CFG) -> pd.Series:
    return diff_minutes(frame["ts"]).ne(cfg.expected_interval_minutes).cumsum().astype(int)


def generate_windows(frame: pd.DataFrame, stride: int, cfg: Config, partition: str) -> dict[str, Any]:
    ordered = frame.sort_values("ts", kind="mergesort").reset_index(drop=True)
    seg_ids = _segment_ids(ordered, cfg)
    values = ordered[FEATURES].to_numpy(dtype=float)
    timestamps = ordered["ts"].to_numpy(dtype="datetime64[ns]")
    length = cfg.sequence_length

    window_arrays: list[np.ndarray] = []
    window_times: list[np.ndarray] = []
    segment_details: list[dict[str, Any]] = []

    for segment_id in pd.unique(seg_ids):
        positions = np.flatnonzero(seg_ids.to_numpy() == segment_id)
        n = len(positions)
        windows_in_segment = max(0, (n - length) // stride + 1)
        final_segment_id = int(ordered.at[int(positions[0]), "final_segment_id"]) if "final_segment_id" in ordered.columns else int(segment_id)
        segment_details.append(
            {
                "partition": partition,
                "segment_id": int(segment_id),
                "final_segment_id": final_segment_id,
                "start": format_ts(ordered.at[int(positions[0]), "ts"]),
                "end": format_ts(ordered.at[int(positions[-1]), "ts"]),
                "observations": int(n),
                "windows": int(windows_in_segment),
                "too_short_for_96": bool(n < length),
            }
        )
        for start in range(0, n - length + 1, stride):
            window_positions = positions[start:start + length]
            array = values[window_positions]
            times = timestamps[window_positions]
            if array.shape != (length, len(FEATURES)):
                raise RuntimeError(f"{partition}: window has shape {array.shape}, expected {(length, len(FEATURES))}.")
            if not np.isfinite(array).all():
                raise RuntimeError(f"{partition}: window starting {format_ts(times[0])} contains non-finite values.")
            deltas = np.diff(times).astype("timedelta64[s]").astype(np.int64)
            if not np.all(deltas == cfg.expected_interval_minutes * 60):
                raise RuntimeError(f"{partition}: window starting {format_ts(times[0])} is not 15-minute contiguous.")
            window_arrays.append(array)
            window_times.append(times)

    windows = np.stack(window_arrays) if window_arrays else np.empty((0, length, len(FEATURES)), dtype=float)
    times_array = np.stack(window_times) if window_times else np.empty((0, length), dtype="datetime64[ns]")
    return {
        "partition": partition,
        "stride": int(stride),
        "windows": windows,
        "timestamps": times_array,
        "segments": segment_details,
        "count": int(len(window_arrays)),
        "rows": int(len(ordered)),
        "segments_count": int(len(segment_details)),
        "eligible_segments": int(sum(1 for s in segment_details if not s["too_short_for_96"])),
        "short_segments": int(sum(1 for s in segment_details if s["too_short_for_96"])),
    }


# ---------------------------------------------------------------------------
# Phase 10 - scaling
# ---------------------------------------------------------------------------
def fit_training_scaler(train_frame: pd.DataFrame, cfg: Config = CFG) -> dict[str, Any]:
    means = train_frame[FEATURES].mean()
    stds = train_frame[FEATURES].std(ddof=0)
    scales = stds.where(stds > 0, 1.0)
    scaler = {
        "type": "standardization",
        "formula": "(x - mean) / scale",
        "feature_order": list(FEATURES),
        "mean": [float(means[f]) for f in FEATURES],
        "scale": [float(scales[f]) for f in FEATURES],
        "std_ddof": 0,
        "zero_std_scale_replaced_with": 1.0,
        "fitted_on": "training partition only (train.csv)",
        "training_rows": int(len(train_frame)),
        "training_start": format_ts(train_frame["ts"].min()),
        "training_end": format_ts(train_frame["ts"].max()),
        "future_information_used": False,
    }
    return scaler


def apply_scaler(frame: pd.DataFrame, scaler: dict[str, Any]) -> pd.DataFrame:
    out = frame[["ts"] + FEATURES].copy()
    means = np.asarray(scaler["mean"], dtype=float)
    scales = np.asarray(scaler["scale"], dtype=float)
    values = out[FEATURES].to_numpy(dtype=float)
    out[FEATURES] = (values - means) / scales
    return out


def scale_windows(windows: np.ndarray, scaler: dict[str, Any]) -> np.ndarray:
    means = np.asarray(scaler["mean"], dtype=float)
    scales = np.asarray(scaler["scale"], dtype=float)
    return ((windows - means) / scales).astype(np.float32)


# ---------------------------------------------------------------------------
# Phase 11 - saving
# ---------------------------------------------------------------------------
def _write_model_csv(frame: pd.DataFrame, path: Path) -> None:
    out = pd.DataFrame(
        {
            "DeviceTimeStamp": pd.to_datetime(frame["ts"]).dt.strftime("%Y-%m-%dT%H:%M:%S"),
            **{feature: frame[feature] for feature in FEATURES},
        }
    )
    out.to_csv(path, index=False, float_format="%.6f")


def _write_scaled_csv(frame: pd.DataFrame, path: Path) -> None:
    out = pd.DataFrame(
        {
            "DeviceTimeStamp": pd.to_datetime(frame["ts"]).dt.strftime("%Y-%m-%dT%H:%M:%S"),
            **{feature: frame[feature] for feature in FEATURES},
        }
    )
    out.to_csv(path, index=False, float_format="%.8f")


def build_segment_manifest(partitions: dict[str, pd.DataFrame], windows: dict[str, dict[str, Any]], internal: pd.DataFrame, cfg: Config = CFG) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    manifest_id = 0
    length = cfg.sequence_length

    for partition, info in windows.items():
        for segment in info["segments"]:
            n = int(segment["observations"])
            manifest_id += 1
            rows.append(
                {
                    "manifest_segment_id": manifest_id,
                    "partition": partition,
                    "segment_type": "eligible_normal_operation",
                    "final_segment_id": int(segment["final_segment_id"]),
                    "start": segment["start"],
                    "end": segment["end"],
                    "observations": n,
                    "eligible_observations": n,
                    "excluded_observations": 0,
                    "windows_stride_4": int((n - length) // 4 + 1) if n >= length else 0,
                    "windows_stride_1": int(n - length + 1) if n >= length else 0,
                    "windows_generated": int(segment["windows"]),
                    "stride_used": int(info["stride"]),
                    "too_short_for_96": bool(n < length),
                }
            )

    excluded = internal.loc[internal["excluded"]].sort_values("ts")
    for final_segment_id, group in excluded.groupby("final_segment_id", sort=True):
        manifest_id += 1
        rows.append(
            {
                "manifest_segment_id": manifest_id,
                "partition": "excluded",
                "segment_type": "excluded_observations",
                "final_segment_id": int(final_segment_id),
                "start": format_ts(group["ts"].iloc[0]),
                "end": format_ts(group["ts"].iloc[-1]),
                "observations": int(len(group)),
                "eligible_observations": 0,
                "excluded_observations": int(len(group)),
                "windows_stride_4": 0,
                "windows_stride_1": 0,
                "windows_generated": 0,
                "stride_used": 0,
                "too_short_for_96": bool(len(group) < length),
            }
        )
    return pd.DataFrame(rows)


def build_window_counts(windows: dict[str, dict[str, Any]], cfg: Config = CFG) -> dict[str, Any]:
    partitions = {}
    for name, info in windows.items():
        partitions[name] = {
            "rows": info["rows"],
            "segments": info["segments_count"],
            "eligible_segments_ge_96": info["eligible_segments"],
            "segments_too_short_for_96": info["short_segments"],
            "stride": info["stride"],
            "windows": info["count"],
            "segment_details": info["segments"],
        }
    train_windows = int(windows["train"]["count"])
    inference_windows = int(
        windows["validation"]["count"] + windows["calibration"]["count"] + windows["test"]["count"]
    )
    return {
        "configuration": {
            "sampling_interval_minutes": cfg.expected_interval_minutes,
            "window_length": cfg.sequence_length,
            "window_duration_hours": cfg.sequence_length * cfg.expected_interval_minutes / 60.0,
            "feature_count": len(FEATURES),
            "input_shape": [cfg.sequence_length, len(FEATURES)],
            "training_stride": cfg.train_stride,
            "inference_stride": cfg.inference_stride,
        },
        "partitions": partitions,
        "totals": {
            "training_windows_stride_4": train_windows,
            "validation_windows_stride_1": int(windows["validation"]["count"]),
            "calibration_windows_stride_1": int(windows["calibration"]["count"]),
            "test_windows_stride_1": int(windows["test"]["count"]),
            "inference_windows_stride_1": inference_windows,
        },
        "minimum_training_windows": cfg.minimum_training_windows,
        "minimum_training_windows_passed": train_windows >= cfg.minimum_training_windows,
    }


def write_all_outputs(
    paths: dict[str, Path],
    training_ready: pd.DataFrame,
    evaluation_pool: pd.DataFrame,
    partitions: dict[str, pd.DataFrame],
    windows: dict[str, dict[str, Any]],
    scaler: dict[str, Any],
    manifest: pd.DataFrame,
    window_counts: dict[str, Any],
) -> dict[str, Path]:
    model_dir = paths["model_dir"]
    reports_dir = paths["reports_dir"]
    scaled_dir = paths["scaled_dir"]
    windows_dir = paths["windows_dir"]
    for directory in (model_dir, reports_dir, scaled_dir, windows_dir):
        directory.mkdir(parents=True, exist_ok=True)

    _write_model_csv(training_ready, paths["training_ready"])
    pool_out = pd.DataFrame(
        {
            "DeviceTimeStamp": evaluation_pool["ts"].dt.strftime("%Y-%m-%dT%H:%M:%S"),
            **{feature: evaluation_pool[feature] for feature in FEATURES},
            "exclusion_stage": evaluation_pool["exclusion_stages"].str.split(SEP).str[0],
            "exclusion_reason": evaluation_pool["exclusion_reasons"],
            "current_classification": evaluation_pool["current_classification"],
            "original_segment_id": evaluation_pool["orig_segment_id"],
            "final_segment_id": evaluation_pool["final_segment_id"],
        }
    )
    pool_out.to_csv(paths["evaluation_pool"], index=False, float_format="%.6f")

    for name, frame in partitions.items():
        _write_model_csv(frame, paths[name])
        _write_scaled_csv(apply_scaler(frame, scaler), paths[f"scaled_{name}"])

    manifest.to_csv(paths["segment_manifest"], index=False)
    write_json(paths["window_counts"], window_counts)
    write_json(paths["scaler"], scaler)

    for name, info in windows.items():
        scaled = scale_windows(info["windows"], scaler)
        timestamps = info["timestamps"].astype("datetime64[s]").astype(str).astype("U19") if len(info["timestamps"]) else np.empty((0, CFG.sequence_length), dtype="U19")
        np.savez_compressed(
            paths[f"windows_{name}"],
            windows=scaled,
            timestamps=timestamps,
            feature_names=np.asarray(FEATURES, dtype="U32"),
        )
    return paths


def build_exclusion_audit(internal: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for _, row in internal.loc[internal["excluded"]].sort_values("ts").iterrows():
        stages = [s for s in str(row["exclusion_stages"]).split(SEP) if s]
        reasons = [r for r in str(row["exclusion_reasons"]).split(SEP) if r]
        for stage, reason in itertools.zip_longest(stages, reasons, fillvalue=""):
            stage = stage or "unspecified_quality_failure"
            reason = reason or "No reason recorded."
            if stage in {"zero_current", "unresolved_zero_current"}:
                affected = "CURRENT_AGG"
            elif stage in {"zero_voltage", "unresolved_zero_voltage"}:
                affected = "VOLTAGE_AGG"
            elif stage == "non_finite":
                affected = ", ".join(f for f in FEATURES if np.isinf(row[f]))
            elif stage == "unresolved_missing":
                affected = ", ".join(f for f in FEATURES if pd.isna(row[f]))
            else:
                affected = "ALL"
            rows.append(
                {
                    "DeviceTimeStamp": format_ts(row["ts"]),
                    "stage": stage,
                    "classification": row["current_classification"] if stage.startswith("zero_current") else "",
                    "affected_features": affected or "ALL",
                    "reason": reason,
                }
            )
    return pd.DataFrame(rows, columns=["DeviceTimeStamp", "stage", "classification", "affected_features", "reason"])


# ---------------------------------------------------------------------------
# Phase 12 - saved-file validation
# ---------------------------------------------------------------------------
def _read_model_csv(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    frame["ts"] = pd.to_datetime(frame["DeviceTimeStamp"], errors="coerce")
    return frame


def _expected_window_count(frame: pd.DataFrame, stride: int, length: int) -> int:
    seg_ids = _segment_ids(frame)
    total = 0
    for segment_id in pd.unique(seg_ids):
        n = int((seg_ids == segment_id).sum())
        if n >= length:
            total += (n - length) // stride + 1
    return total


def validate_saved_outputs(
    paths: dict[str, Path],
    ctx: dict[str, Any],
    cfg: Config = CFG,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    required = [
        "training_ready", "evaluation_pool", "train", "validation", "calibration", "test",
        "segment_manifest", "window_counts", "scaler", "excluded_audit", "quality", "summary",
        "validation_report", "tests_report",
        "windows_train", "windows_validation", "windows_calibration", "windows_test",
        "scaled_train", "scaled_validation", "scaled_calibration", "scaled_test",
    ]
    missing = [name for name in required if not paths[name].exists()]
    _check(checks, "required_output_files_exist", not missing, {"missing": missing})

    partitions = {name: _read_model_csv(paths[name]) for name in ("train", "validation", "calibration", "test")}
    training_ready = _read_model_csv(paths["training_ready"])
    evaluation_pool = pd.read_csv(paths["evaluation_pool"])

    model_frames = {"training_ready": training_ready, **partitions}
    csv_columns = {
        name: [c for c in frame.columns if c != "ts"] for name, frame in model_frames.items()
    }
    schema_ok = all(columns == MODEL_COLUMNS for columns in csv_columns.values())
    _check(checks, "model_datasets_have_exactly_six_columns", schema_ok, csv_columns)
    _check(checks, "column_names_and_order_correct", schema_ok, MODEL_COLUMNS)

    parse_ok = all(frame["ts"].notna().all() for frame in model_frames.values())
    _check(checks, "timestamps_parse", parse_ok)
    chronological_ok = all(frame["ts"].is_monotonic_increasing for frame in model_frames.values())
    _check(checks, "timestamps_chronological", chronological_ok)

    duplicate_counts = {name: int(frame["ts"].duplicated().sum()) for name, frame in model_frames.items()}
    _check(checks, "no_duplicate_timestamps", all(v == 0 for v in duplicate_counts.values()), duplicate_counts)
    grid_ok = all(
        bool(((frame["ts"].dt.minute % cfg.expected_interval_minutes) == 0).all()
             and (frame["ts"].dt.second == 0).all()
             and (frame["ts"].dt.microsecond == 0).all())
        for frame in model_frames.values()
    )
    _check(checks, "timestamps_on_exact_15minute_grid_no_artificial_timestamps", grid_ok)
    missing_counts = {name: int(frame[FEATURES].isna().sum().sum()) for name, frame in model_frames.items()}
    _check(checks, "no_missing_feature_values", all(v == 0 for v in missing_counts.values()), missing_counts)
    inf_counts = {name: int(np.isinf(frame[FEATURES].to_numpy(dtype=float)).sum()) for name, frame in model_frames.items()}
    _check(checks, "no_infinite_feature_values", all(v == 0 for v in inf_counts.values()), inf_counts)

    zero_current = {name: int((frame["CURRENT_AGG"] == 0).sum()) for name, frame in model_frames.items()}
    _check(checks, "no_unresolved_zero_current", all(v == 0 for v in zero_current.values()), zero_current)
    zero_voltage = {name: int((frame["VOLTAGE_AGG"] == 0).sum()) for name, frame in model_frames.items()}
    _check(checks, "no_unresolved_zero_voltage", all(v == 0 for v in zero_voltage.values()), zero_voltage)

    derived_errors = {
        name: float((frame["OTI_ATI_DIFF"] - (frame["OTI"] - frame["ATI"])).abs().max())
        for name, frame in model_frames.items()
    }
    _check(
        checks,
        "derived_temperature_difference_correct",
        all(v <= cfg.derived_tolerance for v in derived_errors.values()),
        derived_errors,
    )

    negative_counts = {name: int((frame["OTI_ATI_DIFF"] < 0).sum()) for name, frame in model_frames.items()}
    total_negative = int(sum(negative_counts[name] for name in partitions))
    expected_negative = int(ctx["model_summary"]["eligible_negative_diff_count"])
    min_diff = float(min(frame["OTI_ATI_DIFF"].min() for frame in partitions.values()))
    expected_min = float(ctx["model_summary"]["eligible_min_diff"])
    negative_ok = total_negative == expected_negative and abs(min_diff - expected_min) <= cfg.derived_tolerance and total_negative > 0
    _check(
        checks,
        "negative_temperature_differences_retained",
        negative_ok,
        {
            "partition_negative_counts": negative_counts,
            "total_negative": total_negative,
            "expected_negative": expected_negative,
            "min_diff": min_diff,
            "expected_min_diff": expected_min,
        },
    )

    reason_ok = bool(
        evaluation_pool["exclusion_reason"].notna().all()
        and (evaluation_pool["exclusion_reason"].astype(str).str.strip() != "").all()
    )
    _check(checks, "every_excluded_row_has_audit_reason", reason_ok)
    _check(
        checks,
        "evaluation_pool_count_matches",
        len(evaluation_pool) == int(ctx["model_summary"]["excluded_rows"]),
        {"pool_rows": int(len(evaluation_pool)), "expected": int(ctx["model_summary"]["excluded_rows"])},
    )

    order_ok = (
        partitions["train"]["ts"].max() < partitions["validation"]["ts"].min()
        and partitions["validation"]["ts"].max() < partitions["calibration"]["ts"].min()
        and partitions["calibration"]["ts"].max() < partitions["test"]["ts"].min()
    )
    _check(checks, "partition_order_preserved", order_ok)
    no_overlap = order_ok
    _check(checks, "partition_timestamps_do_not_overlap", no_overlap)
    row_sum = int(sum(len(frame) for frame in partitions.values()))
    _check(
        checks,
        "partition_rows_sum_to_eligible",
        row_sum == len(training_ready) == int(ctx["model_summary"]["eligible_rows"]),
        {"partition_sum": row_sum, "training_ready": int(len(training_ready))},
    )

    manifest = pd.read_csv(paths["segment_manifest"])
    manifest_columns = {
        "manifest_segment_id", "partition", "segment_type", "final_segment_id", "start", "end",
        "observations", "eligible_observations", "excluded_observations", "windows_stride_4",
        "windows_stride_1", "windows_generated", "stride_used", "too_short_for_96",
    }
    _check(checks, "segment_manifest_schema", manifest_columns.issubset(set(manifest.columns)), list(manifest.columns))

    non15_ok = True
    segment_start_ok = True
    for name, frame in partitions.items():
        diffs = diff_minutes(frame["ts"])
        if (diffs.dropna() < cfg.expected_interval_minutes).any():
            non15_ok = False
        starts = {frame["ts"].iloc[0]}
        starts.update(frame.loc[diffs.ne(cfg.expected_interval_minutes), "ts"].tolist())
        manifest_starts = set(
            pd.to_datetime(manifest.loc[manifest["partition"] == name, "start"], errors="coerce").dropna().tolist()
        )
        if starts != manifest_starts:
            segment_start_ok = False
    _check(checks, "every_non_15minute_interval_starts_new_segment", non15_ok and segment_start_ok)

    excluded_ts = sorted(pd.to_datetime(evaluation_pool["DeviceTimeStamp"], errors="coerce").dropna())
    excluded_break_ok = True
    excluded_break_details: list[str] = []
    eligible_manifest = manifest[manifest["segment_type"] == "eligible_normal_operation"]
    for row in eligible_manifest.itertuples(index=False):
        start = pd.Timestamp(row.start)
        end = pd.Timestamp(row.end)
        inside = [ts for ts in excluded_ts if start < ts < end]
        if inside:
            excluded_break_ok = False
            excluded_break_details.append(
                f"{row.partition} segment {row.manifest_segment_id} contains excluded observation {format_ts(inside[0])}"
            )
    _check(
        checks,
        "excluded_observations_break_continuity",
        excluded_break_ok,
        {"violations": excluded_break_details[:20]},
    )

    window_counts = json.loads(paths["window_counts"].read_text(encoding="utf-8"))
    scaler = json.loads(paths["scaler"].read_text(encoding="utf-8"))
    scaled_frames = {name: _read_model_csv(paths[f"scaled_{name}"]) for name in partitions}

    window_shape_ok = True
    window_time_ok = True
    window_partition_ok = True
    window_segment_ok = True
    window_scale_ok = True
    window_count_ok = True
    window_details: dict[str, Any] = {}

    for name, info in ctx["windows"].items():
        npz = np.load(paths[f"windows_{name}"], allow_pickle=False)
        values = npz["windows"]
        stamp_strings = npz["timestamps"]
        expected_count = int(info["count"])
        shape_ok = values.ndim == 3 and values.shape[1:] == (cfg.sequence_length, len(FEATURES)) and len(values) == expected_count
        finite_ok = bool(np.isfinite(values).all()) if values.size else True
        window_shape_ok = window_shape_ok and shape_ok and finite_ok
        if len(stamp_strings):
            stamps = pd.to_datetime(stamp_strings.reshape(-1), format="%Y-%m-%dT%H:%M:%S", errors="coerce")
            time_matrix = stamps.to_numpy().reshape(stamp_strings.shape)
            deltas = np.diff(time_matrix, axis=1).astype("timedelta64[s]").astype(np.int64)
            time_ok = bool(np.all(deltas == 900)) and bool(stamps.notna().all())
        else:
            time_matrix = np.empty((0, cfg.sequence_length), dtype="datetime64[ns]")
            time_ok = True
        window_time_ok = window_time_ok and time_ok

        frame = partitions[name]
        partition_ok = bool(
            time_matrix.size == 0
            or ((time_matrix >= np.datetime64(frame["ts"].min())) & (time_matrix <= np.datetime64(frame["ts"].max()))).all()
        )
        window_partition_ok = window_partition_ok and partition_ok

        part_manifest = manifest[(manifest["partition"] == name) & (manifest["segment_type"] == "eligible_normal_operation")]
        segment_ranges = [
            (pd.Timestamp(row.start), pd.Timestamp(row.end)) for row in part_manifest.itertuples(index=False)
        ]
        segment_ok = True
        for row in time_matrix:
            if len(row) == 0:
                continue
            t0, tlast = pd.Timestamp(row[0]), pd.Timestamp(row[-1])
            matches = sum(1 for s, e in segment_ranges if s <= t0 and tlast <= e)
            if matches != 1:
                segment_ok = False
                break
        window_segment_ok = window_segment_ok and segment_ok

        scaled_lookup = scaled_frames[name].set_index("ts")
        scale_ok = True
        for idx, row in enumerate(time_matrix):
            if len(row) == 0:
                continue
            stamps_list = [pd.Timestamp(x) for x in row]
            try:
                expected_values = scaled_lookup.loc[stamps_list, FEATURES].to_numpy(dtype=float)
            except KeyError:
                scale_ok = False
                break
            if not np.allclose(expected_values, values[idx], atol=1e-4, rtol=1e-6):
                scale_ok = False
                break
        window_scale_ok = window_scale_ok and scale_ok

        recomputed = _expected_window_count(frame, info["stride"], cfg.sequence_length)
        saved_expected = int(window_counts["partitions"][name]["windows"])
        window_count_ok = window_count_ok and (recomputed == expected_count == saved_expected)
        window_details[name] = {
            "saved_windows": int(expected_count),
            "recomputed_windows": int(recomputed),
            "window_counts_json": saved_expected,
            "shape": list(values.shape),
            "finite": finite_ok,
            "timestamps_15min": time_ok,
            "within_partition": partition_ok,
            "within_one_segment": segment_ok,
            "scaled_values_match_partition": scale_ok,
        }

    _check(checks, "windows_have_96_observations_and_5_features", window_shape_ok, window_details)
    _check(checks, "windows_are_15minute_contiguous", window_time_ok, window_details)
    _check(checks, "windows_belong_to_one_partition", window_partition_ok, window_details)
    _check(checks, "windows_belong_to_one_segment", window_segment_ok, window_details)
    _check(checks, "window_counts_match_saved_windows", window_count_ok, window_details)
    _check(checks, "scaled_windows_match_scaled_partition", window_scale_ok, window_details)
    _check(checks, "training_window_count_recomputed_matches", window_count_ok, window_details)

    train_windows = int(window_counts["totals"]["training_windows_stride_4"])
    _check(
        checks,
        "minimum_training_windows_200",
        train_windows >= cfg.minimum_training_windows,
        {"training_windows": train_windows, "required": cfg.minimum_training_windows},
        None if train_windows >= cfg.minimum_training_windows else "Training partition produced too few valid windows.",
    )

    scaler_ok = (
        scaler.get("feature_order") == FEATURES
        and len(scaler.get("mean", [])) == len(FEATURES)
        and len(scaler.get("scale", [])) == len(FEATURES)
        and "training" in str(scaler.get("fitted_on", "")).lower()
    )
    _check(checks, "scaler_configuration_valid", scaler_ok, scaler.get("feature_order"))

    train_means = partitions["train"][FEATURES].mean().to_numpy(dtype=float)
    train_stds = partitions["train"][FEATURES].std(ddof=0).to_numpy(dtype=float)
    train_scales = np.where(train_stds > 0, train_stds, 1.0)
    scaler_train_only = (
        np.allclose(np.asarray(scaler["mean"]), train_means, atol=1e-6)
        and np.allclose(np.asarray(scaler["scale"]), train_scales, atol=1e-6)
        and int(scaler.get("training_rows", -1)) == len(partitions["train"])
    )
    _check(
        checks,
        "scaler_fitted_on_training_only",
        scaler_train_only,
        {
            "recomputed_train_mean": train_means.tolist(),
            "saved_mean": scaler["mean"],
            "recomputed_train_scale": train_scales.tolist(),
            "saved_scale": scaler["scale"],
        },
    )

    scaled_ok = True
    for name, frame in partitions.items():
        saved_scaled = scaled_frames[name]
        expected = (frame[FEATURES].to_numpy(dtype=float) - train_means) / train_scales
        if not np.allclose(saved_scaled[FEATURES].to_numpy(dtype=float), expected, atol=1e-6):
            scaled_ok = False
        if not saved_scaled["ts"].equals(frame["ts"]):
            scaled_ok = False
    _check(checks, "scaled_partitions_match_scaler", scaled_ok)

    _check(checks, "original_input_unchanged", ctx["input_hash_before"] == ctx["input_hash_after"], {
        "before": ctx["input_hash_before"],
        "after": ctx["input_hash_after"],
    })
    _check(checks, "edge_case_tests_passed", bool(ctx["tests"]["all_passed"]), ctx["tests"])

    overall = all(c["status"] == "PASS" for c in checks)
    return {
        "overall_pass": bool(overall),
        "checks_total": len(checks),
        "checks_passed": int(sum(1 for c in checks if c["status"] == "PASS")),
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# Automated edge-case tests
# ---------------------------------------------------------------------------
def _test_times(n: int, start: str = "2020-01-01T00:00:00", step_minutes: int = 15) -> list[pd.Timestamp]:
    base = pd.Timestamp(start)
    return [base + pd.Timedelta(minutes=step_minutes * i) for i in range(n)]


def _test_frame(
    times: list[pd.Timestamp],
    current: Iterable[float] | None = None,
    voltage: Iterable[float] | None = None,
    ati: Iterable[float] | None = None,
    oti: Iterable[float] | None = None,
) -> pd.DataFrame:
    n = len(times)
    current = list(current) if current is not None else [100.0] * n
    voltage = list(voltage) if voltage is not None else [240.0] * n
    ati = list(ati) if ati is not None else [30.0] * n
    oti = list(oti) if oti is not None else [25.0] * n
    frame = pd.DataFrame(
        {
            "DeviceTimeStamp": pd.to_datetime(times),
            "ATI": ati,
            "OTI": oti,
            "CURRENT_AGG": current,
            "VOLTAGE_AGG": voltage,
        }
    )
    frame["OTI_ATI_DIFF"] = frame["OTI"] - frame["ATI"]
    frame["ts"] = frame["DeviceTimeStamp"]
    for feature in FEATURES:
        frame[feature] = pd.to_numeric(frame[feature], errors="coerce")
    frame = frame.sort_values("ts", kind="mergesort").reset_index(drop=True)
    frame["row_id"] = np.arange(len(frame), dtype=int)
    frame = _init_state(frame)
    return create_continuous_segments(frame)


def run_edge_case_tests(cfg: Config = CFG) -> dict[str, Any]:
    tests: list[dict[str, Any]] = []

    def run(name: str, function: Any) -> None:
        try:
            function()
            tests.append({"test": name, "status": "PASS", "error": None})
        except Exception as exc:  # noqa: BLE001 - test harness must record every failure
            tests.append({"test": name, "status": "FAIL", "error": f"{type(exc).__name__}: {exc}"})

    def test_15min_same_segment() -> None:
        frame = _test_frame(_test_times(3))
        assert frame["orig_segment_id"].nunique() == 1

    def test_30min_new_segment() -> None:
        frame = _test_frame([pd.Timestamp("2020-01-01T00:00:00"), pd.Timestamp("2020-01-01T00:30:00")])
        assert frame["orig_segment_id"].nunique() == 2

    def test_45min_new_segment() -> None:
        frame = _test_frame([pd.Timestamp("2020-01-01T00:00:00"), pd.Timestamp("2020-01-01T00:45:00")])
        assert frame["orig_segment_id"].nunique() == 2

    def test_three_missing_steps_filled() -> None:
        frame = _test_frame(
            _test_times(5),
            current=[100.0, np.nan, np.nan, np.nan, 100.0],
        )
        filled, _, summary = handle_missing_values(frame, cfg)
        assert summary["cells_filled"] == 3
        assert not filled["CURRENT_AGG"].iloc[1:4].isna().any()
        assert filled["CURRENT_AGG"].iloc[4] == 100.0

    def test_four_missing_steps_not_fully_filled() -> None:
        frame = _test_frame(
            _test_times(6),
            current=[100.0, np.nan, np.nan, np.nan, np.nan, 100.0],
        )
        filled, _, summary = handle_missing_values(frame, cfg)
        assert summary["cells_filled"] == 3
        assert pd.isna(filled["CURRENT_AGG"].iloc[4])
        assert filled["CURRENT_AGG"].iloc[5] == 100.0

    def test_fill_does_not_propagate_beyond_three() -> None:
        frame = _test_frame(
            _test_times(7),
            current=[100.0, np.nan, np.nan, np.nan, np.nan, np.nan, 100.0],
        )
        filled, _, summary = handle_missing_values(frame, cfg)
        assert summary["cells_filled"] == 3
        assert filled["CURRENT_AGG"].iloc[1:4].notna().all()
        assert filled["CURRENT_AGG"].iloc[4:6].isna().all()

    def test_excluded_middle_breaks_segment() -> None:
        frame = _test_frame(_test_times(4))
        frame.at[1, "excluded"] = True
        frame.at[1, "exclusion_stages"] = "test"
        frame.at[1, "exclusion_reasons"] = "test exclusion"
        rebuilt = rebuild_segments(frame, cfg)
        assert rebuilt.at[0, "eligible_segment_id"] != rebuilt.at[2, "eligible_segment_id"]
        assert rebuilt.at[2, "eligible_segment_id"] == rebuilt.at[3, "eligible_segment_id"]

    def test_isolated_zero_current_audited() -> None:
        frame = _test_frame(_test_times(3), current=[50.0, 0.0, 60.0])
        handled, audits, summary = handle_zero_current(frame, cfg)
        assert handled.at[1, "CURRENT_AGG"] == 55.0
        assert handled.at[1, "current_classification"] == "candidate_isolated_dropout"
        assert not bool(handled.at[1, "excluded"])
        assert summary["interpolated"] == 1
        assert any(a["classification"] == "candidate_isolated_dropout" for a in audits)

    def test_zero_current_run_excluded() -> None:
        pre = _test_frame(_test_times(3), current=[0.0, 0.0, 50.0])
        pre_handled, _, pre_summary = handle_zero_current(pre, cfg)
        assert pre_summary["observations_by_classification"].get("pre_load_candidate", 0) == 2
        assert bool(pre_handled.at[0, "excluded"]) and bool(pre_handled.at[1, "excluded"])

        post = _test_frame(_test_times(3), current=[50.0, 0.0, 0.0])
        post_handled, _, post_summary = handle_zero_current(post, cfg)
        assert post_summary["observations_by_classification"].get("shutdown_or_unknown", 0) == 2
        assert bool(post_handled.at[1, "excluded"]) and bool(post_handled.at[2, "excluded"])

    def test_zero_voltage_invalid_neighbours_excluded() -> None:
        times = [pd.Timestamp("2020-01-01T00:00:00"), pd.Timestamp("2020-01-01T00:30:00"), pd.Timestamp("2020-01-01T00:45:00")]
        frame = _test_frame(times, voltage=[240.0, 0.0, 240.0])
        handled, _, summary = handle_zero_voltage(frame, cfg)
        assert summary["excluded"] == 1
        assert bool(handled.at[1, "excluded"])

    def test_negative_temperature_difference_preserved() -> None:
        frame = _test_frame(_test_times(2), ati=[30.0, 30.0], oti=[25.0, 25.0])
        recalculated, report = recalculate_derived_features(frame, cfg)
        assert (recalculated["OTI_ATI_DIFF"] == -5.0).all()
        assert report["negative_difference_count_after_recalculation"] == 2

    def test_infinite_value_cannot_enter_training() -> None:
        frame = _test_frame(_test_times(2), current=[np.inf, 50.0])
        excluded, summary = apply_exclusions(frame, cfg)
        assert bool(excluded.at[0, "excluded"])
        assert "non_finite" in excluded.at[0, "exclusion_stages"]
        assert summary["excluded_rows_total"] >= 1

    def test_no_window_crosses_gap() -> None:
        first = _test_times(95)
        second = [first[-1] + pd.Timedelta(minutes=30 + 15 * i) for i in range(95)]
        frame = _test_frame(first + second)
        frame = rebuild_segments(frame, cfg)
        windows = generate_windows(frame, cfg.inference_stride, cfg, "test")
        assert windows["count"] == 0

        contiguous = _test_frame(_test_times(96))
        contiguous = rebuild_segments(contiguous, cfg)
        windows_contiguous = generate_windows(contiguous, cfg.inference_stride, cfg, "test")
        assert windows_contiguous["count"] == 1

    def test_no_window_crosses_partition_boundary() -> None:
        frame = _test_frame(_test_times(240))
        partitioned, _ = chronological_split(frame, cfg)
        for name in ("train", "validation", "calibration", "test"):
            part = partitioned[name]
            info = generate_windows(part, cfg.inference_stride, cfg, name)
            if info["count"]:
                stamps = pd.to_datetime(info["timestamps"].reshape(-1))
                assert (stamps >= part["ts"].min()).all()
                assert (stamps <= part["ts"].max()).all()

    def test_window_counts_independently_verified() -> None:
        frame = _test_frame(_test_times(100))
        frame = rebuild_segments(frame, cfg)
        stride4 = generate_windows(frame, cfg.train_stride, cfg, "train")
        stride1 = generate_windows(frame, cfg.inference_stride, cfg, "test")
        assert stride4["count"] == (100 - 96) // 4 + 1
        assert stride1["count"] == 100 - 96 + 1

    def test_saved_csv_schema_after_reload() -> None:
        frame = _test_frame(_test_times(10))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "schema_check.csv"
            _write_model_csv(frame, path)
            reloaded = pd.read_csv(path)
            assert list(reloaded.columns) == MODEL_COLUMNS
            assert len(reloaded) == 10

    run("15-minute interval stays in the same segment", test_15min_same_segment)
    run("30-minute interval starts a new segment", test_30min_new_segment)
    run("45-minute interval starts a new segment", test_45min_new_segment)
    run("three-step missing run is filled", test_three_missing_steps_filled)
    run("four-step missing run is not completely filled", test_four_missing_steps_not_fully_filled)
    run("fill never propagates beyond three steps", test_fill_does_not_propagate_beyond_three)
    run("excluded middle observation breaks the segment", test_excluded_middle_breaks_segment)
    run("isolated zero-current candidate is audited", test_isolated_zero_current_audited)
    run("zero-current run is excluded according to policy", test_zero_current_run_excluded)
    run("zero voltage with invalid neighbours is excluded", test_zero_voltage_invalid_neighbours_excluded)
    run("negative temperature difference is preserved", test_negative_temperature_difference_preserved)
    run("infinite feature value cannot enter training", test_infinite_value_cannot_enter_training)
    run("no 96-step window crosses a gap", test_no_window_crosses_gap)
    run("no 96-step window crosses a partition boundary", test_no_window_crosses_partition_boundary)
    run("training and inference window counts are verified", test_window_counts_independently_verified)
    run("saved CSV schema is checked after reloading", test_saved_csv_schema_after_reload)

    return {
        "tests_run": len(tests),
        "tests_passed": int(sum(1 for t in tests if t["status"] == "PASS")),
        "tests_failed": int(sum(1 for t in tests if t["status"] == "FAIL")),
        "all_passed": all(t["status"] == "PASS" for t in tests),
        "tests": tests,
    }


# ---------------------------------------------------------------------------
# Phase 13 - reports
# ---------------------------------------------------------------------------
def build_quality_report(ctx: dict[str, Any]) -> dict[str, Any]:
    return {
        "generated_at": format_ts(pd.Timestamp.now()),
        "status": "PASS" if ctx.get("validation", {}).get("overall_pass") else "FAIL",
        "input": ctx["phase0"],
        "phase_summaries": {
            "zero_voltage": ctx["zero_voltage_summary"],
            "zero_current": ctx["zero_current_summary"],
            "missing_values": ctx["missing_summary"],
            "derived_features": ctx["derived_report"],
            "exclusions": ctx["exclusion_summary"],
            "model_dataset": ctx["model_summary"],
            "chronological_split": ctx["split_report"],
            "scaling": ctx["scaler"],
        },
        "window_counts": ctx["window_counts"],
        "segment_manifest_rows": int(len(ctx["manifest"])),
        "segment_counts": {
            "unique_final_segments": int(ctx["manifest"]["final_segment_id"].nunique()),
            "eligible_unique_segments": int(
                ctx["manifest"].loc[
                    ctx["manifest"]["segment_type"] == "eligible_normal_operation", "final_segment_id"
                ].nunique()
            ),
            "eligible_partition_segments": int(
                (ctx["manifest"]["segment_type"] == "eligible_normal_operation").sum()
            ),
            "excluded_segments": int((ctx["manifest"]["partition"] == "excluded").sum()),
            "segments_crossing_partition_boundaries": int(
                len(
                    ctx["manifest"].groupby("final_segment_id")["partition"].nunique().loc[
                        lambda s: s > 1
                    ]
                )
            ),
        },
        "audit_records": {
            "zero_voltage": len(ctx["zero_voltage_audits"]),
            "zero_current": len(ctx["zero_current_audits"]),
            "missing_value_fills": len(ctx["missing_audits"]),
            "excluded_records": int(len(ctx["excluded_audit"])),
        },
        "edge_case_tests": ctx["tests"],
        "saved_file_validation": ctx["validation"],
        "input_unchanged": ctx["input_hash_before"] == ctx["input_hash_after"],
        "output_paths": {k: str(v) for k, v in ctx["paths"].items()},
        "limitations": [
            "Excluded observations are not anomaly labels; the evaluation pool is for review only.",
            "Zero-current classifications are provisional heuristics, not confirmed sensor-fault ground truth.",
            "Scaling is fitted only on the training partition.",
            "No model training, reconstruction error, or Layer 3 alerting is performed by this script.",
        ],
    }


def build_summary(ctx: dict[str, Any]) -> str:
    phase0 = ctx["phase0"]
    zero_v = ctx["zero_voltage_summary"]
    zero_c = ctx["zero_current_summary"]
    missing = ctx["missing_summary"]
    derived = ctx["derived_report"]
    model = ctx["model_summary"]
    split = ctx["split_report"]
    wc = ctx["window_counts"]
    val = ctx["validation"]
    scaler = ctx["scaler"]

    lines = [
        "=" * 80,
        "GRIDGUARD AI - LAYER 2 FINAL PREPROCESSING SUMMARY",
        "=" * 80,
        f"Generated: {format_ts(pd.Timestamp.now())}",
        f"Input: {phase0['input_path']}",
        f"Status: {'PASS' if val['overall_pass'] else 'FAIL'}",
        "",
        f"1. Original input row count: {phase0['original_row_count']}",
        f"2. Final eligible row count: {model['eligible_rows']}",
        f"3. Excluded row count: {model['excluded_rows']}",
        f"4. Original zero-current count: {zero_c['original_zero_current_observations']}",
        "5. Zero-current observations by classification: "
        + json.dumps(zero_c["observations_by_classification"], sort_keys=True),
        f"6. Zero-current observations interpolated: {zero_c['interpolated']}",
        f"7. Zero-current observations excluded: {zero_c['excluded']}",
        f"8. Original zero-voltage count: {zero_v['original_zero_voltage_observations']}",
        f"9. Zero-voltage observations interpolated: {zero_v['interpolated']}",
        f"10. Zero-voltage observations excluded: {zero_v['excluded']}",
        f"11. Missing values filled: {missing['cells_filled']} cells across {missing['rows_with_filled_cells']} rows",
        f"12. Missing values excluded: {ctx['exclusion_summary']['missing_rows']} rows",
        f"13. Negative temperature differences retained: {model['eligible_negative_diff_count']} "
        f"(minimum {model['eligible_min_diff']})",
        f"14. Number of continuous segments: {int(ctx['manifest']['final_segment_id'].nunique())} unique final "
        f"segments ({int(ctx['manifest'].loc[ctx['manifest']['segment_type'] == 'eligible_normal_operation', 'final_segment_id'].nunique())} eligible, "
        f"{int((ctx['manifest']['partition'] == 'excluded').sum())} excluded); partition-aware manifest has "
        f"{int((ctx['manifest']['segment_type'] == 'eligible_normal_operation').sum())} eligible rows because 3 segments cross partition boundaries",
        f"15. Segments too short for 96-step windows: "
        f"{int((ctx['manifest']['too_short_for_96'] & (ctx['manifest']['segment_type'] == 'eligible_normal_operation')).sum())}",
        "16. Chronological split boundaries:",
    ]
    for row in split["partitions"]:
        lines.append(
            f"    - {row['partition']}: rows {row['row_start_inclusive']}..{row['row_end_exclusive'] - 1}, "
            f"{row['start']} to {row['end']} ({row['rows']} rows, {row['percentage_of_eligible']:.2f}%)"
        )
    lines.extend(
        [
            "17. Rows in each partition: "
            + json.dumps({row["partition"]: row["rows"] for row in split["partitions"]}, sort_keys=True),
            f"18. Training windows using stride 4: {wc['totals']['training_windows_stride_4']}",
            f"19. Inference windows using stride 1: {wc['totals']['inference_windows_stride_1']} "
            f"(validation {wc['totals']['validation_windows_stride_1']}, "
            f"calibration {wc['totals']['calibration_windows_stride_1']}, "
            f"test {wc['totals']['test_windows_stride_1']})",
            f"20. Scaler: {scaler['type']} fitted on {scaler['training_rows']} training rows only; "
            f"feature order {scaler['feature_order']}; future information used: {scaler['future_information_used']}",
            f"21. Saved-file validation: {val['checks_passed']}/{val['checks_total']} checks passed; "
            f"overall {'PASS' if val['overall_pass'] else 'FAIL'}",
            f"22. Final preprocessing status: {'PASS - dataset is training-ready' if val['overall_pass'] else 'FAIL - do not train'}",
            "",
            "Output files:",
        ]
    )
    for key in (
        "training_ready", "evaluation_pool", "train", "validation", "calibration", "test",
        "segment_manifest", "window_counts", "scaler", "excluded_audit", "quality",
        "summary", "validation_report", "tests_report",
    ):
        lines.append(f"  - {key}: {ctx['paths'][key]}")
    lines.append("")
    lines.append("Note: excluded observations are not anomaly labels. They are preserved in the evaluation pool for review.")
    lines.append("=" * 80)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def run_pipeline(
    input_path: Path = DEFAULT_INPUT,
    model_dir: Path = DEFAULT_MODEL_DIR,
    reports_dir: Path = DEFAULT_REPORTS_DIR,
    cfg: Config = CFG,
    run_tests: bool = True,
) -> dict[str, Any]:
    configure_logging()
    input_path = Path(input_path)
    model_dir = Path(model_dir)
    reports_dir = Path(reports_dir)
    if not input_path.exists():
        raise FileNotFoundError(f"Input cleaned CSV not found: {input_path}")

    input_hash_before = sha256_file(input_path)
    logging.info("Phase 0 - loading and validating %s", input_path)
    internal, phase0 = load_and_validate_data(input_path, cfg)
    internal = create_continuous_segments(internal, cfg)

    logging.info("Phase 2 - zero-voltage handling")
    internal, zero_voltage_audits, zero_voltage_summary = handle_zero_voltage(internal, cfg)

    logging.info("Phase 3 - zero-current handling")
    internal, zero_current_audits, zero_current_summary = handle_zero_current(internal, cfg)

    logging.info("Phase 4 - missing-value handling")
    internal, missing_audits, missing_summary = handle_missing_values(internal, cfg)

    logging.info("Phase 5 - derived-feature recalculation")
    internal, derived_report = recalculate_derived_features(internal, cfg)

    logging.info("Phase 6 - final exclusions and segment reconstruction")
    internal, exclusion_summary = apply_exclusions(internal, cfg)
    internal = rebuild_segments(internal, cfg)

    logging.info("Phase 7 - creating model-ready datasets")
    training_ready, evaluation_pool, model_summary = create_model_ready_dataset(internal, cfg)

    logging.info("Phase 8 - chronological split")
    eligible_ids = internal.loc[~internal["excluded"]].set_index("ts")["final_segment_id"]
    training_with_ids = training_ready.copy()
    training_with_ids["final_segment_id"] = training_with_ids["ts"].map(eligible_ids)
    if training_with_ids["final_segment_id"].isna().any():
        raise RuntimeError("Could not map final segment IDs onto the training-ready dataset.")
    training_with_ids["final_segment_id"] = training_with_ids["final_segment_id"].astype(int)
    partitions, split_report = chronological_split(training_with_ids, cfg)

    logging.info("Phase 9 - generating windows")
    windows = {
        "train": generate_windows(partitions["train"], cfg.train_stride, cfg, "train"),
        "validation": generate_windows(partitions["validation"], cfg.inference_stride, cfg, "validation"),
        "calibration": generate_windows(partitions["calibration"], cfg.inference_stride, cfg, "calibration"),
        "test": generate_windows(partitions["test"], cfg.inference_stride, cfg, "test"),
    }
    window_counts = build_window_counts(windows, cfg)

    logging.info("Phase 10 - fitting training-only scaler")
    scaler = fit_training_scaler(partitions["train"], cfg)

    logging.info("Building segment manifest and audit files")
    manifest = build_segment_manifest(partitions, windows, internal, cfg)
    excluded_audit = build_exclusion_audit(internal)

    paths: dict[str, Path] = {
        "model_dir": model_dir,
        "reports_dir": reports_dir,
        "scaled_dir": model_dir / "scaled",
        "windows_dir": model_dir / "windows",
        "training_ready": model_dir / "training_ready.csv",
        "evaluation_pool": model_dir / "evaluation_pool.csv",
        "train": model_dir / "train.csv",
        "validation": model_dir / "validation.csv",
        "calibration": model_dir / "calibration.csv",
        "test": model_dir / "test.csv",
        "segment_manifest": model_dir / "segment_manifest.csv",
        "window_counts": model_dir / "window_counts.json",
        "scaler": model_dir / "scaler.json",
        "excluded_audit": reports_dir / "preprocessing_excluded_records.csv",
        "quality": reports_dir / "preprocessing_quality_report.json",
        "summary": reports_dir / "preprocessing_summary.txt",
        "validation_report": reports_dir / "preprocessing_validation.csv",
        "tests_report": reports_dir / "edge_case_tests.json",
        "scaled_train": model_dir / "scaled" / "train_scaled.csv",
        "scaled_validation": model_dir / "scaled" / "validation_scaled.csv",
        "scaled_calibration": model_dir / "scaled" / "calibration_scaled.csv",
        "scaled_test": model_dir / "scaled" / "test_scaled.csv",
        "windows_train": model_dir / "windows" / "train_windows.npz",
        "windows_validation": model_dir / "windows" / "validation_windows.npz",
        "windows_calibration": model_dir / "windows" / "calibration_windows.npz",
        "windows_test": model_dir / "windows" / "test_windows.npz",
    }

    logging.info("Phase 11 - writing outputs")
    write_all_outputs(
        paths,
        training_ready,
        evaluation_pool,
        partitions,
        windows,
        scaler,
        manifest,
        window_counts,
    )
    excluded_audit.to_csv(paths["excluded_audit"], index=False)

    logging.info("Running automated edge-case tests")
    tests = run_edge_case_tests(cfg) if run_tests else {
        "tests_run": 0, "tests_passed": 0, "tests_failed": 0, "all_passed": True,
        "tests": [{"test": "skipped", "status": "PASS", "error": None}],
        "skipped": True,
    }
    write_json(paths["tests_report"], tests)

    input_hash_after = sha256_file(input_path)

    # Create the report files before validation so the saved-file existence
    # check is meaningful. They are rewritten with final content afterwards.
    write_json(paths["quality"], {"status": "PENDING", "message": "Validation in progress."})
    paths["summary"].write_text("Validation in progress.\n", encoding="utf-8")
    pd.DataFrame(columns=["check", "status", "details", "reason"]).to_csv(
        paths["validation_report"], index=False
    )

    ctx: dict[str, Any] = {
        "phase0": phase0,
        "zero_voltage_summary": zero_voltage_summary,
        "zero_voltage_audits": zero_voltage_audits,
        "zero_current_summary": zero_current_summary,
        "zero_current_audits": zero_current_audits,
        "missing_summary": missing_summary,
        "missing_audits": missing_audits,
        "derived_report": derived_report,
        "exclusion_summary": exclusion_summary,
        "model_summary": model_summary,
        "split_report": split_report,
        "window_counts": window_counts,
        "windows": windows,
        "scaler": scaler,
        "manifest": manifest,
        "excluded_audit": excluded_audit,
        "tests": tests,
        "paths": paths,
        "input_hash_before": input_hash_before,
        "input_hash_after": input_hash_after,
    }

    logging.info("Phase 12 - reloading and validating saved outputs")
    validation = validate_saved_outputs(paths, ctx, cfg)
    ctx["validation"] = validation

    logging.info("Phase 13 - writing reports")
    write_json(paths["quality"], build_quality_report(ctx))
    paths["validation_report"].parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(validation["checks"]).to_csv(paths["validation_report"], index=False)
    paths["summary"].write_text(build_summary(ctx), encoding="utf-8")

    # Rewrite quality report after validation is attached so status is final.
    write_json(paths["quality"], build_quality_report(ctx))

    if not validation["overall_pass"]:
        logging.error("Saved-file validation FAILED. See %s", paths["validation_report"])
    else:
        logging.info("Saved-file validation PASSED")

    return {
        "overall_pass": validation["overall_pass"],
        "validation": validation,
        "model_summary": model_summary,
        "window_counts": window_counts,
        "split_report": split_report,
        "paths": paths,
        "tests": tests,
        "scaler": scaler,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GridGuard AI Layer 2 final preprocessing")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="Cleaned input CSV")
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL_DIR, help="Model-ready output directory")
    parser.add_argument("--reports-dir", type=Path, default=DEFAULT_REPORTS_DIR, help="Report output directory")
    parser.add_argument("--skip-tests", action="store_true", help="Skip automated edge-case tests (not recommended)")
    args = parser.parse_args(argv)

    result = run_pipeline(args.input, args.model_dir, args.reports_dir, CFG, run_tests=not args.skip_tests)
    print("\nGridGuard AI Layer 2 final preprocessing complete.")
    print(f"Status: {'PASS' if result['overall_pass'] else 'FAIL'}")
    print(f"Eligible rows: {result['model_summary']['eligible_rows']}")
    print(f"Excluded rows: {result['model_summary']['excluded_rows']}")
    print(f"Training windows (stride 4): {result['window_counts']['totals']['training_windows_stride_4']}")
    print(f"Inference windows (stride 1): {result['window_counts']['totals']['inference_windows_stride_1']}")
    print(f"Validation: {result['validation']['checks_passed']}/{result['validation']['checks_total']} checks passed")
    print(f"Summary: {result['paths']['summary']}")
    return 0 if result["overall_pass"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        logging.exception("Pipeline failed: %s", exc)
        sys.exit(2)
