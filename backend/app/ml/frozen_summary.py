"""Translate the frozen Layer 2 output into the legacy live-summary contract."""

from __future__ import annotations

import math
from typing import Any

from app.ml.inference import _calculate_scores

FROZEN_THRESHOLD = 1.2131887987199024

_FEATURE_DISPLAY = {
    "ATI": "Ambient Temperature",
    "OTI": "Oil Temperature",
    "OTI_ATI_DIFF": "Temperature Rise",
    "CURRENT_AGG": "Current",
    "VOLTAGE_AGG": "Voltage",
}


def _dominant_signal(layer2: dict[str, Any]) -> str:
    feature_errors = layer2.get("feature_errors")
    if isinstance(feature_errors, dict) and feature_errors:
        valid = [
            (key, float(value))
            for key, value in feature_errors.items()
            if value is not None and math.isfinite(float(value))
        ]
        if valid:
            key = max(valid, key=lambda item: item[1])[0]
            return _FEATURE_DISPLAY.get(key, key)
    return "Temperature Rise"


def summarize_frozen_layer2(
    layer2: dict[str, Any],
    *,
    thermal_stress: float = 0.0,
    sensor_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the anomaly/health summary from the frozen PyTorch Layer 2 result.

    The legacy TensorFlow service is intentionally not used here. If the frozen
    runtime has not produced a window score yet, the summary reports no AI
    anomaly instead of inventing one.
    """
    threshold = layer2.get("threshold")
    try:
        threshold = float(threshold) if threshold is not None else FROZEN_THRESHOLD
    except (TypeError, ValueError):
        threshold = FROZEN_THRESHOLD
    if threshold <= 0:
        threshold = FROZEN_THRESHOLD

    score = layer2.get("overall_score")
    try:
        score = float(score) if score is not None else None
    except (TypeError, ValueError):
        score = None

    if score is not None and math.isfinite(score):
        scores = _calculate_scores(score, threshold)
        is_anomaly = bool(scores["is_anomaly"])
        anomaly_score = float(scores["anomaly_score"])
        health_score = float(scores["health_score"])
        risk_category = str(scores["risk_category"])
        ratio = score / threshold
        status = "ANOMALY DETECTED" if is_anomaly else "NORMAL"
        explanation = (
            f"Frozen 5-feature LSTM-VAE reconstruction error {score:.4f} "
            f"(threshold {threshold:.4f}, ratio {ratio:.2f}). "
            f"Dominant signal: {_dominant_signal(layer2)}."
        )
    else:
        # Warm-up / unavailable: bounded thermal baseline only, never an AI anomaly.
        anomaly_score = round(min(0.25, max(0.0, thermal_stress * 0.20)), 4)
        health_score = round(min(100.0, max(0.0, 100.0 - thermal_stress * 20.0)), 1)
        is_anomaly = False
        risk_category = (
            "LOW" if health_score >= 80.0 else "MEDIUM" if health_score >= 60.0 else "HIGH"
        )
        depth = (layer2.get("detail") or {}).get("buffer_level")
        status = "NORMAL"
        explanation = (
            "Frozen 5-feature LSTM-VAE is warming up "
            f"({depth if depth is not None else 0}/96 valid sequence readings) "
            "and has not produced a window score yet. No AI anomaly is claimed."
        )

    features = sensor_data or {}
    temperature = features.get("temperature")
    ambient = features.get("ambient_temperature")
    try:
        temperature_deviation = (
            float(temperature) - float(ambient)
            if temperature is not None and ambient is not None
            else 0.0
        )
    except (TypeError, ValueError):
        temperature_deviation = 0.0

    return {
        "anomaly_score": float(anomaly_score),
        "reconstruction_error": float(score) if score is not None else 0.0,
        "threshold": float(threshold),
        "threshold_ratio": round(float(score) / threshold, 4) if score is not None else 0.0,
        "is_anomaly": is_anomaly,
        "status": status,
        "health_score": health_score,
        "risk_category": risk_category,
        "dominant_signal": _dominant_signal(layer2),
        "explanation": explanation,
        "ml_mode": "frozen_layer2",
        "model_type": f"Frozen {layer2.get('model_version') or 'Layer 2'} LSTM-VAE",
        "inference_status": layer2.get("inference_status"),
        "anomaly_status": layer2.get("anomaly_status"),
        "temperature_deviation": round(temperature_deviation, 2),
        "raw_features": features,
    }
