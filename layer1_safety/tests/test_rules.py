"""Rule boundary tests for every configured rule (Â§18.1)."""

from __future__ import annotations

import pytest

from helpers import evaluation_for,  all_alerts_for, feed, make_reading, open_alerts, to_utc_iso, ts_step

EPSILON = 0.01


class RuleSpec:
    def __init__(
        self,
        rule_id: str,
        parameter: str,
        activation: float,
        recovery: float,
        bound: str,
        *,
        extra: dict | None = None,
    ):
        self.rule_id = rule_id
        self.parameter = parameter
        self.activation = activation
        self.recovery = recovery
        self.bound = bound  # "upper" or "lower"
        self.extra = extra or {}

    def value_below_activation(self) -> float:
        return self.activation - EPSILON if self.bound == "upper" else self.activation + EPSILON

    def value_above_activation(self) -> float:
        return self.activation + EPSILON if self.bound == "upper" else self.activation - EPSILON

    def value_in_band(self) -> float:
        return (self.activation + self.recovery) / 2.0

    def value_at_recovery(self) -> float:
        return self.recovery

    def value_past_recovery(self) -> float:
        return self.recovery - EPSILON if self.bound == "upper" else self.recovery + EPSILON


RULE_SPECS = [
    RuleSpec("L1_ATI_HIGH", "ATI", 42.0, 39.0, "upper"),
    RuleSpec("L1_OTI_WARNING", "OTI", 45.0, 42.0, "upper", extra={"OTI_ATI_DIFF": 5.0}),
    RuleSpec("L1_DIFF_HIGH", "OTI_ATI_DIFF", 8.0, 6.0, "upper"),
    RuleSpec("L1_CURRENT_HIGH", "CURRENT_AGG", 150.0, 135.0, "upper"),
    RuleSpec("L1_VOLTAGE_LOW", "VOLTAGE_AGG", 220.0, 223.0, "lower"),
    RuleSpec("L1_VOLTAGE_HIGH", "VOLTAGE_AGG", 260.0, 257.0, "upper"),
]


def _reading(spec: RuleSpec, ts: str, value: float) -> dict:
    overrides = dict(spec.extra)
    overrides[spec.parameter] = value
    if spec.parameter == "OTI_ATI_DIFF":
        # Keep the derived difference consistent: OTI = ATI + diff.
        overrides["OTI"] = 30.0 + value
    return make_reading(ts, **overrides)


def test_configuration_loads_with_expected_thresholds(rule_set):
    by_id = {rule.rule_id: rule for rule in rule_set.rules}
    assert by_id["L1_ATI_HIGH"].activation_threshold == 42.0
    assert by_id["L1_ATI_HIGH"].recovery_threshold == 39.0
    assert by_id["L1_CURRENT_HIGH"].threshold_classification == "data_derived_demonstration_threshold"
    assert by_id["L1_VOLTAGE_LOW"].threshold_classification == "data_derived_demonstration_threshold"
    assert by_id["L1_VOLTAGE_HIGH"].threshold_classification == "simulation_test_threshold"
    assert by_id["L1_OTI_WARNING"].critical is not None
    assert by_id["L1_OTI_WARNING"].critical.activation_threshold == 50.0


@pytest.mark.parametrize("spec", RULE_SPECS, ids=lambda spec: spec.rule_id)
def test_value_just_below_activation_does_not_start_candidate(engine, spec):
    timestamps = ts_step("2019-07-04T17:15:00", 4)
    results = feed(engine, [_reading(spec, ts, spec.value_below_activation()) for ts in timestamps])
    assert all(result.status == "accepted" for result in results)
    assert open_alerts(engine, spec.rule_id) == []
    evaluation = evaluation_for(results[-1], spec.rule_id)
    assert evaluation.new_state in ("NORMAL", "CANDIDATE") or evaluation.transition in (
        "no_action",
        "candidate_reset",
    )


@pytest.mark.parametrize("spec", RULE_SPECS, ids=lambda spec: spec.rule_id)
def test_value_exactly_at_activation_counts(engine, spec):
    result = engine.process_reading(_reading(spec, "2019-07-04T17:15:00", spec.activation))
    assert result.status == "accepted"
    evaluation = evaluation_for(result, spec.rule_id)
    assert evaluation.new_state == "CANDIDATE"
    assert evaluation.transition == "candidate_started"
    assert open_alerts(engine, spec.rule_id) == []


@pytest.mark.parametrize("spec", RULE_SPECS, ids=lambda spec: spec.rule_id)
def test_value_just_above_activation_counts(engine, spec):
    result = engine.process_reading(_reading(spec, "2019-07-04T17:15:00", spec.value_above_activation()))
    assert evaluation_for(result, spec.rule_id).new_state == "CANDIDATE"


@pytest.mark.parametrize("spec", RULE_SPECS, ids=lambda spec: spec.rule_id)
def test_three_consecutive_activations_confirm_alert(engine, spec):
    timestamps = ts_step("2019-07-04T17:15:00", 3)
    feed(engine, [_reading(spec, ts, spec.activation) for ts in timestamps])
    alerts = open_alerts(engine, spec.rule_id)
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert["status"] == "ACTIVE"
    assert alert["started_at"] == to_utc_iso(timestamps[0])
    assert alert["confirmed_at"] == to_utc_iso(timestamps[-1])


