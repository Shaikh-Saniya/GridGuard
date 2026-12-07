"""Generate deterministic, schema-valid synthetic Transformer replay sources."""

from __future__ import annotations

import csv
import json
import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
OUTPUT_DIR = REPO_ROOT / "baseline_precheck" / "synthetic_sensor_sources"
MANIFEST_PATH = OUTPUT_DIR / "manifest.json"
FIELDNAMES = (
    "DeviceTimeStamp",
    "ATI",
    "OTI",
    "OTI_ATI_DIFF",
    "CURRENT_AGG",
    "VOLTAGE_AGG",
)
START = datetime(2026, 1, 1)

SCENARIOS: dict[int, tuple[int, str]] = {
    6: (105, "OTI warning-tier readings; ATI and OTI difference remain below their configured activation thresholds."),
    7: (105, "Low-voltage activation at the configured 220 V boundary."),
    8: (105, "Combined ATI, OTI-critical, and temperature-difference activation; the interacting rules are intentional."),
    9: (105, "High-current activation at the configured 150 A boundary."),
    10: (105, "ATI activation at the configured 42 degC boundary."),
    13: (104, "Mildly varying valid sensor stream with enough readings for frozen Layer 2 inference."),
    14: (128, "Thermal sensor excursion followed by baseline readings; configured rules determine outputs."),
    15: (100, "One deliberately missing current value tests input-quality handling."),
    16: (120, "Combined high-temperature sensor values for simultaneous safety-rule evaluation."),
    17: (144, "Transient thermal sensor excursion followed by baseline readings."),
    18: (104, "OTI critical readings followed by values in the warning tier."),
    19: (104, "Repeated identical timestamp and sensor payload for duplicate-reading validation."),
    20: (120, "Sustained OTI warning readings while other sensor values remain nominal."),
    21: (112, "Valid readings with an eight-hour timestamp discontinuity."),
    22: (100, "One deliberately invalid current token tests numeric-input validation."),
    23: (100, "One deliberately missing voltage value tests missing-feature validation."),
    24: (104, "Missing input followed by valid readings."),
    25: (95, "Ninety-five valid readings deliberately remain below the approved 96-reading inference window."),
}


def _base_values(index: int) -> dict[str, float]:
    ati = 24.0 + math.sin(index / 12.0)
    oti = ati + 2.5 + math.sin(index / 17.0) * 0.2
    return {
        "ATI": ati,
        "OTI": oti,
        "OTI_ATI_DIFF": oti - ati,
        "CURRENT_AGG": 82.0 + math.sin(index / 9.0) * 3.0,
        "VOLTAGE_AGG": 240.0 + math.sin(index / 14.0) * 1.5,
    }


def _profile_values(case_number: int, index: int, count: int) -> dict[str, float | str]:
    value_index = index - 1 if case_number == 19 and index == 98 else index
    values: dict[str, float | str] = _base_values(value_index)

    if case_number == 6:
        values.update(ATI=40.0, OTI=47.0, OTI_ATI_DIFF=7.0)
    elif case_number == 7:
        values["VOLTAGE_AGG"] = 220.0
    elif case_number == 8:
        values.update(ATI=42.0, OTI=50.0, OTI_ATI_DIFF=8.0)
    elif case_number == 9:
        values["CURRENT_AGG"] = 150.0
    elif case_number == 10:
        values.update(ATI=42.0, OTI=44.0, OTI_ATI_DIFF=2.0)
    elif case_number == 14 and 96 <= index < 108:
        values.update(ATI=35.0, OTI=38.0, OTI_ATI_DIFF=3.0)
    elif case_number == 15 and index == count - 1:
        values["CURRENT_AGG"] = ""
    elif case_number == 16:
        values.update(ATI=43.0, OTI=51.0, OTI_ATI_DIFF=8.0)
    elif case_number == 17 and 96 <= index < 112:
        values.update(ATI=36.0, OTI=39.0, OTI_ATI_DIFF=3.0)
    elif case_number == 18:
        if 96 <= index < 100:
            values.update(ATI=40.0, OTI=51.0, OTI_ATI_DIFF=11.0)
        elif 100 <= index < 104:
            values.update(ATI=40.0, OTI=46.0, OTI_ATI_DIFF=6.0)
    elif case_number == 20:
        values.update(ATI=40.0, OTI=47.0, OTI_ATI_DIFF=7.0)
    elif case_number == 22 and index == count - 1:
        values["CURRENT_AGG"] = "invalid"
    elif case_number == 23 and index == count - 1:
        values["VOLTAGE_AGG"] = ""
    elif case_number == 24 and index == 96:
        values["CURRENT_AGG"] = ""

    return values


def _timestamp(case_number: int, index: int) -> datetime:
    if case_number == 19 and index == 98:
        return START + timedelta(minutes=15 * 97)
    discontinuity = timedelta(hours=8) if case_number == 21 and index >= 100 else timedelta()
    return START + timedelta(minutes=15 * index) + discontinuity


def _write_case(case_number: int, row_count: int) -> dict[str, Any]:
    case_id = f"CASE-{case_number:02d}"
    filename = f"{case_id}.csv"
    path = OUTPUT_DIR / filename
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES, lineterminator="\n")
        writer.writeheader()
        for index in range(row_count):
            values = _profile_values(case_number, index, row_count)
            row: dict[str, Any] = {
                "DeviceTimeStamp": _timestamp(case_number, index).isoformat(timespec="seconds"),
            }
            row.update(
                {
                    field: (
                        value
                        if isinstance(value, str)
                        else f"{value:.6f}"
                    )
                    for field, value in values.items()
                }
            )
            writer.writerow(row)

    return {
        "case_id": case_id,
        "source_type": "SYNTHETIC",
        "path": str(path.relative_to(REPO_ROOT)),
        "source_note": SCENARIOS[case_number],
        "readings": row_count,
        "generation_version": "transformer_replay_sources_v1",
    }


def main() -> None:
    cases = [
        _write_case(case_number, row_count)
        for case_number, (row_count, _note) in sorted(SCENARIOS.items())
    ]
    MANIFEST_PATH.write_text(
        json.dumps(
            {
                "manifest_version": "transformer_replay_sources_v1",
                "schema": {
                    "columns": list(FIELDNAMES),
                    "timestamp_timezone": "Asia/Kolkata",
                    "units": {
                        "ATI": "degC",
                        "OTI": "degC",
                        "OTI_ATI_DIFF": "degC",
                        "CURRENT_AGG": "A",
                        "VOLTAGE_AGG": "V",
                    },
                    "sampling_interval_minutes": 15,
                },
                "cases": cases,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Generated {len(cases)} deterministic CSV sources at {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
