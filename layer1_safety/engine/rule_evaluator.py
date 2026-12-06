"""Evaluation of one parameter value against one rule (§6.1, §6.2, §6.3)."""

from __future__ import annotations

from ..models.rule import RuleDefinition

ACTIVATION = "activation"
RECOVERY = "recovery"
HYSTERESIS = "hysteresis"


def evaluate_value(rule: RuleDefinition, value: float) -> str:
    """Classify a valid parameter value for this rule.

    ``hysteresis`` covers values between the recovery and activation
    thresholds; such values neither activate a new alert nor recover an
    existing one (§6.1-§6.3).
    """

    if rule.activation_condition(value):
        return ACTIVATION
    if rule.recovery_condition(value):
        return RECOVERY
    return HYSTERESIS
