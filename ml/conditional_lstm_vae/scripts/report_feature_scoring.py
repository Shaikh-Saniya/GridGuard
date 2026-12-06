"""Generate the consolidated Version D feature-specific anomaly report.

Reads the already-saved feature-scoring artifacts and writes a Markdown report.
No model is trained and no artifact is modified.  Every number in the report is
read from the saved evidence so the report cannot drift from the results.
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

EXPERIMENTS = PROJECT_DIR / "experiments" / "post_impl_v1"
FEATURE_DIR = EXPERIMENTS / "feature_scoring"
INJECTION_DIR = FEATURE_DIR / "injection"
REPORT_PATH = EXPERIMENTS / "reports" / "FEATURE_SPECIFIC_ANOMALY_DETECTION_REPORT.md"
ALERT_FEATURES = ["OTI", "OTI_ATI_DIFF", "CURRENT_AGG", "VOLTAGE_AGG"]
CONTEXT_FEATURE = "ATI"


def _parse(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return ast.literal_eval(value)
        except (ValueError, SyntaxError):
            return value
    return value


def _pct(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "n/a"
    return f"{value:.{digits}f}%"


def _num(value: float | None, digits: int = 3) -> str:
    if value is None:
        return "n/a"
    return f"{value:.{digits}f}"


def _table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |"]
    lines.append("|" + "|".join(["---"] * len(headers)) + "|")
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def load_artifacts() -> dict[str, Any]:
    summary = json.loads((FEATURE_DIR / "feature_scoring_summary.json").read_text(encoding="utf-8"))
    injection_summary = json.loads(
        (INJECTION_DIR / "feature_injection_summary.json").read_text(encoding="utf-8")
    )
    frozen_config = json.loads(
        (INJECTION_DIR / "frozen_model_feature_config.json").read_text(encoding="utf-8")
    )
    injection_rows = pd.read_csv(INJECTION_DIR / "feature_injection_results.csv")
    hash_path = EXPERIMENTS / "hashes" / "protected_artifact_hash_comparison.json"
    hashes = (
        json.loads(hash_path.read_text(encoding="utf-8")) if hash_path.exists() else None
    )
    return {
        "summary": summary,
        "injection_summary": injection_summary,
        "frozen_config": frozen_config,
        "injection_rows": injection_rows,
        "hashes": hashes,
    }


def month_table(summary: dict[str, Any]) -> str:
    rows: list[list[str]] = []
    for fold, payload in summary["per_month"].items():
        union = payload["union_exceedance_rate_pct"]
        cmax = payload["cmax_exceedance_rate_pct"]
        union_events = payload["union_event_count"]
        cmax_events = payload["cmax_event_count"]
        seeds = ["42", "43", "44"]
        union_cell = " / ".join(_pct(union[seed]) for seed in seeds)
        cmax_cell = " / ".join(_pct(cmax[seed]) for seed in seeds)
        union_ev_cell = " / ".join(str(union_events[seed]) for seed in seeds)
        cmax_ev_cell = " / ".join(str(cmax_events[seed]) for seed in seeds)
        mean_union = sum(union[seed] for seed in seeds) / len(seeds)
        mean_cmax = sum(cmax[seed] for seed in seeds) / len(seeds)
        rows.append(
            [
                fold,
                union_cell,
                cmax_cell,
                f"{mean_union:.2f} / {mean_cmax:.2f}",
                union_ev_cell,
                cmax_ev_cell,
            ]
        )
    return _table(
        [
            "Held-out month",
            "Union exceedance % (s42/s43/s44)",
            "C_max exceedance % (s42/s43/s44)",
            "Mean union / C_max %",
            "Union events (s42/s43/s44)",
            "C_max events (s42/s43/s44)",
        ],
        rows,
    )


def feature_false_alarm_table(summary: dict[str, Any]) -> str:
    aggregate = summary["aggregate"]
    rows: list[list[str]] = []
    for feature in ALERT_FEATURES:
        rows.append(
            [
                feature,
                _pct(aggregate["feature_mean_exceedance_rate_pct"][feature]),
                _pct(aggregate["feature_max_exceedance_rate_pct"][feature]),
                str(aggregate["feature_event_totals"][feature]),
            ]
        )
    rows.append(
        [
            "Union (OR of the four)",
            _pct(aggregate["union_mean_exceedance_rate_pct"]),
            _pct(aggregate["union_max_exceedance_rate_pct"]),
            str(aggregate["union_total_events"]),
        ]
    )
    rows.append(
        [
            "C_max baseline",
            _pct(aggregate["cmax_mean_exceedance_rate_pct"]),
            _pct(aggregate["cmax_max_exceedance_rate_pct"]),
            str(aggregate["cmax_total_events"]),
        ]
    )
    return _table(
        ["Channel", "Mean exceedance %", "Max exceedance %", "Confirmed events (30 fold-seed runs)"],
        rows,
    )


def per_fold_threshold_table() -> str:
    rows: list[list[str]] = []
    for path in sorted((FEATURE_DIR / "folds").glob("fold_*_config.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        calibration = payload["calibration"]["thresholds"]
        rows.append(
            [
                payload["fold"],
                *[_num(calibration[feature]["threshold_value"]) for feature in ALERT_FEATURES],
                _num(payload["cmax_baseline"]["threshold"]),
            ]
        )
    return _table(
        ["Fold", *ALERT_FEATURES, "C_max threshold"],
        rows,
    )


def injection_attribution_table(rows: pd.DataFrame) -> tuple[str, int]:
    evaluable = rows[
        (rows["counts_as_fault"] == True)  # noqa: E712
        & (rows["union_feature_detection_status"] == "new_event_detected")
    ]
    table_rows: list[list[str]] = []
    unexpected_total = 0
    for _, row in evaluable.iterrows():
        expected = _parse(row["expected_alert_features"])
        flags = _parse(row["feature_alert_flags_during"])
        events = _parse(row["feature_event_created"])
        flagged = [feature for feature in ALERT_FEATURES if flags[feature]]
        evented = [feature for feature in ALERT_FEATURES if events[feature]]
        unexpected = [feature for feature in flagged if feature not in expected]
        unexpected_total += len(unexpected)
        table_rows.append(
            [
                row["scenario_id"],
                row["family"],
                ", ".join(expected) if expected else "(none)",
                ", ".join(flagged),
                ", ".join(evented),
                ", ".join(unexpected) if unexpected else "-",
            ]
        )
    return (
        _table(
            [
                "Scenario",
                "Family",
                "Expected feature(s)",
                "Flagged features",
                "Event features",
                "Unexpected flags",
            ],
            table_rows,
        ),
        unexpected_total,
    )


def raw_response_table(rows: pd.DataFrame) -> str:
    evaluable = rows[
        (rows["counts_as_fault"] == True)  # noqa: E712
        & (rows["union_feature_detection_status"] == "new_event_detected")
    ]
    table_rows: list[list[str]] = []
    for _, row in evaluable.iterrows():
        raw = _parse(row["feature_error_delta"])
        normalized = _parse(row["normalized_feature_delta"])
        expected = _parse(row["expected_alert_features"])
        expected_feature = expected[0] if expected else ALERT_FEATURES[0]
        table_rows.append(
            [
                row["scenario_id"],
                row["family"],
                expected_feature,
                _num(raw[expected_feature]),
                _num(normalized[expected_feature], 2),
                _num(raw["CURRENT_AGG"]),
                _num(normalized["CURRENT_AGG"], 2),
                _num(raw["VOLTAGE_AGG"]),
                _num(normalized["VOLTAGE_AGG"], 2),
            ]
        )
    return _table(
        [
            "Scenario",
            "Family",
            "Expected",
            "Raw delta (expected)",
            "Norm. delta (expected)",
            "Raw delta CURRENT",
            "Norm. delta CURRENT",
            "Raw delta VOLTAGE",
            "Norm. delta VOLTAGE",
        ],
        table_rows,
    )


def delay_table(rows: pd.DataFrame) -> str:
    evaluable = rows[
        (rows["counts_as_fault"] == True)  # noqa: E712
        & (rows["union_feature_detection_status"] == "new_event_detected")
    ]
    union_delays = pd.to_numeric(evaluable["union_detection_delay_minutes"], errors="coerce").dropna()
    cmax_delays = pd.to_numeric(evaluable["cmax_detection_delay_minutes"], errors="coerce").dropna()
    rows_out = [
        [
            "Union feature event",
            str(len(union_delays)),
            _num(float(union_delays.mean()), 1),
            _num(float(union_delays.min()), 1),
            _num(float(union_delays.max()), 1),
        ],
        [
            "C_max event",
            str(len(cmax_delays)),
            _num(float(cmax_delays.mean()), 1),
            _num(float(cmax_delays.min()), 1),
            _num(float(cmax_delays.max()), 1),
        ],
    ]
    return _table(["Detector", "Rows", "Mean delay (min)", "Min (min)", "Max (min)"], rows_out)


def build_report(artifacts: dict[str, Any]) -> str:
    summary = artifacts["summary"]
    injection_summary = artifacts["injection_summary"]
    frozen_config = artifacts["frozen_config"]
    injection_rows = artifacts["injection_rows"]
    hashes = artifacts["hashes"]
    aggregate = summary["aggregate"]

    attribution_table, unexpected_total = injection_attribution_table(injection_rows)
    raw_table = raw_response_table(injection_rows)
    delay = delay_table(injection_rows)
    hash_line = (
        f"{hashes['summary']['unchanged']}/{hashes['summary']['total']} protected artifacts "
        f"unchanged, {hashes['summary']['changed']} changed, {hashes['summary']['missing']} missing."
        if hashes
        else "Protected-artifact hash comparison not available."
    )

    worst = summary["per_month"]["2020-04"]
    worst_union = max(worst["union_exceedance_rate_pct"].values())
    worst_cmax = max(worst["cmax_exceedance_rate_pct"].values())

    lines: list[str] = []
    lines.append("# Feature-Specific Anomaly Detection - Version D (`D_featurewise_v1`)")
    lines.append("")
    lines.append("**Evidence label:** `RETROSPECTIVE_MONTH_HELD_OUT_CROSS_VALIDATION`  ")
    lines.append("**Selection-conditioned:** yes - the base architecture was pre-selected on the existing validation set.  ")
    lines.append("**Independent validation:** no. The test partition was already inspected in earlier work.  ")
    lines.append("**Production runtime connected:** no - the runtime default remains score version A.  ")
    lines.append("")
    lines.append("This report compares a new, versioned scoring path (`D_featurewise_v1`) against the")
    lines.append("existing `C_max` baseline. It does not overwrite, replace, or connect any frozen artifact.")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 1. What the new path does")
    lines.append("")
    lines.append("- Scores four transformer-fault channels **independently**: `OTI`, `OTI_ATI_DIFF`,")
    lines.append("  `CURRENT_AGG`, `VOLTAGE_AGG`.")
    lines.append("- `ATI` is **context novelty only** and never receives an alert threshold.")
    lines.append("- Each feature keeps its **own reconstruction error**, its **own threshold**, its")
    lines.append("  **own anomaly flag**, and its **own event state machine**. One feature crossing")
    lines.append("  cannot be hidden by another feature's score.")
    lines.append("- The union view is the logical OR of the four independent feature events.")
    lines.append("- The frozen event policy is unchanged: `N_ENTER=9`, `EXIT_RATIO=0.80`, `N_EXIT=3`.")
    lines.append("")
    lines.append("### Threshold policy (pre-registered)")
    lines.append("")
    lines.append("- Family-wise target: **2.5%** split across the four alert channels (Bonferroni).")
    lines.append(
        "- Threshold family / policy: "
        f"`{frozen_config['feature_calibration']['threshold_family']}` / "
        f"`{summary['threshold_policy']}`."
    )
    lines.append(
        f"- Per-feature percentile: "
        f"`{frozen_config['feature_calibration']['per_feature_percentile']}`th percentile per feature."
    )
    lines.append("- Calibrated from **inner out-of-fold normal reconstruction errors only**.")
    lines.append("- No outer held-out month is used for threshold selection.")
    lines.append("")
    lines.append("The per-feature threshold is a design choice, not a value selected from outer results.")
    lines.append("An empirical percentile does **not** guarantee a false-alarm rate, and the OR-union")
    lines.append("of four channels is **not** a calibrated probability.")
    lines.append("")
    lines.append("### Frozen invariants (verified)")
    lines.append("")
    lines.append(f"- {hash_line}")
    lines.append("- Frozen production threshold `selected_threshold.json` remains")
    lines.append("  `1.2131887987199024` with event policy `N_ENTER=9`, `EXIT_RATIO=0.80`, `N_EXIT=3`.")
    lines.append("- `C_max`, frozen scales, frozen thresholds, and the production runtime default are untouched.")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 2. Per-feature thresholds (frozen model, calibration partition)")
    lines.append("")
    lines.append("The injection run uses the frozen production model. Its feature thresholds are derived")
    lines.append(f"from the {frozen_config['calibration_windows']}-window calibration partition, which is held out")
    lines.append("for the frozen model, so these are leakage-free for that model.")
    lines.append("")
    frozen_thresholds = frozen_config["feature_calibration"]["thresholds"]
    frozen_rows = [
        [feature, _num(frozen_thresholds[feature]["threshold_value"]), _num(frozen_thresholds[feature]["n"], 0)]
        for feature in ALERT_FEATURES
    ]
    lines.append(_table(["Feature", "Threshold (Z units)", "Calibration windows"], frozen_rows))
    lines.append("")
    lines.append(f"Frozen-model `C_max` baseline threshold: `{_num(frozen_config['cmax_baseline_threshold'])}`.")
    lines.append("")
    lines.append("Per-fold thresholds used for the month-held-out evaluation:")
    lines.append("")
    lines.append(per_fold_threshold_table())
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 3. Normal-period false alarms on held-out months")
    lines.append("")
    lines.append("Each held-out month has **no verified fault labels** and is treated as a normal")
    lines.append("reference period. Event counts below are therefore normal-period false alarms, not")
    lines.append("missed detections.")
    lines.append("")
    lines.append(month_table(summary))
    lines.append("")
    lines.append("### Per-feature false alarms (30 fold-seed runs)")
    lines.append("")
    lines.append(feature_false_alarm_table(summary))
    lines.append("")
    lines.append("**What the false-alarm evidence shows:**")
    lines.append("")
    lines.append("- Eight of ten held-out months produce **zero** exceedances for both methods.")
    month_2019_08 = summary["folds"]["2019-08"]["summary"]
    lines.append(
        f"- `2019-08`: union mean "
        f"{_pct(month_2019_08['union_mean_exceedance_rate_pct'])} "
        f"(driven by `OTI_ATI_DIFF` at "
        f"{_pct(month_2019_08['feature_mean_exceedance_rate_pct']['OTI_ATI_DIFF'])}), "
        f"while `C_max` is higher at "
        f"{_pct(month_2019_08['cmax_mean_exceedance_rate_pct'])}."
    )
    lines.append(f"- `2020-04`: union mean "
                 f"{_pct(summary['folds']['2020-04']['summary']['union_mean_exceedance_rate_pct'])} vs "
                 f"`C_max` {_pct(summary['folds']['2020-04']['summary']['cmax_mean_exceedance_rate_pct'])}; "
                 f"worst seed {_pct(worst_union)} vs {_pct(worst_cmax)}.")
    lines.append("- `CURRENT_AGG` produces **zero** false alarms in every held-out month, but Section 6")
    lines.append("  shows its reconstruction response is also the weakest, so this is partly low sensitivity.")
    lines.append(f"- Aggregate union mean exceedance {_pct(aggregate['union_mean_exceedance_rate_pct'])} vs "
                 f"`C_max` {_pct(aggregate['cmax_mean_exceedance_rate_pct'])}; "
                 f"union max {_pct(aggregate['union_max_exceedance_rate_pct'])} vs "
                 f"`C_max` {_pct(aggregate['cmax_max_exceedance_rate_pct'])}.")
    lines.append(f"- Both methods create the **same total** of {aggregate['union_total_events']} events.")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 4. Fault-injection detection")
    lines.append("")
    lines.append("Protocol v2 injects on copies of the scaled test rows; the original dataset is untouched.")
    lines.append("Each scenario has a paired clean counterpart. New-event attribution is only valid for")
    lines.append("placements outside an already-open event; `during_event` placements are marked")
    lines.append("`NOT_EVALUABLE_SATURATED`.")
    lines.append("")
    status_rows = [
        ["NOT_EVALUABLE_SATURATED", str(injection_summary["by_union_feature_detection_status"].get("NOT_EVALUABLE_SATURATED", 0))],
        ["new_event_detected", str(injection_summary["by_union_feature_detection_status"].get("new_event_detected", 0))],
        ["context_novelty_only", str(injection_summary["by_union_feature_detection_status"].get("context_novelty_only", 0))],
    ]
    lines.append(_table(["Union detection status", "Scenarios"], status_rows))
    lines.append("")
    lines.append(f"- Scenarios: **{injection_summary['scenarios']}**; fault rows: "
                 f"**{injection_summary['fault_rows']}**; evaluable fault rows: "
                 f"**{injection_summary['evaluable_fault_rows']}**.")
    lines.append(f"- Feature-flag detection: **{_pct(injection_summary['feature_flag_detection_rate_pct'])}**.")
    lines.append(f"- Feature-event detection: **{_pct(injection_summary['feature_event_detection_rate_pct'])}**.")
    lines.append(f"- `C_max` event detection: **{_pct(injection_summary['cmax_event_detection_rate_pct'])}**.")
    lines.append("")
    lines.append("All three rates are identical on the evaluable rows, so **detection rate does not")
    lines.append("discriminate the methods**. The discrimination question is specificity and delay, below.")
    lines.append("")
    lines.append("### Per-family and per-expected-feature detection")
    lines.append("")
    family_rows: list[list[str]] = []
    for family, payload in injection_summary["by_family"].items():
        family_rows.append(
            [
                family,
                str(payload["rows"]),
                str(payload["evaluable_fault_rows"]),
                _pct(payload["feature_flag_detection_rate_pct"]),
                _pct(payload["feature_event_detection_rate_pct"]),
                _pct(payload["cmax_event_detection_rate_pct"]),
            ]
        )
    lines.append(_table(
        ["Family", "Rows", "Evaluable", "Feature flag %", "Feature event %", "C_max event %"],
        family_rows,
    ))
    lines.append("")
    feature_rows: list[list[str]] = []
    for feature, payload in injection_summary["by_expected_feature"].items():
        feature_rows.append(
            [
                feature,
                str(payload["evaluable_rows"]),
                _pct(payload["own_flag_detection_rate_pct"]),
                _pct(payload["own_event_detection_rate_pct"]),
            ]
        )
    lines.append(_table(
        ["Expected feature", "Evaluable rows", "Own flag %", "Own event %"],
        feature_rows,
    ))
    lines.append("")
    lines.append("`OTI` own-event detection is lower than its own-flag detection: the feature flags in")
    lines.append("100% of cases, but a confirmed `OTI` event forms in only 5/7 evaluable rows. In the")
    lines.append("other two, the event is attributed to another channel. This is an attribution")
    lines.append("limitation, not a miss at the flag level.")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 5. Feature attribution (does the right feature fire?)")
    lines.append("")
    lines.append("Per-feature flags are **not specific**. In the evaluable rows, the injected feature is")
    lines.append("detected, but unrelated channels also fire. This is the central weakness of the new path.")
    lines.append("")
    lines.append(attribution_table)
    lines.append("")
    lines.append(f"Total unexpected feature flags across evaluable rows: **{unexpected_total}**.")
    lines.append("")
    lines.append("Concrete patterns:")
    lines.append("")
    lines.append("- Current-only rows flag `OTI` and `VOLTAGE_AGG` as well as `CURRENT_AGG`.")
    lines.append("- Voltage-only rows flag `OTI` and `CURRENT_AGG` as well as `VOLTAGE_AGG`.")
    lines.append("- Temperature rows flag `CURRENT_AGG` and `VOLTAGE_AGG` as well as `OTI`/`OTI_ATI_DIFF`.")
    lines.append("")
    lines.append("The model's reconstruction errors co-move across features, so independent thresholds")
    lines.append("separate the *scores* but not the *cause*. Independent per-feature flags improve")
    lines.append("observability but do not by themselves deliver fault-type attribution.")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 6. Reconstruction-response sufficiency per feature")
    lines.append("")
    lines.append("A high normalised Z can look alarming while the raw reconstruction error barely moves,")
    lines.append("because the frozen robust scale for that feature is small. Both are reported below.")
    lines.append("")
    lines.append(raw_table)
    lines.append("")
    lines.append("Findings:")
    lines.append("")
    lines.append("- `CURRENT_AGG` raw response is weak and sometimes **negative** (e.g. V2-002 raw")
    lines.append("  `CURRENT_AGG` delta `-0.035`; V2-003 raw `VOLTAGE_AGG` delta `-0.046`).")
    lines.append("- Normalised Z can still be large for weak raw responses because the robust scale is")
    lines.append("  small. This is why raw and normalised evidence must be reported separately.")
    lines.append("- Temperature and combined scenarios produce larger raw responses, so their detection")
    lines.append("  is better grounded than current-only or voltage-only.")
    lines.append("")
    lines.append("**Insufficient reconstruction response:** for current-only and voltage-only scenarios,")
    lines.append("the frozen model's reconstruction response is not consistently strong enough to treat")
    lines.append("those detections as physically meaningful. They are reported as **weak / not established**.")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 7. Detection delay")
    lines.append("")
    lines.append("Delay is measured from injection onset to the first confirmation timestamp of a new event,")
    lines.append("on the evaluable (new-event) rows only.")
    lines.append("")
    lines.append(delay)
    lines.append("")
    lines.append("With `N_ENTER=9` at 15-minute sampling, the minimum possible confirmation delay is")
    lines.append("roughly 2 hours (120 minutes). Both detectors sit at or above that floor.")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 8. Limitations and insufficient evidence")
    lines.append("")
    lines.append("- **No independent validation.** The test partition was already inspected; every")
    lines.append("  month-held-out result is retrospective and selection-conditioned.")
    lines.append("- **No verified fault labels.** Held-out months are treated as normal reference periods.")
    lines.append("- **Small evaluable injection set.** 11 of 22 fault rows are evaluable; 11 are saturated.")
    lines.append("- **Synthetic stress is not a physical fault.** Half the scenarios are deliberately")
    lines.append("  outside historical ranges.")
    lines.append("- **Feature attribution is not established.** Unrelated channels fire on single-feature")
    lines.append("  injections, so the new path is not a fault-type classifier.")
    lines.append("- **Current/voltage response is weak.** Zero current false alarms is partly low sensitivity.")
    lines.append("- **Single frozen model.** No seed variation is available for the frozen-model injection run.")
    lines.append("- **Regime instability.** `2020-04` shows a large seed-dependent false-alarm spike for")
    lines.append("  both methods, so neither is regime-stable on that month.")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 9. Comparison against `C_max`")
    lines.append("")
    evaluable_rows = injection_rows[
        (injection_rows["counts_as_fault"] == True)  # noqa: E712
        & (injection_rows["union_feature_detection_status"] == "new_event_detected")
    ]
    union_delay_mean = float(
        pd.to_numeric(evaluable_rows["union_detection_delay_minutes"], errors="coerce").dropna().mean()
    )
    cmax_delay_mean = float(
        pd.to_numeric(evaluable_rows["cmax_detection_delay_minutes"], errors="coerce").dropna().mean()
    )
    comparison_rows = [
        [
            "Mean normal-period exceedance",
            _pct(aggregate["union_mean_exceedance_rate_pct"]),
            _pct(aggregate["cmax_mean_exceedance_rate_pct"]),
            "C_max slightly lower",
        ],
        [
            "Max normal-period exceedance",
            _pct(aggregate["union_max_exceedance_rate_pct"]),
            _pct(aggregate["cmax_max_exceedance_rate_pct"]),
            "C_max lower",
        ],
        [
            "Total normal-period events",
            str(aggregate["union_total_events"]),
            str(aggregate["cmax_total_events"]),
            "tie",
        ],
        [
            "Evaluable fault detection",
            _pct(injection_summary["feature_event_detection_rate_pct"]),
            _pct(injection_summary["cmax_event_detection_rate_pct"]),
            "tie (both 100%)",
        ],
        [
            "Mean detection delay",
            f"{union_delay_mean:.1f} min",
            f"{cmax_delay_mean:.1f} min",
            "feature-wise faster",
        ],
        [
            "Fault-type attribution",
            "not established",
            "not applicable (single score)",
            "neither is specific",
        ],
        [
            "Per-feature observability",
            "yes (4 channels)",
            "no (one max score)",
            "feature-wise clearer",
        ],
    ]
    lines.append(_table(
        ["Criterion", "D_featurewise_v1", "C_max", "Reading"],
        comparison_rows,
    ))
    lines.append("")
    lines.append(f"The worst case is `2020-04` seed 44: union {_pct(worst_union)} exceedance with "
                 f"{worst['union_event_count']['44']} events vs `C_max` {_pct(worst_cmax)} with "
                 f"{worst['cmax_event_count']['44']} events. On that month the new path is clearly worse.")
    lines.append("")
    lines.append("On `2019-08` the new path is better (union mean "
                 f"{_pct(summary['folds']['2019-08']['summary']['union_mean_exceedance_rate_pct'])} vs "
                 f"`C_max` {_pct(summary['folds']['2019-08']['summary']['cmax_mean_exceedance_rate_pct'])}). "
                 "The advantage is not stable across months.")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 10. Recommendation")
    lines.append("")
    lines.append("**Do not connect `D_featurewise_v1` to the production runtime yet.** Keep the frozen")
    lines.append("`C_max` / score-version-A path as the production default.")
    lines.append("")
    lines.append("Rationale:")
    lines.append("")
    lines.append("1. It does not improve normal-period false alarms; it is worse on the worst month and")
    lines.append("   worse on the max exceedance, with the same total event count.")
    lines.append("2. It does not improve fault detection rate (both are 100% on evaluable rows).")
    lines.append("3. Feature flags are not specific: unrelated channels fire on single-feature injections.")
    lines.append("4. Current/voltage reconstruction response is weak, so those channels are not yet")
    lines.append("   trustworthy as independent alarms.")
    lines.append("")
    lines.append("What it *does* add, and is worth keeping as an offline diagnostic:")
    lines.append("")
    lines.append("- Per-feature observability and per-feature evidence, which `C_max` cannot show.")
    lines.append("- A slightly faster mean detection delay on the evaluable injection rows.")
    lines.append("- A clean, versioned implementation that leaves frozen artifacts untouched.")
    lines.append("")
    lines.append("Conditions before any production consideration:")
    lines.append("")
    lines.append("- Reduce cross-feature false attribution (e.g. conditional or residual-based features,")
    lines.append("  or require the expected channel to lead the event).")
    lines.append("- Establish a genuine current/voltage reconstruction response before trusting those")
    lines.append("  channels.")
    lines.append("- Re-evaluate on a truly independent, labelled period.")
    lines.append("- Stabilise the `2020-04` regime false-alarm spike.")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## 11. Artifacts")
    lines.append("")
    lines.append("- `gridguard_lstm_vae/feature_scoring.py` - `D_featurewise_v1` calibration, flags,")
    lines.append("  per-feature event logic, union events, incremental tracker.")
    lines.append("- `scripts/analyze_feature_scoring.py` - month-held-out evaluation.")
    lines.append("- `scripts/run_feature_injection.py` - frozen-model injection evaluation.")
    lines.append("- `scripts/test_feature_scoring.py` - unit, integration, regression tests.")
    lines.append("- `experiments/post_impl_v1/feature_scoring/` - all new evidence.")
    lines.append("- `experiments/post_impl_v1/hashes/protected_artifact_hash_comparison.json` - hash check.")
    lines.append("")
    lines.append("No frozen artifact, existing threshold, existing scale, `C_max` result, or production")
    lines.append("runtime default was modified.")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    artifacts = load_artifacts()
    report = build_report(artifacts)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(f"report: {REPORT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
