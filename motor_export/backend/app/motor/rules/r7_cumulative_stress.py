from app.motor.config import load_motor_config
from app.motor.rules.types import RuleResult


def evaluate_r7(degree_minutes, source, cfg=None):
    cfg = cfg or load_motor_config()
    rule_cfg = cfg.rules["R7"]
    if degree_minutes is None:
        return RuleResult(
            "R7",
            "UNAVAILABLE",
            None,
            None,
            None,
            "degree-minutes unavailable",
            "INVALID_INPUT",
            ["ds18b20", "timestamps"],
            source,
        )
    if degree_minutes >= rule_cfg["crit_degree_minutes"]:
        level = "Critical"
        threshold = rule_cfg["crit_degree_minutes"]
    elif degree_minutes >= rule_cfg["warn_degree_minutes"]:
        level = "Warning"
        threshold = rule_cfg["warn_degree_minutes"]
    else:
        level = "Normal"
        threshold = None
    return RuleResult(
        "R7",
        "TRIGGERED" if level != "Normal" else "OK",
        level,
        degree_minutes,
        threshold,
        f"cumulative thermal stress ({degree_minutes:.1f} deg-min)"
        if level != "Normal"
        else "degree-minutes within bounds",
        "THRESHOLD" if level != "Normal" else "OK",
        ["ds18b20", "timestamps"],
        source,
    )
