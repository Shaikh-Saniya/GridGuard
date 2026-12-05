import ast
from pathlib import Path

from app.modules.motor.config import load_motor_config


def test_motor_config_loads_and_validates():
    config = load_motor_config()
    assert sum(config.health["weights"].values()) == 100
    assert config.state_machine["starting_watchdog_s"] >= config.state_machine["starting_min_s"]


def test_motor_starting_watchdog_config_is_valid():
    config = load_motor_config()
    assert config.state_machine["starting_watchdog_s"] == 20
    assert config.validity["ranges"]["current_mA"][1] > config.validity["spike_max_delta_per_s"]["current_mA"]


def test_motor_source_isolation_ast():
    motor_dir = Path(__file__).resolve().parents[2] / "app" / "modules" / "motor"
    forbidden = {
        "app.modules.telemetry.models",
        "backend.app.modules.telemetry.models",
    }
    for path in motor_dir.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
        assert not (imported & forbidden), f"Transformer import found in {path}"


def test_motor_config_route_is_mounted():
    from app.main import app

    paths = app.openapi().get("paths", {})
    assert "/api/v1/motor/config" in paths
