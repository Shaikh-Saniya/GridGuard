"""Adapter for the frozen 5-feature PyTorch LSTM-VAE (Layer 2Runtime)."""

from __future__ import annotations

import sys
import threading
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
_ML_PKG_ROOT = _REPO_ROOT / "ml" / "conditional_lstm_vae"
if str(_ML_PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(_ML_PKG_ROOT))
_RUNTIME_LOCK = threading.RLock()


@lru_cache(maxsize=1)
def get_frozen_layer2_runtime():
    """Load the frozen 5-feature Layer2Runtime once per process."""
    from gridguard_lstm_vae.layer2_runtime import Layer2Runtime

    return Layer2Runtime()


def evaluate_frozen_layer2(
    *,
    device_id: str,
    timestamp: datetime,
    ati: float | None,
    oti: float | None,
    current_agg: float | None,
    voltage_agg: float | None,
    oti_ati_diff: float | None = None,
    derive_difference: bool = True,
) -> dict[str, Any]:
    """Run one observation through the frozen 5-feature Layer2Runtime."""
    try:
        runtime = get_frozen_layer2_runtime()
    except Exception as exc:
        return {
            "layer2_available": False,
            "inference_status": "unavailable",
            "anomaly_status": "unavailable",
            "overall_score": None,
            "threshold": None,
            "model_version": "phase2_selected",
            "error": str(exc),
        }

    ts = timestamp
    difference = (
        float(oti) - float(ati)
        if derive_difference and oti is not None and ati is not None
        else oti_ati_diff
    )
    values = {
        "ATI": ati,
        "OTI": oti,
        "OTI_ATI_DIFF": difference,
        "CURRENT_AGG": current_agg,
        "VOLTAGE_AGG": voltage_agg,
    }
    with _RUNTIME_LOCK:
        out = runtime.feed_reading(device_id=device_id, timestamp=ts, values=values)
    return out.to_dict()


def reset_frozen_layer2_device(device_id: str) -> None:
    """Clear one device buffer before rebuilding its state from persisted replay events."""
    with _RUNTIME_LOCK:
        runtime = get_frozen_layer2_runtime()
        runtime.buffers.pop(device_id, None)


@lru_cache(maxsize=1)
def _reference_window():
    """Last 95 readings of the approved normal baseline (cold-start context)."""
    import csv
    import json

    import numpy as np

    from gridguard_lstm_vae import config as C

    normal_cases_path = _REPO_ROOT / "baseline_precheck" / "normal_cases.json"
    payload = json.loads(normal_cases_path.read_text(encoding="utf-8"))
    cases = payload.get("cases") or []
    case = next((item for item in cases if item.get("case_id") == "CASE-01"), cases[0])
    partition = str(case["source_partition"])
    model_ready = (
        _ML_PKG_ROOT
        / "layer2"
        / "gridguard_layer2"
        / "backend"
        / "data"
        / "processed"
        / "model_ready"
    )
    start = str(case["source_start"])
    end = str(case["source_end"])
    rows: list[list[float]] = []
    with open(model_ready / f"{partition}.csv", "r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            timestamp = str(row.get("DeviceTimeStamp") or "")
            if start <= timestamp <= end:
                rows.append([float(row[column]) for column in C.FEATURE_COLUMNS])
    return np.asarray(rows[-95:], dtype=np.float32)


def evaluate_frozen_layer2_bootstrap(
    *,
    ati: float | None,
    oti: float | None,
    current_agg: float | None,
    voltage_agg: float | None,
    oti_ati_diff: float | None = None,
) -> dict[str, Any]:
    """Score one reading with the frozen model using the approved normal window as context.

    This is a cold-start estimate only. It never changes the frozen checkpoint,
    scaler or threshold, and it is used solely while the stateful runtime is
    still warming up (fewer than 96 readings for the device).
    """
    try:
        import numpy as np
        import torch

        from gridguard_lstm_vae import config as C

        runtime = get_frozen_layer2_runtime()
        if not runtime.ready:
            return {"overall_score": None, "inference_status": "unavailable", "layer2_available": False}

        difference = (
            float(oti) - float(ati)
            if oti is not None and ati is not None
            else oti_ati_diff
        )
        current = np.asarray(
            [ati, oti, difference, current_agg, voltage_agg], dtype=np.float32
        )
        reference = _reference_window()
        window = np.vstack([reference, current[None, :]])
        means = np.asarray(runtime.scaler["mean"], dtype=np.float32)
        stds = np.asarray(runtime.scaler["scale"], dtype=np.float32)
        scaled = ((window - means) / stds).astype(np.float32)
        with _RUNTIME_LOCK:
            tensor = torch.from_numpy(np.ascontiguousarray(scaled)).unsqueeze(0).to(runtime.device)
            with torch.no_grad():
                reconstructed, _, _ = runtime.model(tensor, sample=False)
        reconstructed = reconstructed.cpu().numpy()[0]
        squared_error = (scaled.astype(np.float64) - reconstructed.astype(np.float64)) ** 2
        score = float(squared_error.mean())
        feature_errors = {
            feature: float(squared_error[:, index].mean())
            for index, feature in enumerate(C.FEATURE_COLUMNS)
        }
        threshold = float(runtime.threshold_value)
        return {
            "overall_score": score,
            "feature_errors": feature_errors,
            "threshold": threshold,
            "inference_status": "ok",
            "anomaly_status": (
                "exceedance_pending_confirmation" if score > threshold else "normal"
            ),
            "layer2_available": True,
            "model_version": runtime.model_version,
            "threshold_version": runtime.threshold_version,
            "detail": {"bootstrap": True, "reference_rows": int(reference.shape[0])},
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "overall_score": None,
            "inference_status": "unavailable",
            "layer2_available": False,
            "error": str(exc),
        }
