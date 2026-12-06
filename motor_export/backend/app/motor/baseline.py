from __future__ import annotations

import math
import threading
from collections import deque
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.motor.models.motor_baseline import MotorBaseline


@dataclass
class BaselineStats:
    mean: float
    std: float
    min: float
    max: float
    p50: float
    p95: float
    sample_count: int
    seeded: bool
    source: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "mean": self.mean,
            "std": self.std,
            "min": self.min,
            "max": self.max,
            "p50": self.p50,
            "p95": self.p95,
            "sample_count": self.sample_count,
            "seeded": self.seeded,
            "source": self.source,
        }


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * pct
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)


class BaselineStore:
    """Thread-safe, source-isolated rolling baseline store backed by MotorBaseline persistence."""

    def __init__(self) -> None:
        self._baselines: dict[tuple[str, str, str], BaselineStats] = {}
        self._samples: dict[tuple[str, str, str], deque[float]] = {}
        self._lock = threading.Lock()

    def get(self, motor_id: str, source: str, metric: str, db: Session | None = None) -> BaselineStats | None:
        with self._lock:
            cached = self._baselines.get((motor_id, source, metric))
        if cached is not None:
            return cached
        if db is not None:
            row = (
                db.query(MotorBaseline)
                .filter(
                    MotorBaseline.motor_id == motor_id,
                    MotorBaseline.source == source,
                    MotorBaseline.metric == metric,
                )
                .first()
            )
            if row is not None and row.mean is not None:
                stats = BaselineStats(
                    mean=float(row.mean),
                    std=float(row.std or 0.0),
                    min=float(row.min if row.min is not None else row.mean),
                    max=float(row.max if row.max is not None else row.mean),
                    p50=float(row.p50 if row.p50 is not None else row.mean),
                    p95=float(row.p95 if row.p95 is not None else row.mean),
                    sample_count=int(row.sample_count),
                    seeded=bool(row.seeded),
                    source=source,
                )
                with self._lock:
                    self._baselines[(motor_id, source, metric)] = stats
                return stats
        return None

    def get_ready(self, motor_id: str, source: str, metric: str, cfg, db: Session | None = None) -> BaselineStats | None:
        """Return baseline only when min_samples is reached (never fabricates cold-start LIVE baselines)."""
        b = self.get(motor_id, source, metric, db=db)
        if b is None:
            return None
        if b.sample_count < int(cfg.baseline["min_samples"]):
            return None
        return b

    def put(self, motor_id: str, source: str, metric: str, baseline: BaselineStats, db: Session | None = None) -> None:
        with self._lock:
            self._baselines[(motor_id, source, metric)] = baseline
        if db is not None:
            self._persist_row(motor_id, source, metric, baseline, db)

    def _persist_row(
        self,
        motor_id: str,
        source: str,
        metric: str,
        baseline: BaselineStats,
        db: Session,
    ) -> None:
        row = (
            db.query(MotorBaseline)
            .filter(
                MotorBaseline.motor_id == motor_id,
                MotorBaseline.source == source,
                MotorBaseline.metric == metric,
            )
            .first()
        )
        if row is None:
            row = MotorBaseline(
                motor_id=motor_id,
                source=source,
                metric=metric,
            )
            db.add(row)
        row.mean = baseline.mean
        row.std = baseline.std
        row.min = baseline.min
        row.max = baseline.max
        row.p50 = baseline.p50
        row.p95 = baseline.p95
        row.sample_count = baseline.sample_count
        row.seeded = baseline.seeded

    def observe(
        self,
        motor_id: str,
        source: str,
        metric: str,
        value: float | None,
        cfg,
        db: Session | None = None,
    ) -> BaselineStats | None:
        """Update rolling baseline for valid observations; LIVE/RECORDED remain cold until min_samples."""
        if value is None or not math.isfinite(float(value)):
            return self.get(motor_id, source, metric, db=db)

        window = int(cfg.baseline["rolling_window"])
        key = (motor_id, source, metric)
        with self._lock:
            existing = self._baselines.get(key)
            if existing is not None and existing.seeded and source in ("DUMMY", "SIMULATION"):
                # Keep seeded simulation/dummy baseline stable so fault offsets trigger rules cleanly
                return existing

            buf = self._samples.get(key)
            if buf is None:
                buf = deque(maxlen=window)
                self._samples[key] = buf
            buf.append(float(value))
            vals = list(buf)
            sorted_vals = sorted(vals)
            n = len(vals)
            mean = sum(vals) / n
            variance = sum((v - mean) ** 2 for v in vals) / n if n > 1 else 0.0
            stats = BaselineStats(
                mean=round(mean, 4),
                std=round(math.sqrt(variance), 4),
                min=round(sorted_vals[0], 4),
                max=round(sorted_vals[-1], 4),
                p50=round(_percentile(sorted_vals, 0.50), 4),
                p95=round(_percentile(sorted_vals, 0.95), 4),
                sample_count=n,
                seeded=False,
                source=source,
            )
            self._baselines[key] = stats

        if db is not None:
            self._persist_row(motor_id, source, metric, stats, db)
        return stats

    def seed_dummy(self, motor_id: str, cfg, db: Session | None = None) -> None:
        self.seed_source(motor_id, "DUMMY", cfg, db=db)

    def seed_source(self, motor_id: str, source: str, cfg, db: Session | None = None) -> None:
        if source not in ("DUMMY", "SIMULATION"):
            raise ValueError("Only synthetic DUMMY or SIMULATION sources may be seeded")
        motor = cfg.motor
        physics = cfg.physics
        min_samples = int(cfg.baseline["min_samples"])
        values = {
            "t_amb": (30.0, 2.0),
            "t_motor": (motor["rated_temp_C"], motor["rated_temp_C"] * 0.05),
            "current_mA": (motor["rated_current_mA"] * 0.5, motor["rated_current_mA"] * 0.1),
            "voltage_V": (motor["rated_voltage_V"], 2.0),
            "vibration_count_per_min": (motor["expected_vibration_count_per_min"], 2.0),
            "residual_K": (0.0, 2.0),
            "rise_rate_c_per_min": (0.5, 0.3),
            "tau_s": (physics["tau_s"], physics["tau_s"] * 0.15),
        }
        for metric, (mean, std) in values.items():
            baseline = BaselineStats(
                mean=float(mean),
                std=float(std),
                min=float(mean - std),
                max=float(mean + std),
                p50=float(mean),
                p95=float(mean + 1.645 * std),
                sample_count=min_samples,
                seeded=True,
                source=source,
            )
            self.put(motor_id, source, metric, baseline, db=db)

    def snapshot(self, motor_id: str, source: str, db: Session | None = None) -> dict[str, Any]:
        snap: dict[str, Any] = {}
        with self._lock:
            for (m_id, src, metric), stats in self._baselines.items():
                if m_id == motor_id and src == source:
                    snap[metric] = stats.to_dict()
        if db is not None:
            for row in (
                db.query(MotorBaseline)
                .filter(MotorBaseline.motor_id == motor_id, MotorBaseline.source == source)
                .all()
            ):
                if row.metric not in snap and row.mean is not None:
                    snap[row.metric] = {
                        "mean": row.mean,
                        "std": row.std or 0.0,
                        "min": row.min,
                        "max": row.max,
                        "p50": row.p50,
                        "p95": row.p95,
                        "sample_count": int(row.sample_count),
                        "seeded": bool(row.seeded),
                        "source": source,
                    }
        return snap

    def restore_snapshot(
        self,
        motor_id: str,
        target_source: str,
        snap: dict[str, Any],
        db: Session | None = None,
    ) -> None:
        for metric, data in snap.items():
            stats = BaselineStats(
                mean=float(data["mean"]),
                std=float(data.get("std", 0.0)),
                min=float(data.get("min", data["mean"])),
                max=float(data.get("max", data["mean"])),
                p50=float(data.get("p50", data["mean"])),
                p95=float(data.get("p95", data["mean"])),
                sample_count=int(data.get("sample_count", 0)),
                seeded=bool(data.get("seeded", False)),
                source=target_source,
            )
            self.put(motor_id, target_source, metric, stats, db=db)

    def clear_source(self, motor_id: str, source: str) -> None:
        with self._lock:
            for key in [k for k in self._baselines if k[0] == motor_id and k[1] == source]:
                self._baselines.pop(key, None)
            for key in [k for k in self._samples if k[0] == motor_id and k[1] == source]:
                self._samples.pop(key, None)


baseline_store = BaselineStore()
