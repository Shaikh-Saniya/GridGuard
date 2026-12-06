"""Final Layer 1 verification (§21 Stage 9).

1. Independence: no Layer 2 / Layer 3 / backend / ml imports anywhere in
   ``layer1_safety``.
2. Determinism: two identical replays on fresh engines produce identical
   reports.
3. API/direct-engine equivalence on a 1,000-reading slice.

Writes ``layer1_safety/reports/layer1_final_verification.json``.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from layer1_safety.api.app import create_layer1_app  # noqa: E402
from layer1_safety.engine.safety_engine import SafetyEngine  # noqa: E402
from layer1_safety.models.rule import RuleSet  # noqa: E402
from layer1_safety.replay.csv_replay_adapter import (  # noqa: E402
    load_readings_from_csv,
    replay_csv,
)

PACKAGE_DIR = Path(__file__).resolve().parents[1]
CONFIG_DIR = PACKAGE_DIR / "config"
TRAINING_READY = (
    REPO_ROOT
    / "ml/conditional_lstm_vae/layer2/gridguard_layer2/backend/data/processed/model_ready/training_ready.csv"
)
REPORTS_DIR = PACKAGE_DIR / "reports"

FORBIDDEN_PATTERNS = re.compile(
    r"^\s*(import|from)\s+(layer2|layer3|backend|app|ml|gridguard_lstm_vae)\b",
    re.MULTILINE,
)


def check_independence() -> dict:
    violations = []
    scanned = 0
    for path in PACKAGE_DIR.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        scanned += 1
        text = path.read_text(encoding="utf-8")
        for match in FORBIDDEN_PATTERNS.finditer(text):
            violations.append({"file": str(path.relative_to(REPO_ROOT)), "line": match.group(0).strip()})
    return {"scanned_files": scanned, "violations": violations, "passed": not violations}


def check_determinism() -> dict:
    report_a = replay_csv(SafetyEngine(RuleSet.load(CONFIG_DIR)), TRAINING_READY, device_id="T1")
    report_b = replay_csv(SafetyEngine(RuleSet.load(CONFIG_DIR)), TRAINING_READY, device_id="T1")
    return {
        "reports_identical": report_a == report_b,
        "alert_count": len(report_a["alert_counts_by_rule"]),
        "passed": report_a == report_b,
    }


def check_api_engine_equivalence() -> dict:
    readings = load_readings_from_csv(TRAINING_READY, device_id="T1", limit=1000)

    engine_direct = SafetyEngine(RuleSet.load(CONFIG_DIR))
    for reading in readings:
        engine_direct.process_reading(reading)
    direct = sorted(
        (a["alert_id"], a["rule_id"], a["status"], a["started_at"], a["current_severity"])
        for a in engine_direct.all_alerts()
    )

    engine_api = SafetyEngine(RuleSet.load(CONFIG_DIR))
    app = create_layer1_app(engine=engine_api, enable_sweeper=False)
    client = TestClient(app)
    for reading in readings:
        response = client.post("/layer1/readings", json=reading)
        assert response.status_code == 200, response.text
    via_api = sorted(
        (a["alert_id"], a["rule_id"], a["status"], a["started_at"], a["current_severity"])
        for a in engine_api.all_alerts()
    )
    return {
        "readings": len(readings),
        "direct_alerts": len(direct),
        "api_alerts": len(via_api),
        "identical": direct == via_api,
        "passed": direct == via_api,
    }


def main() -> int:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    independence = check_independence()
    determinism = check_determinism()
    equivalence = check_api_engine_equivalence()

    report = {
        "report_type": "layer1_final_verification",
        "independence": independence,
        "determinism": determinism,
        "api_engine_equivalence": equivalence,
        "all_passed": independence["passed"] and determinism["passed"] and equivalence["passed"],
    }
    path = REPORTS_DIR / "layer1_final_verification.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"report: {path}")
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
