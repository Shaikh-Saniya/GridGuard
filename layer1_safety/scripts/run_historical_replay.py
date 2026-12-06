"""Historical replay of the complete supplied dataset (Layer 1 spec §17, §20).

Runs the full rule engine over ``training_ready.csv`` (17,164 readings),
compares results with the earlier simplified-replay diagnostic expectations,
and writes a machine-readable replay report plus diagnostic evidence.

The replay is deterministic: source timestamps only, no wall clock.
"""

from __future__ import annotations

import csv
import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from layer1_safety.engine.safety_engine import SafetyEngine  # noqa: E402
from layer1_safety.models.rule import RuleSet  # noqa: E402
from layer1_safety.replay.csv_replay_adapter import replay_csv  # noqa: E402

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"
DATASET = (
    REPO_ROOT
    / "ml/conditional_lstm_vae/layer2/gridguard_layer2/backend/data/processed/model_ready/training_ready.csv"
)
REPORTS_DIR = Path(__file__).resolve().parents[1] / "reports"


def monthly_column_stats(csv_path: Path, column: str) -> dict[str, dict[str, float]]:
    """Per-month count/min/mean/max/p95 for one raw column (diagnostics)."""

    values: dict[str, list[float]] = defaultdict(list)
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            raw = (row.get(column) or "").strip()
            if not raw:
                continue
            month = row["DeviceTimeStamp"][:7]
            values[month].append(float(raw))
    stats: dict[str, dict[str, float]] = {}
    for month, samples in sorted(values.items()):
        ordered = sorted(samples)
        stats[month] = {
            "count": len(ordered),
            "min": ordered[0],
            "mean": sum(ordered) / len(ordered),
            "p95": ordered[int(len(ordered) * 0.95)],
            "max": ordered[-1],
        }
    return stats


