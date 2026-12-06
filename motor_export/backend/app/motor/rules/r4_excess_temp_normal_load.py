from app.motor.config import load_motor_config
from app.motor.rules.types import RuleResult


def evaluate_r4(residual_K, normal_load, normal_ambient, source, cfg=None):
    cfg = cfg or load_motor_config()
    rule_cfg = cfg.rules["R4"]
    if residual_K is None:
        return RuleResult(
            "R4",
            "UNAVAILABLE",
            None,
            None,
            None,
            "physics residual unavailable",
            "INVALID_INPUT",
            ["ds18b20", "dht22_temperature", "ina219"],
            source,
        )
    absolute = abs(residual_K)
    if not (normal_load and normal_ambient):
        return RuleResult(
            "R4",
            "OK",
            "Normal",
            absolute,
            None,
            "operating outside nominal load/ambient band; excess-temp check bypassed",
            "OUTSIDE_NOMINAL_BAND",
            ["ds18b20", "dht22_temperature", "ina219"],
            source,
        )
    if absolute >= rule_cfg["residual_crit_K"]:
        level = "Critical"
        threshold = rule_cfg["residual_crit_K"]
    elif absolute >= rule_cfg["residual_warn_K"]:
        level = "Warning"
        threshold = rule_cfg["residual_warn_K"]
    else:
        level = "Normal"
        threshold = None
    return RuleResult(
        "R4",
        "TRIGGERED" if level != "Normal" else "OK",
        level,
        absolute,
        threshold,
        f"excess thermal residual ({absolute:.2f} K) under normal load and ambient"
        if level != "Normal"
        else "residual within bounds",
        "THRESHOLD" if level != "Normal" else "OK",
        ["ds18b20", "dht22_temperature", "ina219"],
        source,
    )
