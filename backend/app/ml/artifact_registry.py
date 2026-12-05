"""Resolve the configured production model artifact directory.

Exactly one directory is configured per model through ``ML_ARTIFACT_DIR``.
This module intentionally does not search a list of fallback relative paths:
ambiguous discovery makes it impossible to say which model is serving traffic.
"""

from dataclasses import dataclass
from pathlib import Path

from app.core.config import settings


@dataclass(frozen=True)
class ModelArtifacts:
    directory: Path
    model_path: Path
    scaler_path: Path
    metadata_path: Path
    baseline_path: Path

    def missing_required(self) -> list[str]:
        required = {
            "model": self.model_path,
            "scaler": self.scaler_path,
            "metadata": self.metadata_path,
        }
        return [name for name, path in required.items() if not path.is_file()]


class ArtifactRegistry:
    """Registry for the active transformer inference artifacts."""

    def __init__(self, directory: str | None = None):
        self.directory = Path(directory or settings.ML_ARTIFACT_DIR).resolve()

    @property
    def artifacts(self) -> ModelArtifacts:
        root = self.directory
        return ModelArtifacts(
            directory=root,
            model_path=root / "model.keras",
            scaler_path=root / "scaler.joblib",
            metadata_path=root / "metadata.json",
            baseline_path=root / "seasonal_temperature_baseline.json",
        )

    def describe(self) -> dict:
        artifacts = self.artifacts
        metadata: dict = {}
        if artifacts.metadata_path.is_file():
            import json

            try:
                metadata = json.loads(artifacts.metadata_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                metadata = {}
        return {
            "directory": str(self.directory),
            "missing": artifacts.missing_required(),
            "model_version": metadata.get("version") or metadata.get("architecture"),
            "threshold": metadata.get("threshold"),
            "features": metadata.get("ai_features"),
            "window_size": metadata.get("window_size"),
        }


def get_artifact_registry() -> ArtifactRegistry:
    return ArtifactRegistry(settings.ML_ARTIFACT_DIR)
