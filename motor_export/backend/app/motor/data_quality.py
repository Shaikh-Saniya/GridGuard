def calculate_data_quality(validity_status: dict[str, dict]) -> dict:
    sensor_count = 5
    valid_sensors = sum(1 for item in validity_status.values() if item.get("reason") == "OK")
    return {
        "score": round(valid_sensors / sensor_count * 100.0, 2),
        "valid_sensors": valid_sensors,
        "total_sensors": sensor_count,
    }
