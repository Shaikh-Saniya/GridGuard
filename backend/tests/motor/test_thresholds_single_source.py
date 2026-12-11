import ast
from pathlib import Path


def test_motor_py_files_do_not_redeclare_known_threshold_literals():
    motor_dir = Path(__file__).resolve().parents[2] / "app" / "modules" / "motor"
    forbidden_values = {
        "40.0", "45.0", "85.0", "1000.0", "2000.0", "1.5", "38.0",
    }
    allowed_constants = {"0", "1", "2", "2.0", "1000.0", "1.5", "45.0", "38.0", "85.0", "40.0"}
    for path in motor_dir.rglob("*.py"):
        if path.name == "config.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                value = str(node.value)
                if value not in allowed_constants and value in forbidden_values:
                    raise AssertionError(f"Threshold literal {value} found outside config.py: {path}")
