from app.modules.motor.config import load_motor_config
from app.modules.motor.health import calculate_health


def result(rule_id, level=None, status="OK"):
    return {"rule_id": rule_id, "level": level, "status": status}


def rules_for(levels):
    return [result(f"R{i}", levels.get(f"R{i}", "Normal")) for i in range(1, 8)]


def test_health_acceptance_values():
    cfg = load_motor_config()
    cases = [
        (rules_for({}), 100.0, "Healthy"),
        (rules_for({"R1": "Warning"}), 98.25, "Healthy"),
        (rules_for({"R2": "Critical"}), 82.0, "Good"),
        (rules_for({"R4": "Critical"}), 80.0, "Good"),
        (rules_for({"R7": "Warning"}), 93.7, "Healthy"),
        (rules_for({"R2": "Critical", "R4": "Warning", "R7": "Warning"}), 68.7, "Degraded"),
        (rules_for({name: "Critical" for name in ("R1", "R2", "R3", "R4", "R5", "R6", "R7")}), 0.0, "Critical"),
    ]
    for rule_results, expected_score, expected_band in cases:
        health = calculate_health(rule_results, cfg)
        assert health["score"] == expected_score
        assert health["band"] == expected_band


def test_r2_suppresses_r1_health_penalty():
    cfg = load_motor_config()
    health = calculate_health(rules_for({"R1": "Critical", "R2": "Critical"}), cfg)
    assert health["score"] == 82.0


def test_unavailable_is_provisional_without_health_penalty():
    cfg = load_motor_config()
    rule_results = rules_for({})
    rule_results[0] = result("R1", None, "UNAVAILABLE")
    health = calculate_health(rule_results, cfg)
    assert health["score"] == 100.0
    assert health["band"] == "Healthy"
    assert health["provisional"] is True
    assert health["status"] == "PROVISIONAL"


def test_protective_trip_forces_zero():
    cfg = load_motor_config()
    health = calculate_health(rules_for({}), cfg, protective_trip=True)
    assert health["score"] == 0.0
    assert health["band"] == "Critical"
    assert health["status"] == "PROTECTIVE_TRIP"
