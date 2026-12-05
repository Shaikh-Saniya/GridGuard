from datetime import datetime

from app.modules.motor.routes.runs import CSV_COLUMNS


def test_csv_export_column_contract():
    assert CSV_COLUMNS == [
        "timestamp", "run_id", "source", "motor_id", "t_amb", "humidity",
        "t_motor", "current_mA", "voltage_V", "power_W", "vibration_count",
        "pwm_setting", "motor_state", "sensor_ok", "reason_code", "label",
    ]


def test_csv_timestamp_milliseconds_format():
    ts = datetime(2026, 1, 15, 10, 23, 45, 123000)
    text = ts.isoformat(timespec="milliseconds") + "Z"
    assert text == "2026-01-15T10:23:45.123Z"
