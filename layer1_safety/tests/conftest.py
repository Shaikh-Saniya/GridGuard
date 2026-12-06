"""Pytest bootstrap for Layer 1 tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from layer1_safety.engine.safety_engine import SafetyEngine  # noqa: E402
from layer1_safety.models.rule import RuleSet  # noqa: E402

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"


@pytest.fixture(scope="session")
def rule_set() -> RuleSet:
    return RuleSet.load(CONFIG_DIR)


@pytest.fixture()
def engine(rule_set: RuleSet) -> SafetyEngine:
    return SafetyEngine(rule_set)
