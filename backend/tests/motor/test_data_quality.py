from app.modules.motor.config import load_motor_config
from app.modules.motor.data_quality import calculate_data_quality
from app.modules.motor.health import calculate_health


def test_data_quality_separate_from_health():
    validity = {
        "dht22_temperature": {"reason": "OK"},
        "dht22_humidity": {"reason": "OK"},
        "ds18b20": {"reason": "NAN"},
        "ina219": {"reason": "OK"},
        "sw420": {"reason": "OK"},
    }
    dq = calculate_data_quality(validity)
    assert dq == {"score": 80.0, "valid_sensors": 4, "total_sensors": 5}
    cfg = load_motor_config()
    rule_results = [{"rule_id": f"R{i}", "level": "Normal", "status": "UNAVAILABLE" if i == 3 else "OK"} for i in range(1, 8)]
    health = calculate_health(rule_results, cfg)
    assert health["score"] == 100.0
