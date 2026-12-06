from pathlib import Path

import pytest

from app.modules.transformer.rule_deductions import RULE_DEDUCTIONS, get_deduction


@pytest.mark.parametrize("rule_id", ("R1", "R2", "R3", "R4", "R5", "R6", "R7"))
@pytest.mark.parametrize("status", ("NORMAL", "WARNING", "CRITICAL"))
def test_21_rule_status_matrix(rule_id, status):
    if status == "NORMAL":
        expected = 0
    elif status == "WARNING":
        expected = RULE_DEDUCTIONS[rule_id]["warning"]
    else:
        expected = RULE_DEDUCTIONS[rule_id]["critical"]
    assert get_deduction(rule_id, status) == expected


def test_active_rules_remain_separate():
    results = [
        {"rule_id": "R1", "deduction": get_deduction("R1", "WARNING")},
        {"rule_id": "R3", "deduction": get_deduction("R3", "CRITICAL")},
    ]
    assert results == [
        {"rule_id": "R1", "deduction": 40},
        {"rule_id": "R3", "deduction": 80},
    ]


def test_stale_retains_last_valid_and_unavailable_has_no_new_deduction():
    assert get_deduction("R1", "STALE", 40) == 40
    assert get_deduction("R1", "UNAVAILABLE") == 0


def test_unknown_rule_and_status_raise():
    with pytest.raises(KeyError):
        get_deduction("R99", "NORMAL")
    with pytest.raises(ValueError):
        get_deduction("R1", "UNKNOWN")


def test_no_aggregate_deduction_names_in_transformer_and_frontend():
    root = Path(__file__).resolve().parents[3]
    forbidden = (
        "total_deduction",
        "combined_deduction",
        "aggregate_deduction",
    )
    for directory in (
        root / "backend" / "app" / "modules" / "transformer",
        root / "frontend" / "src" / "features",
    ):
        for path in directory.rglob("*"):
            if path.suffix not in (".py", ".js", ".jsx", ".ts", ".tsx"):
                continue
            text = path.read_text(encoding="utf-8").lower()
            for name in forbidden:
                assert name not in text, f"{name} is forbidden in {path}"
