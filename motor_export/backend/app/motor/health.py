from __future__ import annotations

_DISCLAIMER = (
    "Diagnostic software health indicator derived from R1–R7 rule deductions; "
    "not a certified electrical safety rating or failure probability."
)


def health_band(score: float) -> str:
    if score >= 80:
        return "Healthy"
    if score >= 50:
        return "Warning"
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
            "explanation": "Protective trip latched; software health score overridden to 0.0 (Critical) until operator acknowledgement and safe reset.",
            "disclaimer": _DISCLAIMER,
        }

    deductions_cfg = cfg.health["deductions"]

    breakdown = {}
    max_deduction = 0.0
    deduction_parts = []
    for item in rule_results:
        rule_id = item["rule_id"]
        level = item.get("level") or "Normal"
        rule_cfg = deductions_cfg.get(rule_id, {})
        warn_ded = float(rule_cfg.get("Warning", 0.0))
        crit_ded = float(rule_cfg.get("Critical", 0.0))
        deduction = float(rule_cfg.get(level, 0.0)) if level in ("Warning", "Critical") else 0.0
        if deduction > max_deduction:
            max_deduction = deduction
        breakdown[rule_id] = {
            "weight": crit_ded,
            "warning_deduction": warn_ded,
            "critical_deduction": crit_ded,
            "level": level,
            "deduction": deduction,
            "suppressed_by_r2": False,
        }
        if deduction > 0:
            deduction_parts.append(f"{rule_id} ({level}: -{deduction:.0f})")

    for info in breakdown.values():
        info["applied"] = bool(max_deduction > 0 and info["deduction"] == max_deduction)

    score = max(20.0, min(100.0, 100.0 - max_deduction))

    unavailable_rules = [
        item["rule_id"]
        for item in rule_results
        if item.get("status") in ("SKIPPED", "UNAVAILABLE")
    ]
    has_unavailable = len(unavailable_rules) > 0

    highest = None
    for level in ("Critical", "Warning"):
        if any(item.get("level") == level for item in rule_results):
            highest = level
            break

    if max_deduction > 0:
        explanation = f"Max deduction from 100: -{max_deduction:.0f} (active: {', '.join(deduction_parts)})."
    else:
        explanation = "No active rule deductions."
    if has_unavailable:
        explanation += f" Provisional: {', '.join(unavailable_rules)} skipped or unavailable."

    return {
        "score": round(score, 2),
        "band": health_band(score),
        "status": "PROVISIONAL" if has_unavailable else "OK",
        "provisional": has_unavailable,
        "highest_active_severity": highest,
        "breakdown": breakdown,
        "explanation": explanation,
        "disclaimer": _DISCLAIMER,
    }
