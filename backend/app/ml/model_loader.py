"""Load and validate production inference artifacts.

Loading succeeds only when the Keras model, the scaler and the metadata are all
readable and valid. A metadata JSON file alone is *not* enough to consider the
model ready.
"""

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from app.ml.artifact_registry import ArtifactRegistry, ModelArtifacts

logger = logging.getLogger(__name__)

DEFAULT_FEATURES = ["temperature_deviation", "current", "voltage"]
DEFAULT_THRESHOLD = 0.243166
DEFAULT_MONTHLY_MEDIANS = {
    "1": 19.0,
    "2": 21.0,
    "3": 27.0,
    "4": 29.0,
    "6": 33.4,
    "7": 29.0,
    "8": 29.0,
    "9": 29.0,
    "10": 27.0,
    "11": 25.0,
    "12": 22.0,
}
DEFAULT_OVERALL_MEDIAN = 27.0


@dataclass
class LoadedArtifacts:
    model: Any = None
    scaler: Any = None
    metadata: dict[str, Any] = field(default_factory=dict)
    monthly_medians: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_MONTHLY_MEDIANS))
    overall_median_temp: float = DEFAULT_OVERALL_MEDIAN
    threshold: float = DEFAULT_THRESHOLD
    features: list[str] = field(default_factory=lambda: list(DEFAULT_FEATURES))
    errors: list[str] = field(default_factory=list)

    @property
    def is_ready(self) -> bool:
        return self.model is not None and self.scaler is not None and not self.errors


def load_artifacts(registry: ArtifactRegistry | None = None) -> LoadedArtifacts:
    registry = registry or ArtifactRegistry()
    artifacts: ModelArtifacts = registry.artifacts
    loaded = LoadedArtifacts()

    missing = artifacts.missing_required()
    if missing:
        message = (
            f"Missing required model artifacts in {artifacts.directory}: "
            f"{', '.join(missing)}"
        )
        logger.error(message)
        loaded.errors.append(message)
        return loaded

    # 1. Metadata drives feature order and threshold.
    try:
        loaded.metadata = json.loads(artifacts.metadata_path.read_text(encoding="utf-8"))
        loaded.threshold = float(loaded.metadata.get("threshold", DEFAULT_THRESHOLD))
        loaded.features = list(loaded.metadata.get("ai_features") or DEFAULT_FEATURES)
    except (OSError, ValueError, TypeError) as exc:
        message = f"Could not load model metadata: {exc}"
        logger.error(message)
        loaded.errors.append(message)
        return loaded

    # 2. Seasonal baseline is optional, with documented defaults.
    if artifacts.baseline_path.is_file():
        try:
            baseline = json.loads(artifacts.baseline_path.read_text(encoding="utf-8"))
            loaded.monthly_medians = baseline.get(
                "monthly_train_medians", loaded.monthly_medians
            )
            loaded.overall_median_temp = float(
                baseline.get("overall_train_temperature_median", DEFAULT_OVERALL_MEDIAN)
            )
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("Could not load seasonal baseline, using defaults: %s", exc)
    else:
        logger.warning("Seasonal baseline missing at %s; using defaults", artifacts.baseline_path)

    # 3. Scaler.
    try:
        import joblib

        loaded.scaler = joblib.load(artifacts.scaler_path)
    except Exception as exc:  # pragma: no cover - depends on optional dependencies
        message = f"Could not load scaler from {artifacts.scaler_path}: {exc}"
        logger.error(message)
        loaded.errors.append(message)

    # 4. Keras model.
    try:
        import tensorflow as tf

        loaded.model = tf.keras.models.load_model(artifacts.model_path)
    except Exception as exc:  # pragma: no cover - depends on optional dependencies
        message = f"Could not load Keras model from {artifacts.model_path}: {exc}"
        logger.error(message)
        loaded.errors.append(message)

    if loaded.is_ready:
        logger.info(
            "Loaded transformer model from %s (features=%s, threshold=%s)",
            artifacts.directory,
            loaded.features,
            loaded.threshold,
        )
    return loaded
