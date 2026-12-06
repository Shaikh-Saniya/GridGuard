from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass
class ProtectiveResult:
    latched: bool
    alarm: bool
    trip_rule: str | None
    reason: str | None
    casing_count: int = 0
    current_count: int = 0
    newly_latched: bool = False
    trigger_value: float | None = None
    threshold: float | None = None
    below_all_thresholds: bool = False


def evaluate_protective(
    t_motor: float | None,
    current_mA: float | None,
    valid_sensor_count: int,
    casing_count: int,
    current_count: int,
    cfg,
    *,
    already_latched: bool = False,
    latched_rule: str | None = None,
) -> ProtectiveResult:
    """Evaluate consecutive protective-trip thresholds and maintain latch state."""
    prot = cfg.protective
    rated = float(cfg.motor["rated_current_mA"])
    casing_limit = float(prot["casing_trip_C"])
    current_limit_fraction = float(prot["current_trip_fraction_of_rated"])
    current_limit_mA = current_limit_fraction * rated

    casing_valid = t_motor is not None
    current_valid = current_mA is not None

    casing_exceeded = casing_valid and float(t_motor) >= casing_limit
    current_exceeded = current_valid and (float(current_mA) / rated) >= current_limit_fraction

    next_casing_count = casing_count + 1 if casing_exceeded else 0
    next_current_count = current_count + 1 if current_exceeded else 0
    below_all = (
        valid_sensor_count >= 3
        and casing_valid
        and current_valid
        and not casing_exceeded
        and not current_exceeded
    )

    if already_latched and prot.get("latch_until_reset", True):
        return ProtectiveResult(
            latched=True,
            alarm=True,
            trip_rule=latched_rule,
            reason=f"{latched_rule}_TRIP_LATCHED" if latched_rule else "PROTECTIVE_TRIP_LATCHED",
            casing_count=next_casing_count,
            current_count=next_current_count,
            newly_latched=False,
            below_all_thresholds=below_all,
        )

    if valid_sensor_count >= 3 and next_casing_count >= int(prot["casing_trip_consecutive"]):
        return ProtectiveResult(
            latched=True,
            alarm=True,
            trip_rule="CASING",
            reason="CASING_TRIP",
            casing_count=next_casing_count,
            current_count=next_current_count,
            newly_latched=True,
            trigger_value=float(t_motor) if t_motor is not None else None,
            threshold=casing_limit,
            below_all_thresholds=False,
        )

    if valid_sensor_count >= 3 and next_current_count >= int(prot["current_trip_consecutive"]):
        return ProtectiveResult(
            latched=True,
            alarm=True,
            trip_rule="CURRENT",
            reason="CURRENT_TRIP",
            casing_count=next_casing_count,
            current_count=next_current_count,
            newly_latched=True,
            trigger_value=float(current_mA) if current_mA is not None else None,
            threshold=current_limit_mA,
            below_all_thresholds=False,
        )

    return ProtectiveResult(
        latched=False,
        alarm=False,
        trip_rule=None,
        reason=None,
        casing_count=next_casing_count,
        current_count=next_current_count,
        newly_latched=False,
        below_all_thresholds=below_all,
    )


def can_reset_protective_trip(
    runtime,
    now: datetime,
    cfg,
    valid_sensor_count: int | None = None,
) -> tuple[bool, str]:
    """Verify safe recovery conditions before clearing a latched software protective trip."""
    if not runtime.protective_trip_latched:
        return True, "No protective trip latched"

    required_clear_s = float(cfg.protective["reset_requires_below_for_s"])
    if valid_sensor_count is not None and valid_sensor_count < 3:
        return (
            False,
            f"Cannot reset: at least 3 valid sensors required (currently {valid_sensor_count}/5)",
        )
    if runtime.protective_clear_since is None:
        return (
            False,
            "Cannot reset: conditions are not currently confirmed below trip thresholds",
        )
    elapsed_clear = (now - runtime.protective_clear_since).total_seconds()
    if elapsed_clear < required_clear_s:
        remaining = round(required_clear_s - elapsed_clear, 1)
        return (
            False,
            f"Cannot reset: conditions must stay below trip thresholds for {required_clear_s:.0f}s ({remaining}s remaining)",
        )
    return True, "Safe reset conditions satisfied"
