"""Independent presentation deductions for transformer R1-R7 rules.

These values must never participate in physical detection, model scoring,
incident severity, or any combined/total health calculation.
"""

from __future__ import annotations

from typing import Final


RULE_DEDUCTIONS: Final[dict[str, dict[str, object]]] = {
    "R1": {"name": "High Ambient Temperature", "warning": 40, "critical": 65},
    "R2": {"name": "High Load + High Ambient", "warning": 45, "critical": 70},
    "R3": {"name": "Abnormal Temperature Rise", "warning": 50, "critical": 80},
    "R4": {"name": "Excessive Motor Temperature", "warning": 45, "critical": 75},
    "R5": {"name": "Slow Cooling", "warning": 25, "critical": 45},
    "R6": {"name": "Abnormal Thermal Cycles", "warning": 20, "critical": 35},
    "R7": {"name": "Cumulative Thermal Stress", "warning": 30, "critical": 55},
}


def get_deduction(
    rule_id: str,
    status: str,
    last_valid_deduction: int | None = None,
) -> int:
    """Return one rule's configured presentation deduction.

    STALE retains a caller-supplied last valid deduction. UNAVAILABLE and NORMAL
    do not invent a new deduction.
    """

    if rule_id not in RULE_DEDUCTIONS:
        raise KeyError(f"Unknown rule ID: {rule_id}")

    normalized = status.upper()
    if normalized == "NORMAL":
        return 0
    if normalized == "WARNING":
        return int(RULE_DEDUCTIONS[rule_id]["warning"])
    if normalized == "CRITICAL":
        return int(RULE_DEDUCTIONS[rule_id]["critical"])
    if normalized == "STALE":
        if last_valid_deduction is None:
            return 0
        if not isinstance(last_valid_deduction, int):
            raise TypeError("last_valid_deduction must be an integer")
        return last_valid_deduction
    if normalized == "UNAVAILABLE":
        return 0
    raise ValueError(f"Unknown status: {status}")
