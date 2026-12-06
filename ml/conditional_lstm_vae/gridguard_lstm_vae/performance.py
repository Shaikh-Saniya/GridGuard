"""Inference and computational performance benchmark (Phase 4 §4.11).

Offline benchmark on the available hardware. The project samples every
15 minutes, so latency is reported in that context; a small offline benchmark
does not establish real-time deployment performance.
"""

from __future__ import annotations

import time
import tracemalloc
from typing import Any

import numpy as np
import torch

from . import config as C
from .data import load_split_windows
from .model import load_model_from_checkpoint


def measure_performance(checkpoint_path, device) -> dict[str, Any]:
    load_started = time.perf_counter()
    model, _ = load_model_from_checkpoint(checkpoint_path, device)
    load_seconds = time.perf_counter() - load_started

    windows, _ = load_split_windows("test")
    single = torch.from_numpy(np.ascontiguousarray(windows[:1], dtype=np.float32)).to(device)

    # Warm-up inference (excluded from timing).
    with torch.no_grad():
        model(single, sample=False)

    repetitions = 200
    single_times = []
    with torch.no_grad():
        for _ in range(repetitions):
            started = time.perf_counter()
            model(single, sample=False)
            single_times.append(time.perf_counter() - started)

    batch = torch.from_numpy(np.ascontiguousarray(windows, dtype=np.float32)).to(device)
    tracemalloc.start()
    batch_started = time.perf_counter()
    with torch.no_grad():
        model(batch, sample=False)
    batch_seconds = time.perf_counter() - batch_started
    _, peak_memory_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    return {
        "device": str(device),
        "torch_version": torch.__version__,
        "torch_num_threads": int(torch.get_num_threads()),
        "model_load_seconds": float(load_seconds),
        "single_window_inference": {
            "repetitions": repetitions,
            "mean_seconds": float(np.mean(single_times)),
            "median_seconds": float(np.median(single_times)),
            "p95_seconds": float(np.percentile(single_times, 95)),
            "max_seconds": float(np.max(single_times)),
        },
        "batch_inference": {
            "windows": int(len(windows)),
            "seconds": float(batch_seconds),
            "windows_per_second": float(len(windows) / batch_seconds) if batch_seconds else None,
            "peak_traced_memory_mib": float(peak_memory_bytes / (1024 * 1024)),
        },
        "context": {
            "sampling_interval_minutes": C.SAMPLING_INTERVAL_MINUTES,
            "note": (
                "Offline benchmark on the development machine. The pipeline samples "
                "every 15 minutes; single-window latency is orders of magnitude below "
                "that interval, but this does not establish real-time deployment "
                "performance."
            ),
        },
    }
