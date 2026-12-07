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
