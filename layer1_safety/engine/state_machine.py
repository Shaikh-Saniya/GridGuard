"""Rule evaluation state machines (§6, §7).

Two machines:

* :func:`process_ordinary_rule` - upper/lower hysteresis rules with
  three-reading activation and two-reading recovery (§7.3).
* :func:`process_oti_rule` - the single OTI alert lifecycle with WARNING and
  CRITICAL severity tiers (§6.4). The close condition is always checked before
  the downgrade condition for an existing CRITICAL alert.

Both machines mutate the caller's :class:`RuleState` and emit alert transitions
through the :class:`AlertManager`. Counters are reset by the caller on gaps,
missing/invalid parameters (§9.1, §10). Candidate peak/trough extremes are
tracked on the rule state and seeded into the alert at confirmation so
``peak_value``/``trough_value`` span the whole alert (§12).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..models.rule import RuleDefinition
from ..models.rule_state import RuleEvaluationState, RuleState
from .alert_manager import AlertManager
from .rule_evaluator import ACTIVATION, HYSTERESIS, RECOVERY


def _update_candidate_extremes(state: RuleState, value: float, ts_utc: datetime) -> None:
    if state.candidate_peak_value is None or value > state.candidate_peak_value:
        state.candidate_peak_value = value
        state.candidate_peak_at = ts_utc
    if state.candidate_trough_value is None or value < state.candidate_trough_value:
        state.candidate_trough_value = value
        state.candidate_trough_at = ts_utc


def _seed_peak(state: RuleState) -> dict[str, Any]:
    return {
        "peak_value": state.candidate_peak_value,
        "peak_at": state.candidate_peak_at,
        "trough_value": state.candidate_trough_value,
        "trough_at": state.candidate_trough_at,
    }


def process_ordinary_rule(
    rule: RuleDefinition,
    state: RuleState,
    value: float,
    ts_utc: datetime,
    manager: AlertManager,
    runtime: Any,
) -> str:
    """Evaluate an upper- or lower-bound hysteresis rule for one valid reading."""

    classification = (
        ACTIVATION
        if rule.activation_condition(value)
        else (RECOVERY if rule.recovery_condition(value) else HYSTERESIS)
    )

    if state.active_alert_id is None:
        if state.state is RuleEvaluationState.CANDIDATE and classification != ACTIVATION:
            state.reset_candidate()
            state.state = RuleEvaluationState.NORMAL
            return "candidate_reset"
        if classification == ACTIVATION:
            if state.state is not RuleEvaluationState.CANDIDATE or state.candidate_count == 0:
                state.candidate_count = 1
                state.candidate_start_ts = ts_utc
            else:
                state.candidate_count += 1
            state.state = RuleEvaluationState.CANDIDATE
            _update_candidate_extremes(state, value, ts_utc)
            if state.candidate_count >= rule.activation_count:
                alert = manager.create_alert(
                    runtime=runtime,
                    rule=rule,
                    started_at=state.candidate_start_ts,
                    confirmed_at=ts_utc,
                    severity=rule.severity,
                    seed_peak=_seed_peak(state),
                )
                state.active_alert_id = alert.alert_id
                state.state = RuleEvaluationState.ACTIVE
                state.reset_candidate()
                return "alert_confirmed"
            return "candidate_started" if state.candidate_count == 1 else "candidate_progress"
        return "no_action"

    # Alert open (ACTIVE or RECOVERING).
    if classification == RECOVERY:
        state.recovery_count += 1
        state.state = RuleEvaluationState.RECOVERING
        if state.recovery_count >= rule.recovery_count:
            manager.close_alert(
                runtime=runtime, alert_id=state.active_alert_id, reason="recovered", ts_utc=ts_utc
            )
            state.active_alert_id = None
            state.state = RuleEvaluationState.NORMAL
            return "alert_closed"
        return "recovery_progress"

    state.recovery_count = 0
    if state.state is RuleEvaluationState.RECOVERING:
        state.state = RuleEvaluationState.ACTIVE
    return "recovery_reset" if classification == ACTIVATION else "hysteresis_hold"


def process_oti_rule(
    rule: RuleDefinition,
    state: RuleState,
    value: float,
    ts_utc: datetime,
    manager: AlertManager,
    runtime: Any,
) -> str:
    """Evaluate the OTI WARNING/CRITICAL lifecycle for one valid reading (§6.4)."""

    critical = rule.critical
    assert critical is not None, "OTI rule must define a critical tier"

    if state.active_alert_id is None:
        if value < rule.activation_threshold:
            if state.state is RuleEvaluationState.CANDIDATE:
                state.reset_candidate()
                state.state = RuleEvaluationState.NORMAL
                return "candidate_reset"
            return "no_action"

        if state.state is not RuleEvaluationState.CANDIDATE or state.candidate_count == 0:
            state.candidate_count = 1
            state.candidate_start_ts = ts_utc
            state.candidate_all_critical = value >= critical.activation_threshold
        else:
            state.candidate_count += 1
            state.candidate_all_critical = state.candidate_all_critical and (
                value >= critical.activation_threshold
            )
        state.state = RuleEvaluationState.CANDIDATE
        _update_candidate_extremes(state, value, ts_utc)

        if state.candidate_count >= rule.activation_count:
            severity = "critical" if state.candidate_all_critical else "warning"
            alert = manager.create_alert(
                runtime=runtime,
                rule=rule,
                started_at=state.candidate_start_ts,
                confirmed_at=ts_utc,
                severity=severity,
                seed_peak=_seed_peak(state),
            )
            state.active_alert_id = alert.alert_id
            state.current_severity = severity
            state.state = RuleEvaluationState.ACTIVE
            state.escalation_count = 0
            state.downgrade_count = 0
            state.recovery_count = 0
            state.reset_candidate()
            return "alert_confirmed"
        return "candidate_started" if state.candidate_count == 1 else "candidate_progress"

    # Alert open. Close condition is checked before downgrade for CRITICAL (§6.4).
    if value <= rule.recovery_threshold:
        state.recovery_count += 1
        state.downgrade_count = state.downgrade_count + 1 if value <= critical.downgrade_threshold else 0
        close_count = (
            critical.close_count if state.current_severity == "critical" else rule.recovery_count
        )
        state.state = RuleEvaluationState.RECOVERING
        if state.recovery_count >= close_count:
            manager.close_alert(
                runtime=runtime, alert_id=state.active_alert_id, reason="recovered", ts_utc=ts_utc
            )
            state.active_alert_id = None
            state.current_severity = None
            state.state = RuleEvaluationState.NORMAL
            return "alert_closed"
        return "recovery_progress"

    state.recovery_count = 0

    if state.current_severity == "critical":
        if value <= critical.downgrade_threshold:
            state.downgrade_count += 1
            state.state = RuleEvaluationState.ACTIVE
            if state.downgrade_count >= critical.downgrade_count:
                manager.downgrade_alert(runtime=runtime, alert_id=state.active_alert_id, ts_utc=ts_utc)
                state.current_severity = "warning"
                state.downgrade_count = 0
                return "severity_downgraded"
            return "downgrade_progress"
        state.downgrade_count = 0
        state.state = RuleEvaluationState.ACTIVE
        return "no_action"

    # WARNING open.
    if value >= critical.activation_threshold:
        state.escalation_count += 1
        state.state = RuleEvaluationState.ACTIVE
        if state.escalation_count >= critical.activation_count:
            manager.escalate_alert(runtime=runtime, alert_id=state.active_alert_id, ts_utc=ts_utc)
            state.current_severity = "critical"
            state.escalation_count = 0
            return "severity_escalated"
        return "escalation_progress"

    state.escalation_count = 0
    state.state = RuleEvaluationState.ACTIVE
    return "hysteresis_hold"
