import ast
from pathlib import Path


def test_motor_module_never_imports_transformer_models():
    motor_dir = Path(__file__).resolve().parents[2] / "app" / "modules" / "motor"
    for path in motor_dir.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            module = getattr(node, "module", "")
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [module]
            assert not any(name.startswith("app.models.") or name.startswith("app.services") for name in names), path


def test_motor_files_do_not_reference_transformer_sensor_table():
    motor_dir = Path(__file__).resolve().parents[2] / "app" / "modules" / "motor"
    for path in motor_dir.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "SensorReading" not in text
        assert "sensor_readings" not in text
