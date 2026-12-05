"""Production inference interface for transformer anomaly detection.

``get_ml_service`` is cached so the TensorFlow graph is loaded once per process.
Modes are explicit:

* ``mock`` — deterministic development heuristic, clearly labelled.
* ``production`` — requires real artifacts; raises instead of silently falling
  back to a heuristic.
* ``auto`` — use real artifacts when they load, otherwise the labelled mock.
"""

from datetime import datetime
from functools import lru_cache
from typing import Any

import numpy as np

from app.core.config import settings
from app.ml.artifact_registry import ArtifactRegistry
from app.ml.model_loader import (
    DEFAULT_MONTHLY_MEDIANS,
    DEFAULT_OVERALL_MEDIAN,
    LoadedArtifacts,
    load_artifacts,
)
from app.ml.preprocessing import build_feature_matrix, expected_temperature


class InferenceError(RuntimeError):
    """Raised when the configured production model cannot serve a prediction."""


class BaseMLInferenceService:
    def predict(self, sensor_data: dict[str, float]) -> dict[str, Any]:
        raise NotImplementedError

    def predict_sequence(
        self, observations: list[dict[str, Any]], current_time: datetime | None = None
    ) -> dict[str, Any]:
        raise NotImplementedError


def _calculate_scores(reconstruction_error: float, threshold: float) -> dict[str, Any]:
    threshold = float(threshold)
    is_anomaly = reconstruction_error > threshold
    ratio = float(reconstruction_error / threshold) if threshold > 0 else 0.0

    if not is_anomaly:
        if ratio < 0.70:
            risk = "LOW"
            anomaly_score = ratio * 0.35
        else:
            risk = "MEDIUM"
            anomaly_score = 0.25 + (ratio - 0.70) * 0.50
    else:
        if ratio < 1.60:
            risk = "HIGH"
            anomaly_score = 0.40 + min(0.30, (ratio - 1.0) * 0.50)
        else:
            risk = "CRITICAL"
            anomaly_score = min(1.0, 0.70 + (ratio - 1.60) * 0.30)

    anomaly_score = float(min(1.0, max(0.0, anomaly_score)))
    health_score = float(min(100.0, max(0.0, 100.0 * (1.0 - anomaly_score))))
    return {
        "is_anomaly": is_anomaly,
        "status": "ANOMALY DETECTED" if is_anomaly else "NORMAL",
        "threshold_ratio": round(ratio, 4),
        "anomaly_score": round(anomaly_score, 4),
        "health_score": round(health_score, 1),
        "risk_category": risk,
    }


class MockMLInferenceService(BaseMLInferenceService):
    """Development heuristic. ``ml_mode`` is always ``mock``."""

    def predict(self, sensor_data: dict[str, float]) -> dict[str, Any]:
        temp = sensor_data.get("temperature", 68.4)
        vib = sensor_data.get("vibration", 2.35)
        curr = sensor_data.get("current", 156.8)

        temp_stress = max(0.0, (temp - 60.0) / 40.0)
        vib_stress = max(0.0, (vib - 1.5) / 3.5)
        curr_stress = max(0.0, (curr - 140.0) / 100.0)

        anomaly_score = round(
            min(0.98, max(0.12, (temp_stress * 0.5 + vib_stress * 0.3 + curr_stress * 0.2))),
            2,
        )
        reconstruction_error = round(anomaly_score * 0.95, 3)
        threshold = 0.243166
        is_anomaly = anomaly_score >= threshold
        health_score = round(max(20.0, min(100.0, 100.0 - (anomaly_score * 60.0))), 1)

        return {
            "anomaly_score": anomaly_score,
            "reconstruction_error": reconstruction_error,
            "threshold": threshold,
            "is_anomaly": is_anomaly,
            "status": "High Anomaly" if is_anomaly else "Normal",
            "health_score": health_score,
            "explanation": (
                "The development heuristic estimated elevated sensor stress. Review current "
                "telemetry and thermal conditions."
                if is_anomaly
                else "The development heuristic estimated sensor readings within its configured limits."
            ),
            "ml_mode": "mock",
            "model_type": "Mock heuristic (development fallback)",
        }

    def predict_sequence(
        self, observations: list[dict[str, Any]], current_time: datetime | None = None
    ) -> dict[str, Any]:
        current_time = current_time or datetime.utcnow()
        expected_temp = expected_temperature(
            DEFAULT_MONTHLY_MEDIANS, DEFAULT_OVERALL_MEDIAN, current_time
        )
        obs = list(observations) or [{"temperature": 68.4, "current": 156.8, "voltage": 230.0}]
        latest = obs[-1]
        latest_temp = latest.get("temperature", 68.4)
        latest_curr = latest.get("current", 156.8)
        latest_volt = latest.get("voltage", 230.0)
        latest_dev = latest_temp - expected_temp

        temp_stress = max(0.0, (latest_dev - 15.0) / 30.0)
        curr_stress = max(0.0, (latest_curr - 140.0) / 100.0)
        volt_stress = max(0.0, abs(latest_volt - 230.0) / 30.0)

        if temp_stress >= curr_stress and temp_stress >= volt_stress:
            dominant_signal = "Temperature Deviation"
        elif curr_stress >= volt_stress:
            dominant_signal = "Current"
        else:
            dominant_signal = "Voltage"

        threshold = 0.243166
        reconstruction_error = round(
            0.0825 + (temp_stress * 0.25) + (curr_stress * 0.15) + (volt_stress * 0.10), 4
        )
        scores = _calculate_scores(reconstruction_error, threshold)

        explanation = (
            f"Heuristic fallback used because the trained LSTM and scaler are unavailable. "
            f"Estimated reconstruction error {reconstruction_error:.4f} (threshold {threshold:.4f}); "
            f"dominant signal: {dominant_signal}."
            if scores["is_anomaly"]
            else f"Heuristic fallback used because the trained LSTM and scaler are unavailable. "
            f"Estimated sequence error {reconstruction_error:.4f} is below threshold {threshold:.4f}."
        )

        return {
            "anomaly_score": scores["anomaly_score"],
            "reconstruction_error": reconstruction_error,
            "threshold": threshold,
            "threshold_ratio": scores["threshold_ratio"],
            "is_anomaly": scores["is_anomaly"],
            "status": scores["status"],
            "health_score": scores["health_score"],
            "risk_category": scores["risk_category"],
            "dominant_signal": dominant_signal,
            "temperature_deviation": round(latest_dev, 2),
            "observation_count": len(obs),
            "explanation": explanation,
            "ml_mode": "heuristic_fallback",
            "model_type": "Heuristic fallback (trained LSTM artifacts unavailable)",
            "raw_features": {
                "temperature": latest_temp,
                "current": latest_curr,
                "voltage": latest_volt,
                "humidity": latest.get("humidity", 54.0),
                "vibration": latest.get("vibration", 2.35),
            },
        }


