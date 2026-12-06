"""Rolling Z-score baseline detector (Phase 4 §4.5).

One simple, causal baseline: for each feature, a rolling mean and standard
deviation computed from the **preceding** 96 observations within the same
segment (the current observation never contributes), and

    Z[t, f] = |x[t, f] - mu[t, f]| / (sigma[t, f] + epsilon)
    Z_max[t] = max_f Z[t, f]

The baseline threshold is calibrated on the calibration split only, with the
same six candidate methods and the same temporal event policy as the LSTM-VAE,
then frozen before test evaluation.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from . import config as C
from .data import load_raw_split, with_segment_ids
from .events import EventPolicy, run_event_logic
from .thresholds import compute_threshold_candidates, select_provisional_threshold


def rolling_baseline_scores(
    frame: pd.DataFrame,
    *,
    window: int = C.ROLLING_BASELINE_WINDOW,
    epsilon: float = C.ROLLING_BASELINE_EPSILON,
) -> pd.DataFrame:
    """Causal rolling Z-scores for a chronological raw split.

    ``frame`` needs ``ts`` plus the five raw feature columns. Rolling statistics
    are computed per segment and never across a gap or segment boundary. The
    first ``window - 1`` observations of each segment have insufficient history
    and receive a NaN score (excluded from thresholds and events).
    """

    ordered = with_segment_ids(frame)
    features = list(C.FEATURE_COLUMNS)
    values = ordered[features].to_numpy(dtype=float)

    z_matrix = np.full_like(values, np.nan)
    for segment in pd.unique(ordered["segment_index"]):
        indices = np.flatnonzero(ordered["segment_index"].to_numpy() == segment)
        segment_values = values[indices]
        series = pd.DataFrame(segment_values, columns=features)
        rolling_mean = series.rolling(window, min_periods=window).mean().shift(1)
        rolling_std = series.rolling(window, min_periods=window).std(ddof=0).shift(1)
        z = (series - rolling_mean).abs() / (rolling_std + epsilon)
        z_matrix[indices] = z.to_numpy(dtype=float)

    result = ordered[["ts", "segment_index"]].copy()
    for index, feature in enumerate(features):
        result[f"z_{feature}"] = z_matrix[:, index]
    any_finite = np.isfinite(z_matrix).any(axis=1)
    masked = np.where(np.isfinite(z_matrix), z_matrix, -np.inf)
    baseline_score = masked.max(axis=1)
    baseline_score[~any_finite] = np.nan
    result["baseline_score"] = baseline_score
    insufficient = ~any_finite
    result["has_history"] = ~insufficient
    result["endpoint_timestamp"] = result["ts"].dt.strftime("%Y-%m-%dT%H:%M:%S")
    return result


def calibrate_baseline(
    calibration_frame: pd.DataFrame,
    *,
    n_enter: int = C.N_ENTER,
    exit_ratio: float = C.EXIT_THRESHOLD_RATIO,
    n_exit: int = C.N_EXIT,
) -> dict[str, Any]:
    """Calibrate the baseline threshold on calibration data only (§4.5)."""

    valid = calibration_frame.loc[calibration_frame["has_history"]].copy()
    scores = valid["baseline_score"].to_numpy(dtype=float)
    candidates = compute_threshold_candidates(scores)
    endpoint_hours = len(valid) * C.SAMPLING_INTERVAL_MINUTES / 60.0

    evaluations = []
    for candidate in candidates:
        policy = EventPolicy(
            entry_threshold=float(candidate["threshold_value"]),
            exit_ratio=exit_ratio,
            n_enter=n_enter,
            n_exit=n_exit,
        )
        event_frame = valid.rename(columns={"baseline_score": "anomaly_score"})
        events, annotated = run_event_logic(event_frame, policy, event_prefix="BASE")
        evaluations.append(
            {
                "method": candidate["method"],
                "family": candidate["family"],
                "threshold_value": float(candidate["threshold_value"]),
                "parameters": candidate["parameters"],
                "exceedance_endpoints": int(annotated["exceeds_entry"].sum()),
                "exceedance_rate_pct": float(annotated["exceeds_entry"].mean() * 100.0),
                "confirmed_events": int(len(events)),
                "events_per_endpoint_hour": float(len(events) / endpoint_hours)
                if endpoint_hours
                else 0.0,
                "segments_with_events": int(events["segment_index"].nunique())
                if not events.empty
                else 0,
                "isolated_exceedance_runs": 0,
                "max_exceedance_run_length": 0,
                "selected": False,
                "dominant_event_feature": "",
                "event_mean_feature_mse": {},
            }
        )
    selected, rationale = select_provisional_threshold(evaluations)
    for evaluation in evaluations:
        evaluation["selected"] = evaluation["method"] == selected["method"]
    return {
        "selected": selected,
        "rationale": rationale,
        "evaluations": evaluations,
        "calibration_rows": int(len(valid)),
        "rows_without_history": int((~calibration_frame["has_history"]).sum()),
        "endpoint_hours": float(endpoint_hours),
    }


def evaluate_baseline_on_split(
    frame: pd.DataFrame,
    threshold_value: float,
    *,
    n_enter: int = C.N_ENTER,
    exit_ratio: float = C.EXIT_THRESHOLD_RATIO,
    n_exit: int = C.N_EXIT,
    event_prefix: str = "BASE",
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Apply the frozen baseline threshold + event policy to a split."""

    policy = EventPolicy(
        entry_threshold=float(threshold_value),
        exit_ratio=exit_ratio,
        n_enter=n_enter,
        n_exit=n_exit,
    )
    event_frame = frame.rename(columns={"baseline_score": "anomaly_score"})
    events, annotated = run_event_logic(event_frame, policy, event_prefix=event_prefix)
    scored_endpoints = int(frame["has_history"].sum())
    metrics = {
        "scored_endpoints": scored_endpoints,
        "endpoint_hours": scored_endpoints * C.SAMPLING_INTERVAL_MINUTES / 60.0,
        "exceedance_endpoints": int(annotated["exceeds_entry"].sum()),
        "confirmed_events": int(len(events)),
        "events_per_endpoint_hour": float(len(events) / (scored_endpoints * C.SAMPLING_INTERVAL_MINUTES / 60.0))
        if scored_endpoints
        else 0.0,
        "mean_event_duration_minutes": float(events["event_duration_minutes"].mean())
        if not events.empty
        else 0.0,
        "max_event_duration_minutes": float(events["event_duration_minutes"].max())
        if not events.empty
        else 0.0,
        "segments_with_events": int(events["segment_index"].nunique()) if not events.empty else 0,
        "peak_baseline_score": float(frame["baseline_score"].max()),
    }
    return events, annotated, metrics
