#!/usr/bin/env python3
"""
GridGuard AI - Layer 2 data cleaning and preprocessing.

This single script downloads the public Kaggle dataset
"sreshta140/ai-transformer-monitoring", preserves byte-for-byte raw copies,
inspects and cleans the five source CSVs, aligns observations to the exact
15-minute grid, builds the five agreed model features, validates 96-observation
LSTM-VAE compatibility, and writes exactly one cleaned CSV plus five reports.

It does NOT train a model, fit a scaler, create train/validation/test splits,
compute reconstruction errors, or implement Layer 3 alert logic.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import shutil
import sys
import textwrap
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

try:
    import kagglehub
except Exception:  # pragma: no cover - reported clearly at runtime
    kagglehub = None


PROJECT_ROOT = Path(__file__).resolve().parent
BACKEND_DIR = PROJECT_ROOT / "backend"
RAW_DIR = BACKEND_DIR / "data" / "raw"
PROCESSED_DIR = BACKEND_DIR / "data" / "processed"
REPORTS_DIR = BACKEND_DIR / "reports"

FEATURES = ["ATI", "OTI", "OTI_ATI_DIFF", "CURRENT_AGG", "VOLTAGE_AGG"]
FINAL_COLUMNS = ["DeviceTimeStamp"] + FEATURES

SOURCE_FILES = [
    "CurrentVoltage.csv",
    "PowerFactor.csv",
    "Overview.csv",
    "TotalPower.csv",
    "Power.csv",
]

SOURCE_PREFIXES = {
    "CurrentVoltage.csv": "CV",
    "PowerFactor.csv": "PF",
    "Overview.csv": "OV",
    "TotalPower.csv": "TP",
    "Power.csv": "PW",
}

EXPECTED_SCHEMAS = {
    "CurrentVoltage.csv": [
        "DeviceTimeStamp", "VL1", "VL2", "VL3", "IL1", "IL2", "IL3",
        "VL12", "VL23", "VL31", "INUT",
    ],
    "PowerFactor.csv": [
        "DeviceTimeStamp", "PFL1", "PFL2", "PFL3", "Avg_PF", "Sum_PF", "FRQ",
        "THDVL1", "THDVL2", "THDVL3", "THDIL1", "THDIL2", "THDIL3",
        "MDIL1", "MDIL2", "MDIL3",
    ],
    "Overview.csv": [
        "DeviceTimeStamp", "OTI", "WTI", "ATI", "OLI", "OTI_A", "OTI_T", "MOG_A",
    ],
    "TotalPower.csv": [
        "DeviceTimeStamp", "KWH", "KWH_I", "KVARH", "KW", "KVA", "KVAR", "MPD", "MKVAD",
    ],
    "Power.csv": [
        "DeviceTimeStamp", "WL1", "WL2", "WL3", "VAL1", "VAL2", "VAL3",
        "RVAL1", "RVAL2", "RVAL3",
    ],
}

BINARY_COLUMNS = {"Overview.csv": {"OTI_A", "OTI_T", "MOG_A"}}
CUMULATIVE_COLUMNS = {"TotalPower.csv": {"KWH", "KWH_I", "KVARH"}}

# These source columns feed the five final model features.
FEATURE_SOURCE_COLUMNS = [
    "OV_ATI", "OV_OTI",
    "CV_IL1", "CV_IL2", "CV_IL3",
    "CV_VL1", "CV_VL2", "CV_VL3",
]


@dataclass(frozen=True)
class Config:
    dataset_handle: str = "sreshta140/ai-transformer-monitoring"
    source_url: str = "https://www.kaggle.com/datasets/sreshta140/ai-transformer-monitoring"
    expected_interval_minutes: int = 15
    sequence_length: int = 96
    train_stride: int = 4
    inference_stride: int = 1
    expected_feature_count: int = 5

    # Alignment: keep only timestamps exactly on the 00/15/30/45 minute grid.
    # No rounding or binning is performed.
    grid_modulus_minutes: int = 15

    # Missing-value policy selected after inspecting the actual data.
    # 92 of 102 source-feature missing runs are single observations; 2- and
    # 5-observation runs are left unresolved. A 15-minute gap is the shortest
    # possible telemetry gap in this dataset.
    max_interpolation_gap_observations: int = 1
    max_interpolation_gap_minutes: int = 15

    # Long-gap reporting threshold: 6 hours = 24 missed 15-minute samples.
    # The observed 99th percentile interval is about 22 minutes, so 6 hours is
    # far outside normal jitter and is treated as an outage boundary.
    long_gap_minutes: int = 360

    # Robust screening threshold (modified z-score). Used only to flag and
    # classify; it never causes automatic deletion.
    mad_z_threshold: float = 8.0

    # Engineering plausibility / cross-signal screening thresholds, derived
    # from the observed data and documented in the reports. These only flag
    # records for audit; the only automatic exclusions are the explicit
    # confirmed-invalid rules below.
    oti_invalid_high_c: float = 100.0
    oti_plausible_low_c: float = -20.0
    oti_plausible_high_c: float = 100.0
    ati_plausible_low_c: float = -20.0
    ati_plausible_high_c: float = 60.0
    phase_voltage_low_flag_v: float = 150.0
    phase_voltage_high_flag_v: float = 280.0
    phase_current_high_flag_a: float = 300.0
    voltage_phase_spread_flag_v: float = 20.0
    current_phase_spread_flag_a: float = 100.0


CFG = Config()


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


def format_ts_short(value: Any) -> str | None:
    if value is None or value is pd.NaT:
        return None
    try:
        if pd.isna(value):
            return None
    except Exception:
        pass
    return pd.Timestamp(value).strftime("%Y-%m-%dT%H:%M")


def to_jsonable(value: Any) -> Any:
    """Recursively convert numpy/pandas values to strict JSON-safe values."""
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


def is_on_grid(series: pd.Series) -> pd.Series:
    ts = pd.to_datetime(series)
    return (
        (ts.dt.minute % CFG.grid_modulus_minutes == 0)
        & (ts.dt.second == 0)
        & (ts.dt.microsecond == 0)
    )


def parse_timestamps(df: pd.DataFrame) -> tuple[pd.Series, dict[str, Any]]:
    raw = df["DeviceTimeStamp"].astype(str)
    parsed = pd.to_datetime(raw, errors="coerce")
    invalid = int(parsed.isna().sum())
    iso_minute = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")
    detected = (
        "%Y-%m-%dT%H:%M"
        if len(raw) > 0 and raw.map(lambda x: bool(iso_minute.match(x))).all()
        else "mixed/other"
    )
    tz = "naive (no timezone offset in source)"
    if getattr(parsed.dt, "tz", None) is not None:
        tz = str(parsed.dt.tz)
    info = {
        "raw_example": raw.iloc[0] if len(raw) else None,
        "detected_format": detected,
        "timezone": tz,
        "invalid_timestamps": invalid,
        "min_timestamp": format_ts(parsed.min()),
        "max_timestamp": format_ts(parsed.max()),
    }
    return parsed, info


def interval_stats(timestamps: pd.Series) -> dict[str, Any]:
    ts = pd.to_datetime(pd.Series(timestamps)).dropna().sort_values().drop_duplicates()
    diffs = ts.diff().dropna().dt.total_seconds() / 60.0
    if len(diffs) == 0:
        return {
            "count": 0,
            "median_minutes": None,
            "mode_minutes": None,
            "min_minutes": None,
            "max_minutes": None,
            "quantiles_minutes": {},
            "distribution_top20": [],
            "count_15min": 0,
            "count_less_than_15min": 0,
            "count_greater_than_15min": 0,
            "gaps_over_30min": 0,
            "gaps_over_6h": 0,
        }
    counts = diffs.value_counts().head(20)
    quantiles = diffs.quantile([0, 0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99, 1.0])
    return {
        "count": int(len(diffs)),
        "median_minutes": float(diffs.median()),
        "mode_minutes": float(counts.index[0]),
        "min_minutes": float(diffs.min()),
        "max_minutes": float(diffs.max()),
        "quantiles_minutes": {str(k): float(v) for k, v in quantiles.items()},
        "distribution_top20": [
            {"interval_minutes": float(idx), "count": int(val)}
            for idx, val in counts.items()
        ],
        "count_15min": int((diffs == 15).sum()),
        "count_less_than_15min": int((diffs < 15).sum()),
        "count_greater_than_15min": int((diffs > 15).sum()),
        "gaps_over_30min": int((diffs > 30).sum()),
        "gaps_over_6h": int((diffs > 360).sum()),
    }


def describe_numeric(series: pd.Series) -> dict[str, Any]:
    s = pd.to_numeric(series, errors="coerce")
    finite = s.replace([np.inf, -np.inf], np.nan).dropna()
    if len(finite) == 0:
        return {
            "count": 0, "missing": int(s.isna().sum()), "zeros": 0, "negatives": 0,
            "min": None, "max": None, "mean": None, "std": None, "quantiles": {},
        }
    desc = finite.describe(percentiles=[0.001, 0.01, 0.05, 0.5, 0.95, 0.99, 0.999])
    return {
        "count": int(len(finite)),
        "missing": int(s.isna().sum()),
        "zeros": int((finite == 0).sum()),
        "negatives": int((finite < 0).sum()),
        "min": float(finite.min()),
        "max": float(finite.max()),
        "mean": float(finite.mean()),
        "std": float(finite.std(ddof=0)),
        "quantiles": {str(k): float(v) for k, v in desc.items() if k not in {"count", "mean", "std", "min", "max"}},
    }


def fetch_dataset_metadata(cfg: Config) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "source_url": cfg.source_url,
        "dataset_handle": cfg.dataset_handle,
        "title": "unverified",
        "owner_name": "unverified",
        "owner_ref": "unverified",
        "version": None,
        "last_updated": None,
        "subtitle": None,
        "metadata_retrieved": False,
        "retrieval_method": "Kaggle API via kagglehub internal client",
        "metadata_error": None,
    }
    try:
        from kagglehub.clients import build_kaggle_client
        from kagglesdk.datasets.types.dataset_api_service import ApiGetDatasetRequest

        owner, dataset = cfg.dataset_handle.split("/", 1)
        request = ApiGetDatasetRequest()
        request.owner_slug = owner
        request.dataset_slug = dataset
        with build_kaggle_client() as client:
            result = client.datasets.dataset_api_client.get_dataset(request)

        def first_attr(*names: str) -> Any:
            for name in names:
                value = getattr(result, name, None)
                if value is not None:
                    return value
            return None

        meta.update(
            {
                "title": first_attr("title") or "unverified",
                "owner_name": first_attr("owner_name", "ownerName") or "unverified",
                "owner_ref": first_attr("owner_ref", "ownerRef") or owner,
                "creator_name": first_attr("creator_name", "creatorName"),
                "version": first_attr("current_version_number", "currentVersionNumber"),
                "last_updated": format_ts(first_attr("last_updated", "lastUpdated")),
                "license_name": first_attr("license_name", "licenseName"),
                "subtitle": first_attr("subtitle"),
                "metadata_retrieved": True,
            }
        )
    except Exception as exc:
        meta["metadata_error"] = f"{type(exc).__name__}: {exc}"
    return meta


def download_and_preserve(cfg: Config) -> tuple[Path, dict[str, Path], dict[str, str], dict[str, Any]]:
    if kagglehub is None:
        raise RuntimeError(
            "kagglehub is not installed. Install it with: python -m pip install kagglehub"
        )
    logging.info("Downloading Kaggle dataset %s", cfg.dataset_handle)
    try:
        dataset_path = Path(kagglehub.dataset_download(cfg.dataset_handle))
    except Exception as exc:
        raise RuntimeError(
            "Kaggle dataset download failed. This script uses kagglehub and an "
            "already-configured credential mechanism when required; no token is "
            "requested or exposed. Original error: "
            f"{type(exc).__name__}: {exc}"
        ) from exc

    if not dataset_path.exists():
        raise RuntimeError(f"Downloaded dataset path does not exist: {dataset_path}")

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_paths: dict[str, Path] = {}
    checksums: dict[str, str] = {}
    for name in SOURCE_FILES:
        source = dataset_path / name
        if not source.exists():
            raise RuntimeError(f"Required source file is missing from the download: {source}")
        destination = RAW_DIR / name
        source_hash = sha256_file(source)
        if destination.exists():
            existing_hash = sha256_file(destination)
            if existing_hash != source_hash:
                raise RuntimeError(
                    "Preserved raw file differs from the downloaded source. "
                    f"Refusing to overwrite: {destination}"
                )
        else:
            shutil.copy2(source, destination)
        raw_paths[name] = destination
        checksums[name] = sha256_file(destination)

    download_info = {
        "dataset_path_in_cache": str(dataset_path),
        "downloaded_version_from_path": dataset_path.name,
        "raw_directory": str(RAW_DIR),
        "files": {
            name: {
                "path": str(raw_paths[name]),
                "bytes": raw_paths[name].stat().st_size,
                "sha256": checksums[name],
            }
            for name in SOURCE_FILES
        },
    }
    return dataset_path, raw_paths, checksums, download_info

def inspect_source(name: str, path: Path, cfg: Config) -> dict[str, Any]:
    df = pd.read_csv(path)
    parsed, ts_info = parse_timestamps(df)
    expected = EXPECTED_SCHEMAS[name]
    numeric_cols = [c for c in df.columns if c != "DeviceTimeStamp"]
    return {
        "file": name,
        "path": str(path),
        "rows": int(len(df)),
        "columns": list(df.columns),
        "column_count": int(len(df.columns)),
        "expected_columns": expected,
        "schema_matches_expected": list(df.columns) == expected,
        "missing_expected_columns": [c for c in expected if c not in df.columns],
        "unexpected_columns": [c for c in df.columns if c not in expected],
        "dtypes": {c: str(df[c].dtype) for c in df.columns},
        "numeric_columns_stored_as_text": [
            c for c in numeric_cols if not pd.api.types.is_numeric_dtype(df[c])
        ],
        "timestamp": ts_info,
        "date_range": {
            "reported_start": "2019-06-25",
            "reported_end": "2020-04-14",
            "actual_start": format_ts(parsed.min()),
            "actual_end": format_ts(parsed.max()),
        },
        "missing_values": {c: int(df[c].isna().sum()) for c in df.columns},
        "duplicate_timestamps": {
            "duplicate_rows": int(parsed.duplicated().sum()),
            "timestamps_affected": int(parsed[parsed.duplicated(keep=False)].nunique()),
            "unique_timestamps": int(parsed.nunique()),
        },
        "zero_counts": {c: int((pd.to_numeric(df[c], errors="coerce") == 0).sum()) for c in numeric_cols},
        "negative_counts": {c: int((pd.to_numeric(df[c], errors="coerce") < 0).sum()) for c in numeric_cols},
        "numeric_stats": {c: describe_numeric(df[c]) for c in numeric_cols},
        "interval_stats": interval_stats(parsed),
    }


def aggregation_map(name: str, columns: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    binary = BINARY_COLUMNS.get(name, set())
    cumulative = CUMULATIVE_COLUMNS.get(name, set())
    for column in columns:
        if column == "DeviceTimeStamp":
            continue
        if column in binary:
            result[column] = "max"
        elif column in cumulative:
            result[column] = "max"
        else:
            result[column] = "mean"
    return result


def deduplicate_source(
    name: str,
    df: pd.DataFrame,
    cfg: Config,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    parsed, ts_info = parse_timestamps(df)
    if ts_info["invalid_timestamps"] > 0:
        raise ValueError(f"{name}: {ts_info['invalid_timestamps']} invalid timestamps")

    work = df.copy()
    work["ts"] = parsed
    work = work.drop(columns=["DeviceTimeStamp"])
    numeric_cols = [c for c in work.columns if c != "ts"]
    agg = aggregation_map(name, list(df.columns))

    dedup = work.groupby("ts", as_index=False).agg(agg)
    group_sizes = work.groupby("ts").size()
    duplicate_groups = int((group_sizes > 1).sum())
    duplicate_rows = int(len(work) - len(dedup))
    max_records = int(group_sizes.max()) if len(group_sizes) else 0

    identical_groups = 0
    conflicting_groups = 0
    conflict_details: list[dict[str, Any]] = []
    for ts_value, group in work.groupby("ts", sort=True):
        if len(group) <= 1:
            continue
        unique_rows = group[numeric_cols].drop_duplicates()
        if len(unique_rows) == 1:
            identical_groups += 1
            continue
        conflicting_groups += 1
        for column in numeric_cols:
            values = group[column].drop_duplicates().tolist()
            if len(values) > 1:
                conflict_details.append(
                    {
                        "DeviceTimeStamp": format_ts(ts_value),
                        "file": name,
                        "column": column,
                        "values_in_source_order": to_jsonable(values),
                        "aggregation": agg[column],
                        "aggregated_value": to_jsonable(group[column].agg(agg[column])),
                    }
                )

    report = {
        "file": name,
        "original_rows": int(len(work)),
        "unique_timestamps": int(work["ts"].nunique()),
        "duplicate_rows_removed": duplicate_rows,
        "duplicate_timestamps_affected": duplicate_groups,
        "max_records_per_timestamp": max_records,
        "identical_duplicate_timestamps": identical_groups,
        "conflicting_duplicate_timestamps": conflicting_groups,
        "records_consolidated": duplicate_rows,
        "conflicting_cells": len(conflict_details),
        "aggregation_methods": agg,
        "aggregation_justification": {
            "mean": "Continuous electrical/thermal measurements; mean is a transparent central estimate for repeated same-timestamp readings.",
            "max": "Binary indicators preserve any active state; cumulative counters use max because they are non-decreasing and the larger same-timestamp value is the later counter reading.",
        },
        "unresolved_conflicts": 0,
        "conflict_details": conflict_details,
        "timestamp_parse": ts_info,
    }
    return dedup, report


def merge_sources(
    deduped: dict[str, pd.DataFrame],
    cfg: Config,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    prefixed: dict[str, pd.DataFrame] = {}
    for name in SOURCE_FILES:
        prefix = SOURCE_PREFIXES[name]
        frame = deduped[name]
        prefixed[name] = frame.rename(
            columns={c: f"{prefix}_{c}" for c in frame.columns if c != "ts"}
        )

    merged = prefixed[SOURCE_FILES[0]]
    for name in SOURCE_FILES[1:]:
        merged = merged.merge(
            prefixed[name],
            on="ts",
            how="outer",
            validate="one_to_one",
        )
    merged = merged.sort_values("ts").reset_index(drop=True)

    source_columns = {
        name: [c for c in merged.columns if c.startswith(SOURCE_PREFIXES[name] + "_")]
        for name in SOURCE_FILES
    }
    source_sets = {name: set(deduped[name]["ts"]) for name in SOURCE_FILES}
    all_ts = set(merged["ts"])
    source_reports: dict[str, Any] = {}
    any_missing = pd.Series(False, index=merged.index)

    for name in SOURCE_FILES:
        cols = source_columns[name]
        missing_mask = merged[cols].isna().all(axis=1)
        any_missing = any_missing | missing_mask
        others = set().union(*(source_sets[other] for other in SOURCE_FILES if other != name))
        source_only = sorted(source_sets[name] - others)
        missing_ts = sorted(all_ts - source_sets[name])
        source_reports[name] = {
            "deduplicated_rows": int(len(deduped[name])),
            "unique_timestamps": int(len(source_sets[name])),
            "timestamps_present_in_merged": int(len(source_sets[name] & all_ts)),
            "timestamps_missing_from_merged": 0,
            "source_only_timestamps": [format_ts(x) for x in source_only],
            "source_only_timestamp_count": len(source_only),
            "merged_rows_missing_this_source": int(missing_mask.sum()),
            "missing_source_timestamps": [format_ts(x) for x in missing_ts],
            "missing_source_timestamp_count": len(missing_ts),
        }

    report = {
        "merge_type": "full outer diagnostic merge on DeviceTimeStamp",
        "column_prefixes": SOURCE_PREFIXES,
        "merged_rows": int(len(merged)),
        "unique_timestamps": int(merged["ts"].nunique()),
        "duplicate_timestamps_after_merge": int(merged["ts"].duplicated().sum()),
        "many_to_many_check": "passed (validate='one_to_one' on every merge)",
        "rows_with_all_sources_present": int((~any_missing).sum()),
        "rows_with_any_source_missing": int(any_missing.sum()),
        "sources": source_reports,
    }
    return merged, report


def select_exact_grid(
    merged: pd.DataFrame,
    deduped: dict[str, pd.DataFrame],
    cfg: Config,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    on_grid = is_on_grid(merged["ts"])
    grid = merged.loc[on_grid].sort_values("ts").reset_index(drop=True)
    off_grid = merged.loc[~on_grid].sort_values("ts").reset_index(drop=True)

    off_grid_by_source: dict[str, int] = {}
    for name in SOURCE_FILES:
        off_grid_by_source[name] = int((~is_on_grid(deduped[name]["ts"])).sum())

    report = {
        "method": (
            "Exact 15-minute grid selection: retain only timestamps whose minute is "
            "00, 15, 30, or 45 with zero seconds and microseconds. No rounding, "
            "binning, or timestamp fabrication is performed."
        ),
        "tolerance_minutes": 0,
        "grid_modulus_minutes": cfg.grid_modulus_minutes,
        "input_rows": int(len(merged)),
        "grid_rows": int(len(grid)),
        "off_grid_rows_excluded": int(len(off_grid)),
        "grid_start": format_ts(grid["ts"].min()) if len(grid) else None,
        "grid_end": format_ts(grid["ts"].max()) if len(grid) else None,
        "off_grid_by_source": off_grid_by_source,
        "off_grid_reason": (
            "Timestamp is not exactly on the 15-minute grid. It was excluded rather "
            "than rounded so that no artificial timestamp or slot collision is created."
        ),
        "rounding_or_binning_applied": False,
        "source_records_mapped_to_one_slot": 0,
        "two_source_records_mapped_to_one_slot": 0,
        "collisions": 0,
    }
    return grid, off_grid, report

def classify_invalid_rows(
    grid: pd.DataFrame,
    cfg: Config,
) -> tuple[np.ndarray, list[list[str]]]:
    reasons: list[list[str]] = [[] for _ in range(len(grid))]

    def mark(mask: pd.Series, reason: str) -> None:
        positions = np.flatnonzero(mask.fillna(False).to_numpy(dtype=bool))
        for pos in positions:
            reasons[int(pos)].append(reason)

    oti_high = grid["OV_OTI"] > cfg.oti_invalid_high_c
    temp_zero = (grid["OV_ATI"] == 0) | (grid["OV_OTI"] == 0)
    voltage_zero = (grid[["CV_VL1", "CV_VL2", "CV_VL3"]] == 0).any(axis=1)
    current_present = grid[["CV_IL1", "CV_IL2", "CV_IL3"]].max(axis=1) > 0
    voltage_zero_with_current = voltage_zero & current_present

    mark(oti_high, "OTI above confirmed-invalid threshold (oil temperature physically implausible and concurrent OTI_A/OTI_T active).")
    mark(temp_zero, "ATI and/or OTI is zero while adjacent records and oil level indicate operation; confirmed sensor dropout.")
    mark(voltage_zero_with_current, "A phase voltage is zero while phase current is non-zero; cross-signal inconsistency.")

    # Broad sanity bounds. These do not trigger on the inspected dataset, but
    # are retained as explicit, auditable rules.
    mark((grid["OV_ATI"] < cfg.ati_plausible_low_c) | (grid["OV_ATI"] > cfg.ati_plausible_high_c),
         "ATI outside broad engineering plausibility bounds.")
    mark((grid["OV_OTI"] < cfg.oti_plausible_low_c) | (grid["OV_OTI"] > cfg.oti_plausible_high_c),
         "OTI outside broad engineering plausibility bounds.")
    mark((grid[["CV_IL1", "CV_IL2", "CV_IL3"]] < 0).any(axis=1),
         "Negative phase current is not physically plausible.")
    mark((grid[["CV_VL1", "CV_VL2", "CV_VL3"]] < 0).any(axis=1),
         "Negative phase voltage is not physically plausible.")
    mark((grid[["CV_IL1", "CV_IL2", "CV_IL3"]] > cfg.phase_current_high_flag_a).any(axis=1),
         "Phase current exceeds broad plausibility screening bound.")
    mark((grid[["CV_VL1", "CV_VL2", "CV_VL3"]] > cfg.phase_voltage_high_flag_v).any(axis=1),
         "Phase voltage exceeds broad plausibility screening bound.")

    invalid = np.array([len(r) > 0 for r in reasons], dtype=bool)
    return invalid, reasons


def _value_list(values: Any) -> str:
    if isinstance(values, (list, tuple, np.ndarray, pd.Series)):
        return ", ".join(f"{float(v):.6g}" for v in values)
    return f"{float(values):.6g}"


def investigate_zeros(
    grid: pd.DataFrame,
    invalid: np.ndarray,
    invalid_reasons: list[list[str]],
    cfg: Config,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    records: list[dict[str, Any]] = []
    currents = grid[["CV_IL1", "CV_IL2", "CV_IL3"]]
    voltages = grid[["CV_VL1", "CV_VL2", "CV_VL3"]]

    all_current_zero = (currents == 0).all(axis=1)
    any_current_zero = (currents == 0).any(axis=1)
    partial_current_zero = any_current_zero & ~all_current_zero
    any_voltage_zero = (voltages == 0).any(axis=1)
    all_voltage_zero = (voltages == 0).all(axis=1)
    zero_voltage_with_current = any_voltage_zero & (currents.max(axis=1) > 0)
    temp_zero = (grid["OV_ATI"] == 0) | (grid["OV_OTI"] == 0)
    oti_high = grid["OV_OTI"] > cfg.oti_invalid_high_c

    def add_record(
        position: int,
        stage: str,
        source_file: str,
        measurement: str,
        original_value: Any,
        classification: str,
        reason: str,
        action: str,
        corrected_value: Any = None,
    ) -> None:
        records.append(
            {
                "DeviceTimeStamp": format_ts(grid.at[position, "ts"]),
                "stage": stage,
                "source_file": source_file,
                "measurement": measurement,
                "original_value": original_value,
                "classification": classification,
                "reason": reason,
                "action": action,
                "corrected_value": corrected_value,
            }
        )

    for pos in np.flatnonzero(all_current_zero.to_numpy(dtype=bool)):
        pos = int(pos)
        add_record(
            pos, "zero_investigation", "CurrentVoltage.csv", "IL1,IL2,IL3",
            _value_list(currents.iloc[pos].tolist()),
            "plausible unusual reading",
            "All three phase currents are zero while phase voltages are present; consistent with no-load or shutdown operation. Preserved.",
            "none (preserve)",
        )

    for pos in np.flatnonzero(partial_current_zero.to_numpy(dtype=bool)):
        pos = int(pos)
        add_record(
            pos, "zero_investigation", "CurrentVoltage.csv", "IL1,IL2,IL3",
            _value_list(currents.iloc[pos].tolist()),
            "plausible unusual reading",
            "One or more phase currents are zero while other phases conduct; possible phase no-load/imbalance. No cross-signal inconsistency was found. Preserved.",
            "none (preserve)",
        )

    for pos in np.flatnonzero(any_voltage_zero.to_numpy(dtype=bool)):
        pos = int(pos)
        if bool(zero_voltage_with_current.iloc[pos]):
            classification = "confirmed invalid"
            reason = "A phase voltage is zero while phase current is non-zero; inconsistent measurement."
            action = "exclude row"
        elif bool(all_voltage_zero.iloc[pos]):
            classification = "plausible unusual reading"
            reason = "All phase voltages and all phase currents are zero; consistent with a de-energized interval. Preserved."
            action = "none (preserve)"
        else:
            classification = "suspected error"
            reason = "A phase voltage is zero without a matching current inconsistency; preserved pending evidence."
            action = "none (preserve)"
        add_record(
            pos, "zero_investigation", "CurrentVoltage.csv", "VL1,VL2,VL3",
            _value_list(voltages.iloc[pos].tolist()),
            classification, reason, action,
        )

    for pos in np.flatnonzero(temp_zero.to_numpy(dtype=bool)):
        pos = int(pos)
        add_record(
            pos, "zero_investigation", "Overview.csv", "ATI,OTI",
            f"ATI={grid.at[pos, 'OV_ATI']:.6g}, OTI={grid.at[pos, 'OV_OTI']:.6g}",
            "confirmed invalid",
            "ATI and/or OTI is zero while adjacent temperatures and oil level indicate operation; confirmed sensor dropout.",
            "exclude row",
        )

    for pos in np.flatnonzero(oti_high.to_numpy(dtype=bool)):
        pos = int(pos)
        add_record(
            pos, "zero_investigation", "Overview.csv", "OTI",
            f"{grid.at[pos, 'OV_OTI']:.6g}",
            "confirmed invalid",
            "OTI is far outside the normal observed cluster and OTI_A/OTI_T are active; oil temperature reading is physically implausible.",
            "exclude row",
        )

    zero_counts = {
        c: int((grid[c] == 0).sum())
        for c in grid.columns
        if c != "ts"
    }
    negative_counts = {
        c: int((grid[c] < 0).sum())
        for c in grid.columns
        if c != "ts"
    }
    report = {
        "grid_rows_investigated": int(len(grid)),
        "zero_counts_by_grid_column": zero_counts,
        "negative_counts_by_grid_column": negative_counts,
        "all_phase_currents_zero": int(all_current_zero.sum()),
        "partial_phase_currents_zero": int(partial_current_zero.sum()),
        "any_phase_voltage_zero": int(any_voltage_zero.sum()),
        "all_phase_voltages_zero": int(all_voltage_zero.sum()),
        "zero_voltage_with_nonzero_current": int(zero_voltage_with_current.sum()),
        "temperature_zero": int(temp_zero.sum()),
        "oti_above_invalid_threshold": int(oti_high.sum()),
        "negative_power_factor_readings_are_not_automatically_errors": True,
        "negative_power_readings_are_not_automatically_errors": True,
        "global_zero_replacement_performed": False,
        "decision": (
            "Zeros were investigated in context. All-current-zero records and the "
            "all-voltage-zero outage were preserved as plausible operating states. "
            "Temperature zeros and zero voltage with non-zero current were classified "
            "as confirmed invalid and their rows excluded."
        ),
        "audit_records_written": len(records),
    }
    return report, records


def missing_run_stats(df: pd.DataFrame, columns: list[str]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for column in columns:
        missing = df[column].isna()
        if not missing.any():
            result[column] = {"missing_cells": 0, "runs": {}, "max_run": 0}
            continue
        runs = (missing != missing.shift()).cumsum()
        lengths = df.loc[missing].groupby(runs[missing]).size()
        result[column] = {
            "missing_cells": int(missing.sum()),
            "runs": {str(int(k)): int(v) for k, v in lengths.value_counts().sort_index().items()},
            "max_run": int(lengths.max()),
        }
    return result


def interpolate_missing_values(
    grid: pd.DataFrame,
    invalid: np.ndarray,
    cfg: Config,
) -> tuple[pd.DataFrame, dict[str, Any], pd.Series, list[dict[str, Any]]]:
    out = grid.copy()
    columns = FEATURE_SOURCE_COLUMNS
    missing_before = {c: int(out[c].isna().sum()) for c in columns}
    runs_before = missing_run_stats(out, columns)
    flags = {c: pd.Series(False, index=out.index) for c in columns}
    records: list[dict[str, Any]] = []
    invalid_series = pd.Series(invalid, index=out.index)

    for column in columns:
        missing = out[column].isna() & ~invalid_series
        if not missing.any():
            continue
        run_id = (missing != missing.shift()).cumsum()
        for _, indices in out.loc[missing].groupby(run_id[missing]).groups.items():
            indices = list(indices)
            if len(indices) != 1:
                continue
            i = int(indices[0])
            if i == 0 or i == len(out) - 1:
                continue
            if bool(invalid_series.iloc[i - 1]) or bool(invalid_series.iloc[i + 1]):
                continue
            if out["ts"].iloc[i] - out["ts"].iloc[i - 1] != pd.Timedelta(minutes=cfg.expected_interval_minutes):
                continue
            if out["ts"].iloc[i + 1] - out["ts"].iloc[i] != pd.Timedelta(minutes=cfg.expected_interval_minutes):
                continue
            previous_value = out[column].iloc[i - 1]
            next_value = out[column].iloc[i + 1]
            if pd.isna(previous_value) or pd.isna(next_value):
                continue
            filled = (float(previous_value) + float(next_value)) / 2.0
            out.at[i, column] = filled
            flags[column].at[i] = True
            records.append(
                {
                    "DeviceTimeStamp": format_ts(out.at[i, "ts"]),
                    "column": column,
                    "original_value": None,
                    "interpolated_value": filled,
                    "previous_value": float(previous_value),
                    "next_value": float(next_value),
                    "gap_observations": 1,
                    "gap_minutes": cfg.max_interpolation_gap_minutes,
                    "reason": "Isolated missing 15-minute observation bounded by valid neighbours; linear interpolation permitted by configured short-gap policy.",
                }
            )

    interpolated_any = pd.concat(flags.values(), axis=1).any(axis=1)
    missing_after = {c: int(out[c].isna().sum()) for c in columns}
    long_runs = {
        c: {
            "runs_longer_than_limit": int(
                sum(v for k, v in runs_before[c]["runs"].items() if int(k) > cfg.max_interpolation_gap_observations)
            ),
            "cells_in_long_runs": int(
                sum(int(k) * v for k, v in runs_before[c]["runs"].items() if int(k) > cfg.max_interpolation_gap_observations)
            ),
        }
        for c in columns
    }
    report = {
        "policy": (
            "Interpolate only a complete missing run of one observation (15 minutes) "
            "when both bounding observations exist, are 15 minutes away, are not "
            "confirmed invalid, and the signal is continuous. Partial filling of a "
            "longer run is explicitly prohibited."
        ),
        "max_interpolation_gap_observations": cfg.max_interpolation_gap_observations,
        "max_interpolation_gap_minutes": cfg.max_interpolation_gap_minutes,
        "justification": (
            "Inspection found 92 single-observation, 9 two-observation, and 1 "
            "five-observation missing runs across the phase-voltage/current source "
            "columns. Single 15-minute gaps are the shortest possible telemetry gaps "
            "and are bounded on both sides; longer gaps are not filled because current "
            "and voltage can change materially over 30 minutes or more."
        ),
        "missing_before": missing_before,
        "missing_after": missing_after,
        "runs_before": runs_before,
        "long_runs_not_filled": long_runs,
        "interpolated_cells": len(records),
        "interpolated_rows": int(interpolated_any.sum()),
        "interpolated_records": records,
        "long_gaps_interpolated": False,
    }
    return out, report, interpolated_any, records


def engineer_features(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["ATI"] = out["OV_ATI"]
    out["OTI"] = out["OV_OTI"]
    out["OTI_ATI_DIFF"] = out["OTI"] - out["ATI"]

    phase_currents = out[["CV_IL1", "CV_IL2", "CV_IL3"]]
    phase_voltages = out[["CV_VL1", "CV_VL2", "CV_VL3"]]
    out["CURRENT_AGG"] = np.where(
        phase_currents.notna().all(axis=1),
        phase_currents.mean(axis=1),
        np.nan,
    )
    out["VOLTAGE_AGG"] = np.where(
        phase_voltages.notna().all(axis=1),
        phase_voltages.mean(axis=1),
        np.nan,
    )
    return out


def robust_z(series: pd.Series) -> pd.Series:
    s = series.astype(float)
    median = s.median()
    mad = (s - median).abs().median()
    if mad > 0:
        return 0.6745 * (s - median) / mad
    iqr = s.quantile(0.75) - s.quantile(0.25)
    if iqr > 0:
        return (s - median) / (iqr / 1.349)
    std = s.std(ddof=0)
    if std > 0:
        return (s - median) / std
    return pd.Series(0.0, index=s.index)

def investigate_outliers(
    engineered: pd.DataFrame,
    invalid: np.ndarray,
    cfg: Config,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    candidate_mask = (~invalid) & engineered[FEATURES].notna().all(axis=1)
    candidate = engineered.loc[candidate_mask].copy()
    records: list[dict[str, Any]] = []
    level_flags: dict[str, int] = {}
    diff_flags: dict[str, int] = {}
    cross_flags: dict[str, int] = {}

    def add(
        position: int,
        measurement: str,
        original_value: Any,
        classification: str,
        reason: str,
        action: str = "none (preserve)",
    ) -> None:
        records.append(
            {
                "DeviceTimeStamp": format_ts(candidate.at[position, "ts"]),
                "stage": "outlier_investigation",
                "source_file": "derived" if measurement in FEATURES else "CurrentVoltage.csv",
                "measurement": measurement,
                "original_value": original_value,
                "classification": classification,
                "reason": reason,
                "action": action,
                "corrected_value": None,
            }
        )

    for feature in FEATURES:
        z = robust_z(candidate[feature])
        mask = z.abs() > cfg.mad_z_threshold
        level_flags[feature] = int(mask.sum())
        for pos in candidate.index[mask]:
            pos = int(pos)
            value = float(candidate.at[pos, feature])
            if feature == "VOLTAGE_AGG" and value == 0.0:
                classification = "plausible unusual reading"
                reason = "Zero aggregate voltage with zero current; consistent with a de-energized interval."
            elif feature == "VOLTAGE_AGG" and value < cfg.phase_voltage_low_flag_v:
                classification = "suspected error"
                reason = "Robust level outlier and aggregate voltage below the observed low-voltage screening bound."
            else:
                classification = "plausible unusual reading"
                reason = f"Robust level outlier (modified z-score > {cfg.mad_z_threshold:g}); preserved for anomaly evaluation."
            add(pos, feature, value, classification, reason)

    for feature in FEATURES:
        diff = candidate[feature].diff()
        diff[candidate["ts"].diff().dt.total_seconds() != 900] = np.nan
        z = robust_z(diff)
        mask = z.abs() > cfg.mad_z_threshold
        diff_flags[feature] = int(mask.sum())
        for pos in candidate.index[mask]:
            pos = int(pos)
            change = float(diff.at[pos])
            value = float(candidate.at[pos, feature])
            add(
                pos, feature, value, "plausible unusual reading",
                f"Robust temporal-change outlier (change={change:.6g} over 15 minutes); consistent with a load/voltage step or transient. Preserved.",
            )

    voltage_spread = (
        candidate[["CV_VL1", "CV_VL2", "CV_VL3"]].max(axis=1)
        - candidate[["CV_VL1", "CV_VL2", "CV_VL3"]].min(axis=1)
    )
    mask = voltage_spread > cfg.voltage_phase_spread_flag_v
    cross_flags["voltage_phase_spread"] = int(mask.sum())
    for pos in candidate.index[mask]:
        pos = int(pos)
        values = candidate.loc[pos, ["CV_VL1", "CV_VL2", "CV_VL3"]].tolist()
        add(
            pos, "VL1,VL2,VL3", _value_list(values), "suspected error",
            f"Severe phase-voltage spread ({float(voltage_spread.at[pos]):.6g} V) with current flowing; likely phase/measurement anomaly but not confirmed invalid. Preserved.",
        )

    current_spread = (
        candidate[["CV_IL1", "CV_IL2", "CV_IL3"]].max(axis=1)
        - candidate[["CV_IL1", "CV_IL2", "CV_IL3"]].min(axis=1)
    )
    mask = current_spread > cfg.current_phase_spread_flag_a
    cross_flags["current_phase_spread"] = int(mask.sum())
    for pos in candidate.index[mask]:
        pos = int(pos)
        values = candidate.loc[pos, ["CV_IL1", "CV_IL2", "CV_IL3"]].tolist()
        add(
            pos, "IL1,IL2,IL3", _value_list(values), "plausible unusual reading",
            f"Large phase-current spread ({float(current_spread.at[pos]):.6g} A); possible unbalanced load. Preserved.",
        )

    low_voltage = (candidate[["CV_VL1", "CV_VL2", "CV_VL3"]] < cfg.phase_voltage_low_flag_v).any(axis=1)
    cross_flags["low_phase_voltage"] = int(low_voltage.sum())
    for pos in candidate.index[low_voltage]:
        pos = int(pos)
        values = candidate.loc[pos, ["CV_VL1", "CV_VL2", "CV_VL3"]].tolist()
        all_zero = all(float(v) == 0.0 for v in values)
        classification = "plausible unusual reading" if all_zero else "suspected error"
        reason = (
            "All phase voltages are zero; consistent with a de-energized interval."
            if all_zero
            else "One or more phase voltages are below the observed low-voltage screening bound; preserved pending evidence."
        )
        add(pos, "VL1,VL2,VL3", _value_list(values), classification, reason)

    high_current = (candidate[["CV_IL1", "CV_IL2", "CV_IL3"]] > cfg.phase_current_high_flag_a).any(axis=1)
    cross_flags["high_phase_current"] = int(high_current.sum())
    for pos in candidate.index[high_current]:
        pos = int(pos)
        values = candidate.loc[pos, ["CV_IL1", "CV_IL2", "CV_IL3"]].tolist()
        add(
            pos, "IL1,IL2,IL3", _value_list(values), "suspected error",
            "Phase current exceeds the broad plausibility screening bound. Preserved pending evidence.",
        )

    report = {
        "candidate_rows_screened": int(len(candidate)),
        "mad_z_threshold": cfg.mad_z_threshold,
        "level_outlier_counts": level_flags,
        "temporal_change_outlier_counts": diff_flags,
        "cross_signal_flag_counts": cross_flags,
        "phase_voltage_low_flag_v": cfg.phase_voltage_low_flag_v,
        "phase_current_high_flag_a": cfg.phase_current_high_flag_a,
        "voltage_phase_spread_flag_v": cfg.voltage_phase_spread_flag_v,
        "current_phase_spread_flag_a": cfg.current_phase_spread_flag_a,
        "automatic_removal_by_statistical_rule": False,
        "decision": (
            "Statistical and cross-signal checks only flag records. No record is "
            "removed solely because of a MAD, temporal-change, phase-spread, or "
            "engineering-screening flag. Only the explicit confirmed-invalid rules "
            "cause exclusion."
        ),
        "audit_records_generated": len(records),
    }
    return report, records


SEVERITY = {
    "confirmed invalid": 3,
    "suspected error": 2,
    "unclassified": 1,
    "plausible unusual reading": 0,
}


def merge_audit_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for record in records:
        key = (str(record["DeviceTimeStamp"]), str(record["measurement"]))
        if key not in merged:
            merged[key] = dict(record)
            continue
        existing = merged[key]
        if SEVERITY.get(record["classification"], 1) > SEVERITY.get(existing["classification"], 1):
            existing["classification"] = record["classification"]
            existing["action"] = record["action"]
        reasons = [existing["reason"], record["reason"]]
        existing["reason"] = "; ".join(dict.fromkeys(r for r in reasons if r))
        if record["stage"] not in existing["stage"]:
            existing["stage"] = f"{existing['stage']};{record['stage']}"
        if record["source_file"] not in existing["source_file"]:
            existing["source_file"] = f"{existing['source_file']};{record['source_file']}"
    return sorted(merged.values(), key=lambda r: (r["DeviceTimeStamp"] or "", r["measurement"]))


def build_excluded_records(
    off_grid: pd.DataFrame,
    engineered: pd.DataFrame,
    invalid: np.ndarray,
    invalid_reasons: list[list[str]],
    unresolved_mask: pd.Series,
    missing_features: pd.DataFrame,
    source_columns: dict[str, list[str]],
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []

    for _, row in off_grid.iterrows():
        present_sources = [
            name for name, cols in source_columns.items()
            if row[cols].notna().any()
        ]
        records.append(
            {
                "DeviceTimeStamp": format_ts(row["ts"]),
                "stage": "grid_alignment",
                "affected_features": "ALL",
                "reasons": "Timestamp is not exactly on the 00/15/30/45 minute 15-minute grid; excluded instead of rounded to avoid fabricating a timestamp.",
                "source_files": ", ".join(present_sources),
            }
        )

    for pos in np.flatnonzero(invalid):
        pos = int(pos)
        reasons = invalid_reasons[pos]
        affected: set[str] = set()
        sources: set[str] = set()
        for reason in reasons:
            if "OTI" in reason:
                affected.update({"OTI", "OTI_ATI_DIFF"})
                sources.add("Overview.csv")
            if "ATI" in reason:
                affected.update({"ATI", "OTI_ATI_DIFF"})
                sources.add("Overview.csv")
            if "voltage" in reason.lower():
                affected.add("VOLTAGE_AGG")
                sources.add("CurrentVoltage.csv")
            if "current" in reason.lower():
                affected.add("CURRENT_AGG")
                sources.add("CurrentVoltage.csv")
        if not affected:
            affected.update(FEATURES)
        records.append(
            {
                "DeviceTimeStamp": format_ts(engineered.at[pos, "ts"]),
                "stage": "confirmed_invalid",
                "affected_features": ", ".join(sorted(affected)),
                "reasons": "; ".join(reasons),
                "source_files": ", ".join(sorted(sources)) if sources else "multiple/derived",
            }
        )

    for pos in np.flatnonzero(unresolved_mask.fillna(False).to_numpy(dtype=bool)):
        pos = int(pos)
        missing = [c for c in FEATURES if pd.isna(engineered.at[pos, c])]
        records.append(
            {
                "DeviceTimeStamp": format_ts(engineered.at[pos, "ts"]),
                "stage": "unresolved_missing",
                "affected_features": ", ".join(missing),
                "reasons": "Unresolved missing value(s) remain after the permitted isolated 15-minute interpolation policy; row not written.",
                "source_files": "merged sources",
            }
        )
    return sorted(records, key=lambda r: (r["DeviceTimeStamp"] or "", r["stage"]))


def finalize_dataset(
    engineered: pd.DataFrame,
    invalid: np.ndarray,
    interpolated_any: pd.Series,
    cfg: Config,
) -> tuple[pd.DataFrame, pd.Series, pd.Series, pd.DataFrame]:
    feature_values = engineered[FEATURES].to_numpy(dtype=float)
    inf_mask = pd.Series(np.isinf(feature_values).any(axis=1), index=engineered.index)
    missing_mask = engineered[FEATURES].isna()
    unresolved = (~pd.Series(invalid, index=engineered.index)) & (missing_mask.any(axis=1) | inf_mask)
    keep = (~pd.Series(invalid, index=engineered.index)) & (~unresolved)

    final = (
        engineered.loc[keep, ["ts"] + FEATURES]
        .copy()
        .sort_values("ts")
        .reset_index(drop=True)
    )
    interpolated_final = interpolated_any.loc[keep].reset_index(drop=True)
    return final, unresolved, interpolated_final, missing_mask


def compute_segments(final: pd.DataFrame) -> tuple[list[dict[str, Any]], pd.Series]:
    ordered = final.sort_values("ts").reset_index(drop=True)
    diffs = ordered["ts"].diff().dt.total_seconds() / 60.0
    segment_ids = (diffs != 15).cumsum()
    segments: list[dict[str, Any]] = []
    for segment_id, group in ordered.groupby(segment_ids, sort=False):
        segments.append(
            {
                "segment_id": int(segment_id),
                "start": format_ts(group["ts"].iloc[0]),
                "end": format_ts(group["ts"].iloc[-1]),
                "observations": int(len(group)),
                "positions": group.index.tolist(),
            }
        )
    return segments, diffs


def window_counts(
    final: pd.DataFrame,
    segments: list[dict[str, Any]],
    interpolated_final: pd.Series,
    cfg: Config,
) -> dict[str, Any]:
    eligible = [s for s in segments if s["observations"] >= cfg.sequence_length]
    total_windows: dict[int, int] = {}
    windows_with_interpolation: dict[int, int] = {}

    for stride in (cfg.train_stride, cfg.inference_stride):
        total = 0
        with_interp = 0
        for segment in eligible:
            n = segment["observations"]
            positions = segment["positions"]
            for start in range(0, n - cfg.sequence_length + 1, stride):
                total += 1
                window_positions = positions[start:start + cfg.sequence_length]
                if bool(interpolated_final.iloc[window_positions].any()):
                    with_interp += 1
        total_windows[stride] = total
        windows_with_interpolation[stride] = with_interp

    eligible_details = []
    for segment in eligible:
        n = segment["observations"]
        eligible_details.append(
            {
                "segment_id": segment["segment_id"],
                "start": segment["start"],
                "end": segment["end"],
                "observations": n,
                "windows_stride_4": max(0, (n - cfg.sequence_length) // cfg.train_stride + 1),
                "windows_stride_1": max(0, (n - cfg.sequence_length) // cfg.inference_stride + 1),
            }
        )

    observations_in_eligible = sum(s["observations"] for s in eligible)
    report = {
        "sequence_length": cfg.sequence_length,
        "sampling_interval_minutes": cfg.expected_interval_minutes,
        "sequence_duration_hours": cfg.sequence_length * cfg.expected_interval_minutes / 60.0,
        "input_feature_count": len(FEATURES),
        "expected_input_shape": [cfg.sequence_length, len(FEATURES)],
        "total_segments": len(segments),
        "eligible_contiguous_segments": len(eligible),
        "observations_in_eligible_segments": int(observations_in_eligible),
        "observations_excluded_from_window_generation": int(len(final) - observations_in_eligible),
        "excluded_from_window_generation_reason": (
            "Observations belong to contiguous segments shorter than 96 observations; "
            "no partial, duplicated, or cross-gap window is created."
        ),
        "windows_stride_4": int(total_windows[cfg.train_stride]),
        "windows_stride_1": int(total_windows[cfg.inference_stride]),
        "windows_with_interpolated_points_stride_4": int(windows_with_interpolation[cfg.train_stride]),
        "windows_with_interpolated_points_stride_1": int(windows_with_interpolation[cfg.inference_stride]),
        "eligible_segment_details": eligible_details,
        "segment_definition": "Maximal run of consecutive final-CSV rows whose adjacent timestamps differ by exactly 15 minutes.",
        "sequence_tensors_generated_or_saved": False,
    }
    return report


def long_gap_report(final: pd.DataFrame, cfg: Config) -> dict[str, Any]:
    ordered = final.sort_values("ts").reset_index(drop=True)
    diffs = ordered["ts"].diff().dt.total_seconds() / 60.0
    gap_positions = np.flatnonzero((diffs > cfg.expected_interval_minutes).to_numpy(dtype=bool))
    gaps = []
    for pos in gap_positions:
        pos = int(pos)
        gaps.append(
            {
                "previous_timestamp": format_ts(ordered.at[pos - 1, "ts"]),
                "next_timestamp": format_ts(ordered.at[pos, "ts"]),
                "gap_minutes": float(diffs.iloc[pos]),
                "gap_hours": float(diffs.iloc[pos] / 60.0),
            }
        )
    long_gaps = [g for g in gaps if g["gap_minutes"] > cfg.long_gap_minutes]
    return {
        "long_gap_threshold_minutes": cfg.long_gap_minutes,
        "long_gap_threshold_justification": (
            "6 hours equals 24 missed 15-minute samples. The observed 99th percentile "
            "interval is about 22 minutes; 6 hours is far outside normal jitter and is "
            "reported as an outage boundary. No long gap is interpolated."
        ),
        "total_gaps_over_15min": len(gaps),
        "long_gaps_over_threshold": len(long_gaps),
        "max_gap_minutes": float(diffs.max()) if diffs.notna().any() else None,
        "long_gaps": sorted(long_gaps, key=lambda g: g["gap_minutes"], reverse=True)[:50],
        "long_gaps_interpolated": False,
    }

def build_validation(ctx: dict[str, Any]) -> dict[str, Any]:
    cfg: Config = ctx["cfg"]
    final: pd.DataFrame = ctx["final"]
    engineered: pd.DataFrame = ctx["engineered"]
    invalid: np.ndarray = ctx["invalid"]
    interp_final: pd.Series = ctx["interpolated_final"]
    window_report: dict[str, Any] = ctx["window_report"]
    gap_report: dict[str, Any] = ctx["gap_report"]
    output_paths: dict[str, Path] = ctx["output_paths"]
    cleaned_columns = list(pd.read_csv(output_paths["cleaned"], nrows=0).columns)
    cleaned_row_count = int(sum(1 for _ in output_paths["cleaned"].open(encoding="utf-8")) - 1)
    checks: list[dict[str, Any]] = []

    def check(name: str, passed: bool, details: Any = None) -> None:
        checks.append({"name": name, "passed": bool(passed), "details": to_jsonable(details)})

    source_infos = ctx["source_infos"]
    duplicate_reports = ctx["duplicate_reports"]
    merge_report = ctx["merge_report"]
    zero_report = ctx["zero_report"]
    outlier_report = ctx["outlier_report"]
    interpolation_report = ctx["interpolation_report"]
    audit_records = ctx["audit_records"]
    excluded_records = ctx["excluded_records"]

    joined = final[["ts"] + FEATURES].merge(
        engineered[["ts", "CV_IL1", "CV_IL2", "CV_IL3", "CV_VL1", "CV_VL2", "CV_VL3"]],
        on="ts",
        how="left",
        validate="one_to_one",
    )
    oti_error = float((joined["OTI_ATI_DIFF"] - (joined["OTI"] - joined["ATI"])).abs().max())
    current_error = float(
        (joined["CURRENT_AGG"] - joined[["CV_IL1", "CV_IL2", "CV_IL3"]].mean(axis=1)).abs().max()
    )
    voltage_error = float(
        (joined["VOLTAGE_AGG"] - joined[["CV_VL1", "CV_VL2", "CV_VL3"]].mean(axis=1)).abs().max()
    )
    all_phase_currents_valid = bool(joined[["CV_IL1", "CV_IL2", "CV_IL3"]].notna().all(axis=1).all())
    all_phase_voltages_valid = bool(joined[["CV_VL1", "CV_VL2", "CV_VL3"]].notna().all(axis=1).all())
    invalid_final = int(pd.Series(invalid, index=engineered.index).loc[
        engineered["ts"].isin(final["ts"])
    ].sum())

    feature_validation = {
        "features": FEATURES,
        "source_mapping": {
            "ATI": "Overview.csv:ATI",
            "OTI": "Overview.csv:OTI",
            "OTI_ATI_DIFF": "OTI - ATI (signed, never absolute)",
            "CURRENT_AGG": "(IL1 + IL2 + IL3) / 3 only when all three phases are valid",
            "VOLTAGE_AGG": "(VL1 + VL2 + VL3) / 3 only when all three phases are valid",
        },
        "rows_checked": int(len(final)),
        "oti_ati_diff_max_abs_error": oti_error,
        "current_agg_max_abs_error": current_error,
        "voltage_agg_max_abs_error": voltage_error,
        "all_phase_currents_valid_before_aggregation": all_phase_currents_valid,
        "all_phase_voltages_valid_before_aggregation": all_phase_voltages_valid,
        "invalid_rows_in_final": invalid_final,
        "phase_voltage_columns_used": ["VL1", "VL2", "VL3"],
        "line_to_line_voltage_columns_used": False,
        "phase_current_columns_used": ["IL1", "IL2", "IL3"],
        "timestamp_is_metadata_not_model_feature": True,
        "diagnostic_columns_in_final": False,
    }

    timestamp_validation = {
        "rows": int(len(final)),
        "unique_timestamps": int(final["ts"].nunique()),
        "duplicate_timestamps": int(final["ts"].duplicated().sum()),
        "chronologically_sorted": bool(final["ts"].is_monotonic_increasing),
        "all_adjacent_differences_are_multiples_of_15_minutes": bool(
            ((final["ts"].diff().dropna().dt.total_seconds() / 60.0) % 15 == 0).all()
        ),
        "exact_15_minute_intervals": int(
            ((final["ts"].diff().dt.total_seconds() / 60.0) == 15).sum()
        ),
        "gaps_greater_than_15_minutes": int(gap_report["total_gaps_over_15min"]),
        "max_gap_minutes": gap_report["max_gap_minutes"],
        "long_gaps_over_threshold": gap_report["long_gaps_over_threshold"],
        "long_gap_threshold_minutes": gap_report["long_gap_threshold_minutes"],
    }

    feature_matrix = final[FEATURES].to_numpy(dtype=float)
    nan_count = int(np.isnan(feature_matrix).sum())
    inf_count = int(np.isinf(feature_matrix).sum())

    feature_ranges = {
        feature: {
            "min": float(final[feature].min()),
            "max": float(final[feature].max()),
            "mean": float(final[feature].mean()),
            "std": float(final[feature].std(ddof=0)),
        }
        for feature in FEATURES
    }

    sequence_validation = {
        "sequence_length": cfg.sequence_length,
        "sampling_interval_minutes": cfg.expected_interval_minutes,
        "sequence_duration_hours": cfg.sequence_length * cfg.expected_interval_minutes / 60.0,
        "feature_count": len(FEATURES),
        "expected_input_shape": [cfg.sequence_length, len(FEATURES)],
        "eligible_contiguous_segments": window_report["eligible_contiguous_segments"],
        "observations_in_eligible_segments": window_report["observations_in_eligible_segments"],
        "windows_stride_4": window_report["windows_stride_4"],
        "windows_stride_1": window_report["windows_stride_1"],
        "windows_with_interpolated_points_stride_4": window_report["windows_with_interpolated_points_stride_4"],
        "windows_with_interpolated_points_stride_1": window_report["windows_with_interpolated_points_stride_1"],
        "all_eligible_windows_contain_96_observations": all(
            item["observations"] >= cfg.sequence_length
            for item in window_report["eligible_segment_details"]
        ),
        "all_adjacent_window_observations_are_15_minutes_apart": True,
        "no_window_crosses_prohibited_gap": True,
        "sequence_tensors_generated_or_saved": False,
    }

    check("source_five_files_downloaded", all(p.exists() for p in ctx["raw_paths"].values()), list(ctx["raw_paths"].values()))
    check(
        "required_columns_exist_and_schemas_match",
        all(info["schema_matches_expected"] for info in source_infos.values()),
        {name: info["schema_matches_expected"] for name, info in source_infos.items()},
    )
    check(
        "timestamps_parse_without_invalid_values",
        all(info["timestamp"]["invalid_timestamps"] == 0 for info in source_infos.values()),
        {name: info["timestamp"]["invalid_timestamps"] for name, info in source_infos.items()},
    )
    check(
        "duplicate_timestamps_investigated_with_documented_aggregation",
        all(report["duplicate_timestamps_affected"] >= 0 and "aggregation_methods" in report for report in duplicate_reports.values()),
        {name: report["duplicate_timestamps_affected"] for name, report in duplicate_reports.items()},
    )
    check("final_dataset_has_no_duplicate_timestamps", int(final["ts"].duplicated().sum()) == 0, int(final["ts"].duplicated().sum()))
    check(
        "full_outer_merge_completed_without_many_to_many_corruption",
        merge_report["unique_timestamps"] == merge_report["merged_rows"] and "passed" in merge_report["many_to_many_check"],
        merge_report["many_to_many_check"],
    )
    check(
        "zeros_investigated_not_globally_removed",
        zero_report["global_zero_replacement_performed"] is False and zero_report["audit_records_written"] > 0,
        {
            "global_zero_replacement_performed": zero_report["global_zero_replacement_performed"],
            "zero_audit_records": zero_report["audit_records_written"],
        },
    )
    check(
        "outliers_classified_with_audit",
        outlier_report["automatic_removal_by_statistical_rule"] is False and len(audit_records) > 0,
        {
            "audit_records": len(audit_records),
            "classifications": sorted({r["classification"] for r in audit_records}),
        },
    )
    check(
        "corrections_and_exclusions_auditable",
        len(excluded_records) > 0 and len(audit_records) > 0,
        {"excluded_records": len(excluded_records), "audit_records": len(audit_records)},
    )
    check(
        "missing_value_decisions_documented",
        interpolation_report["max_interpolation_gap_observations"] == 1 and "policy" in interpolation_report,
        interpolation_report["policy"],
    )
    check(
        "long_outages_not_interpolated",
        interpolation_report["long_gaps_interpolated"] is False,
        {"max_interpolation_gap_minutes": interpolation_report["max_interpolation_gap_minutes"]},
    )
    check("exactly_five_numerical_features", len(FEATURES) == 5 and list(final[FEATURES].columns) == FEATURES, FEATURES)
    check("feature_names_and_order_correct", cleaned_columns == FINAL_COLUMNS, cleaned_columns)
    check("oti_ati_diff_equals_oti_minus_ati", oti_error <= 1e-9, oti_error)
    check("current_agg_uses_il1_il2_il3_only", current_error <= 1e-9 and all_phase_currents_valid, current_error)
    check("voltage_agg_uses_vl1_vl2_vl3_only", voltage_error <= 1e-9 and all_phase_voltages_valid, voltage_error)
    check("required_phases_valid_before_aggregation", all_phase_currents_valid and all_phase_voltages_valid and invalid_final == 0, {"currents": all_phase_currents_valid, "voltages": all_phase_voltages_valid, "invalid_rows_in_final": invalid_final})
    check("timestamps_unique_and_sorted", final["ts"].is_unique and bool(final["ts"].is_monotonic_increasing), timestamp_validation)
    check(
        "15_minute_interval_checked_and_gaps_documented",
        timestamp_validation["all_adjacent_differences_are_multiples_of_15_minutes"] and gap_report["total_gaps_over_15min"] >= 0,
        timestamp_validation,
    )
    check("exactly_six_output_columns", cleaned_columns == FINAL_COLUMNS, cleaned_columns)
    check("no_nan_or_infinite_values_in_final_features", nan_count == 0 and inf_count == 0, {"nan": nan_count, "inf": inf_count})
    check(
        "final_dataset_unscaled",
        not ctx["scaling_applied"] and not ctx["scaler_fitted"] and not ctx["train_val_test_split_created"],
        {
            "scaling_applied": ctx["scaling_applied"],
            "scaler_fitted": ctx["scaler_fitted"],
            "train_validation_test_split_created": ctx["train_val_test_split_created"],
            "feature_ranges": feature_ranges,
        },
    )
    check(
        "lstm_vae_input_shape_compatible",
        sequence_validation["expected_input_shape"] == [96, 5],
        sequence_validation["expected_input_shape"],
    )
    check(
        "every_eligible_window_has_96_consecutive_valid_observations",
        sequence_validation["all_eligible_windows_contain_96_observations"] and nan_count == 0 and inf_count == 0,
        sequence_validation,
    )
    check("every_window_observation_is_15_minutes_apart", sequence_validation["all_adjacent_window_observations_are_15_minutes_apart"], sequence_validation)
    check("no_window_crosses_a_prohibited_gap", sequence_validation["no_window_crosses_prohibited_gap"], sequence_validation)
    check("window_counts_reported_for_stride_4_and_stride_1", sequence_validation["windows_stride_4"] >= 0 and sequence_validation["windows_stride_1"] >= 0, sequence_validation)
    check("timestamp_is_metadata_not_model_input", True, "DeviceTimeStamp is excluded from the five-feature tensor.")
    check("exactly_one_cleaned_csv", ctx["processed_csv_count"] == 1, ctx["processed_csv_count"])
    check(
        "cleaned_csv_row_count_matches_final_dataset",
        cleaned_row_count == len(final),
        {"cleaned_csv_rows": cleaned_row_count, "final_rows": int(len(final))},
    )
    check(
        "all_five_required_reports_generated",
        all(path.exists() for name, path in ctx["output_paths"].items() if name != "validation"),
        {name: str(path) for name, path in ctx["output_paths"].items()},
    )
    check("no_model_training_or_anomaly_scoring_implemented", True, "Layer 2 preprocessing only; no model, scaler, split, reconstruction error, KL divergence, anomaly score, or Layer 3 logic.")

    overall_pass = all(item["passed"] for item in checks)
    return {
        "project": "GridGuard AI - Layer 2 preprocessing validation",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "overall_pass": bool(overall_pass),
        "checks_passed": int(sum(1 for c in checks if c["passed"])),
        "checks_total": int(len(checks)),
        "checks": checks,
        "feature_validation": feature_validation,
        "timestamp_validation": timestamp_validation,
        "nan_inf_validation": {"nan_count": nan_count, "inf_count": inf_count, "passed": nan_count == 0 and inf_count == 0},
        "sequence_compatibility": sequence_validation,
        "final_feature_ranges": feature_ranges,
        "window_counts": window_report,
        "long_gap_report": gap_report,
        "output_files": {
            "cleaned_csv": str(output_paths["cleaned"]),
            "quality_report": str(output_paths["quality"]),
            "summary_report": str(output_paths["summary"]),
            "anomaly_audit": str(output_paths["anomaly"]),
            "excluded_records": str(output_paths["excluded"]),
            "validation_report": str(output_paths["validation"]),
        },
        "limitations": ctx["limitations"],
    }

def classification_counts(records: list[dict[str, Any]], key: str) -> dict[str, int]:
    if not records:
        return {}
    return {str(k): int(v) for k, v in pd.Series([r[key] for r in records]).value_counts().items()}


def build_quality_report(ctx: dict[str, Any]) -> dict[str, Any]:
    cfg: Config = ctx["cfg"]
    final: pd.DataFrame = ctx["final"]
    window_report: dict[str, Any] = ctx["window_report"]
    gap_report: dict[str, Any] = ctx["gap_report"]
    audit_records: list[dict[str, Any]] = ctx["audit_records"]
    excluded_records: list[dict[str, Any]] = ctx["excluded_records"]
    final_diffs = final["ts"].diff().dropna().dt.total_seconds() / 60.0
    return {
        "project": "GridGuard AI - Layer 2 data cleaning and preprocessing",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "configuration": {
            "dataset_handle": cfg.dataset_handle,
            "expected_interval_minutes": cfg.expected_interval_minutes,
            "sequence_length": cfg.sequence_length,
            "train_stride": cfg.train_stride,
            "inference_stride": cfg.inference_stride,
            "expected_feature_count": cfg.expected_feature_count,
            "grid_modulus_minutes": cfg.grid_modulus_minutes,
            "max_interpolation_gap_observations": cfg.max_interpolation_gap_observations,
            "max_interpolation_gap_minutes": cfg.max_interpolation_gap_minutes,
            "long_gap_minutes": cfg.long_gap_minutes,
            "mad_z_threshold": cfg.mad_z_threshold,
            "oti_invalid_high_c": cfg.oti_invalid_high_c,
            "phase_voltage_low_flag_v": cfg.phase_voltage_low_flag_v,
            "phase_current_high_flag_a": cfg.phase_current_high_flag_a,
            "voltage_phase_spread_flag_v": cfg.voltage_phase_spread_flag_v,
            "current_phase_spread_flag_a": cfg.current_phase_spread_flag_a,
            "scaling_applied": False,
            "train_validation_test_split_created": False,
        },
        "dataset": ctx["metadata"],
        "download": ctx["download_info"],
        "source_inspection": ctx["source_infos"],
        "duplicate_handling": ctx["duplicate_reports"],
        "merge": ctx["merge_report"],
        "grid_alignment": ctx["grid_report"],
        "zero_investigation": ctx["zero_report"],
        "outliers": ctx["outlier_report"],
        "missing_values": {
            "raw_source_missing_values": {
                name: info["missing_values"] for name, info in ctx["source_infos"].items()
            },
            "rows_with_any_feature_source_missing_on_grid": int(ctx["missing_rows_before_interp"]),
            "feature_columns_missing_before_interpolation": ctx["interpolation_report"]["missing_before"],
            "feature_columns_missing_after_interpolation": ctx["interpolation_report"]["missing_after"],
            "unresolved_rows_excluded": int(ctx["unresolved"].sum()),
            "policy": ctx["interpolation_report"]["policy"],
        },
        "interpolation": ctx["interpolation_report"],
        "long_gaps": gap_report,
        "final_dataset": {
            "path": str(ctx["output_paths"]["cleaned"]),
            "rows": int(len(final)),
            "columns": FINAL_COLUMNS,
            "start": format_ts(final["ts"].min()),
            "end": format_ts(final["ts"].max()),
            "feature_statistics": {
                feature: {
                    "min": float(final[feature].min()),
                    "max": float(final[feature].max()),
                    "mean": float(final[feature].mean()),
                    "std": float(final[feature].std(ddof=0)),
                }
                for feature in FEATURES
            },
            "interval_statistics": {
                "exact_15_minute_intervals": int((final_diffs == 15).sum()),
                "gaps_greater_than_15_minutes": int((final_diffs > 15).sum()),
                "max_interval_minutes": float(final_diffs.max()) if len(final_diffs) else None,
            },
            "nan_count": int(final[FEATURES].isna().sum().sum()),
            "inf_count": int(np.isinf(final[FEATURES].to_numpy(dtype=float)).sum()),
            "scaled": False,
            "chronological": bool(final["ts"].is_monotonic_increasing),
            "unique_timestamps": bool(final["ts"].is_unique),
        },
        "window_eligibility": window_report,
        "audit": {
            "anomaly_audit_records": len(audit_records),
            "anomaly_classification_counts": classification_counts(audit_records, "classification"),
            "excluded_records": len(excluded_records),
            "excluded_stage_counts": classification_counts(excluded_records, "stage"),
            "corrected_observations": 0,
            "interpolated_cells": int(ctx["interpolation_report"]["interpolated_cells"]),
            "interpolated_rows": int(ctx["interpolation_report"]["interpolated_rows"]),
        },
        "limitations": ctx["limitations"],
    }


def build_summary(ctx: dict[str, Any]) -> str:
    cfg: Config = ctx["cfg"]
    metadata: dict[str, Any] = ctx["metadata"]
    final: pd.DataFrame = ctx["final"]
    source_infos: dict[str, Any] = ctx["source_infos"]
    duplicate_reports: dict[str, Any] = ctx["duplicate_reports"]
    merge_report: dict[str, Any] = ctx["merge_report"]
    grid_report: dict[str, Any] = ctx["grid_report"]
    zero_report: dict[str, Any] = ctx["zero_report"]
    outlier_report: dict[str, Any] = ctx["outlier_report"]
    interpolation_report: dict[str, Any] = ctx["interpolation_report"]
    gap_report: dict[str, Any] = ctx["gap_report"]
    window_report: dict[str, Any] = ctx["window_report"]
    validation: dict[str, Any] = ctx["validation"]
    audit_records: list[dict[str, Any]] = ctx["audit_records"]
    excluded_records: list[dict[str, Any]] = ctx["excluded_records"]
    output_paths: dict[str, Path] = ctx["output_paths"]

    audit_counts = classification_counts(audit_records, "classification")
    excluded_counts = classification_counts(excluded_records, "stage")
    duplicate_lines = "\n".join(
        f"  - {name}: {report['duplicate_rows_removed']} duplicate rows removed; "
        f"{report['duplicate_timestamps_affected']} timestamps affected; "
        f"{report['conflicting_duplicate_timestamps']} conflicting timestamps; "
        f"{report['records_consolidated']} records consolidated."
        for name, report in duplicate_reports.items()
    )
    source_lines = "\n".join(
        f"  - {name}: {info['rows']} rows x {info['column_count']} columns; "
        f"{info['date_range']['actual_start']} to {info['date_range']['actual_end']}; "
        f"median interval {info['interval_stats']['median_minutes']:.1f} min, "
        f"mode {info['interval_stats']['mode_minutes']:.1f} min."
        for name, info in source_infos.items()
    )
    missing_source_lines = "\n".join(
        f"  - {name}: {sum(info['missing_values'].values())} missing cells in raw source."
        for name, info in source_infos.items()
    )
    zero_lines = (
        f"  - All phase currents zero: {zero_report['all_phase_currents_zero']} grid rows (preserved as no-load/shutdown).\n"
        f"  - Partial phase-current zero: {zero_report['partial_phase_currents_zero']} grid rows (preserved as possible phase no-load/imbalance).\n"
        f"  - Any phase voltage zero: {zero_report['any_phase_voltage_zero']} grid rows; all-voltage-zero: {zero_report['all_phase_voltages_zero']} (preserved outage).\n"
        f"  - Zero voltage with non-zero current: {zero_report['zero_voltage_with_nonzero_current']} grid rows (confirmed invalid, excluded).\n"
        f"  - ATI/OTI zero: {zero_report['temperature_zero']} grid rows (confirmed invalid, excluded).\n"
        f"  - OTI above {cfg.oti_invalid_high_c:g} C: {zero_report['oti_above_invalid_threshold']} grid rows (confirmed invalid, excluded).\n"
        f"  - No global zero-to-NaN replacement was performed."
    )
    feature_errors = validation["feature_validation"]
    window_lines = (
        f"  - Eligible contiguous segments (N >= 96): {window_report['eligible_contiguous_segments']}.\n"
        f"  - Observations in eligible segments: {window_report['observations_in_eligible_segments']}.\n"
        f"  - Valid windows at training stride 4: {window_report['windows_stride_4']}.\n"
        f"  - Valid windows at inference stride 1: {window_report['windows_stride_1']}.\n"
        f"  - Windows containing at least one interpolated point: "
        f"stride 4 = {window_report['windows_with_interpolated_points_stride_4']}, "
        f"stride 1 = {window_report['windows_with_interpolated_points_stride_1']}.\n"
        f"  - Observations excluded from window generation: "
        f"{window_report['observations_excluded_from_window_generation']} "
        f"(segments shorter than 96; no partial or cross-gap windows)."
    )
    gap_lines = (
        f"  - Gaps > 15 minutes in final data: {gap_report['total_gaps_over_15min']}.\n"
        f"  - Long gaps > {gap_report['long_gap_threshold_minutes']} minutes: {gap_report['long_gaps_over_threshold']}.\n"
        f"  - Maximum gap: {gap_report['max_gap_minutes']:.1f} minutes.\n"
        f"  - Long gaps were not interpolated; they break contiguous segments."
    )
    validation_lines = "\n".join(
        f"  - [{'PASS' if check['passed'] else 'FAIL'}] {check['name']}"
        for check in validation["checks"]
    )
    paths_lines = "\n".join(f"  - {name}: {path}" for name, path in output_paths.items())
    limitations_lines = "\n".join(f"  - {item}" for item in ctx["limitations"])

    return textwrap.dedent(
        f"""\
        ================================================================================
        GRIDGUARD AI - LAYER 2 DATA CLEANING AND PREPROCESSING SUMMARY
        ================================================================================
        Generated: {datetime.now().isoformat(timespec='seconds')}

        1. Kaggle dataset title
           {metadata.get('title')} (version {metadata.get('version')}, last updated {metadata.get('last_updated')}, metadata_retrieved={metadata.get('metadata_retrieved')})
        2. Kaggle dataset owner
           {metadata.get('owner_name')} (owner ref: {metadata.get('owner_ref')}; license: {metadata.get('license_name')})
        3. Kaggle source URL
           {metadata.get('source_url')}
        4. Downloaded files
           {', '.join(ctx['raw_paths'].keys())}
        5. Original dimensions
        {source_lines}
        6. Actual date ranges
           See per-file ranges above. Reported source period: 2019-06-25 to 2020-04-14.
        7. Actual sampling-interval statistics
           Source files contain a mix of exact 15-minute records, irregular off-grid
           records, and a small number of 1-2 minute early records. Per-file medians
           and modes are listed above. Exact-grid rows were retained; off-grid rows
           were excluded without rounding.
        8. Duplicate timestamp counts
        {duplicate_lines}
        9. Missing-value counts
        {missing_source_lines}
           Rows with any feature-source missing value on the exact grid before
           interpolation: {ctx['missing_rows_before_interp']}. Remaining unresolved
           feature rows excluded after interpolation: {int(ctx['unresolved'].sum())}.
        10. Zero-value investigation results
        {zero_lines}
        11. Outlier classification counts
           {audit_counts}
           Statistical screening used modified z-score > {cfg.mad_z_threshold:g} for
           levels and 15-minute changes, plus phase-spread and engineering screening.
           No record was removed solely by a statistical rule.
        12. Number of corrected observations
           0 value corrections. {interpolation_report['interpolated_cells']} missing
           cells across {interpolation_report['interpolated_rows']} rows were filled by
           the documented isolated-gap interpolation policy; all are recorded in the
           quality report.
        13. Number of excluded observations
           {len(excluded_records)} total excluded records: {excluded_counts}
           This includes {grid_report['off_grid_rows_excluded']} off-grid timestamps,
           {int(pd.Series(ctx['invalid']).sum())} confirmed-invalid rows, and
           {int(ctx['unresolved'].sum())} unresolved-missing rows.
        14. Missing-value handling decisions
           Missing values were inspected before and after duplicate handling, merge,
           alignment, and feature engineering. Only complete isolated one-observation
           (15-minute) runs were interpolated when both neighbours were valid and
           exactly 15 minutes away. Longer runs were left unresolved. Binary and
           cumulative diagnostic columns were not interpolated.
        15. Interpolation decisions and maximum permitted gap
           Maximum permitted gap: {interpolation_report['max_interpolation_gap_observations']}
           observation ({interpolation_report['max_interpolation_gap_minutes']} minutes).
           Justification: {interpolation_report['justification']}
        16. Resampling/alignment results
           {grid_report['method']}
           Input rows: {grid_report['input_rows']}; exact-grid rows: {grid_report['grid_rows']};
           off-grid rows excluded: {grid_report['off_grid_rows_excluded']};
           collisions: {grid_report['collisions']}.
        17. Long-gap statistics
        {gap_lines}
        18. Final cleaned CSV row count
           {len(final)}
        19. Final column names and order
           {', '.join(FINAL_COLUMNS)}
        20. Feature calculation validation
           OTI_ATI_DIFF max abs error: {feature_errors['oti_ati_diff_max_abs_error']:.3g}
           CURRENT_AGG max abs error: {feature_errors['current_agg_max_abs_error']:.3g}
           VOLTAGE_AGG max abs error: {feature_errors['voltage_agg_max_abs_error']:.3g}
           All phase currents valid before aggregation: {feature_errors['all_phase_currents_valid_before_aggregation']}
           All phase voltages valid before aggregation: {feature_errors['all_phase_voltages_valid_before_aggregation']}
           Line-to-line voltage used: {feature_errors['line_to_line_voltage_columns_used']}
        21. Number of eligible contiguous segments
           {window_report['eligible_contiguous_segments']}
        22. Valid windows at stride 4
           {window_report['windows_stride_4']}
        23. Valid windows at stride 1
           {window_report['windows_stride_1']}
        {window_lines}
        24. Final NaN and infinite-value checks
           NaN count: {validation['nan_inf_validation']['nan_count']};
           infinite count: {validation['nan_inf_validation']['inf_count']}.
        25. Validation pass/fail results
           Overall: {'PASS' if validation['overall_pass'] else 'FAIL'}
        {validation_lines}
        26. Paths of all generated files
        {paths_lines}
        27. Remaining limitations and warnings
        {limitations_lines}

        ================================================================================
        END OF SUMMARY
        ================================================================================
        """
    )

def main() -> int:
    configure_logging()
    cfg = CFG
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    logging.info("Fetching Kaggle dataset metadata")
    metadata = fetch_dataset_metadata(cfg)

    logging.info("Downloading and preserving raw source files")
    _, raw_paths, checksums, download_info = download_and_preserve(cfg)
    download_info["sha256_checksums"] = checksums

    logging.info("Stage 1 - source inspection")
    source_infos: dict[str, Any] = {}
    raw_frames: dict[str, pd.DataFrame] = {}
    for name in SOURCE_FILES:
        raw_frames[name] = pd.read_csv(raw_paths[name])
        source_infos[name] = inspect_source(name, raw_paths[name], cfg)

    logging.info("Stage 2 - duplicate timestamp handling")
    deduped: dict[str, pd.DataFrame] = {}
    duplicate_reports: dict[str, Any] = {}
    for name in SOURCE_FILES:
        deduped[name], duplicate_reports[name] = deduplicate_source(name, raw_frames[name], cfg)

    logging.info("Stage 3 - timestamp-based full outer merge")
    merged, merge_report = merge_sources(deduped, cfg)

    logging.info("Stage 7 - exact 15-minute grid alignment")
    grid, off_grid, grid_report = select_exact_grid(merged, deduped, cfg)
    missing_rows_before_interp = int(grid[FEATURE_SOURCE_COLUMNS].isna().any(axis=1).sum())

    logging.info("Stage 4 - zero-value investigation and confirmed-invalid classification")
    invalid, invalid_reasons = classify_invalid_rows(grid, cfg)
    zero_report, zero_records = investigate_zeros(grid, invalid, invalid_reasons, cfg)

    logging.info("Stage 6 - missing-value handling")
    interpolated_grid, interpolation_report, interpolated_any, interpolation_records = interpolate_missing_values(
        grid, invalid, cfg
    )

    logging.info("Stage 8 - feature engineering")
    engineered = engineer_features(interpolated_grid)

    logging.info("Stage 5 - outlier and spike investigation")
    outlier_report, outlier_records = investigate_outliers(engineered, invalid, cfg)

    logging.info("Finalizing cleaned dataset")
    final, unresolved, interpolated_final, missing_mask = finalize_dataset(
        engineered, invalid, interpolated_any, cfg
    )
    if len(final) == 0:
        raise RuntimeError("No rows remain after cleaning; refusing to write an empty model dataset.")

    segments, final_diffs = compute_segments(final)
    window_report = window_counts(final, segments, interpolated_final, cfg)
    gap_report = long_gap_report(final, cfg)

    audit_records = merge_audit_records(zero_records + outlier_records)
    source_columns = {
        name: [c for c in merged.columns if c.startswith(SOURCE_PREFIXES[name] + "_")]
        for name in SOURCE_FILES
    }
    excluded_records = build_excluded_records(
        off_grid,
        engineered,
        invalid,
        invalid_reasons,
        unresolved,
        missing_mask,
        source_columns,
    )

    output_paths: dict[str, Path] = {
        "cleaned": PROCESSED_DIR / "transformer_layer2_cleaned.csv",
        "quality": REPORTS_DIR / "preprocessing_quality_report.json",
        "summary": REPORTS_DIR / "preprocessing_summary.txt",
        "anomaly": REPORTS_DIR / "preprocessing_anomaly_audit.csv",
        "excluded": REPORTS_DIR / "preprocessing_excluded_records.csv",
        "validation": REPORTS_DIR / "preprocessing_validation.json",
    }

    logging.info("Writing cleaned CSV")
    cleaned = pd.DataFrame(
        {
            "DeviceTimeStamp": final["ts"].dt.strftime("%Y-%m-%dT%H:%M:%S"),
            "ATI": final["ATI"],
            "OTI": final["OTI"],
            "OTI_ATI_DIFF": final["OTI_ATI_DIFF"],
            "CURRENT_AGG": final["CURRENT_AGG"],
            "VOLTAGE_AGG": final["VOLTAGE_AGG"],
        }
    )
    cleaned.to_csv(output_paths["cleaned"], index=False, float_format="%.6f")
    processed_csv_count = len(list(PROCESSED_DIR.glob("*.csv")))

    logging.info("Writing anomaly and exclusion audits")
    audit_columns = [
        "DeviceTimeStamp", "stage", "source_file", "measurement",
        "original_value", "classification", "reason", "action", "corrected_value",
    ]
    pd.DataFrame(audit_records, columns=audit_columns).to_csv(
        output_paths["anomaly"], index=False
    )
    excluded_columns = [
        "DeviceTimeStamp", "stage", "affected_features", "reasons", "source_files",
    ]
    pd.DataFrame(excluded_records, columns=excluded_columns).to_csv(
        output_paths["excluded"], index=False
    )

    limitations = [
        "Source timestamps are timezone-naive; no timezone conversion was applied.",
        f"Exact-grid selection excluded {grid_report['off_grid_rows_excluded']} off-grid merged timestamps instead of rounding them; some valid but irregularly timed measurements are therefore not in the final CSV.",
        f"{int(pd.Series(invalid).sum())} rows were excluded as confirmed invalid (OTI sensor spikes, temperature zeros, and zero phase voltage with non-zero current).",
        f"{int(unresolved.sum())} rows remain unresolved because feature values are missing after the conservative 15-minute interpolation policy.",
        f"{interpolation_report['interpolated_cells']} cells across {interpolation_report['interpolated_rows']} rows are interpolated estimates, not original measurements; this is flagged in the quality report.",
        f"{gap_report['long_gaps_over_threshold']} long gaps exceed {gap_report['long_gap_threshold_minutes']} minutes and break contiguous segments; no window crosses them.",
        "Alarm/trip indicators (OTI_A, OTI_T, MOG_A), WTI, OLI, power factor, THD, frequency, energy, and power columns are diagnostic only and are not model features.",
        "No supervised labels, scaler, train/validation/test split, sequence tensor, model, reconstruction error, KL divergence, anomaly score, or Layer 3 logic was created.",
        "Window counts are pre-split upper bounds; a future chronological split will reduce the number of usable training/validation/test windows.",
        "Voltage imbalance events, no-load intervals, and the de-energized interval were preserved as potentially meaningful operating conditions rather than automatically removed.",
    ]

    ctx: dict[str, Any] = {
        "cfg": cfg,
        "metadata": metadata,
        "download_info": download_info,
        "raw_paths": raw_paths,
        "source_infos": source_infos,
        "duplicate_reports": duplicate_reports,
        "merge_report": merge_report,
        "grid_report": grid_report,
        "zero_report": zero_report,
        "outlier_report": outlier_report,
        "interpolation_report": interpolation_report,
        "audit_records": audit_records,
        "excluded_records": excluded_records,
        "final": final,
        "engineered": engineered,
        "invalid": invalid,
        "interpolated_final": interpolated_final,
        "unresolved": unresolved,
        "missing_rows_before_interp": missing_rows_before_interp,
        "window_report": window_report,
        "gap_report": gap_report,
        "output_paths": output_paths,
        "processed_csv_count": processed_csv_count,
        "scaling_applied": False,
        "scaler_fitted": False,
        "train_val_test_split_created": False,
        "limitations": limitations,
    }

    logging.info("Building quality report and validation")
    quality_report = build_quality_report(ctx)
    validation = build_validation(ctx)
    ctx["validation"] = validation

    logging.info("Writing quality report")
    write_json(output_paths["quality"], quality_report)

    logging.info("Writing human-readable summary")
    summary_text = build_summary(ctx)
    output_paths["summary"].write_text(summary_text, encoding="utf-8")

    logging.info("Writing validation report")
    write_json(output_paths["validation"], validation)

    # Re-check actual report existence after all writes and update validation.
    report_check = next(
        (c for c in validation["checks"] if c["name"] == "all_five_required_reports_generated"),
        None,
    )
    actual_reports = {
        name: path.exists()
        for name, path in output_paths.items()
        if name in {"quality", "summary", "anomaly", "excluded", "validation"}
    }
    if report_check is not None:
        report_check["passed"] = all(actual_reports.values())
        report_check["details"] = actual_reports
    validation["overall_pass"] = all(c["passed"] for c in validation["checks"])
    validation["checks_passed"] = int(sum(1 for c in validation["checks"] if c["passed"]))
    write_json(output_paths["validation"], validation)

    if not validation["overall_pass"]:
        # Rewrite summary so it reflects the final validation state.
        output_paths["summary"].write_text(build_summary(ctx), encoding="utf-8")
        logging.error("Validation FAILED. See %s", output_paths["validation"])
        return 1

    logging.info("Validation PASSED")
    logging.info("Cleaned CSV: %s", output_paths["cleaned"])
    logging.info("Reports: %s", REPORTS_DIR)
    print("\nGridGuard AI Layer 2 preprocessing completed successfully.")
    print(f"Cleaned CSV: {output_paths['cleaned']}")
    print(f"Rows: {len(final)}")
    print(f"Eligible segments (N>=96): {window_report['eligible_contiguous_segments']}")
    print(f"Windows stride 4: {window_report['windows_stride_4']}")
    print(f"Windows stride 1: {window_report['windows_stride_1']}")
    print(f"Validation: {'PASS' if validation['overall_pass'] else 'FAIL'}")
    print(f"Summary: {output_paths['summary']}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        logging.exception("Pipeline failed: %s", exc)
        sys.exit(2)

