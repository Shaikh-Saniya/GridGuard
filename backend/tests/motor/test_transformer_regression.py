from pathlib import Path


def test_transformer_protected_files_exist():
    root = Path(__file__).resolve().parents[3]
    protected = [
        root / "backend/app/modules/telemetry/models.py",
        root / "backend/app/ml/inference.py",
        root / "backend/app/modules/dashboard/router.py",
        root / "backend/app/modules/telemetry/router.py",
    ]
    for path in protected:
        assert path.exists(), f"Protected transformer file missing: {path}"


def test_motor_package_does_not_replace_transformer_models():
    root = Path(__file__).resolve().parents[3]
    motor_dir = root / "backend/app/modules/motor"
    sensor_reading = root / "backend/app/modules/telemetry/models.py"
    for path in motor_dir.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "from app.modules.telemetry.models" not in text
        assert "app/models/sensor_reading.py" not in text
    assert sensor_reading.exists()


def test_simulation_source_remains_outside_transformer_queries():
    root = Path(__file__).resolve().parents[3]
    motor_files = list((root / "backend/app/modules/motor").rglob("*.py"))
    for path in motor_files:
        text = path.read_text(encoding="utf-8")
        assert "SensorReading" not in text