class RealMLInferenceService(BaseMLInferenceService):
    """LSTM autoencoder inference backed by a single configured artifact set."""

    def __init__(self, registry: ArtifactRegistry | None = None):
        self.registry = registry or ArtifactRegistry(settings.ML_ARTIFACT_DIR)
        self.loaded: LoadedArtifacts = load_artifacts(self.registry)

    @property
    def artifacts_loaded(self) -> bool:
        return self.loaded.is_ready

    def _require_ready(self) -> None:
        if not self.loaded.is_ready:
            detail = "; ".join(self.loaded.errors) or "artifacts are not loaded"
            raise InferenceError(
                f"Production ML inference is not available: {detail}. "
                "Set ML_MODE=mock for development or provision the configured artifacts."
            )

    def predict_sequence(
        self, observations: list[dict[str, Any]], current_time: datetime | None = None
    ) -> dict[str, Any]:
        self._require_ready()
        current_time = current_time or datetime.utcnow()
        expected_temp = expected_temperature(
            self.loaded.monthly_medians, self.loaded.overall_median_temp, current_time
        )

        obs = list(observations) or [
            {"temperature": 68.4, "current": 156.8, "voltage": 230.0}
        ]
        latest = obs[-1]
        latest_temp = latest.get("temperature", 68.4)
        latest_curr = latest.get("current", 156.8)
        latest_volt = latest.get("voltage", 230.0)
        latest_dev = latest_temp - expected_temp

        matrix = build_feature_matrix(obs, self.loaded.features, expected_temp)
        try:
            scaled = self.loaded.scaler.transform(matrix)
            lstm_input = np.expand_dims(scaled, axis=0)
            reconstruction = self.loaded.model.predict(lstm_input, verbose=0)
            diff = lstm_input[0] - reconstruction[0]
            mse_per_feature = np.mean(np.square(diff), axis=0)
        except Exception as exc:  # pragma: no cover - depends on TensorFlow runtime
            raise InferenceError(f"LSTM inference failed: {exc}") from exc

        names = {
            "temperature_deviation": "Temperature Deviation",
            "current": "Current",
            "voltage": "Voltage",
        }
        dominant_idx = int(np.argmax(mse_per_feature))
        dominant_signal = names.get(self.loaded.features[dominant_idx], self.loaded.features[dominant_idx])

        reconstruction_error = float(np.mean(mse_per_feature))
        scores = _calculate_scores(reconstruction_error, self.loaded.threshold)
        explanation = (
            f"24-Hour (96-step) LSTM Autoencoder sequence inference. Reconstruction Error: "
            f"{reconstruction_error:.4f} (Threshold: {self.loaded.threshold:.4f}, Error Ratio: "
            f"{scores['threshold_ratio']:.2f}). Dominant anomalous signal: {dominant_signal}."
            if scores["is_anomaly"]
            else f"24-Hour (96-step) sequence features match learned normal baseline limits. "
            f"Reconstruction Error: {reconstruction_error:.4f} "
            f"(Threshold: {self.loaded.threshold:.4f}, Error Ratio: {scores['threshold_ratio']:.2f})."
        )

        return {
            "anomaly_score": scores["anomaly_score"],
            "reconstruction_error": round(reconstruction_error, 4),
            "threshold": round(self.loaded.threshold, 4),
            "threshold_ratio": scores["threshold_ratio"],
            "is_anomaly": scores["is_anomaly"],
            "status": scores["status"],
            "health_score": scores["health_score"],
            "risk_category": scores["risk_category"],
            "dominant_signal": dominant_signal,
            "temperature_deviation": round(latest_dev, 2),
            "observation_count": len(obs),
            "explanation": explanation,
            "ml_mode": "production",
            "model_type": "LSTM Autoencoder (model.keras)",
            "raw_features": {
                "temperature": latest_temp,
                "current": latest_curr,
                "voltage": latest_volt,
                "humidity": latest.get("humidity", 54.0),
                "vibration": latest.get("vibration", 2.35),
            },
        }

    def predict(self, sensor_data: dict[str, float]) -> dict[str, Any]:
        return self.predict_sequence([sensor_data] * 96)


@lru_cache(maxsize=1)
def get_ml_service() -> BaseMLInferenceService:
    """Return the process-wide inference service.

    Called once per process; use ``get_ml_service.cache_clear()`` in tests when
    settings change.
    """
    mode = settings.ML_MODE.lower()
    if mode == "mock":
        return MockMLInferenceService()

    real_service = RealMLInferenceService()
    if mode == "production":
        return real_service
    return real_service if real_service.artifacts_loaded else MockMLInferenceService()
