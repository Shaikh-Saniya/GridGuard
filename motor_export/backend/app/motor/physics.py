from __future__ import annotations

import math
from collections.abc import Iterable


def expected_steady_temp(t_amb: float, r_th: float, power_W: float) -> float:
    return t_amb + r_th * power_W


def expected_transient_temp(
    t_amb: float,
    r_th: float,
    r_w: float,
    current_mA: float,
    tau_s: float,
    elapsed_s: float,
) -> float:
    current_A = current_mA / 1000.0
    return t_amb + r_th * r_w * (current_A ** 2) * (1.0 - math.exp(-max(0.0, elapsed_s) / tau_s))


def calculate_residual(t_motor: float, t_expected: float) -> float:
    return t_motor - t_expected


def update_ewma(residual_K: float, previous_ewma: float | None, lam: float) -> float:
    if previous_ewma is None:
        return residual_K
    return lam * residual_K + (1.0 - lam) * previous_ewma


def residual_sigma(samples: Iterable[float]) -> float:
    values = list(samples)
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    return math.sqrt(variance)


def update_cusum(
    residual_K: float,
    previous_pos: float,
    previous_neg: float,
    k: float,
) -> tuple[float, float]:
    cusum_pos = max(0.0, previous_pos + (residual_K - k))
    cusum_neg = max(0.0, previous_neg + (-residual_K - k))
    return cusum_pos, cusum_neg
