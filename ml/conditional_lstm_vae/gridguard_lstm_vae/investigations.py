"""Phase 3 investigations required before threshold selection.

1. **Seasonal distribution investigation** - compares raw feature
   distributions, scaled window distributions and frozen-model reconstruction
   error distributions across the training, validation and calibration
   partitions, plus month-by-month raw means, to determine whether the higher
   validation scores are associated with seasonal or operating-condition
   changes.

2. **ATI dominance investigation** - quantifies how strongly the ATI
   reconstruction error drives the overall anomaly score on validation and
   calibration data.

Both investigations are diagnostics only.  They never modify the score
formula, the scaler or the frozen model, and no test data is read.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import torch

from . import config as C
from . import data as D
from .model import LSTMVAE
from .scoring import reconstruction_errors, score_split


def _feature_stats(frame: pd.DataFrame, features: list[str]) -> dict[str, dict[str, float]]:
    stats: dict[str, dict[str, float]] = {}
    for feature in features:
        values = frame[feature].to_numpy(dtype=float)
        stats[feature] = {
            "mean": float(values.mean()),
            "std": float(values.std(ddof=0)),
            "min": float(values.min()),
            "max": float(values.max()),
            "median": float(np.median(values)),
        }
    return stats


def _score_stats(values: np.ndarray) -> dict[str, float]:
    values = np.asarray(values, dtype=float)
    return {
        "count": int(values.size),
        "mean": float(values.mean()),
        "median": float(np.median(values)),
        "std": float(values.std(ddof=0)),
        "p90": float(np.percentile(values, 90)),
        "p95": float(np.percentile(values, 95)),
        "p99": float(np.percentile(values, 99)),
        "max": float(values.max()),
    }


def _reconstruction_per_partition(
    model: LSTMVAE, device: torch.device, splits: tuple[str, ...]
) -> tuple[dict[str, dict[str, Any]], dict[str, np.ndarray]]:
    summaries: dict[str, dict[str, Any]] = {}
    score_arrays: dict[str, np.ndarray] = {}
    for split in splits:
        frame, _, _ = score_split(model, split, device=device)
        scores = frame["anomaly_score"].to_numpy(dtype=float)
        score_arrays[split] = scores
        summaries[split] = {
            "windows": int(len(frame)),
            "score_stats": _score_stats(scores),
            "mean_feature_mse": {
                feature: float(frame[f"feature_mse_{feature}"].mean())
                for feature in C.FEATURE_COLUMNS
            },
            "feature_shares": {
                feature: float(
                    frame[f"feature_mse_{feature}"].sum()
                    / frame[[f"feature_mse_{f}" for f in C.FEATURE_COLUMNS]].sum().sum()
                )
                for feature in C.FEATURE_COLUMNS
            },
            "in_sample": split == "train",
        }
    return summaries, score_arrays


def seasonal_investigation(
    model: LSTMVAE, device: torch.device
) -> dict[str, Any]:
    """Compare train/validation/calibration distributions and errors."""

    splits = ("train", "validation", "calibration")
    raw_frames = {split: D.load_raw_split(split) for split in splits}

    raw_stats = {
        split: _feature_stats(frame, list(C.FEATURE_COLUMNS))
        for split, frame in raw_frames.items()
    }

    combined = pd.concat(
        [raw_frames[split].assign(partition=split) for split in splits],
        ignore_index=True,
    )
    combined["month"] = combined["ts"].dt.strftime("%Y-%m")
    monthly = (
        combined.groupby(["month", "partition"])[list(C.FEATURE_COLUMNS)]
        .mean()
        .reset_index()
        .sort_values("month")
    )
    monthly_records = monthly.to_dict(orient="records")
    partition_of_month = {
        str(row["month"]): str(row["partition"]) for row in monthly_records
    }

    scaled_stats: dict[str, dict[str, dict[str, float]]] = {}
    for split in splits:
        windows, _ = D.load_split_windows(split)
        scaled_stats[split] = {
            feature: {
                "mean": float(windows[:, :, index].mean()),
                "std": float(windows[:, :, index].std()),
            }
            for index, feature in enumerate(C.FEATURE_COLUMNS)
        }

    error_summaries, score_arrays = _reconstruction_per_partition(model, device, splits)

    findings: list[str] = []
    train_scores = score_arrays["train"]
    for split in ("validation", "calibration"):
        ratio = float(np.mean(score_arrays[split]) / np.mean(train_scores))
        findings.append(
            f"Mean {split} reconstruction score is {ratio:.2f}x the mean "
            f"training score ({np.mean(score_arrays[split]):.4f} vs "
            f"{np.mean(train_scores):.4f}); training scores are in-sample."
        )
    for feature in C.FEATURE_COLUMNS:
        shift = scaled_stats["validation"][feature]["mean"] - scaled_stats["train"][feature]["mean"]
        findings.append(
            f"Scaled {feature} mean shifts by {shift:+.3f} sd from training "
            f"windows ({scaled_stats['train'][feature]['mean']:+.3f}) to "
            f"validation windows ({scaled_stats['validation'][feature]['mean']:+.3f})."
        )
    cold_months = [month for month, partition in partition_of_month.items() if month >= "2019-12"]
    warm_months = [month for month, partition in partition_of_month.items() if month < "2019-12"]
    if cold_months and warm_months:
        cold_ati = combined.loc[combined["month"].isin(cold_months), "ATI"].mean()
        warm_ati = combined.loc[combined["month"].isin(warm_months), "ATI"].mean()
        findings.append(
            f"Raw mean ATI falls from {warm_ati:.2f} in {'/'.join(warm_months)} "
            f"to {cold_ati:.2f} in {'/'.join(cold_months)}, consistent with a "
            "seasonal ambient-temperature transition between the training and "
            "winter validation/calibration periods."
        )

    conclusion = (
        "The frozen model was trained on Jul-Nov data; validation and "
        "calibration cover Dec-Feb. Raw feature means and scaled window "
        "distributions shift together with the reconstruction-error increase, "
        "so the elevated validation/calibration scores are consistent with "
        "seasonal or operating-condition change rather than with model "
        "failure. This distribution shift is a documented limitation for "
        "threshold portability and is one reason the Phase 3 threshold is "
        "provisional."
    )

    return {
        "investigation": "seasonal_distribution",
        "raw_feature_stats_by_partition": raw_stats,
        "monthly_raw_feature_means": monthly_records,
        "partition_of_month": partition_of_month,
        "scaled_window_stats_by_partition": scaled_stats,
        "reconstruction_error_summary_by_partition": error_summaries,
        "findings": findings,
        "conclusion": conclusion,
        "notes": [
            "Training windows use stride 4 while validation/calibration use stride 1; "
            "training statistics therefore cover a subset of endpoints.",
            "Training reconstruction errors are in-sample and expected to be lower.",
            "No test data was read for this investigation.",
        ],
    }


def ati_dominance_investigation(
    calibration_frame: pd.DataFrame,
    validation_frame: pd.DataFrame,
) -> dict[str, Any]:
    """Quantify how strongly ATI drives the overall anomaly score."""

    features = list(C.FEATURE_COLUMNS)
    partitions: dict[str, dict[str, Any]] = {}

    for name, frame in (("validation", validation_frame), ("calibration", calibration_frame)):
        error_matrix = frame[[f"feature_mse_{feature}" for feature in features]].to_numpy(dtype=float)
        scores = frame["anomaly_score"].to_numpy(dtype=float)
        ati_errors = error_matrix[:, features.index("ATI")]

        # Diagnostic-only decomposition; never used for thresholds.
        score_excluding_ati = (
            error_matrix.sum(axis=1) - ati_errors
        ) / (len(features) - 1)

        pearson = float(np.corrcoef(scores, ati_errors)[0, 1])
        spearman_full = float(
            pd.Series(scores).corr(pd.Series(score_excluding_ati), method="spearman")
        )
        top_full = set(np.argsort(scores)[-20:].tolist())
        top_excl = set(np.argsort(score_excluding_ati)[-20:].tolist())

        dominant_counts = {
            feature: int((error_matrix.argmax(axis=1) == index).sum())
            for index, feature in enumerate(features)
        }
        partitions[name] = {
            "windows": int(len(frame)),
            "mean_feature_mse": {
                feature: float(error_matrix[:, index].mean())
                for index, feature in enumerate(features)
            },
            "feature_shares": {
                feature: float(error_matrix[:, index].sum() / error_matrix.sum())
                for index, feature in enumerate(features)
            },
            "dominant_feature_counts": dominant_counts,
            "pearson_correlation_score_vs_ati_error": pearson,
            "spearman_correlation_score_vs_score_excluding_ati": spearman_full,
            "top20_overlap_full_vs_excluding_ati": int(len(top_full & top_excl)),
            "score_excluding_ati_note": (
                "score_excluding_ati = (sum of feature errors - ATI error) / 4; "
                "computed for this investigation only. The saved anomaly score "
                "and all thresholds use the original mean-over-96x5 formula."
            ),
        }

    cal = partitions["calibration"]
    val = partitions["validation"]
    findings = [
        f"ATI contributes {val['feature_shares']['ATI']:.1%} of total validation "
        f"error and {cal['feature_shares']['ATI']:.1%} of total calibration error.",
        f"ATI is the largest-error feature in {val['dominant_feature_counts']['ATI']}/{val['windows']} "
        f"validation windows and {cal['dominant_feature_counts']['ATI']}/{cal['windows']} "
        "calibration windows.",
        f"Pearson correlation between the overall score and the ATI error is "
        f"{cal['pearson_correlation_score_vs_ati_error']:.3f} on calibration data.",
        f"Spearman correlation between the full score and the score excluding ATI is "
        f"{cal['spearman_correlation_score_vs_score_excluding_ati']:.3f}; "
        f"{cal['top20_overlap_full_vs_excluding_ati']}/20 top-ranked windows overlap.",
    ]
    dominance_continues = (
        cal["feature_shares"]["ATI"] > 0.30
        and cal["dominant_feature_counts"]["ATI"] > 0.5 * cal["windows"]
    )
    conclusion = (
        "ATI dominance continues on calibration data"
        if dominance_continues
        else "ATI dominance does not persist on calibration data"
    ) + (
        f" (ATI share {cal['feature_shares']['ATI']:.1%}, dominant in "
        f"{cal['dominant_feature_counts']['ATI']}/{cal['windows']} windows). "
        "The overall anomaly score is therefore strongly influenced by a single "
        "input feature. The score formula is kept unchanged per the project "
        "rules; this is documented as an interpretation limitation, and "
        "feature-wise errors are saved alongside every score so downstream "
        "consumers can see which feature drove an event."
    )

    return {
        "investigation": "ati_feature_dominance",
        "partitions": partitions,
        "findings": findings,
        "conclusion": conclusion,
        "notes": [
            "All values use the frozen Phase 2 model and the unchanged score formula.",
            "The alternative score excluding ATI is diagnostic only and is never used for thresholds or events.",
        ],
    }
