from app.motor.config import load_motor_config
from app.motor.rules.types import RuleResult


def evaluate_r6(cycle_count, source, cfg=None):
    cfg = cfg or load_motor_config()
    rule_cfg = cfg.rules["R6"]
    if cycle_count is None:
        return RuleResult(
            "R6",
            "UNAVAILABLE",
            None,
            None,
            None,
            "cycle count unavailable",
            "INVALID_INPUT",
            ["ds18b20", "timestamps", "motor_state"],
            source,
        )
    if cycle_count >= rule_cfg["crit_count"]:
        level = "Critical"
        threshold = float(rule_cfg["crit_count"])
    elif cycle_count >= rule_cfg["warn_count"]:
        level = "Warning"
        threshold = float(rule_cfg["warn_count"])
    else:
        level = "Normal"
        threshold = None
    return RuleResult(
        "R6",
        "TRIGGERED" if level != "Normal" else "OK",
        level,
        float(cycle_count),
        threshold,
        f"abnormal thermal cycles detected ({int(cycle_count)})"
        if level != "Normal"
        else "abnormal cycle count within bounds",
        "THRESHOLD" if level != "Normal" else "OK",
        ["ds18b20", "timestamps", "motor_state"],
        source,
    )
