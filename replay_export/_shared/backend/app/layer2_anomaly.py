"""Layer 2: Frozen LSTM Autoencoder Anomaly Detection Layer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .config import FROZEN_ANOMALY_THRESHOLD, FROZEN_INTERVAL_MINUTES, FROZEN_WINDOW_SIZE
from .model_service import FrozenLSTMModelService, get_frozen_model_service
from .preprocessing import SequencePreprocessor


@dataclass
class Layer2ScoreRecord:
    """Single evaluated 96-step window record for persistence and CSV export."""

    case_id: str
    window_start: str
    window_end: str
    segment: str
    reconstruction_error: float
    threshold: float
    is_anomaly: bool
    dominant_signal: str
    temperature_error: float
    current_error: float
    voltage_error: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_id": self.case_id,
            "window_start": self.window_start,
            "window_end": self.window_end,
            "segment": self.segment,
            "reconstruction_error": self.reconstruction_error,
            "threshold": self.threshold,
            "is_anomaly": self.is_anomaly,
            "dominant_signal": self.dominant_signal,
            "temperature_error": self.temperature_error,
            "current_error": self.current_error,
            "voltage_error": self.voltage_error,
        }


class Layer2AnomalyDetector:
    """Stateful Layer 2 detector managing the 96-step window and frozen LSTM inference."""

    def __init__(
        self,
        model_service: Optional[FrozenLSTMModelService] = None,
        case_id: str = "DEFAULT",
        segment: str = "replay",
    ) -> None:
        self.model_service = model_service or get_frozen_model_service()
        self.preprocessor = SequencePreprocessor(
            window_size=FROZEN_WINDOW_SIZE,
            interval_minutes=FROZEN_INTERVAL_MINUTES,
        )
        self.case_id = case_id
        self.segment = segment
        self._scores: List[Layer2ScoreRecord] = []

    def reset(self, case_id: Optional[str] = None, segment: Optional[str] = None) -> None:
        if case_id is not None:
            self.case_id = case_id
        if segment is not None:
            self.segment = segment
        self.preprocessor.reset()
        self._scores = []

    def process_observation(
        self, timestamp: Any, ambient: Any, current: Any, voltage: Any
    ) -> Dict[str, Any]:
        """Ingest one observation and run actual frozen model inference once 96 valid steps exist."""
        step, err = self.preprocessor.ingest(timestamp, ambient, current, voltage)

        if err is not None or step is None:
            return {
                "valid_observation": False,
                "error": err or "invalid_observation",
                "status": "insufficient_history",
                "model_ready": False,
                "valid_observation_count": self.preprocessor.valid_count,
                "required_observations": FROZEN_WINDOW_SIZE,
                "message": f"Collecting valid history: {self.preprocessor.valid_count}/{FROZEN_WINDOW_SIZE}",
                "gap_reset": True,
                "reconstruction_error": None,
                "threshold": FROZEN_ANOMALY_THRESHOLD,
                "is_anomaly": None,
                "dominant_signal": None,
                "window_start": None,
                "window_end": None,
                "temperature_deviation": None,
                "expected_temperature": None,
            }

        prediction = self.model_service.predict_window(self.preprocessor)
        prediction["valid_observation"] = True
        prediction["gap_reset"] = step.gap_reset
        prediction["timestamp"] = step.timestamp.isoformat()
        prediction["ambient"] = step.ambient
        prediction["current"] = step.current
        prediction["voltage"] = step.voltage
        prediction["temperature_deviation"] = round(step.temperature_deviation, 4)
        prediction["expected_temperature"] = round(step.expected_temperature, 4)
        prediction["seasonal_baseline_supported"] = step.seasonal_baseline_supported

        if prediction.get("model_ready"):
            record = Layer2ScoreRecord(
                case_id=self.case_id,
                window_start=prediction["window_start"],
                window_end=prediction["window_end"],
                segment=self.segment,
                reconstruction_error=prediction["reconstruction_error"],
                threshold=prediction["threshold"],
                is_anomaly=bool(prediction["is_anomaly"]),
                dominant_signal=str(prediction["dominant_signal"]),
                temperature_error=float(prediction["temperature_error"]),
                current_error=float(prediction["current_error"]),
                voltage_error=float(prediction["voltage_error"]),
            )
            self._scores.append(record)

        return prediction

    @property
    def scores(self) -> List[Layer2ScoreRecord]:
        return list(self._scores)

    def get_scores_dicts(self) -> List[Dict[str, Any]]:
        return [s.to_dict() for s in self._scores]
