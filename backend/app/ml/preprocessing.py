"""Input preprocessing for the transformer LSTM autoencoder.

Feature order and transformations mirror the training pipeline documented in
``ml/artifacts/transformer/lstm_vae/metadata.json``. Do not reorder features.
"""

from datetime import datetime
from typing import Any

import numpy as np

WINDOW_SIZE = 96


def expected_temperature(
    monthly_medians: dict[str, float],
    overall_median: float,
    current_time: datetime | None = None,
) -> float:
    current_time = current_time or datetime.utcnow()
    return float(monthly_medians.get(str(current_time.month), overall_median))


def _feature_value(feature: str, observation: dict[str, Any], expected_temp: float) -> float:
    if feature == "temperature_deviation":
        if "temperature_deviation" in observation:
            return float(observation["temperature_deviation"])
        return float(observation.get("temperature", 68.4)) - expected_temp
    defaults = {
        "temperature": 68.4,
        "current": 156.8,
        "voltage": 230.0,
        "humidity": 54.0,
        "vibration": 2.35,
        "ambient_temperature": 32.7,
    }
    return float(observation.get(feature, defaults.get(feature, 0.0)))


def pad_or_trim(observations: list[dict[str, Any]], window_size: int = WINDOW_SIZE):
    """Ensure exactly ``window_size`` observations, keeping the latest window."""
    obs = list(observations)
    if not obs:
        obs = [{"temperature": 68.4, "current": 156.8, "voltage": 230.0}] * window_size
    if len(obs) < window_size:
        obs = obs + [obs[-1]] * (window_size - len(obs))
    elif len(obs) > window_size:
        obs = obs[-window_size:]
    return obs


def build_feature_matrix(
    observations: list[dict[str, Any]],
    features: list[str],
    expected_temp: float,
    window_size: int = WINDOW_SIZE,
) -> np.ndarray:
    """Return a float32 ``(window_size, n_features)`` matrix in metadata order."""
    obs = pad_or_trim(observations, window_size)
    return np.array(
        [[_feature_value(name, row, expected_temp) for name in features] for row in obs],
        dtype=np.float32,
    )