@pytest.mark.parametrize("spec", RULE_SPECS, ids=lambda spec: spec.rule_id)
def test_hysteresis_band_keeps_alert_active(engine, spec):
    timestamps = ts_step("2019-07-04T17:15:00", 5)
    feed(engine, [_reading(spec, ts, spec.activation) for ts in timestamps[:3]])
    results = feed(
        engine,
        [
            _reading(spec, timestamps[3], spec.value_in_band()),
            _reading(spec, timestamps[4], spec.value_in_band()),
        ],
    )
    alerts = open_alerts(engine, spec.rule_id)
    assert len(alerts) == 1
    assert alerts[0]["status"] == "ACTIVE"
    assert evaluation_for(results[0], spec.rule_id).transition == "hysteresis_hold"


@pytest.mark.parametrize("spec", RULE_SPECS, ids=lambda spec: spec.rule_id)
def test_value_exactly_at_recovery_counts_toward_recovery(engine, spec):
    timestamps = ts_step("2019-07-04T17:15:00", 4)
    feed(engine, [_reading(spec, ts, spec.activation) for ts in timestamps[:3]])
    result = engine.process_reading(_reading(spec, timestamps[3], spec.value_at_recovery()))
    assert evaluation_for(result, spec.rule_id).transition == "recovery_progress"
    assert evaluation_for(result, spec.rule_id).new_state == "RECOVERING"
    assert open_alerts(engine, spec.rule_id)[0]["status"] == "ACTIVE"


@pytest.mark.parametrize("spec", RULE_SPECS, ids=lambda spec: spec.rule_id)
def test_two_consecutive_recoveries_close_alert(engine, spec):
    timestamps = ts_step("2019-07-04T17:15:00", 5)
    feed(engine, [_reading(spec, ts, spec.activation) for ts in timestamps[:3]])
    feed(engine, [_reading(spec, ts, spec.value_at_recovery()) for ts in timestamps[3:]])
    closed = [alert for alert in all_alerts_for(engine, spec.rule_id) if alert["status"] == "CLOSED"]
    assert len(closed) == 1
    assert closed[0]["closure_reason"] == "recovered"
    assert open_alerts(engine, spec.rule_id) == []


@pytest.mark.parametrize("spec", RULE_SPECS, ids=lambda spec: spec.rule_id)
def test_value_past_recovery_is_recovery_condition(engine, spec):
    timestamps = ts_step("2019-07-04T17:15:00", 3)
    feed(engine, [_reading(spec, ts, spec.activation) for ts in timestamps])
    result = engine.process_reading(
        _reading(spec, ts_step("2019-07-04T17:15:00", 4)[3], spec.value_past_recovery())
    )
    assert evaluation_for(result, spec.rule_id).transition == "recovery_progress"


@pytest.mark.parametrize("spec", RULE_SPECS, ids=lambda spec: spec.rule_id)
def test_candidate_counter_resets_after_interruption(engine, spec):
    timestamps = ts_step("2019-07-04T17:15:00", 6)
    feed(engine, [_reading(spec, ts, spec.activation) for ts in timestamps[:2]])
    feed(engine, [_reading(spec, timestamps[2], spec.value_in_band())])  # interruption
    feed(engine, [_reading(spec, ts, spec.activation) for ts in timestamps[3:5]])
    assert open_alerts(engine, spec.rule_id) == []
    feed(engine, [_reading(spec, timestamps[5], spec.activation)])
    alerts = open_alerts(engine, spec.rule_id)
    assert len(alerts) == 1
    assert alerts[0]["started_at"] == to_utc_iso(timestamps[3])


def test_multiple_rules_activate_independently_on_the_same_reading_stream(engine):
    timestamps = ts_step("2019-07-04T17:15:00", 3)
    feed(
        engine,
        [
            make_reading(
                ts,
                ATI=42.0,
                OTI=50.0,
                CURRENT_AGG=150.0,
                VOLTAGE_AGG=220.0,
            )
            for ts in timestamps
        ],
    )

    active_rule_ids = {
        alert["rule_id"]
        for alert in engine.all_alerts()
        if alert["status"] == "ACTIVE"
    }
    assert active_rule_ids == {
        "L1_ATI_HIGH",
        "L1_OTI_WARNING",
        "L1_DIFF_HIGH",
        "L1_CURRENT_HIGH",
        "L1_VOLTAGE_LOW",
    }


def test_recovering_one_rule_does_not_clear_an_unrelated_active_rule(engine):
    timestamps = ts_step("2019-07-04T17:15:00", 5)
    feed(
        engine,
        [
            make_reading(ts, ATI=42.0, OTI=36.0, CURRENT_AGG=150.0)
            for ts in timestamps[:3]
        ],
    )
    feed(
        engine,
        [
            make_reading(ts, ATI=39.0, OTI=36.0, CURRENT_AGG=150.0)
            for ts in timestamps[3:]
        ],
    )

    ati_alerts = all_alerts_for(engine, "L1_ATI_HIGH")
    current_alerts = open_alerts(engine, "L1_CURRENT_HIGH")
    assert len(ati_alerts) == 1
    assert ati_alerts[0]["status"] == "CLOSED"
    assert len(current_alerts) == 1
    assert current_alerts[0]["status"] == "ACTIVE"
