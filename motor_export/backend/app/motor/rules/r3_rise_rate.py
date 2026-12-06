from app.motor.config import load_motor_config
from app.motor.rules.types import RuleResult


def evaluate_r3(rise_rate, source, cfg=None):
    cfg = cfg or load_motor_config()
    rule_cfg = cfg.rules["R3"]
    if rise_rate is None:
        return RuleResult(
            "R3",
            "SKIPPED",
            None,
            None,
            None,
            "rise rate unavailable (collecting window samples)",
            "COLD_START",
            ["ds18b20"],
            source,
        )
    if rise_rate >= rule_cfg["crit_C_per_min"]:
        level = "Critical"
        threshold = rule_cfg["crit_C_per_min"]
    elif rise_rate >= rule_cfg["warn_C_per_min"]:
        level = "Warning"
        threshold = rule_cfg["warn_C_per_min"]
    else:
        level = "Normal"
        threshold = None
    return RuleResult(
        "R3",
        "TRIGGERED" if level != "Normal" else "OK",
        level,
        rise_rate,
        threshold,
        f"abnormal rise rate ({rise_rate:.2f} C/min)" if level != "Normal" else "rise rate within bounds",
        "THRESHOLD" if level != "Normal" else "OK",
        ["ds18b20"],
        source,
    )
