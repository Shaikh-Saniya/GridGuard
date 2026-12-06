"""Phase 3 investigations: seasonal distribution shift and ATI dominance.

These analyses are diagnostic. They never change the frozen model, the scaler,
the score formula, or the threshold policy, and they never reclassify high
scores as confirmed anomalies.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from . import config as C
from .data import load_raw_split, load_split_windows
from .scoring import score_split, summarize_scores


def raw_feature_summary(frame: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Descriptive raw-unit statistics per feature (degrees C, A, V)."""

    summary: dict[str, dict[str, float]] = {}
    for feature in C.FEATURE_COLUMNS:
        values = frame[feature].to_numpy(dtype=float)
        summary[feature] = {
            "count": int(values.size),
            "mean": float(values.mean()),
            "std": float(values.std(ddof=0)),
            "min": float(values.min()),
            "p5": float(np.percentile(values, 5)),
            "p25": float(np.percentile(values, 25)),
            "median": float(np.median(values)),
            "p75": float(np.percentile(values, 75)),
            "p95": float(np.percentile(values, 95)),
            "max": float(values.max()),
        }
    return summary


def monthly_feature_profile(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Monthly row counts and raw feature means (seasonal profile)."""

    months = frame["ts"].dt.strftime("%Y-%m")
    profile: list[dict[str, Any]] = []
    for month in sorted(months.unique()):
        mask = months == month
        entry: dict[str, Any] = {
            "month": month,
            "rows": int(mask.sum()),
            "start": frame.loc[mask, "ts"].min().isoformat(),
            "end": frame.loc[mask, "ts"].max().isoformat(),
        }
        for feature in C.FEATURE_COLUMNS:
            entry[f"mean_{feature}"] = float(frame.loc[mask, feature].mean())
        profile.append(entry)
    return profile


def window_feature_levels(split: str) -> pd.DataFrame:
    """Per-window mean scaled input level for each feature (operating level)."""

    windows, _ = load_split_windows(split)
    data: dict[str, Any] = {"window_index": np.arange(len(windows))}
    for index, feature in enumerate(C.FEATURE_COLUMNS):
        data[f"mean_scaled_{feature}"] = windows[:, :, index].mean(axis=1)
    return pd.DataFrame(data)


def _feature_error_summary(frame: pd.DataFrame) -> dict[str, dict[str, float]]:
    summary: dict[str, dict[str, float]] = {}
    total = frame["anomaly_score"].to_numpy(dtype=float)
    for feature in C.FEATURE_COLUMNS:
        values = frame[f"feature_mse_{feature}"].to_numpy(dtype=float)
        summary[feature] = {
            "mean": float(values.mean()),
            "median": float(np.median(values)),
            "p95": float(np.percentile(values, 95)),
            "p99": float(np.percentile(values, 99)),
            "share_of_mean_total": float(values.mean() / total.mean()) if total.mean() > 0 else 0.0,
        }
    return summary


def seasonal_investigation(
    model,
    *,
    device,
    splits: tuple[str, ...] = C.SEASONAL_SPLITS,
) -> dict[str, Any]:
    """Compare raw feature distributions and reconstruction errors across splits."""

    report: dict[str, Any] = {"splits": {}, "notes": []}
    scored_frames: dict[str, pd.DataFrame] = {}

    for split in splits:
        raw = load_raw_split(split)
        scored, _, _ = score_split(model, split, device=device)
        scored_frames[split] = scored
        levels = window_feature_levels(split)
        merged = scored.merge(levels, on="window_index", how="left", validate="one_to_one")

        correlations: dict[str, float] = {}
        for feature in C.FEATURE_COLUMNS:
            column = f"mean_scaled_{feature}"
            if column in merged and merged[column].std() > 0:
                correlations[feature] = float(
                    np.corrcoef(
                        merged[column].to_numpy(dtype=float),
                        merged["anomaly_score"].to_numpy(dtype=float),
                    )[0, 1]
                )

        report["splits"][split] = {
            "raw_rows": int(len(raw)),
            "raw_window_count": int(len(scored)),
            "raw_start": raw["ts"].min().isoformat(),
            "raw_end": raw["ts"].max().isoformat(),
            "months": sorted(raw["ts"].dt.strftime("%Y-%m").unique().tolist()),
            "raw_feature_summary": raw_feature_summary(raw),
            "monthly_profile": monthly_feature_profile(raw),
            "score_summary": summarize_scores(scored["anomaly_score"].to_numpy(dtype=float)),
            "feature_error_summary": _feature_error_summary(scored),
            "score_vs_mean_scaled_level_correlation": correlations,
        }

    def raw_mean(split: str, feature: str) -> float:
        return report["splits"][split]["raw_feature_summary"][feature]["mean"]

    shift_table = {}
    for feature in C.FEATURE_COLUMNS:
        shift_table[feature] = {
            "validation_minus_train": raw_mean("validation", feature) - raw_mean("train", feature),
            "calibration_minus_train": raw_mean("calibration", feature) - raw_mean("train", feature),
        }
    report["raw_mean_shift"] = shift_table

    val_mean = report["splits"]["validation"]["score_summary"]["mean"]
    train_mean = report["splits"]["train"]["score_summary"]["mean"]
    cal_mean = report["splits"]["calibration"]["score_summary"]["mean"]
    report["score_mean_shift"] = {
        "train": train_mean,
        "validation": val_mean,
        "calibration": cal_mean,
        "validation_over_train": val_mean / train_mean if train_mean else None,
        "calibration_over_train": cal_mean / train_mean if train_mean else None,
    }

    ati_shift = shift_table["ATI"]["validation_minus_train"]
    oti_shift = shift_table["OTI"]["validation_minus_train"]
    report["interpretation"] = [
        (
            "Training covers "
            f"{', '.join(report['splits']['train']['months'])}; validation covers "
            f"{', '.join(report['splits']['validation']['months'])}; calibration covers "
            f"{', '.join(report['splits']['calibration']['months'])}. The partitions are "
            "chronological and therefore seasonally distinct."
        ),
        (
            f"Mean ambient temperature shifts by {ati_shift:+.2f} degC and mean oil temperature "
            f"by {oti_shift:+.2f} degC from training to validation, so the validation and "
            "calibration partitions operate under measurably different seasonal conditions."
        ),
        (
            f"Mean reconstruction score moves from {train_mean:.4f} (train) to {val_mean:.4f} "
            f"(validation) and {cal_mean:.4f} (calibration). Elevated out-of-sample scores are "
            "consistent with this seasonal/operating-condition shift; they are NOT "
            "automatically anomalies and no individual high score is classified as a fault."
        ),
        (
            "Correlations between per-window operating level and score are descriptive only; "
            "association does not establish causation."
        ),
    ]
    return report


def ati_dominance(frames: dict[str, pd.DataFrame]) -> dict[str, Any]:
    """Quantify how strongly ATI drives the overall reconstruction score."""

    report: dict[str, Any] = {"splits": {}, "notes": []}
    for split, frame in frames.items():
        scores = frame["anomaly_score"].to_numpy(dtype=float)
        errors: dict[str, np.ndarray] = {
            feature: frame[f"feature_mse_{feature}"].to_numpy(dtype=float)
            for feature in C.FEATURE_COLUMNS
        }
        matrix = np.column_stack([errors[feature] for feature in C.FEATURE_COLUMNS])
        dominant_indices = matrix.argmax(axis=1)
        dominant_counts = {
            feature: int(np.sum(dominant_indices == index))
            for index, feature in enumerate(C.FEATURE_COLUMNS)
        }
        non_ati = matrix[:, 1:].mean(axis=1)
        row_sums = matrix.sum(axis=1, keepdims=True)
        shares = matrix / np.where(row_sums > 0, row_sums, 1.0)
        ati_shares = shares[:, 0]
        report["splits"][split] = {
            "windows": int(len(frame)),
            "feature_error_summary": _feature_error_summary(frame),
            "dominant_feature_counts": dominant_counts,
            "ati_dominant_window_pct": float(dominant_counts["ATI"] / len(frame) * 100.0)
            if len(frame)
            else 0.0,
            "ati_error_vs_total_score_pearson_r": float(
                np.corrcoef(errors["ATI"], scores)[0, 1]
            )
            if scores.std() > 0
            else None,
            "mean_score": float(scores.mean()),
            "mean_non_ati_feature_error": float(non_ati.mean()),
            "ati_share_median_all_windows": float(np.median(ati_shares))
            if len(frame)
            else 0.0,
        }
        # Median ATI share among the top-decile scoring windows.
        if len(frame):
            threshold = np.percentile(scores, 90)
            top = scores >= threshold
            report["splits"][split]["ati_share_median_top_decile"] = float(
                np.median(ati_shares[top])
            )
            report["splits"][split]["high_score_windows"] = int(top.sum())

    report["notes"] = [
        "ATI dominance is a property of the frozen model on the given partitions; "
        "the model, scaler and score formula were not modified to change it.",
        "A dominant feature identifies where reconstruction error concentrates; "
        "it is not a physical fault diagnosis.",
        "Because ATI dominates, changes in other features may contribute little "
        "to the overall score; Phase 4 feature-wise injection experiments "
        "quantify this sensitivity directly.",
    ]
    return report