def main() -> int:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    rule_set = RuleSet.load(CONFIG_DIR)

    print("Layer 1 historical replay")
    print(f"  dataset: {DATASET}")
    print(f"  configuration: {rule_set.configuration_version}")
    print(f"  hash: {rule_set.settings.configuration_hash}")

    started = time.perf_counter()
    engine = SafetyEngine(rule_set)
    report = replay_csv(engine, DATASET, device_id="T1")
    elapsed = time.perf_counter() - started

    # Diagnostics required by §17 (comparison values, not acceptance targets).
    voltage_by_month = monthly_column_stats(DATASET, "VOLTAGE_AGG")
    current_by_month = monthly_column_stats(DATASET, "CURRENT_AGG")
    oti_by_month = monthly_column_stats(DATASET, "OTI")
    ati_by_month = monthly_column_stats(DATASET, "ATI")

    dec_apr_months = [m for m in voltage_by_month if m >= "2019-12"]
    dec_apr_voltage_min = min(voltage_by_month[m]["min"] for m in dec_apr_months)
    dec_apr_voltage_rows = sum(voltage_by_month[m]["count"] for m in dec_apr_months)
    dataset_voltage_max = max(stats["max"] for stats in voltage_by_month.values())

    alerts = engine.all_alerts()
    current_alerts = [a for a in alerts if a["rule_id"] == "L1_CURRENT_HIGH"]
    oti_alerts = [a for a in alerts if a["rule_id"] == "L1_OTI_WARNING"]
    oti_critical = [a for a in oti_alerts if a["current_severity"] == "critical" or a["initial_severity"] == "critical"]
    low_voltage_alerts = [a for a in alerts if a["rule_id"] == "L1_VOLTAGE_LOW"]
    high_voltage_alerts = [a for a in alerts if a["rule_id"] == "L1_VOLTAGE_HIGH"]

    current_alert_months = defaultdict(int)
    for alert in current_alerts:
        if alert["started_at"]:
            current_alert_months[alert["started_at"][:7]] += 1

    low_voltage_alert_months = defaultdict(int)
    for alert in low_voltage_alerts:
        if alert["started_at"]:
            low_voltage_alert_months[alert["started_at"][:7]] += 1

    diagnostics = {
        "expectation_source": "Section 17 comparison values from the earlier simplified replay; not acceptance targets.",
        "investigation_low_voltage_alert_months": {
            "description": (
                "Section 17 expects no low-voltage activation in December-April. "
                "These are the start months of the observed low-voltage alerts."
            ),
            "low_voltage_alert_start_months": dict(sorted(low_voltage_alert_months.items())),
            "all_alerts_started_before_december": all(
                (a["started_at"] or "9999")[:7] < "2019-12" for a in low_voltage_alerts
            ),
        },
        "investigation_oti_critical_definition": {
            "description": (
                "The simplified replay counted OTI alerts by peak severity; this "
                "engine promotes to CRITICAL only after three consecutive readings "
                "at or above 50 degC (direct or escalated). Alerts whose peak "
                "reached 50 degC without three consecutive readings remain WARNING."
            ),
            "oti_alerts_with_peak_at_or_above_50": sum(
                1 for a in oti_alerts if a["peak_value"] is not None and a["peak_value"] >= 50.0
            ),
            "oti_alerts_current_or_initial_critical": len(oti_critical),
        },
        "investigation_gap_affected_alerts": {
            "description": (
                "Simplified replay reported 15 current alerts affected by gaps. "
                "This engine resets counters at gaps and marks interrupted alerts "
                "STALE; the counts below show alerts whose lifecycle contains a "
                "stale episode."
            ),
            "alerts_with_stale_episode": sum(
                1 for a in alerts if any(h.get("event") == "marked_stale" for h in a["history"])
            ),
        },
        "voltage_low_activation_december_to_april": {
            "expected": "absent (reported minimum 237.0 V in that period)",
            "observed_min_voltage_dec_apr": dec_apr_voltage_min,
            "observed_dec_apr_rows": dec_apr_voltage_rows,
            "low_voltage_alerts": len(low_voltage_alerts),
            "matches_expectation": len(low_voltage_alerts) == 0 and dec_apr_voltage_min >= 237.0,
        },
        "voltage_high_activation": {
            "expected": "absent when dataset maximum stays below 260 V",
            "observed_dataset_voltage_max": dataset_voltage_max,
            "high_voltage_alerts": len(high_voltage_alerts),
            "matches_expectation": len(high_voltage_alerts) == 0 and dataset_voltage_max < 260.0,
        },
        "current_150_135": {
            "expected_from_simplified_replay": {
                "alerts": 54,
                "abnormal_row_pct": 3.8,
                "gap_affected_alerts": 15,
            },
            "observed_alerts": len(current_alerts),
            "observed_alert_months": dict(sorted(current_alert_months.items())),
            "monthly_current_p95": {
                month: stats["p95"] for month, stats in current_by_month.items()
            },
            "monthly_current_max": {
                month: stats["max"] for month, stats in current_by_month.items()
            },
        },
        "oti_severity": {
            "expected_from_simplified_replay": {
                "oti_alerts": "approximately 43",
                "critical_alerts": "approximately 7",
            },
            "observed_oti_alerts": len(oti_alerts),
            "observed_critical_involving_alerts": len(oti_critical),
        },
        "seasonality_note": (
            "Historical current alerts concentrate in July-October. The monthly "
            "current distribution above documents this; a lack of alerts in "
            "November-April does not prove every abnormal condition is detected."
        ),
    }

    report["replay_wall_seconds"] = round(elapsed, 2)
    report["diagnostics"] = diagnostics
    report["gap_handling_note"] = (
        "The gap-aware engine resets counters at gaps, marks interrupted alerts "
        "STALE and closes them after the six-hour timeout; counts therefore can "
        "differ from the earlier simplified replay. Differences are expected and "
        "documented rather than tuned away."
    )
    report["determinism"] = {
        "mode": "source timestamps only; wall clock never used for timeout decisions",
        "end_of_stream": "no explicit end timestamp supplied; unresolved stale alerts remain STALE",
    }

    report_path = REPORTS_DIR / "layer1_replay_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"  rows: {report['row_count']} accepted={report['accepted']} "
          f"rejected={report['rejected']} duplicates={report['duplicate_ignored']}")
    print(f"  gaps: {report['gap_count']} (max {report['gap_durations_seconds']['max'] / 3600:.1f} h)")
    print(f"  missing-param observations: {report['missing_parameter_observations']}; "
          f"invalid: {report['invalid_parameter_observations']}")
    print(f"  alerts: {len(alerts)} by rule: {report['alert_counts_by_rule']}")
    print(f"  by severity: {report['alert_counts_by_severity']}; "
          f"by status: {report['alert_counts_by_status']}")
    print(f"  OTI: {len(oti_alerts)} alerts, {len(oti_critical)} critical-involved "
          f"(expected ~43 / ~7)")
    print(f"  current: {len(current_alerts)} alerts (simplified replay: 54); months: "
          f"{dict(sorted(current_alert_months.items()))}")
    print(f"  Dec-Apr voltage min: {dec_apr_voltage_min:.1f} V "
          f"(low-voltage alerts: {len(low_voltage_alerts)})")
    print(f"  dataset voltage max: {dataset_voltage_max:.1f} V "
          f"(high-voltage alerts: {len(high_voltage_alerts)})")
    print(f"  wall time: {elapsed:.1f}s")
    print(f"  report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
