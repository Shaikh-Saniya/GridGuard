"""Read-only dataset loading and integrity validation for Phases 2-4.

The Layer 2 preprocessing outputs are treated as immutable.  This module
verifies that the recorded windows, scaled CSVs, split CSVs, scaler metadata
and segment manifest are mutually consistent, and it exposes loaders that the
later training/scoring scripts can reuse.  It never rescales, repairs or
re-splits the data.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import platform
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import config as C


TIMESTAMP_COLUMN = "DeviceTimeStamp"
TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%S"
RAW_COLUMNS: tuple[str, ...] = (TIMESTAMP_COLUMN, *C.FEATURE_COLUMNS)

# NPZ windows are float32; the scaled CSVs are written with 8 decimal places.
SCALED_CONSISTENCY_TOLERANCE = 1e-5
RAW_DERIVED_TOLERANCE = 1e-9


class DatasetValidationError(RuntimeError):
    """Raised when a required dataset artifact is missing or malformed."""


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    if not path.exists():
        raise DatasetValidationError(f"Required file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def format_timestamp(value: Any) -> str:
    return pd.Timestamp(value).strftime(TIMESTAMP_FORMAT)


def _package_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def environment_info() -> dict[str, Any]:
    torch_available = _module_available("torch")
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "numpy": _package_version("numpy"),
        "pandas": _package_version("pandas"),
        "torch_available": torch_available,
        "torch_version": _package_version("torch") if torch_available else None,
    }


def _jsonable(value: Any) -> Any:
    """Recursively convert NumPy/Pandas/Path values into JSON-safe values."""

    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.ndarray):
        return _jsonable(value.tolist())
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (pd.Timestamp, datetime, np.datetime64)):
        return pd.Timestamp(value).isoformat()
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    return value


def timestamps_to_datetime64(values: np.ndarray) -> np.ndarray:
    """Parse an array of ISO timestamp strings into ``datetime64[ns]``."""

    array = np.asarray(values)
    parsed = pd.to_datetime(
        pd.Series(array.ravel()), format="ISO8601", errors="raise"
    )
    return parsed.to_numpy().reshape(array.shape)


# ---------------------------------------------------------------------------
# Check log used by the verification report
# ---------------------------------------------------------------------------
@dataclass
class CheckResult:
    name: str
    passed: bool
    critical: bool
    details: Any = None
    reason: str | None = None


class CheckLog:
    def __init__(self) -> None:
        self.checks: list[CheckResult] = []

    def add(
        self,
        name: str,
        passed: bool,
        *,
        details: Any = None,
        critical: bool = True,
        reason: str | None = None,
    ) -> bool:
        passed = bool(passed)
        self.checks.append(
            CheckResult(
                name=name,
                passed=passed,
                critical=bool(critical),
                details=_jsonable(details),
                reason=reason if not passed else None,
            )
        )
        return passed

    def require(
        self,
        condition: bool,
        name: str,
        reason: str,
        *,
        details: Any = None,
        critical: bool = True,
    ) -> bool:
        return self.add(
            name,
            condition,
            details=details,
            critical=critical,
            reason=reason,
        )

    def fail(
        self,
        name: str,
        reason: str,
        *,
        details: Any = None,
        critical: bool = True,
    ) -> bool:
        return self.add(
            name,
            False,
            details=details,
            critical=critical,
            reason=reason,
        )

    @property
    def critical_failures(self) -> list[CheckResult]:
        return [check for check in self.checks if check.critical and not check.passed]

    @property
    def passed(self) -> bool:
        return not self.critical_failures


# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------
def load_scaler() -> dict[str, Any]:
    scaler = load_json(C.SCALER_JSON)
    if not isinstance(scaler, dict):
        raise DatasetValidationError("scaler.json must contain a JSON object.")
    return scaler


def load_window_counts() -> dict[str, Any]:
    payload = load_json(C.WINDOW_COUNTS_JSON)
    if not isinstance(payload, dict):
        raise DatasetValidationError("window_counts.json must contain a JSON object.")
    return payload


def load_segment_manifest() -> pd.DataFrame:
    if not C.SEGMENT_MANIFEST_CSV.exists():
        raise DatasetValidationError(f"Missing {C.SEGMENT_MANIFEST_CSV}")
    manifest = pd.read_csv(C.SEGMENT_MANIFEST_CSV)
    expected = {
        "manifest_segment_id",
        "partition",
        "segment_type",
        "final_segment_id",
        "start",
        "end",
        "observations",
        "eligible_observations",
        "excluded_observations",
        "windows_stride_4",
        "windows_stride_1",
        "windows_generated",
        "stride_used",
        "too_short_for_96",
    }
    missing = expected.difference(manifest.columns)
    if missing:
        raise DatasetValidationError(
            f"segment_manifest.csv is missing columns: {sorted(missing)}"
        )
    return manifest


def load_raw_split(split: str) -> pd.DataFrame:
    path = C.raw_split_path(split)
    if not path.exists():
        raise DatasetValidationError(f"Missing raw split CSV: {path}")
    frame = pd.read_csv(path)
    if list(frame.columns) != list(RAW_COLUMNS):
        raise DatasetValidationError(
            f"{path.name} columns {list(frame.columns)} != {list(RAW_COLUMNS)}"
        )
    frame = frame.copy()
    frame["ts"] = pd.to_datetime(
        frame[TIMESTAMP_COLUMN], format="ISO8601", errors="raise"
    )
    frame = frame.drop(columns=[TIMESTAMP_COLUMN])
    frame[list(C.FEATURE_COLUMNS)] = frame[list(C.FEATURE_COLUMNS)].astype(float)
    return frame.loc[:, ["ts", *C.FEATURE_COLUMNS]]


def load_scaled_split(split: str) -> pd.DataFrame:
    path = C.scaled_split_path(split)
    if not path.exists():
        raise DatasetValidationError(f"Missing scaled split CSV: {path}")
    frame = pd.read_csv(path)
    if list(frame.columns) != list(RAW_COLUMNS):
        raise DatasetValidationError(
            f"{path.name} columns {list(frame.columns)} != {list(RAW_COLUMNS)}"
        )
    frame = frame.copy()
    frame["ts"] = pd.to_datetime(
        frame[TIMESTAMP_COLUMN], format="ISO8601", errors="raise"
    )
    frame = frame.drop(columns=[TIMESTAMP_COLUMN])
    frame[list(C.FEATURE_COLUMNS)] = frame[list(C.FEATURE_COLUMNS)].astype(float)
    return frame.loc[:, ["ts", *C.FEATURE_COLUMNS]].sort_values(
        "ts", kind="mergesort"
    ).reset_index(drop=True)


def load_training_ready() -> pd.DataFrame:
    path = C.FINAL_DATASET_CSV
    if not path.exists():
        raise DatasetValidationError(f"Missing final dataset: {path}")
    frame = pd.read_csv(path)
    if list(frame.columns) != list(RAW_COLUMNS):
        raise DatasetValidationError(
            f"{path.name} columns {list(frame.columns)} != {list(RAW_COLUMNS)}"
        )
    frame = frame.copy()
    frame["ts"] = pd.to_datetime(
        frame[TIMESTAMP_COLUMN], format="ISO8601", errors="raise"
    )
    frame = frame.drop(columns=[TIMESTAMP_COLUMN])
    frame[list(C.FEATURE_COLUMNS)] = frame[list(C.FEATURE_COLUMNS)].astype(float)
    return frame.loc[:, ["ts", *C.FEATURE_COLUMNS]]


def load_windows(split: str) -> tuple[np.ndarray, np.ndarray, tuple[str, ...]]:
    path = C.windows_npz_path(split)
    if not path.exists():
        raise DatasetValidationError(f"Missing window NPZ: {path}")
    with np.load(path, allow_pickle=False) as payload:
        keys = set(payload.keys())
        if "windows" not in keys:
            raise DatasetValidationError(f"{path.name} has no 'windows' array.")
        windows = np.asarray(payload["windows"])
        timestamps = (
            np.asarray(payload["timestamps"]) if "timestamps" in keys else None
        )
        feature_names = (
            tuple(str(value) for value in payload["feature_names"])
            if "feature_names" in keys
            else tuple()
        )
    return windows, timestamps, feature_names


def load_split_windows(split: str) -> tuple[np.ndarray, np.ndarray]:
    """Convenience loader for later phases; validates feature order."""

    windows, timestamps, feature_names = load_windows(split)
    if tuple(feature_names) != C.FEATURE_COLUMNS:
        raise DatasetValidationError(
            f"{split}: feature order {feature_names} != {C.FEATURE_COLUMNS}"
        )
    if timestamps is None:
        raise DatasetValidationError(f"{split}: timestamps are missing.")
    expected = (C.EXPECTED_WINDOW_COUNTS[split], C.WINDOW_LENGTH, C.N_FEATURES)
    if windows.shape != expected:
        raise DatasetValidationError(
            f"{split}: windows shape {windows.shape} != {expected}"
        )
    if not np.isfinite(windows).all():
        raise DatasetValidationError(f"{split}: windows contain non-finite values.")
    return windows, timestamps


# ---------------------------------------------------------------------------
# Segment reconstruction (same rule as the preprocessing pipeline)
# ---------------------------------------------------------------------------
def with_segment_ids(frame: pd.DataFrame) -> pd.DataFrame:
    """Sort by time and assign a segment id wherever the 15-minute step breaks."""

    ordered = frame.sort_values("ts", kind="mergesort").reset_index(drop=True)
    minutes = ordered["ts"].diff().dt.total_seconds().div(60.0)
    ordered["segment_index"] = (
        minutes.ne(float(C.SAMPLING_INTERVAL_MINUTES)).cumsum().astype(int)
    )
    return ordered


def summarize_raw_segments(split: str) -> dict[str, Any]:
    """Recompute segment boundaries and expected window counts from a split CSV."""

    stride = C.SPLIT_STRIDES[split]
    ordered = with_segment_ids(load_raw_split(split))
    segment_ids = ordered["segment_index"].to_numpy()
    segments: list[dict[str, Any]] = []

    for segment_index in pd.unique(segment_ids):
        positions = np.flatnonzero(segment_ids == segment_index)
        observations = int(len(positions))
        windows = (
            max(0, (observations - C.WINDOW_LENGTH) // stride + 1)
            if observations >= C.WINDOW_LENGTH
            else 0
        )
        segments.append(
            {
                "segment_index": int(segment_index),
                "start": format_timestamp(ordered.at[int(positions[0]), "ts"]),
                "end": format_timestamp(ordered.at[int(positions[-1]), "ts"]),
                "observations": observations,
                "windows": int(windows),
                "too_short": bool(observations < C.WINDOW_LENGTH),
            }
        )

    eligible = sum(1 for segment in segments if not segment["too_short"])
    return {
        "n_segments": len(segments),
        "eligible": int(eligible),
        "short": int(len(segments) - eligible),
        "segments": segments,
    }


def segment_metadata(split: str) -> pd.DataFrame:
    """Segment table enriched with the manifest's ``final_segment_id``."""

    summary = summarize_raw_segments(split)
    manifest = load_segment_manifest()
    partition_manifest = manifest[manifest["partition"] == split]
    by_start = {
        format_timestamp(row["start"]): row for _, row in partition_manifest.iterrows()
    }

    rows: list[dict[str, Any]] = []
    for segment in summary["segments"]:
        row = dict(segment)
        manifest_row = by_start.get(segment["start"])
        row["final_segment_id"] = (
            int(manifest_row["final_segment_id"])
            if manifest_row is not None
            else None
        )
        rows.append(row)
    return pd.DataFrame(rows)


