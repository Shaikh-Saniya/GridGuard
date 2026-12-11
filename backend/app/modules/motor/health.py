def health_band(score: float) -> str:
    if score >= 85:
        return "Healthy"
    if score >= 70:
        return "Good"
    if score >= 50:
        return "Degraded"
    if score >= 25:
        return "Poor"
    return "Critical"


def calculate_health(rule_results: list[dict], cfg, protective_trip: bool = False) -> dict:
    if protective_trip:
        return {
            "score": 0.0,
            "band": "Critical",
            "status": "PROTECTIVE_TRIP",
            "provisional": False,
            "highest_active_severity": "Critical",
            "breakdown": {},
            "total_deduction": 100.0,
        }

    weights = cfg.health["weights"]
    factors = cfg.health["severity_factors"]
    rule_names = {
        "R1": "Ambient temperature",
        "R2": "High load + ambient temperature",
        "R3": "Temperature rise rate",
        "R4": "Excess thermal residual",
        "R5": "Slow cooling",
        "R6": "Abnormal thermal cycles",
        "R7": "Cumulative thermal stress",
    }

    breakdown = {}
    total_deduction = 0.0
    score = 100.0
    for item in rule_results:
        rule_id = item["rule_id"]
        level = item.get("level")
        weight = weights[rule_id]
        severity = level if level in ("Normal", "Warning", "Critical") else "Normal"
        multiplier = factors.get(severity, 0.0)
        deduction = round(weight * multiplier, 2)
        total_deduction += deduction
        breakdown[rule_id] = {
            "rule_id": rule_id,
            "rule_name": rule_names.get(rule_id),
            "weight": weight,
            "level": level,
            "severity": level,
            "severity_multiplier": multiplier,
            "deduction": deduction,
        }
        score -= deduction

    score = round(max(0.0, min(100.0, score)), 2)
    total_deduction = round(total_deduction, 2)
    has_unavailable = any(item.get("status") in ("SKIPPED", "UNAVAILABLE") for item in rule_results)
    highest = None
    for severity in ("Critical", "Warning", "Normal"):
        if any(item.get("level") == severity for item in rule_results):
            highest = None if severity == "Normal" else severity
            break

    return {
        "score": score,
        "band": health_band(score),
        "status": "PROVISIONAL" if has_unavailable else "OK",
        "provisional": has_unavailable,
        "highest_active_severity": highest,
        "breakdown": breakdown,
        "total_deduction": total_deduction,
    }
