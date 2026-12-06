from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class MotorConfig:
    motor: dict[str, Any]
    electrical_profiles: dict[str, Any]
    iot: dict[str, Any]
    validity: dict[str, Any]
    state_machine: dict[str, Any]
    features: dict[str, Any]
    physics: dict[str, Any]
    baseline: dict[str, Any]
    rules: dict[str, Any]
    health: dict[str, Any]
    protective: dict[str, Any]
    alerting: dict[str, Any]
    dummy_feed: dict[str, Any]

    def redacted_dict(self) -> dict[str, Any]:
        return {
            "motor": self.motor,
            "electrical_profiles": self.electrical_profiles,
            "iot": self.iot,
            "validity": self.validity,
            "state_machine": self.state_machine,
            "features": self.features,
            "physics": self.physics,
            "baseline": self.baseline,
            "rules": self.rules,
            "health": self.health,
            "protective": self.protective,
            "alerting": self.alerting,
            "dummy_feed": self.dummy_feed,
        }


def load_motor_config(path: str | Path | None = None) -> MotorConfig:
    config_path = Path(path) if path else Path(__file__).with_name("motor_config.yaml")
    with config_path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    if not isinstance(raw, dict):
        raise ValueError("motor_config.yaml must contain a mapping")

    required = (
        "motor",
        "electrical_profiles",
        "iot",
        "validity",
        "state_machine",
        "features",
        "physics",
        "baseline",
        "rules",
        "health",
        "protective",
        "alerting",
        "dummy_feed",
    )
    missing = [key for key in required if key not in raw]
    if missing:
        raise ValueError(f"Missing motor config sections: {', '.join(missing)}")

    state = raw["state_machine"]
    if state["starting_watchdog_s"] <= 0:
        raise ValueError("starting_watchdog_s must be > 0")
    if state["starting_watchdog_s"] < state["starting_min_s"]:
        raise ValueError("starting_watchdog_s must be >= starting_min_s")

    current_range = raw["validity"]["ranges"]["current_mA"]
    spike_delta = raw["validity"]["spike_max_delta_per_s"]["current_mA"]
    if current_range[1] <= spike_delta:
        raise ValueError("current_mA range must allow a detectable in-range spike")

    deductions = raw["health"]["deductions"]
    if set(deductions) != {"R1", "R2", "R3", "R4", "R5", "R6", "R7"}:
        raise ValueError("health.deductions must contain exactly R1 through R7")

    bands = raw["health"]["bands"]
    ordered = ("Healthy", "Warning", "Critical")
    if set(bands) != set(ordered):
        raise ValueError("health.bands must contain Healthy, Warning, and Critical")
    if bands["Healthy"][1] != 100 or bands["Critical"][0] != 20:
        raise ValueError("health bands must cover 20 through 100")

    return MotorConfig(**{key: raw[key] for key in required})


motor_config = load_motor_config()
