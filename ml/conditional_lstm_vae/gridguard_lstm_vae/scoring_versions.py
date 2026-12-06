"""Work 5/6 — feature-wise scoring versions, robust scales and combined thresholds.

All normalised scores are anomaly indicators, NOT probabilities.

* Robust scale per feature: median (centre) and MAD x 1.4826 (scale), with a
  documented fallback (IQR / 1.349, then a numerical floor) when MAD is zero.
* ``Z_f = max(0, E_f - median_f) / robust_scale_f`` (one-sided: only elevated
  errors count).
* Score versions (pre-registered):
    A - original equal-weight mean of the five raw reconstruction errors;
    B - mean of the five normalised scores Z_f;
    C - mean of the four transformer-variable Z_f (OTI, OTI_ATI_DIFF,
        CURRENT_AGG, VOLTAGE_AGG); ATI is reported separately as context
        novelty and is never a transformer-fault alert channel.
* Aggregations (pre-registered): S_max = max(Z_f) [primary] and
  S_mean = mean(Z_f) [only alternative].
* One combined threshold per (version, aggregation), calibrated on the same
  combined score; five independent per-feature thresholds combined by an OR
  are explicitly not used.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from . import config as C

MAD_TO_SIGMA = 1.4826
SCALE_FLOOR = 1e-6
CONTEXT_FEATURE = "ATI"
TRANSFORMER_FEATURES = tuple(f for f in C.FEATURE_COLUMNS if f != CONTEXT_FEATURE)


def derive_feature_scales(error_matrix: np.ndarray, feature_names: list[str]) -> dict[str, Any]:
    """Robust per-feature centre/scale from out-of-fold normal errors."""

    matrix = np.asarray(error_matrix, dtype=float)
    scales: dict[str, Any] = {}
    for index, feature in enumerate(feature_names):
        values = matrix[:, index]
        finite = values[np.isfinite(values)]
        if finite.size == 0:
            scales[feature] = {"median": 0.0, "mad": 0.0, "robust_scale": SCALE_FLOOR,
                               "method": "insufficient", "n": 0}
            continue
        median = float(np.median(finite))
        mad = float(np.median(np.abs(finite - median)))
        method = "mad"
        robust_scale = mad * MAD_TO_SIGMA
        if robust_scale <= SCALE_FLOOR:
            q25, q75 = np.percentile(finite, [25, 75])
            robust_scale = float((q75 - q25) / 1.349)
            method = "iqr"
        if robust_scale <= SCALE_FLOOR:
            robust_scale = max(float(np.mean(finite)) * 0.1, SCALE_FLOOR)
            method = "mean_fraction_floor"
        scales[feature] = {
            "median": median,
            "mad": mad,
            "robust_scale": float(max(robust_scale, SCALE_FLOOR)),
            "method": method,
            "n": int(finite.size),
        }
    return scales


def normalize_errors(error_matrix: np.ndarray, scales: dict[str, Any],
                     feature_names: list[str]) -> np.ndarray:
    matrix = np.asarray(error_matrix, dtype=float)
    z = np.zeros_like(matrix)
    for index, feature in enumerate(feature_names):
        scale = scales[feature]["robust_scale"]
        median = scales[feature]["median"]
        z[:, index] = np.maximum(0.0, (matrix[:, index] - median) / scale)
    return z


def score_A(raw_matrix: np.ndarray) -> np.ndarray:
    """Version A: original equal-weight mean of the five raw errors."""

    return np.asarray(raw_matrix, dtype=float).mean(axis=1)


def score_B(z_matrix: np.ndarray, feature_names: list[str]) -> np.ndarray:
    """Version B: mean of the five normalised scores."""

    return np.asarray(z_matrix, dtype=float).mean(axis=1)


def score_C(z_matrix: np.ndarray, feature_names: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """Version C: mean of the four transformer-variable Z scores.

    Returns ``(score_C, ati_novelty_z)``; ATI never contributes to score C.
    """

    matrix = np.asarray(z_matrix, dtype=float)
    indices = [feature_names.index(f) for f in TRANSFORMER_FEATURES]
    ati_index = feature_names.index(CONTEXT_FEATURE)
    return matrix[:, indices].mean(axis=1), matrix[:, ati_index]


def aggregate(z_matrix: np.ndarray, feature_names: list[str],
              included: list[str], method: str = "max") -> np.ndarray:
    matrix = np.asarray(z_matrix, dtype=float)
    indices = [feature_names.index(f) for f in included if f in feature_names]
    selected = matrix[:, indices]
    if method == "max":
        return selected.max(axis=1)
    return selected.mean(axis=1)


def combined_threshold(scores: np.ndarray, *, percentile: float = 97.5) -> dict[str, Any]:
    """Single combined threshold calibrated on one combined score (Work 6)."""

    values = np.asarray(scores, dtype=float)
    finite = values[np.isfinite(values)]
    median = float(np.median(finite))
    mad = float(np.median(np.abs(finite - median)))
    return {
        "method": f"percentile_{percentile}",
        "threshold_value": float(np.percentile(finite, percentile)),
        "median": median,
        "mad": mad,
        "mad_robust_scale": mad * MAD_TO_SIGMA,
        "candidates": {
            "median_plus_3x_robust_scale": float(median + 3 * mad * MAD_TO_SIGMA),
            "p95": float(np.percentile(finite, 95)),
            "p97_5": float(np.percentile(finite, 97.5)),
            "p99": float(np.percentile(finite, 99)),
        },
        "n": int(finite.size),
        "note": "prototype operating threshold on correlated overlapping windows; no guaranteed false-alarm rate",
    }


def exceedance_rates_by_block(frame, score_column: str, threshold: float,
                              block_column: str = "month") -> dict[str, float]:
    grouped = frame.groupby(block_column)[score_column]
    return {str(key): float((values > threshold).mean() * 100.0)
            for key, values in grouped}
