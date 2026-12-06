"""Leakage-controlled calendar-month-held-out cross-validation (Work 4).

Protocol (documented deviations from the production training budget are
recorded in the manifest):

* Outer folds: one complete calendar month at a time. The held-out month never
  participates in scaler fitting, model training, feature-scale estimation,
  threshold selection or reliability cut-offs.
* Purge: at least 96 readings (24 h) on both sides of each held-out block.
  Whole overlapping windows are removed, not merely endpoint timestamps.
* Inner calibration: for each outer fold, leave-one-month-out over the
  remaining months. Every inner fold has the same 96-reading purge protection,
  and the outer held-out month is excluded from all inner training data.
* Scalers are fitted independently per training partition.
* Three outer seeds (42/43/44) measure training variability; inner calibration
  uses a single seed (documented compute-bound deviation).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from . import config as C

WINDOW = C.WINDOW_LENGTH
PURGE = WINDOW  # 96 readings = 24 hours


def prepare_timeline() -> pd.DataFrame:
    """Chronological timeline of every eligible reading with segment ids."""

    from .data import load_training_ready

    frame = load_training_ready()
    frame = frame.sort_values("ts", kind="mergesort").reset_index(drop=True)
    frame["month"] = frame["ts"].dt.strftime("%Y-%m")
    minutes = frame["ts"].diff().dt.total_seconds().div(60.0)
    frame["segment_index"] = minutes.ne(float(C.SAMPLING_INTERVAL_MINUTES)).cumsum().astype(int)
    return frame


@dataclass
class FoldData:
    heldout_month: str
    train_months: list[str]
    block_start: int
    block_end: int  # exclusive
    purged_rows: int
    train_row_count: int
    train_windows: np.ndarray
    train_window_starts: np.ndarray
    val_windows: np.ndarray
    heldout_windows: np.ndarray
    heldout_endpoints: list[str]
    scaler: dict[str, Any]

    def manifest(self) -> dict[str, Any]:
        return {
            "heldout_month": self.heldout_month,
            "train_months": list(self.train_months),
            "block_start_index": int(self.block_start),
            "block_end_index": int(self.block_end),
            "purged_rows": int(self.purged_rows),
            "train_row_count": int(self.train_row_count),
            "train_windows": int(len(self.train_windows)),
            "val_windows": int(len(self.val_windows)),
            "heldout_windows": int(len(self.heldout_windows)),
            "purge_readings": PURGE,
            "train_stride": 4,
            "eval_stride": 1,
        }


def fit_scaler(rows: pd.DataFrame) -> dict[str, Any]:
    means = rows[list(C.FEATURE_COLUMNS)].mean()
    stds = rows[list(C.FEATURE_COLUMNS)].std(ddof=0)
    scales = stds.where(stds > 0, 1.0)
    return {
        "type": "standardization",
        "formula": "(x - mean) / scale",
        "feature_order": list(C.FEATURE_COLUMNS),
        "mean": [float(means[f]) for f in C.FEATURE_COLUMNS],
        "scale": [float(scales[f]) for f in C.FEATURE_COLUMNS],
        "std_ddof": 0,
        "fitted_on": "post-purge training-partition rows only (month-held-out CV)",
        "zero_std_scale_replaced_with": 1.0,
    }


def scale_windows(windows: np.ndarray, scaler: dict[str, Any]) -> np.ndarray:
    means = np.asarray(scaler["mean"], dtype=np.float32)
    scales = np.asarray(scaler["scale"], dtype=np.float32)
    return ((windows - means) / scales).astype(np.float32)


def _window_starts_for_segment(
    positions: np.ndarray, blocked: np.ndarray, *, window: int, stride: int, require_all_free: bool
) -> list[int]:
    """Allowed window-start offsets within one segment.

    ``blocked`` is a boolean over the full frame; a window is allowed when all
    of its readings are unblocked (``require_all_free``) — used for training
    windows under the purge rule. Held-out windows instead require all readings
    inside the block (handled by passing ``blocked`` inverted).
    """

    if len(positions) < window:
        return []
    seg_blocked = blocked[positions]
    cumulative = np.concatenate([[0], np.cumsum(seg_blocked)])
    starts: list[int] = []
    for offset in range(0, len(positions) - window + 1, stride):
        blocked_count = cumulative[offset + window] - cumulative[offset]
        if (blocked_count == 0) if require_all_free else (blocked_count == window):
            starts.append(offset)
    return starts


def build_fold(
    timeline: pd.DataFrame,
    heldout_month: str,
    *,
    train_stride: int = 4,
    eval_stride: int = 1,
    val_fraction: float = 0.15,
    min_windows: int = 50,
) -> FoldData | None:
    """Assemble one outer fold (purged training windows + held-out windows)."""

    values = timeline[list(C.FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
    timestamps = timeline["ts"].dt.strftime("%Y-%m-%dT%H:%M:%S").to_numpy()
    months = timeline["month"].to_numpy()
    in_block = months == heldout_month
    block_indices = np.flatnonzero(in_block)
    if len(block_indices) == 0:
        return None
    block_start, block_end = int(block_indices[0]), int(block_indices[-1]) + 1

    purge = np.zeros(len(timeline), dtype=bool)
    purge[max(0, block_start - PURGE):min(len(timeline), block_end + PURGE)] = True

    train_months = sorted({m for m in pd.unique(months) if m != heldout_month})
    train_positions_all: list[int] = []
    heldout_positions_all: list[int] = []

    for segment in pd.unique(timeline["segment_index"]):
        positions = np.flatnonzero(timeline["segment_index"].to_numpy() == segment)
        # Training windows: no blocked (purged or held-out) readings; and the
        # window's month must not include the held-out month at all.
        starts = _window_starts_for_segment(positions, purge, window=WINDOW, stride=train_stride, require_all_free=True)
        for offset in starts:
            window_idx = positions[offset : offset + WINDOW]
            if in_block[window_idx].any():
                continue  # window touching the held-out month is excluded entirely
            train_positions_all.extend(window_idx.tolist())
            train_positions_all.append(-1)  # sentinel separator
        # Held-out windows: entirely within the held-out month.
        heldout_starts = _window_starts_for_segment(
            positions, ~in_block, window=WINDOW, stride=eval_stride, require_all_free=True
        )
        for offset in heldout_starts:
            window_idx = positions[offset : offset + WINDOW]
            if in_block[window_idx].all():
                heldout_positions_all.extend(window_idx.tolist())
                heldout_positions_all.append(-1)

    def _split_windows(flat: list[int]) -> tuple[np.ndarray, list[str], np.ndarray]:
        if not flat:
            return np.empty((0, WINDOW, C.N_FEATURES), dtype=np.float32), [], np.empty(0, dtype=int)
        flat_array = np.asarray(flat, dtype=int)
        boundaries = np.flatnonzero(flat_array == -1)
        splits = np.split(np.delete(flat_array, boundaries), boundaries)
        arrays = [values[group] for group in splits if len(group) == WINDOW]
        endpoint_lists = [timestamps[group[-1]] for group in splits if len(group) == WINDOW]
        starts = np.asarray([group[0] for group in splits if len(group) == WINDOW], dtype=int)
        if not arrays:
            return np.empty((0, WINDOW, C.N_FEATURES), dtype=np.float32), [], np.empty(0, dtype=int)
        return np.stack(arrays), list(endpoint_lists), starts

    train_windows, _, train_starts = _split_windows(train_positions_all)
    heldout_windows, heldout_endpoints, _ = _split_windows(heldout_positions_all)

    if len(heldout_windows) < min_windows or len(train_windows) < 100:
        return None  # caller records INSUFFICIENT_EVIDENCE

    # Chronological early-stopping split of the training windows.
    order = np.argsort(train_starts, kind="mergesort")
    train_windows = train_windows[order]
    train_starts = train_starts[order]
    val_count = max(1, int(len(train_windows) * val_fraction))
    val_windows = train_windows[-val_count:]
    train_windows = train_windows[:-val_count]

    scaler_rows = timeline.iloc[
        sorted(set(np.flatnonzero(~purge & (months != heldout_month)).tolist()))
    ]
    scaler = fit_scaler(scaler_rows)

    return FoldData(
        heldout_month=heldout_month,
        train_months=train_months,
        block_start=block_start,
        block_end=block_end,
        purged_rows=int(purge.sum()),
        train_row_count=int(len(scaler_rows)),
        train_windows=train_windows,
        train_window_starts=train_starts,
        val_windows=val_windows,
        heldout_windows=heldout_windows,
        heldout_endpoints=heldout_endpoints,
        scaler=scaler,
    )


def build_inner_fold(
    timeline: pd.DataFrame,
    outer_month: str,
    inner_month: str,
    *,
    train_stride: int = 4,
    eval_stride: int = 1,
    val_fraction: float = 0.15,
) -> FoldData | None:
    """Inner fold: hold out ``inner_month`` from the outer training months.

    The outer held-out month is excluded from all inner training data. The
    inner held-out block receives the same 96-reading purge protection.
    """

    values = timeline[list(C.FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
    timestamps = timeline["ts"].dt.strftime("%Y-%m-%dT%H:%M:%S").to_numpy()
    months = timeline["month"].to_numpy()
    in_block = months == inner_month
    block_indices = np.flatnonzero(in_block)
    if len(block_indices) == 0:
        return None
    block_start, block_end = int(block_indices[0]), int(block_indices[-1]) + 1

    purge = np.zeros(len(timeline), dtype=bool)
    purge[max(0, block_start - PURGE):min(len(timeline), block_end + PURGE)] = True

    train_months = sorted({m for m in pd.unique(months) if m not in (outer_month, inner_month)})
    train_positions_all: list[int] = []
    heldout_positions_all: list[int] = []

    for segment in pd.unique(timeline["segment_index"]):
        positions = np.flatnonzero(timeline["segment_index"].to_numpy() == segment)
        starts = _window_starts_for_segment(positions, purge, window=WINDOW, stride=train_stride, require_all_free=True)
        for offset in starts:
            window_idx = positions[offset : offset + WINDOW]
            window_months = set(months[window_idx])
            if inner_month in window_months or outer_month in window_months:
                continue
            train_positions_all.extend(window_idx.tolist())
            train_positions_all.append(-1)
        heldout_starts = _window_starts_for_segment(
            positions, ~in_block, window=WINDOW, stride=eval_stride, require_all_free=True
        )
        for offset in heldout_starts:
            window_idx = positions[offset : offset + WINDOW]
            if in_block[window_idx].all():
                heldout_positions_all.extend(window_idx.tolist())
                heldout_positions_all.append(-1)

    def _split_windows(flat: list[int]) -> tuple[np.ndarray, np.ndarray]:
        if not flat:
            return np.empty((0, WINDOW, C.N_FEATURES), dtype=np.float32), np.empty(0, dtype=int)
        flat_array = np.asarray(flat, dtype=int)
        boundaries = np.flatnonzero(flat_array == -1)
        splits = np.split(np.delete(flat_array, boundaries), boundaries)
        arrays = [values[group] for group in splits if len(group) == WINDOW]
        starts = np.asarray([group[0] for group in splits if len(group) == WINDOW], dtype=int)
        if not arrays:
            return np.empty((0, WINDOW, C.N_FEATURES), dtype=np.float32), np.empty(0, dtype=int)
        return np.stack(arrays), starts

    train_windows, train_starts = _split_windows(train_positions_all)
    heldout_windows, _ = _split_windows(heldout_positions_all)
    if len(heldout_windows) < 30 or len(train_windows) < 100:
        return None

    order = np.argsort(train_starts, kind="mergesort")
    train_windows = train_windows[order]
    train_starts = train_starts[order]
    val_count = max(1, int(len(train_windows) * val_fraction))
    val_windows = train_windows[-val_count:]
    train_windows = train_windows[:-val_count]

    allowed_months = set(train_months)
    scaler_row_mask = np.array([(m in allowed_months) for m in months]) & ~purge
    scaler_rows = timeline.iloc[np.flatnonzero(scaler_row_mask)]
    scaler = fit_scaler(scaler_rows)

    return FoldData(
        heldout_month=inner_month,
        train_months=train_months,
        block_start=block_start,
        block_end=block_end,
        purged_rows=int(purge.sum()),
        train_row_count=int(len(scaler_rows)),
        train_windows=train_windows,
        train_window_starts=train_starts,
        val_windows=val_windows,
        heldout_windows=heldout_windows,
        heldout_endpoints=[],
        scaler=scaler,
    )
