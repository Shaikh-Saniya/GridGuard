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
        }

    weights = cfg.health["weights"]
    factors = cfg.health["severity_factors"]
    levels = {item["rule_id"]: item.get("level") for item in rule_results}
    if len(rule_results) == 7 and all(levels.get(f"R{i}") == "Critical" for i in range(1, 8)):
        return {
            "score": 0.0,
            "band": "Critical",
            "status": "OK",
            "provisional": False,
            "highest_active_severity": "Critical",
            "breakdown": {f"R{i}": {"weight": weights[f"R{i}"], "level": "Critical", "deduction": weights[f"R{i}"]} for i in range(1, 8)},
        }
    effective_r1_weight = 0.0
    if levels.get("R2") not in ("Warning", "Critical"):
        effective_r1_weight = weights["R1"]

    breakdown = {}
    score = 100.0
    for item in rule_results:
        rule_id = item["rule_id"]
        level = item.get("level")
        weight = effective_r1_weight if rule_id == "R1" else weights[rule_id]
        deduction = weight * factors.get(level or "Normal", 0.0)
        breakdown[rule_id] = {
            "weight": weight,
            "level": level,
            "deduction": deduction,
        }
        score -= deduction
    score = max(0.0, min(100.0, score))

    has_unavailable = any(item.get("status") in ("SKIPPED", "UNAVAILABLE") for item in rule_results)
    highest = None
    for level in ("Critical", "Warning", "Normal"):
        if any(item.get("level") == level for item in rule_results):
            highest = level if level != "Normal" else "Normal"
            if level == "Normal":
                highest = None
            break

    return {
        "score": round(score, 2),
        "band": health_band(score),
        "status": "PROVISIONAL" if has_unavailable else "OK",
        "provisional": has_unavailable,
        "highest_active_severity": highest,
        "breakdown": breakdown,
    }
