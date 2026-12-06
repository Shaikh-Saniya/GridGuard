"""Standalone Layer 2 inference runtime (Phase 5).

Independently usable module: loads the frozen Phase 2 checkpoint and scaler,
validates artifact integrity and input readings, maintains per-device 96-step
sequence buffers with warm-up handling, runs deterministic LSTM-VAE inference,
applies the frozen Phase 3 threshold and the shared temporal event policy, and
reports health/readiness.

It contains no Layer 3 logic and never retrains or modifies frozen artifacts.
A valid 96-step window requires 96 consecutive valid readings; until then the
runtime returns ``WARMING_UP`` with no score and never blocks Layer 1 (it does
not interact with Layer 1 at all).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch

from . import config as C
from .data import load_scaler
from .events import EndpointEventTracker, EventPolicy
from .model import load_model_from_checkpoint


STATUS_WARMING_UP = "WARMING_UP"
STATUS_READY = "READY"
STATUS_UNAVAILABLE = "UNAVAILABLE"
STATUS_DEGRADED = "DEGRADED"

INFERENCE_OK = "ok"
INFERENCE_WARMING_UP = "warming_up"
INFERENCE_INVALID_INPUT = "invalid_input"
INFERENCE_UNAVAILABLE = "unavailable"

ANOMALY_NORMAL = "normal"
ANOMALY_EXCEEDANCE = "exceedance_pending_confirmation"
ANOMALY_EVENT_ACTIVE = "event_active"
ANOMALY_UNAVAILABLE = "unavailable"

MODEL_VERSION_TAG = "phase2_selected"


@dataclass
class DeviceBuffer:
    """Per-device state, fully isolated from other devices."""

    raw_values: list[list[float]] = field(default_factory=list)
    last_timestamp: pd.Timestamp | None = None
    tracker: EndpointEventTracker | None = None
    invalid_input_count: int = 0
    gap_reset_count: int = 0
    windows_scored: int = 0


@dataclass
class Layer2Output:
    """Stable output contract for a future Layer 3 (§7.4 of the directive)."""

    device_id: str
    timestamp: str
    window_start: str | None
    window_end: str | None
    endpoint_timestamp: str | None
    segment_id: str | None
    overall_score: float | None
    feature_errors: dict[str, float] | None
    threshold: float | None
    threshold_status: str
    anomaly_status: str
    inference_status: str
    model_version: str
    threshold_version: str
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "device_id": self.device_id,
            "timestamp": self.timestamp,
            "window_start": self.window_start,
            "window_end": self.window_end,
            "endpoint_timestamp": self.endpoint_timestamp,
            "segment_id": self.segment_id,
            "overall_score": self.overall_score,
            "feature_errors": self.feature_errors,
            "threshold": self.threshold,
            "threshold_status": self.threshold_status,
            "anomaly_status": self.anomaly_status,
            "inference_status": self.inference_status,
            "model_version": self.model_version,
            "threshold_version": self.threshold_version,
            "detail": self.detail,
        }


class Layer2Runtime:
    """Frozen-model inference runtime with buffering, warm-up and health."""

    def __init__(
        self,
        *,
        checkpoint_path: Path | None = None,
        threshold_path: Path | None = None,
        device: str = "cpu",
        verify_hashes: bool = True,
    ) -> None:
        checkpoint_path = checkpoint_path or (C.MODELS_DIR / "lstm_vae_best.pt")
        threshold_path = threshold_path or (C.EVALUATION_DIR / "selected_threshold.json")

        self.checkpoint_path = Path(checkpoint_path)
        self.threshold_path = Path(threshold_path)
        self.device = torch.device(device)
        self.artifacts: dict[str, Any] = {
            "checkpoint": None,
            "scaler": None,
            "threshold": None,
            "errors": [],
        }

        try:
            self.model, checkpoint_payload = load_model_from_checkpoint(self.checkpoint_path, self.device)
            self.checkpoint_sha256 = None
        except Exception as exc:  # noqa: BLE001
            self.model = None
            self.checkpoint_payload = {}
            self.artifacts["errors"].append(f"checkpoint: {exc}")
            self.checkpoint_sha256 = None

        if self.model is not None:
            from .data import sha256_file

            self.checkpoint_sha256 = sha256_file(self.checkpoint_path)
            self.artifacts["checkpoint"] = {
                "path": str(self.checkpoint_path),
                "sha256": self.checkpoint_sha256,
                "architecture": checkpoint_payload.get("architecture"),
                "feature_columns": checkpoint_payload.get("feature_columns"),
            }
            metadata_path = C.MODELS_DIR / "model_metadata.json"
            if verify_hashes and metadata_path.exists():
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                if metadata.get("checkpoint", {}).get("sha256") != self.checkpoint_sha256:
                    self.artifacts["errors"].append("checkpoint hash mismatch against model_metadata.json")

        try:
            self.scaler = load_scaler()
            self.artifacts["scaler"] = {
                "path": str(C.SCALER_JSON),
                "feature_order": self.scaler.get("feature_order"),
                "fitted_on": self.scaler.get("fitted_on"),
            }
        except Exception as exc:  # noqa: BLE001
            self.scaler = None
            self.artifacts["errors"].append(f"scaler: {exc}")

        try:
            self.threshold_config = json.loads(self.threshold_path.read_text(encoding="utf-8"))
            self.threshold_value = float(self.threshold_config["threshold_value"])
            self.policy = EventPolicy(
                entry_threshold=self.threshold_value,
                exit_ratio=float(self.threshold_config["event_policy"]["exit_ratio"]),
                n_enter=int(self.threshold_config["event_policy"]["n_enter"]),
                n_exit=int(self.threshold_config["event_policy"]["n_exit"]),
            )
            self.artifacts["threshold"] = {
                "path": str(self.threshold_path),
                "method": self.threshold_config["threshold_method"],
                "value": self.threshold_value,
                "status": self.threshold_config["threshold_status"],
                "version": self.threshold_config["configuration_version"],
            }
        except Exception as exc:  # noqa: BLE001
            self.threshold_config = None
            self.threshold_value = None
            self.policy = None
            self.artifacts["errors"].append(f"threshold: {exc}")

        self.model_version = (
            f"{MODEL_VERSION_TAG}/{(checkpoint_payload or {}).get('configuration', 'unknown')}"
            if self.model is not None
            else MODEL_VERSION_TAG
        )
        self.threshold_version = (
            self.threshold_config.get("configuration_version", "unknown")
            if self.threshold_config
            else "unknown"
        )
        self.buffers: dict[str, DeviceBuffer] = {}

    # ------------------------------------------------------------------
    @property
    def ready(self) -> bool:
        return self.model is not None and self.scaler is not None and self.policy is not None

    def _buffer(self, device_id: str) -> DeviceBuffer:
        buffer = self.buffers.get(device_id)
        if buffer is None:
            buffer = DeviceBuffer(
                tracker=EndpointEventTracker(
                    self.policy,
                    event_prefix="L2",
                    model_version=self.model_version,
                    threshold_config_version=self.threshold_version,
                )
                if self.policy
                else None,
            )
            self.buffers[device_id] = buffer
        return buffer

    # ------------------------------------------------------------------
    def _validate_values(self, values: dict[str, Any]) -> tuple[list[float] | None, str | None]:
        if not isinstance(values, dict):
            return None, "values must be a mapping of feature names to numbers"
        parsed: list[float] = []
        for feature in C.FEATURE_COLUMNS:
            value = values.get(feature)
            if value is None:
                return None, f"missing feature {feature}"
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return None, f"feature {feature} must be a number"
            number = float(value)
            if not math.isfinite(number):
                return None, f"feature {feature} is not finite"
            parsed.append(number)
        return parsed, None

    def feed_reading(
        self,
        device_id: str,
        timestamp: str,
        values: dict[str, Any],
    ) -> Layer2Output:
        """Process one raw reading for one device (§7 of the directive)."""

        timestamp_text = str(timestamp)
        output = Layer2Output(
            device_id=device_id,
            timestamp=timestamp_text,
            window_start=None,
            window_end=None,
            endpoint_timestamp=None,
            segment_id=None,
            overall_score=None,
            feature_errors=None,
            threshold=self.threshold_value if self.ready else None,
            threshold_status=self.threshold_config.get("threshold_status", "unknown")
            if self.threshold_config
            else "unavailable",
            anomaly_status=ANOMALY_UNAVAILABLE,
            inference_status=INFERENCE_UNAVAILABLE,
            model_version=self.model_version,
            threshold_version=self.threshold_version,
        )

        if not self.ready:
            output.detail["reason"] = "; ".join(self.artifacts["errors"]) or "artifacts unavailable"
            return output

        parsed, error = self._validate_values(values)
        buffer = self._buffer(device_id)
        if parsed is None:
            buffer.invalid_input_count += 1
            # Invalid input never enters the buffer and never produces a score.
            output.inference_status = INFERENCE_INVALID_INPUT
            output.detail["reason"] = error
            return output

        try:
            current_ts = pd.Timestamp(timestamp_text)
        except ValueError as exc:
            buffer.invalid_input_count += 1
            output.inference_status = INFERENCE_INVALID_INPUT
            output.detail["reason"] = f"invalid timestamp: {exc}"
            return output

        # Gap handling: any break of the 15-minute cadence clears the buffer and
        # resets the event tracker; Layer 1 is unaffected (no interaction).
        if buffer.last_timestamp is not None and (
            current_ts - buffer.last_timestamp
        ) != pd.Timedelta(minutes=C.SAMPLING_INTERVAL_MINUTES):
            buffer.gap_reset_count += 1
            buffer.raw_values.clear()
            if buffer.tracker is not None:
                buffer.tracker.reset()

        buffer.raw_values.append(parsed)
        buffer.last_timestamp = current_ts

        if len(buffer.raw_values) < C.WINDOW_LENGTH:
            output.inference_status = INFERENCE_WARMING_UP
            output.detail["buffer_level"] = len(buffer.raw_values)
            output.detail["required_window"] = C.WINDOW_LENGTH
            output.detail["readiness"] = STATUS_WARMING_UP
            return output

        window_raw = np.asarray(buffer.raw_values[-C.WINDOW_LENGTH :], dtype=np.float32)
        means = np.asarray(self.scaler["mean"], dtype=np.float32)
        stds = np.asarray(self.scaler["scale"], dtype=np.float32)
        window_scaled = ((window_raw - means) / stds).astype(np.float32)

        window_tensor = torch.from_numpy(np.ascontiguousarray(window_scaled)).unsqueeze(0).to(self.device)
        with torch.no_grad():
            reconstructed, _, _ = self.model(window_tensor, sample=False)
        reconstructed = reconstructed.cpu().numpy()[0]

        squared_error = (window_scaled.astype(np.float64) - reconstructed.astype(np.float64)) ** 2
        overall_score = float(squared_error.mean())
        feature_errors = {
            feature: float(squared_error[:, index].mean())
            for index, feature in enumerate(C.FEATURE_COLUMNS)
        }
        buffer.windows_scored += 1

        endpoint_ts = current_ts
        window_start_ts = endpoint_ts - pd.Timedelta(
            minutes=C.SAMPLING_INTERVAL_MINUTES * (C.WINDOW_LENGTH - 1)
        )
        tracker_decision = buffer.tracker.update(endpoint_ts, overall_score)

        anomaly_status = {
            "normal": ANOMALY_NORMAL,
            "pending_exceedance": ANOMALY_EXCEEDANCE,
            "event_exceedance": ANOMALY_EVENT_ACTIVE,
            "event_hysteresis": ANOMALY_EVENT_ACTIVE,
            "exit_counting": ANOMALY_EVENT_ACTIVE,
            "invalid_score": ANOMALY_UNAVAILABLE,
        }.get(tracker_decision["event_state"], ANOMALY_NORMAL)

        output.window_start = window_start_ts.isoformat()
        output.window_end = endpoint_ts.isoformat()
        output.endpoint_timestamp = endpoint_ts.isoformat()
        output.segment_id = f"{device_id}-buffer"
        output.overall_score = overall_score
        output.feature_errors = feature_errors
        output.inference_status = INFERENCE_OK
        output.anomaly_status = anomaly_status
        output.detail = {
            "buffer_level": len(buffer.raw_values),
            "readiness": STATUS_READY,
            "event_state": tracker_decision["event_state"],
            "event_id": tracker_decision["event_id"],
            "exceeds_entry": tracker_decision["exceeds_entry"],
        }
        if tracker_decision.get("event_confirmed"):
            output.detail["event_confirmed"] = tracker_decision["event_confirmed"]
        if tracker_decision.get("event_closed"):
            output.detail["event_closed"] = tracker_decision["event_closed"]
        return output

    # ------------------------------------------------------------------
    def health(self) -> dict[str, Any]:
        devices = {}
        for device_id, buffer in self.buffers.items():
            devices[device_id] = {
                "readiness": STATUS_READY
                if len(buffer.raw_values) >= C.WINDOW_LENGTH
                else STATUS_WARMING_UP,
                "buffer_level": len(buffer.raw_values),
                "windows_scored": buffer.windows_scored,
                "invalid_input_count": buffer.invalid_input_count,
                "gap_reset_count": buffer.gap_reset_count,
                "confirmed_events": len(buffer.tracker.confirmed_events)
                if buffer.tracker
                else 0,
            }
        overall = STATUS_READY if self.ready else STATUS_UNAVAILABLE
        if self.ready and self.artifacts["errors"]:
            overall = STATUS_DEGRADED
        return {
            "status": overall,
            "model_version": self.model_version,
            "threshold_version": self.threshold_version,
            "threshold_status": self.threshold_config.get("threshold_status")
            if self.threshold_config
            else "unavailable",
            "window_size": C.WINDOW_LENGTH,
            "sampling_interval_minutes": C.SAMPLING_INTERVAL_MINUTES,
            "artifact_errors": self.artifacts["errors"],
            "devices": devices,
        }