def _window_segment_indices(
    split: str, timestamps: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    ordered = with_segment_ids(load_raw_split(split))
    lookup = {
        format_timestamp(timestamp): int(segment)
        for timestamp, segment in zip(ordered["ts"], ordered["segment_index"])
    }

    array = np.asarray(timestamps)
    starts = [str(value) for value in array[:, 0]]
    ends = [str(value) for value in array[:, -1]]
    missing = sorted({value for value in (*starts, *ends) if value not in lookup})
    if missing:
        raise DatasetValidationError(
            f"{split}: {len(missing)} window timestamps are absent from the raw split, "
            f"first missing: {missing[:3]}"
        )

    start_segments = np.asarray([lookup[value] for value in starts], dtype=int)
    end_segments = np.asarray([lookup[value] for value in ends], dtype=int)
    return start_segments, end_segments


def build_window_metadata(split: str) -> pd.DataFrame:
    """Canonical window-to-timestamp/segment table for Phases 3 and 4."""

    _, timestamps, _ = load_windows(split)
    if timestamps is None:
        raise DatasetValidationError(f"{split}: timestamps are missing.")
    array = np.asarray(timestamps)
    starts = np.asarray([str(value) for value in array[:, 0]])
    ends = np.asarray([str(value) for value in array[:, -1]])

    start_segments, end_segments = _window_segment_indices(split, array)
    if not np.array_equal(start_segments, end_segments):
        raise DatasetValidationError(
            f"{split}: at least one window crosses a segment boundary."
        )

    metadata = segment_metadata(split).set_index("segment_index")
    final_ids = metadata.loc[end_segments, "final_segment_id"].to_numpy()

    return pd.DataFrame(
        {
            "partition": split,
            "window_index": np.arange(len(array), dtype=int),
            "window_start_timestamp": starts,
            "endpoint_timestamp": ends,
            "segment_index": end_segments,
            "final_segment_id": final_ids,
        }
    )


def rebuild_windows_from_scaled(
    split: str,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Rebuild windows from the scaled CSV to prove the NPZ arrays are scaled."""

    stride = C.SPLIT_STRIDES[split]
    scaled = with_segment_ids(load_scaled_split(split))
    values = scaled[list(C.FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
    timestamps = scaled["ts"].dt.strftime(TIMESTAMP_FORMAT).to_numpy()
    segment_ids = scaled["segment_index"].to_numpy()

    arrays: list[np.ndarray] = []
    time_rows: list[np.ndarray] = []
    window_segments: list[int] = []

    for segment_index in pd.unique(segment_ids):
        positions = np.flatnonzero(segment_ids == segment_index)
        observations = len(positions)
        for start in range(0, observations - C.WINDOW_LENGTH + 1, stride):
            window_positions = positions[start : start + C.WINDOW_LENGTH]
            arrays.append(values[window_positions])
            time_rows.append(timestamps[window_positions])
            window_segments.append(int(segment_index))

    if not arrays:
        return (
            np.empty((0, C.WINDOW_LENGTH, C.N_FEATURES), dtype=np.float32),
            np.empty((0, C.WINDOW_LENGTH), dtype=str),
            np.empty((0,), dtype=int),
        )
    return (
        np.stack(arrays),
        np.stack(time_rows),
        np.asarray(window_segments, dtype=int),
    )


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def _validate_scaler(log: CheckLog, loaded: dict[str, dict[str, Any]]) -> dict[str, Any]:
    try:
        scaler = load_scaler()
    except Exception as exc:  # noqa: BLE001 - reported, not swallowed
        log.fail("scaler:load", str(exc))
        return {}

    log.require(
        scaler.get("type") == "standardization"
        and scaler.get("formula") == "(x - mean) / scale",
        "scaler:definition",
        "scaler.json does not describe training-only standardization.",
        details={key: scaler.get(key) for key in ("type", "formula")},
    )
    log.require(
        list(scaler.get("feature_order", [])) == list(C.FEATURE_COLUMNS),
        "scaler:feature_order",
        f"scaler feature order must be {list(C.FEATURE_COLUMNS)}",
        details=scaler.get("feature_order"),
    )

    means = np.asarray(scaler.get("mean", []), dtype=float)
    scales = np.asarray(scaler.get("scale", []), dtype=float)
    log.require(
        means.shape == (C.N_FEATURES,) and scales.shape == (C.N_FEATURES,),
        "scaler:parameter_shapes",
        f"mean/scale must both have {C.N_FEATURES} values.",
        details={"mean_shape": list(means.shape), "scale_shape": list(scales.shape)},
    )
    log.require(
        bool(np.isfinite(means).all() and np.isfinite(scales).all()),
        "scaler:parameters_finite",
        "scaler mean/scale contain non-finite values.",
    )
    log.require(
        bool((scales > 0).all()),
        "scaler:positive_scales",
        "all scaler scales must be strictly positive.",
        details=scales.tolist(),
    )
    log.require(
        scaler.get("std_ddof") == 0,
        "scaler:std_ddof",
        "scaler must use population standard deviation (ddof=0).",
        details=scaler.get("std_ddof"),
    )
    log.require(
        scaler.get("future_information_used") is False,
        "scaler:no_future_information",
        "scaler.json does not assert future_information_used=false.",
    )

    train = loaded.get("train", {}).get("raw")
    if train is not None:
        recomputed_mean = train[list(C.FEATURE_COLUMNS)].mean().to_numpy(dtype=float)
        recomputed_scale = train[list(C.FEATURE_COLUMNS)].std(ddof=0).to_numpy(dtype=float)
        mean_diff = float(np.max(np.abs(recomputed_mean - means)))
        scale_diff = float(np.max(np.abs(recomputed_scale - scales)))
        log.require(
            mean_diff <= 1e-9,
            "scaler:fitted_on_training_means",
            "scaler means do not match statistics recomputed from train.csv.",
            details={"max_abs_difference": mean_diff},
        )
        log.require(
            scale_diff <= 1e-9,
            "scaler:fitted_on_training_scales",
            "scaler scales do not match statistics recomputed from train.csv.",
            details={"max_abs_difference": scale_diff},
        )
        log.require(
            scaler.get("training_rows") == len(train),
            "scaler:training_rows",
            "scaler training_rows does not match train.csv row count.",
            details={
                "scaler_training_rows": scaler.get("training_rows"),
                "train_csv_rows": len(train),
            },
        )
        log.require(
            scaler.get("training_start") == format_timestamp(train["ts"].min())
            and scaler.get("training_end") == format_timestamp(train["ts"].max()),
            "scaler:training_time_range",
            "scaler training start/end do not match train.csv.",
            details={
                "scaler_start": scaler.get("training_start"),
                "scaler_end": scaler.get("training_end"),
                "train_start": format_timestamp(train["ts"].min()),
                "train_end": format_timestamp(train["ts"].max()),
            },
        )

    return scaler


def _validate_final_dataset(
    log: CheckLog,
    loaded: dict[str, dict[str, Any]],
    scaler: dict[str, Any],
) -> dict[str, Any]:
    try:
        final = load_training_ready()
    except Exception as exc:  # noqa: BLE001
        log.fail("final_dataset:load", str(exc))
        return {}

    expected_rows = sum(
        len(loaded[split]["raw"]) for split in C.SPLIT_ORDER if split in loaded
    )
    log.require(
        len(final) == C.EXPECTED_FINAL_ROWS,
        "final_dataset:row_count",
        f"training_ready.csv must have {C.EXPECTED_FINAL_ROWS} rows.",
        details={"rows": len(final)},
    )
    log.require(
        bool(final["ts"].is_monotonic_increasing),
        "final_dataset:chronological",
        "training_ready.csv timestamps are not strictly increasing.",
    )
    log.require(
        not bool(final["ts"].duplicated().any()),
        "final_dataset:unique_timestamps",
        "training_ready.csv contains duplicate timestamps.",
    )
    values = final[list(C.FEATURE_COLUMNS)].to_numpy(dtype=float)
    log.require(
        bool(np.isfinite(values).all()),
        "final_dataset:finite_values",
        "training_ready.csv contains NaN or infinite feature values.",
    )

    derived = final["OTI_ATI_DIFF"].to_numpy(dtype=float) - (
        final["OTI"].to_numpy(dtype=float) - final["ATI"].to_numpy(dtype=float)
    )
    derived_max = float(np.max(np.abs(derived)))
    log.require(
        derived_max <= RAW_DERIVED_TOLERANCE,
        "final_dataset:derived_feature_consistency",
        "OTI_ATI_DIFF is not equal to OTI - ATI in the final dataset.",
        details={"max_abs_difference": derived_max},
    )

    if expected_rows and all(split in loaded for split in C.SPLIT_ORDER):
        concatenated_ts = pd.concat(
            [loaded[split]["raw"]["ts"] for split in C.SPLIT_ORDER],
            ignore_index=True,
        )
        concatenated_values = np.concatenate(
            [
                loaded[split]["raw"][list(C.FEATURE_COLUMNS)].to_numpy(dtype=float)
                for split in C.SPLIT_ORDER
            ],
            axis=0,
        )
        log.require(
            np.array_equal(final["ts"].to_numpy(), concatenated_ts.to_numpy()),
            "final_dataset:matches_split_concatenation_timestamps",
            "training_ready.csv timestamps do not equal train+validation+calibration+test.",
        )
        log.require(
            bool(
                np.allclose(
                    final[list(C.FEATURE_COLUMNS)].to_numpy(dtype=float),
                    concatenated_values,
                    rtol=0.0,
                    atol=1e-9,
                )
            ),
            "final_dataset:matches_split_concatenation_values",
            "training_ready.csv feature values do not equal train+validation+calibration+test.",
        )
        log.require(
            len(final) == expected_rows,
            "final_dataset:matches_split_concatenation_rows",
            "training_ready.csv row count does not equal the sum of split rows.",
            details={"final_rows": len(final), "split_rows": expected_rows},
        )

    return {
        "path": str(C.FINAL_DATASET_CSV),
        "rows": int(len(final)),
        "columns": list(RAW_COLUMNS),
        "start": format_timestamp(final["ts"].min()),
        "end": format_timestamp(final["ts"].max()),
        "rows_by_split": {
            split: int(len(loaded[split]["raw"]))
            for split in C.SPLIT_ORDER
            if split in loaded
        },
        "feature_means": {
            feature: float(final[feature].mean())
            for feature in C.FEATURE_COLUMNS
        },
        "feature_stds_ddof0": {
            feature: float(final[feature].std(ddof=0))
            for feature in C.FEATURE_COLUMNS
        },
        "scaler_type": scaler.get("type"),
        "scaler_fitted_on": scaler.get("fitted_on"),
    }


def _validate_split(
    log: CheckLog,
    split: str,
    info: dict[str, Any],
) -> dict[str, Any]:
    expected_n = C.EXPECTED_WINDOW_COUNTS[split]
    expected_rows = C.EXPECTED_RAW_ROWS[split]
    stride = C.SPLIT_STRIDES[split]
    raw = info["raw"]
    windows = info["windows"]
    timestamps = info["timestamps"]
    feature_names = info["feature_names"]
    summary = summarize_raw_segments(split)

    log.require(
        len(raw) == expected_rows,
        f"{split}:raw_row_count",
        f"{split}.csv must have {expected_rows} rows.",
        details={"rows": len(raw)},
    )
    log.require(
        bool(raw["ts"].is_monotonic_increasing),
        f"{split}:raw_timestamps_sorted",
        f"{split}.csv timestamps are not increasing.",
    )
    log.require(
        not bool(raw["ts"].duplicated().any()),
        f"{split}:raw_timestamps_unique",
        f"{split}.csv contains duplicate timestamps.",
    )
    raw_values = raw[list(C.FEATURE_COLUMNS)].to_numpy(dtype=float)
    log.require(
        bool(np.isfinite(raw_values).all()),
        f"{split}:raw_values_finite",
        f"{split}.csv contains non-finite feature values.",
    )
    derived = raw["OTI_ATI_DIFF"].to_numpy(dtype=float) - (
        raw["OTI"].to_numpy(dtype=float) - raw["ATI"].to_numpy(dtype=float)
    )
    derived_max = float(np.max(np.abs(derived)))
    log.require(
        derived_max <= RAW_DERIVED_TOLERANCE,
        f"{split}:derived_feature_consistency",
        f"{split}.csv: OTI_ATI_DIFF != OTI - ATI.",
        details={"max_abs_difference": derived_max},
    )

    log.require(
        tuple(feature_names) == C.FEATURE_COLUMNS,
        f"{split}:npz_feature_order",
        f"{split} NPZ feature order {feature_names} != {C.FEATURE_COLUMNS}.",
    )
    expected_shape = (expected_n, C.WINDOW_LENGTH, C.N_FEATURES)
    log.require(
        windows.ndim == 3 and windows.shape == expected_shape,
        f"{split}:npz_window_shape",
        f"{split} windows shape {windows.shape} != {expected_shape}.",
        details={"shape": list(windows.shape)},
    )
    log.require(
        np.issubdtype(windows.dtype, np.floating),
        f"{split}:npz_floating_dtype",
        f"{split} windows dtype {windows.dtype} is not floating point.",
        details={"dtype": str(windows.dtype)},
    )
    log.require(
        bool(np.isfinite(windows).all()),
        f"{split}:npz_values_finite",
        f"{split} windows contain NaN or infinite values.",
    )
    log.require(
        timestamps is not None
        and np.asarray(timestamps).shape == (expected_n, C.WINDOW_LENGTH),
        f"{split}:npz_timestamp_shape",
        f"{split} timestamps shape is not ({expected_n}, {C.WINDOW_LENGTH}).",
        details={
            "shape": None if timestamps is None else list(np.asarray(timestamps).shape)
        },
    )

    max_abs_diff: float | None = None
    if timestamps is not None:
        parsed = timestamps_to_datetime64(timestamps)
        steps_seconds = np.diff(
            parsed.astype("datetime64[s]").astype(np.int64), axis=1
        )
        log.require(
            bool(np.all(steps_seconds == C.SAMPLING_INTERVAL_MINUTES * 60)),
            f"{split}:window_15min_contiguity",
            f"{split} windows contain a timestamp step other than 15 minutes.",
        )
        endpoint_ns = (
            parsed[:, -1].astype("datetime64[s]").astype(np.int64)
        )
        log.require(
            bool(np.all(np.diff(endpoint_ns) > 0)),
            f"{split}:endpoint_order",
            f"{split} endpoint timestamps are not strictly increasing.",
        )
        log.require(
            int(len(np.unique(endpoint_ns))) == expected_n,
            f"{split}:endpoint_uniqueness",
            f"{split} endpoint timestamps are not unique.",
        )

        try:
            rebuilt, rebuilt_ts, rebuilt_segments = rebuild_windows_from_scaled(split)
        except Exception as exc:  # noqa: BLE001
            log.fail(f"{split}:scaled_rebuild", str(exc))
        else:
            log.require(
                rebuilt.shape == windows.shape,
                f"{split}:scaled_rebuild_shape",
                f"{split} rebuilt shape {rebuilt.shape} != NPZ shape {windows.shape}.",
            )
            if rebuilt.shape == windows.shape:
                max_abs_diff = float(
                    np.max(
                        np.abs(
                            windows.astype(np.float64)
                            - rebuilt.astype(np.float64)
                        )
                    )
                )
                log.require(
                    max_abs_diff <= SCALED_CONSISTENCY_TOLERANCE,
                    f"{split}:npz_is_already_scaled",
                    f"{split} NPZ windows do not match the scaled CSV exactly.",
                    details={
                        "max_abs_difference": max_abs_diff,
                        "tolerance": SCALED_CONSISTENCY_TOLERANCE,
                    },
                )
            log.require(
                bool(
                    np.array_equal(
                        np.asarray(timestamps).astype(str),
                        np.asarray(rebuilt_ts).astype(str),
                    )
                ),
                f"{split}:scaled_rebuild_timestamps",
                f"{split} rebuilt timestamps do not match the NPZ timestamps.",
            )

        try:
            start_segments, end_segments = _window_segment_indices(split, timestamps)
        except Exception as exc:  # noqa: BLE001
            log.fail(f"{split}:window_segment_mapping", str(exc))
            start_segments = end_segments = np.asarray([], dtype=int)
        else:
            log.require(
                np.array_equal(start_segments, end_segments),
                f"{split}:windows_do_not_cross_segments",
                f"{split} contains a window spanning a segment boundary.",
            )
            counts = dict(
                sorted(Counter(int(value) for value in end_segments).items())
            )
            expected_counts = {
                int(segment["segment_index"]): int(segment["windows"])
                for segment in summary["segments"]
                if segment["windows"] > 0
            }
            log.require(
                counts == expected_counts,
                f"{split}:window_counts_per_segment",
                f"{split} window-to-segment counts do not match the raw split.",
                details={"observed": counts, "expected": expected_counts},
            )
            try:
                _, _, rebuilt_segments = rebuild_windows_from_scaled(split)
            except Exception:  # already reported above
                pass
            else:
                log.require(
                    np.array_equal(end_segments, rebuilt_segments),
                    f"{split}:segment_assignment_matches_rebuild",
                    f"{split} segment assignment differs from the scaled rebuild.",
                )
    else:
        start_segments = end_segments = np.asarray([], dtype=int)
        counts = {}

    feature_stats = {}
    for index, feature in enumerate(C.FEATURE_COLUMNS):
        feature_values = windows[..., index].astype(np.float64)
        feature_stats[feature] = {
            "mean": float(feature_values.mean()),
            "std": float(feature_values.std()),
            "min": float(feature_values.min()),
            "max": float(feature_values.max()),
        }

    parsed_ts = timestamps_to_datetime64(timestamps) if timestamps is not None else None
    return {
        "raw_rows": int(len(raw)),
        "windows": int(windows.shape[0]),
        "segments": int(summary["n_segments"]),
        "eligible_segments": int(summary["eligible"]),
        "short_segments": int(summary["short"]),
        "contributing_segments": int(len(counts)),
        "stride": int(stride),
        "raw_start": format_timestamp(raw["ts"].min()),
        "raw_end": format_timestamp(raw["ts"].max()),
        "window_start_min": (
            format_timestamp(parsed_ts[:, 0].min()) if parsed_ts is not None else None
        ),
        "window_end_max": (
            format_timestamp(parsed_ts[:, -1].max()) if parsed_ts is not None else None
        ),
        "endpoint_min": (
            format_timestamp(parsed_ts[:, -1].min()) if parsed_ts is not None else None
        ),
        "endpoint_max": (
            format_timestamp(parsed_ts[:, -1].max()) if parsed_ts is not None else None
        ),
        "segment_window_counts": {
            str(key): int(value) for key, value in counts.items()
        },
        "scaled_consistency_max_abs_diff": max_abs_diff,
        "feature_stats": feature_stats,
    }


def _validate_partition_integrity(
    log: CheckLog, loaded: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    boundaries: dict[str, dict[str, str]] = {}
    for split in C.SPLIT_ORDER:
        if split not in loaded:
            continue
        raw = loaded[split]["raw"]
        boundaries[split] = {
            "start": format_timestamp(raw["ts"].min()),
            "end": format_timestamp(raw["ts"].max()),
        }

    for previous, following in zip(C.SPLIT_ORDER, C.SPLIT_ORDER[1:]):
        if previous not in loaded or following not in loaded:
            continue
        previous_end = loaded[previous]["raw"]["ts"].max()
        following_start = loaded[following]["raw"]["ts"].min()
        log.require(
            previous_end < following_start,
            f"partitions:{previous}_before_{following}",
            f"{previous} must end before {following} starts.",
            details={
                "previous_end": format_timestamp(previous_end),
                "following_start": format_timestamp(following_start),
            },
        )

    return boundaries


def _validate_window_counts(
    log: CheckLog, loaded: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    try:
        counts = load_window_counts()
    except Exception as exc:  # noqa: BLE001
        log.fail("window_counts:load", str(exc))
        return {}

    configuration = counts.get("configuration", {})
    log.require(
        configuration.get("sampling_interval_minutes")
        == C.SAMPLING_INTERVAL_MINUTES,
        "window_counts:sampling_interval",
        "window_counts sampling interval must be 15 minutes.",
        details=configuration.get("sampling_interval_minutes"),
    )
    log.require(
        configuration.get("window_length") == C.WINDOW_LENGTH,
        "window_counts:window_length",
        "window_counts window length must be 96.",
        details=configuration.get("window_length"),
    )
    log.require(
        configuration.get("feature_count") == C.N_FEATURES
        and list(configuration.get("input_shape", []))
        == [C.WINDOW_LENGTH, C.N_FEATURES],
        "window_counts:input_shape",
        "window_counts input shape must be [96, 5].",
        details={
            "feature_count": configuration.get("feature_count"),
            "input_shape": configuration.get("input_shape"),
        },
    )
    log.require(
        configuration.get("training_stride") == C.SPLIT_STRIDES["train"]
        and configuration.get("inference_stride") == C.SPLIT_STRIDES["validation"],
        "window_counts:strides",
        "window_counts strides do not match stride 4 (train) / stride 1 (inference).",
        details={
            "training_stride": configuration.get("training_stride"),
            "inference_stride": configuration.get("inference_stride"),
        },
    )
    log.require(
        counts.get("minimum_training_windows_passed") is True,
        "window_counts:minimum_training_windows",
        "minimum training window requirement is not recorded as passed.",
        details={
            "minimum": counts.get("minimum_training_windows"),
            "passed": counts.get("minimum_training_windows_passed"),
        },
    )

    observed: dict[str, int] = {}
    for split in C.SPLIT_ORDER:
        if split not in loaded:
            continue
        partition = counts.get("partitions", {}).get(split, {})
        summary = summarize_raw_segments(split)
        observed[split] = expected = C.EXPECTED_WINDOW_COUNTS[split]
        log.require(
            partition.get("windows") == expected,
            f"window_counts:{split}_windows",
            f"{split} window count must be {expected}.",
            details=partition.get("windows"),
        )
        log.require(
            partition.get("rows") == len(loaded[split]["raw"]),
            f"window_counts:{split}_rows",
            f"{split} row count in window_counts does not match the CSV.",
            details={
                "window_counts_rows": partition.get("rows"),
                "csv_rows": len(loaded[split]["raw"]),
            },
        )
        log.require(
            partition.get("segments") == summary["n_segments"],
            f"window_counts:{split}_segments",
            f"{split} segment count does not match the recomputed raw segments.",
            details={
                "window_counts_segments": partition.get("segments"),
                "recomputed_segments": summary["n_segments"],
            },
        )
        log.require(
            partition.get("eligible_segments_ge_96") == summary["eligible"],
            f"window_counts:{split}_eligible_segments",
            f"{split} eligible segment count does not match the recomputed segments.",
            details={
                "window_counts_eligible": partition.get("eligible_segments_ge_96"),
                "recomputed_eligible": summary["eligible"],
            },
        )
        log.require(
            partition.get("segments_too_short_for_96") == summary["short"],
            f"window_counts:{split}_short_segments",
            f"{split} short segment count does not match the recomputed segments.",
            details={
                "window_counts_short": partition.get("segments_too_short_for_96"),
                "recomputed_short": summary["short"],
            },
        )
        log.require(
            partition.get("stride") == C.SPLIT_STRIDES[split],
            f"window_counts:{split}_stride",
            f"{split} stride does not match the specification.",
            details=partition.get("stride"),
        )

    totals = counts.get("totals", {})
    expected_totals = {
        "training_windows_stride_4": C.EXPECTED_WINDOW_COUNTS["train"],
        "validation_windows_stride_1": C.EXPECTED_WINDOW_COUNTS["validation"],
        "calibration_windows_stride_1": C.EXPECTED_WINDOW_COUNTS["calibration"],
        "test_windows_stride_1": C.EXPECTED_WINDOW_COUNTS["test"],
        "inference_windows_stride_1": sum(
            C.EXPECTED_WINDOW_COUNTS[split]
            for split in ("validation", "calibration", "test")
        ),
    }
    for key, expected in expected_totals.items():
        log.require(
            totals.get(key) == expected,
            f"window_counts:total_{key}",
            f"window_counts total {key} must be {expected}.",
            details=totals.get(key),
        )

    return counts


def _validate_manifest(
    log: CheckLog, loaded: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    try:
        manifest = load_segment_manifest()
    except Exception as exc:  # noqa: BLE001
        log.fail("segment_manifest:load", str(exc))
        return {}

    if not loaded:
        return {
            "rows": int(len(manifest)),
            "partition_counts": {
                str(key): int(value)
                for key, value in manifest["partition"].value_counts().items()
            },
        }

    for split in C.SPLIT_ORDER:
        if split not in loaded:
            continue
        summary = summarize_raw_segments(split)
        partition = manifest[manifest["partition"] == split]
        log.require(
            len(partition) == summary["n_segments"],
            f"segment_manifest:{split}_row_count",
            f"{split} manifest row count does not match recomputed segments.",
            details={
                "manifest_rows": len(partition),
                "recomputed_segments": summary["n_segments"],
            },
        )
        log.require(
            bool((partition["segment_type"] == "eligible_normal_operation").all()),
            f"segment_manifest:{split}_segment_type",
            f"{split} manifest contains a non-eligible segment type.",
        )
        log.require(
            bool((partition["stride_used"] == C.SPLIT_STRIDES[split]).all()),
            f"segment_manifest:{split}_stride",
            f"{split} manifest stride does not match the specification.",
        )

        by_start = {
            format_timestamp(row["start"]): row
            for _, row in partition.iterrows()
        }
        mismatches: list[dict[str, Any]] = []
        for segment in summary["segments"]:
            manifest_row = by_start.get(segment["start"])
            if manifest_row is None:
                mismatches.append(
                    {"segment_start": segment["start"], "reason": "missing manifest row"}
                )
                continue
            expected_stride_4 = (
                max(0, (segment["observations"] - C.WINDOW_LENGTH) // 4 + 1)
                if segment["observations"] >= C.WINDOW_LENGTH
                else 0
            )
            expected_stride_1 = (
                max(0, segment["observations"] - C.WINDOW_LENGTH + 1)
                if segment["observations"] >= C.WINDOW_LENGTH
                else 0
            )
            comparisons = {
                "end": format_timestamp(manifest_row["end"]) == segment["end"],
                "observations": int(manifest_row["observations"])
                == segment["observations"],
                "windows_generated": int(manifest_row["windows_generated"])
                == segment["windows"],
                "windows_stride_4": int(manifest_row["windows_stride_4"])
                == expected_stride_4,
                "windows_stride_1": int(manifest_row["windows_stride_1"])
                == expected_stride_1,
                "too_short_for_96": bool(manifest_row["too_short_for_96"])
                == segment["too_short"],
            }
            if not all(comparisons.values()):
                mismatches.append(
                    {
                        "segment_start": segment["start"],
                        "failed": [
                            name for name, passed in comparisons.items() if not passed
                        ],
                    }
                )
        log.require(
            not mismatches,
            f"segment_manifest:{split}_alignment",
            f"{split} manifest rows do not align with the raw split.",
            details={"mismatches": mismatches[:10]},
        )

    return {
        "rows": int(len(manifest)),
        "partition_counts": {
            str(key): int(value)
            for key, value in manifest["partition"].value_counts().items()
        },
        "segment_manifest_column_order": list(manifest.columns),
    }


def _calibration_diagnostics() -> dict[str, Any]:
    metadata = build_window_metadata("calibration")
    counts = metadata["segment_index"].value_counts().sort_index()
    total = int(len(metadata))
    largest_segment = int(counts.idxmax())
    largest_count = int(counts.max())

    final_ids = (
        metadata.groupby("segment_index")["final_segment_id"].first().to_dict()
    )
    details = [
        {
            "segment_index": int(segment),
            "final_segment_id": int(final_ids[segment]),
            "windows": int(count),
            "share": float(count / total),
            "share_pct": float(count / total * 100.0),
        }
        for segment, count in counts.items()
    ]

    _, timestamps, _ = load_windows("calibration")
    parsed = timestamps_to_datetime64(timestamps)
    span_start = parsed[:, 0].min()
    span_end = parsed[:, -1].max()
    elapsed_hours = float(
        (span_end - span_start) / np.timedelta64(1, "h")
    )
    endpoint_hours = total * C.SAMPLING_INTERVAL_MINUTES / 60.0
    summary = summarize_raw_segments("calibration")

    return {
        "windows": total,
        "scored_endpoint_hours": endpoint_hours,
        "represented_segments": int(summary["n_segments"]),
        "eligible_segments": int(summary["eligible"]),
        "contributing_segments": int(len(counts)),
        "largest_segment": {
            "segment_index": largest_segment,
            "final_segment_id": int(final_ids[largest_segment]),
            "windows": largest_count,
            "share": float(largest_count / total),
            "share_pct": float(largest_count / total * 100.0),
        },
        "segments": details,
        "span_start": format_timestamp(span_start),
        "span_end": format_timestamp(span_end),
        "elapsed_span_hours": elapsed_hours,
        "notes": [
            "Calibration windows overlap (stride 1) and are strongly temporally dependent.",
            "378 windows are not 378 independent operating periods.",
            "94.5 endpoint-hours is endpoint exposure (378 x 15 min), not 94.5 hours of independent evidence.",
            "Coverage is uneven: the largest contributing segment supplies most of the scored windows.",
        ],
    }


def compute_dataset_hashes() -> dict[str, str]:
    targets = [
        C.FINAL_DATASET_CSV,
        C.SCALER_JSON,
        C.WINDOW_COUNTS_JSON,
        C.SEGMENT_MANIFEST_CSV,
    ]
    for split in C.SPLIT_ORDER:
        targets.extend(
            [
                C.raw_split_path(split),
                C.scaled_split_path(split),
                C.windows_npz_path(split),
            ]
        )

    hashes: dict[str, str] = {}
    for path in targets:
        if not path.exists():
            continue
        try:
            key = str(path.relative_to(C.REPO_ROOT))
        except ValueError:
            key = str(path)
        hashes[key] = sha256_file(path)
    return hashes


def _assemble_report(
    log: CheckLog,
    *,
    dataset: dict[str, Any],
    calibration: dict[str, Any],
    hashes: dict[str, str],
    config: dict[str, Any],
) -> dict[str, Any]:
    critical = [check for check in log.checks if check.critical]
    failed = [check for check in critical if not check.passed]
    return {
        "report_type": "phase1_dataset_verification",
        "generated_at_utc": utc_now_iso(),
        "status": "passed" if not failed else "failed",
        "summary": {
            "total_checks": len(log.checks),
            "critical_checks": len(critical),
            "critical_passed": len(critical) - len(failed),
            "critical_failed": len(failed),
            "failed_check_names": [check.name for check in failed],
            "informational_checks": len(log.checks) - len(critical),
        },
        "checks": [
            {
                "name": check.name,
                "passed": check.passed,
                "critical": check.critical,
                "reason": check.reason,
                "details": check.details,
            }
            for check in log.checks
        ],
        "dataset": dataset,
        "calibration_diagnostics": calibration,
        "hashes_sha256": hashes,
        "environment": environment_info(),
        "resolved_config": config,
        "limitations": [
            "The dataset has no verified transformer-fault labels; no supervised accuracy can be claimed.",
            "Calibration coverage is limited and uneven; any threshold is provisional.",
            "Overlapping windows are not independent observations.",
            "This report verifies data integrity only; it does not evaluate model performance.",
        ],
    }


def validate_dataset() -> dict[str, Any]:
    """Run every Phase 1 integrity check and return a JSON-ready report."""

    log = CheckLog()
    config = C.resolved_config()

    required_files = {
        "training_ready.csv": C.FINAL_DATASET_CSV,
        "scaler.json": C.SCALER_JSON,
        "window_counts.json": C.WINDOW_COUNTS_JSON,
        "segment_manifest.csv": C.SEGMENT_MANIFEST_CSV,
    }
    for split in C.SPLIT_ORDER:
        required_files[f"{split}.csv"] = C.raw_split_path(split)
        required_files[f"{split}_scaled.csv"] = C.scaled_split_path(split)
        required_files[f"{split}_windows.npz"] = C.windows_npz_path(split)

    missing = [
        f"{name} -> {path}" for name, path in required_files.items() if not path.exists()
    ]
    log.require(
        not missing,
        "dataset:required_files_exist",
        "One or more required dataset artifacts are missing.",
        details={"missing": missing},
    )
    if missing:
        return _assemble_report(
            log,
            dataset={"required_files": {name: str(path) for name, path in required_files.items()}},
            calibration={},
            hashes={},
            config=config,
        )

    loaded: dict[str, dict[str, Any]] = {}
    for split in C.SPLIT_ORDER:
        try:
            windows, timestamps, feature_names = load_windows(split)
            loaded[split] = {
                "raw": load_raw_split(split),
                "scaled": load_scaled_split(split),
                "windows": windows,
                "timestamps": timestamps,
                "feature_names": feature_names,
            }
        except Exception as exc:  # noqa: BLE001 - recorded as a critical failure
            log.fail(f"{split}:load", str(exc))

    scaler = _validate_scaler(log, loaded)
    final_dataset = _validate_final_dataset(log, loaded, scaler)

    split_summaries: dict[str, Any] = {}
    for split, info in loaded.items():
        try:
            split_summaries[split] = _validate_split(log, split, info)
        except Exception as exc:  # noqa: BLE001
            log.fail(f"{split}:validation", str(exc))

    boundaries = _validate_partition_integrity(log, loaded)
    window_counts = _validate_window_counts(log, loaded)
    manifest = _validate_manifest(log, loaded)

    calibration: dict[str, Any] = {}
    try:
        calibration = _calibration_diagnostics()
        log.add(
            "calibration:coverage_diagnostic",
            True,
            details=calibration,
            critical=False,
        )
    except Exception as exc:  # noqa: BLE001
        log.add(
            "calibration:coverage_diagnostic",
            False,
            details={"error": str(exc)},
            critical=False,
        )

    dataset = {
        "required_files": {name: str(path) for name, path in required_files.items()},
        "dataset_dir": str(C.DATASET_DIR),
        "final_dataset": final_dataset,
        "scaler": scaler,
        "window_counts": window_counts,
        "segment_manifest": manifest,
        "partition_boundaries": boundaries,
        "splits": split_summaries,
    }

    hashes = compute_dataset_hashes()
    return _assemble_report(
        log,
        dataset=dataset,
        calibration=calibration,
        hashes=hashes,
        config=config,
    )
