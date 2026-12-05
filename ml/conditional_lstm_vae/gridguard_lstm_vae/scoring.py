"""Deterministic reconstruction scoring shared by Phases 2, 3 and 4."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import torch
from torch.utils.data import DataLoader, TensorDataset

from . import config as C
from .data import build_window_metadata, load_split_windows
from .model import LSTMVAE


def predict_reconstruction(
    model: LSTMVAE,
    windows: np.ndarray,
    *,
    device: torch.device,
    batch_size: int = 128,
) -> np.ndarray:
    """Deterministic reconstruction using the latent mean (no sampling)."""

    model.eval()
    tensor = torch.from_numpy(np.ascontiguousarray(windows, dtype=np.float32))
    loader = DataLoader(
        TensorDataset(tensor),
        batch_size=batch_size,
        shuffle=False,
        num_workers=0,
        drop_last=False,
    )

    outputs: list[np.ndarray] = []
    with torch.no_grad():
        for (batch,) in loader:
            batch = batch.to(device)
            reconstructed, _, _ = model(batch, sample=False)
            outputs.append(reconstructed.detach().cpu().numpy())

    if not outputs:
        raise RuntimeError("No windows were supplied for reconstruction.")
    return np.concatenate(outputs, axis=0)


def reconstruction_errors(
    model: LSTMVAE,
    windows: np.ndarray,
    *,
    device: torch.device,
    batch_size: int = 128,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (window scores, feature-wise errors, reconstructed windows).

    ``window score`` is the mean squared error over all 96 x 5 values.
    ``feature-wise errors`` have shape ``(n_windows, 5)``.
    """

    reconstructed = predict_reconstruction(
        model, windows, device=device, batch_size=batch_size
    )
    if reconstructed.shape != windows.shape:
        raise RuntimeError(
            f"Reconstruction shape {reconstructed.shape} != input shape {windows.shape}"
        )

    squared_error = (
        windows.astype(np.float64) - reconstructed.astype(np.float64)
    ) ** 2
    scores = squared_error.mean(axis=(1, 2))
    feature_errors = squared_error.mean(axis=1)
    return scores, feature_errors, reconstructed


def score_split(
    model: LSTMVAE,
    split: str,
    *,
    device: torch.device,
    batch_size: int = 128,
) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """Score every window in a split and attach timestamp/segment metadata."""

    windows, _ = load_split_windows(split)
    scores, feature_errors, reconstructed = reconstruction_errors(
        model, windows, device=device, batch_size=batch_size
    )
    metadata = build_window_metadata(split)
    if len(metadata) != len(windows):
        raise RuntimeError(
            f"{split}: metadata rows {len(metadata)} != windows {len(windows)}"
        )

    frame = metadata.copy()
    frame["anomaly_score"] = scores
    for index, feature in enumerate(C.FEATURE_COLUMNS):
        frame[f"feature_mse_{feature}"] = feature_errors[:, index]

    feature_columns = [f"feature_mse_{feature}" for feature in C.FEATURE_COLUMNS]
    frame["sum_feature_mse"] = frame[feature_columns].sum(axis=1)
    return frame, feature_errors, reconstructed


def feature_error_long(frame: pd.DataFrame) -> pd.DataFrame:
    """Convert wide feature errors into one row per window and feature."""

    rows: list[dict[str, Any]] = []
    for record in frame.to_dict(orient="records"):
        total = float(record.get("sum_feature_mse", 0.0))
        for feature in C.FEATURE_COLUMNS:
            error = float(record[f"feature_mse_{feature}"])
            rows.append(
                {
                    "window_index": int(record["window_index"]),
                    "partition": record["partition"],
                    "endpoint_timestamp": record["endpoint_timestamp"],
                    "segment_index": int(record["segment_index"]),
                    "final_segment_id": record["final_segment_id"],
                    "feature": feature,
                    "feature_mse": error,
                    "share_of_total_score": (error / total) if total > 0 else 0.0,
                }
            )
    return pd.DataFrame(rows)


def summarize_scores(scores: np.ndarray) -> dict[str, float]:
    """Descriptive score statistics (thresholds belong to Phase 3)."""

    values = np.asarray(scores, dtype=float)
    if values.size == 0:
        raise ValueError("Cannot summarise an empty score array.")
    median = float(np.median(values))
    mad = float(np.median(np.abs(values - median)))
    return {
        "count": int(values.size),
        "min": float(values.min()),
        "max": float(values.max()),
        "mean": float(values.mean()),
        "median": median,
        "std": float(values.std(ddof=0)),
        "p90": float(np.percentile(values, 90)),
        "p95": float(np.percentile(values, 95)),
        "p97_5": float(np.percentile(values, 97.5)),
        "p99": float(np.percentile(values, 99)),
        "mad": mad,
        "scaled_mad": 1.4826 * mad,
    }
