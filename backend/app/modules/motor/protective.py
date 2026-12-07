from dataclasses import dataclass


@dataclass
class ProtectiveResult:
    latched: bool
    alarm: bool
    trip_rule: str | None
    reason: str | None
    casing_count: int = 0
    current_count: int = 0


def evaluate_protective(
    t_motor: float | None,
    current_mA: float | None,
    valid_sensor_count: int,
    casing_count: int,
    current_count: int,
    cfg,
    latched: bool = False,
    latched_rule: str | None = None,
) -> ProtectiveResult:
    if latched:
        return ProtectiveResult(True, True, latched_rule, "PROTECTIVE_TRIP_LATCHED", casing_count, current_count)

    casing_valid = t_motor is not None
    casing_count = casing_count + 1 if casing_valid and t_motor >= cfg.protective["casing_trip_C"] else 0
    current_valid = current_mA is not None
    rated = cfg.motor["rated_current_mA"]
    current_count = (
        current_count + 1
        if current_valid and current_mA / rated >= cfg.protective["current_trip_fraction_of_rated"]
        else 0
    )
    if valid_sensor_count >= 3 and casing_count >= cfg.protective["casing_trip_consecutive"]:
        return ProtectiveResult(True, True, "CASING", "CASING_TRIP", casing_count, current_count)
    if valid_sensor_count >= 3 and current_count >= cfg.protective["current_trip_consecutive"]:
        return ProtectiveResult(True, True, "CURRENT", "CURRENT_TRIP", casing_count, current_count)
    return ProtectiveResult(False, False, None, None, casing_count, current_count)
