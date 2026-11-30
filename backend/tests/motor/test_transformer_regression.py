from pathlib import Path


def test_transformer_protected_files_exist():
    root = Path(__file__).resolve().parents[3]
    protected = [
        root / "backend/app/models/sensor_reading.py",
        root / "backend/app/services/ml_service.py",
        root / "backend/app/api/routes/dashboard.py",
        root / "backend/app/api/routes/telemetry.py",
    ]
    for path in protected:
        assert path.exists(), f"Protected transformer file missing: {path}"


def test_motor_package_does_not_replace_transformer_models():
    root = Path(__file__).resolve().parents[3]
    motor_dir = root / "backend/app/motor"
    sensor_reading = root / "backend/app/models/sensor_reading.py"
    for path in motor_dir.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "from app.models.sensor_reading" not in text
        assert "app/models/sensor_reading.py" not in text
    assert sensor_reading.exists()
