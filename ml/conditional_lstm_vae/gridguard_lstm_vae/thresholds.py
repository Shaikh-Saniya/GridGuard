"""Scientific threshold candidates and sensitivity evaluation (Phase 3 §3.6-§3.7).

Two predefined families, six candidates:

* Empirical percentiles: P95, P97.5, P99 (positions in the observed
  calibration distribution; they do not guarantee any false-alarm rate).
* Robust median + MAD: ``T = median + k * 1.4826 * MAD`` for k in {3.0, 3.5, 4.0}.
  The 1.4826 factor makes the MAD scale comparable to a standard deviation
  under a normality assumption; it does not make the score distribution normal.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from . import config as C
from .events import EventPolicy, run_event_logic


def candidate_name(prefix: str, value: float) -> str:
    """Stable candidate name: integral floats render without a decimal part."""

    if float(value) == int(value):
        return f"{prefix}_{int(value)}"
    return f"{prefix}_{str(value).replace('.', '_')}"


def compute_threshold_candidates(scores: np.ndarray) -> list[dict[str, Any]]:
    """Return the six predefined candidate thresholds with full parameters."""

    values = np.asarray(scores, dtype=float)
    if values.size == 0:
        raise ValueError("Cannot compute thresholds from an empty score array.")
    median = float(np.median(values))
    mad = float(np.median(np.abs(values - median)))
    robust_scale = C.MAD_SCALE_FACTOR * mad

    candidates: list[dict[str, Any]] = []
    for percentile in C.THRESHOLD_PERCENTILES:
        candidates.append(
            {
                "method": candidate_name("percentile", percentile),
                "family": "empirical_percentile",
                "threshold_value": float(np.percentile(values, percentile)),
                "parameters": {"percentile": percentile},
                "median": median,
                "mad": mad,
                "robust_scale": robust_scale,
            }
        )
    for k in C.MAD_K_VALUES:
        candidates.append(
            {
                "method": candidate_name("mad_k", k),
                "family": "median_mad",
                "threshold_value": float(median + k * robust_scale),
                "parameters": {
                    "k": k,
                    "mad_scale_factor": C.MAD_SCALE_FACTOR,
                    "median": median,
                    "mad": mad,
                    "robust_scale": robust_scale,
                },
                "median": median,
                "mad": mad,
                "robust_scale": robust_scale,
            }
        )
    return candidates


def evaluate_candidate(
    frame: pd.DataFrame,
    candidate: dict[str, Any],
    *,
    endpoint_hours: float,
    policy: EventPolicy | None = None,
    event_prefix: str = "CAL",
    model_version: str = "",
    threshold_config_version: str = "",
) -> dict[str, Any]:
    """Apply one candidate entry threshold with the temporal event logic (§3.7)."""

    policy = policy or EventPolicy(entry_threshold=float(candidate["threshold_value"]))
    events, annotated = run_event_logic(
        frame,
        policy,
        event_prefix=event_prefix,
        model_version=model_version,
        threshold_config_version=threshold_config_version,
    )

    scores = annotated["anomaly_score"].to_numpy(dtype=float)
    exceeds = annotated["exceeds_entry"].to_numpy(dtype=bool)
    exceedance_count = int(exceeds.sum())

    durations = (
        events["event_duration_minutes"].to_numpy(dtype=float)
        if not events.empty
        else np.array([], dtype=float)
    )
    segments_with_events = (
        int(events["segment_index"].nunique()) if not events.empty else 0
    )

    isolated_runs = 0
    max_run = 0
    run = 0
    previous_segment = None
    previous_ts = None
    for row in annotated.itertuples(index=False):
        contiguous = (
            previous_segment == row.segment_index
            and previous_ts is not None
            and (row.endpoint_timestamp - previous_ts)
            == pd.Timedelta(minutes=C.SAMPLING_INTERVAL_MINUTES)
        )
        if row.exceeds_entry:
            run = run + 1 if contiguous else 1
            max_run = max(max_run, run)
        else:
            if 0 < run < policy.n_enter:
                isolated_runs += 1
            run = 0
        previous_segment = row.segment_index
        previous_ts = row.endpoint_timestamp
    if 0 < run < policy.n_enter:
        isolated_runs += 1

    result: dict[str, Any] = {
        "method": candidate["method"],
        "family": candidate["family"],
        "threshold_value": float(candidate["threshold_value"]),
        "parameters": candidate["parameters"],
        "exceedance_endpoints": exceedance_count,
        "exceedance_rate_pct": float(exceedance_count / len(annotated) * 100.0),
        "confirmed_events": int(len(events)),
        "events_per_endpoint_hour": float(len(events) / endpoint_hours) if endpoint_hours else 0.0,
        "mean_event_duration_minutes": float(durations.mean()) if durations.size else 0.0,
        "median_event_duration_minutes": float(np.median(durations)) if durations.size else 0.0,
        "max_event_duration_minutes": float(durations.max()) if durations.size else 0.0,
        "segments_with_events": segments_with_events,
        "isolated_exceedance_runs": isolated_runs,
        "max_exceedance_run_length": int(max_run),
        "selected": False,
    }
    if not events.empty:
        result["event_mean_feature_mse"] = (
            events["event_mean_feature_mse"].iloc[0]
            if "event_mean_feature_mse" in events.columns
            else {}
        )
        result["dominant_event_feature"] = (
            events["dominant_feature"].iloc[0]
            if "dominant_feature" in events.columns
            else ""
        )
    else:
        result["event_mean_feature_mse"] = {}
        result["dominant_event_feature"] = ""
    result["_events_frame"] = events
    result["_annotated"] = annotated
    return result


def select_provisional_threshold(evaluations: list[dict[str, Any]]) -> tuple[dict[str, Any], str]:
    """Pre-declared, documented selection rule (§3.7).

    Rule: among candidates with at least one confirmed event and at least one
    represented segment, choose the candidate whose calibration exceedance rate
    is closest to 2.5% - the neutral midpoint of the predefined percentile
    family (P95=5% tail, P99=1% tail). Ties prefer the MAD family (robustness
    to non-normal score shapes), then the higher threshold. 2.5% is a neutral
    target for comparison, NOT a guaranteed false-alarm rate.
    """

    eligible = [
        evaluation
        for evaluation in evaluations
        if evaluation["confirmed_events"] >= 1 and evaluation["segments_with_events"] >= 1
    ]
    if not eligible:
        fallback = max(evaluations, key=lambda e: e["confirmed_events"])
        rationale = (
            "No candidate produced a confirmed event under the temporal policy, "
            "so the standard rule could not discriminate. The candidate with the "
            "most exceedances was retained as a conservative placeholder that "
            "requires further validation before any operational use."
        )
        return fallback, rationale

    target_rate = 2.5
    ranked = sorted(
        eligible,
        key=lambda e: (
            abs(e["exceedance_rate_pct"] - target_rate),
            0 if e["family"] == "median_mad" else 1,
            -e["threshold_value"],
        ),
    )
    chosen = ranked[0]
    tie_group = [
        e
        for e in eligible
        if abs(e["exceedance_rate_pct"] - target_rate) == abs(chosen["exceedance_rate_pct"] - target_rate)
    ]
    if len(tie_group) > 1:
        rationale = (
            f"Candidates {sorted(e['method'] for e in tie_group)} were equally close "
            f"to the neutral 2.5% target; {chosen['method']} was preferred "
            f"({'MAD family for robustness' if chosen['family'] == 'median_mad' else 'higher threshold'})."
        )
    else:
        rationale = (
            f"{chosen['method']} has a calibration exceedance rate of "
            f"{chosen['exceedance_rate_pct']:.2f}%, closest to the neutral 2.5% target "
            f"among candidates with at least one confirmed event "
            f"({chosen['confirmed_events']} events, "
            f"{chosen['segments_with_events']} segments). 2.5% is a neutral comparison "
            "target from the predefined percentile family, not a guaranteed "
            "false-alarm rate; the threshold is provisional."
        )
    return chosen, rationale
