"""Verify the frozen Layer 2 dataset before any model development starts.

Usage (from the repository root or anywhere else):

    python ml/conditional_lstm_vae/scripts/verify_dataset.py

The script is read-only with respect to the dataset.  It writes a JSON report
and a Markdown summary under ``ml/conditional_lstm_vae/artifacts/reports/phase1``
and exits non-zero if any critical integrity check fails.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from gridguard_lstm_vae import config as C  # noqa: E402
from gridguard_lstm_vae.data import validate_dataset  # noqa: E402


def _markdown_report(report: dict[str, Any]) -> str:
    summary = report.get("summary", {})
    dataset = report.get("dataset", {})
    final_dataset = dataset.get("final_dataset", {})
    splits = dataset.get("splits", {})
    calibration = report.get("calibration_diagnostics", {})
    environment = report.get("environment", {})

    lines: list[str] = []
    lines.append("# GridGuard LSTM-VAE - Phase 1 Dataset Verification")
    lines.append("")
    lines.append(f"- **Status:** `{report.get('status', 'unknown').upper()}`")
    lines.append(f"- **Generated (UTC):** `{report.get('generated_at_utc')}`")
    lines.append(
        f"- **Critical checks:** {summary.get('critical_passed', 0)}/"
        f"{summary.get('critical_checks', 0)} passed"
    )
    lines.append(f"- **Dataset directory:** `{dataset.get('dataset_dir')}`")
    lines.append("")

    if final_dataset:
        lines.append("## Final dataset")
        lines.append("")
        lines.append(
            f"`training_ready.csv`: **{final_dataset.get('rows')} rows x "
            f"{len(final_dataset.get('columns', []))} columns** "
            f"({final_dataset.get('start')} to {final_dataset.get('end')})"
        )
        lines.append("")

    if splits:
        lines.append("## Split summary")
        lines.append("")
        lines.append(
            "| Split | Raw rows | Windows | Segments | Eligible | Contributing "
            "| Endpoint range |"
        )
        lines.append("|---|---:|---:|---:|---:|---:|---|")
        for split in C.SPLIT_ORDER:
            info = splits.get(split)
            if not info:
                lines.append(f"| {split} | - | - | - | - | - | - |")
                continue
            lines.append(
                f"| {split} | {info['raw_rows']} | {info['windows']} | "
                f"{info['segments']} | {info['eligible_segments']} | "
                f"{info['contributing_segments']} | "
                f"{info['endpoint_min']} to {info['endpoint_max']} |"
            )
        lines.append("")

    if calibration:
        lines.append("## Calibration coverage (limitation, not a failure)")
        lines.append("")
        lines.append(
            f"- Scored windows: **{calibration.get('windows')}** "
            f"(= {calibration.get('scored_endpoint_hours')} endpoint-hours)"
        )
        lines.append(
            f"- Represented segments: **{calibration.get('represented_segments')}**; "
            f"segments that actually produce windows: "
            f"**{calibration.get('contributing_segments')}**"
        )
        largest = calibration.get("largest_segment", {})
        lines.append(
            f"- Largest contributing segment: **{largest.get('windows')} windows "
            f"({largest.get('share_pct', 0):.1f}%)**, segment_index "
            f"{largest.get('segment_index')}, final_segment_id "
            f"{largest.get('final_segment_id')}"
        )
        lines.append(
            f"- Elapsed span of scored endpoints: "
            f"**{calibration.get('elapsed_span_hours'):.2f} hours**"
        )
        lines.append(
            "- Overlapping stride-1 windows are not independent observations; "
            "the calibration threshold will therefore be provisional."
        )
        lines.append("")

    failures = [check for check in report.get("checks", []) if not check["passed"]]
    if failures:
        lines.append("## Failed checks")
        lines.append("")
        lines.append("| Check | Critical | Reason |")
        lines.append("|---|---|---|")
        for check in failures:
            lines.append(
                f"| `{check['name']}` | {'yes' if check['critical'] else 'no'} | "
                f"{check.get('reason') or ''} |"
            )
        lines.append("")

    lines.append("## All checks")
    lines.append("")
    lines.append("| Check | Critical | Result | Reason |")
    lines.append("|---|---|---|---|")
    for check in report.get("checks", []):
        lines.append(
            f"| `{check['name']}` | {'yes' if check['critical'] else 'no'} | "
            f"{'PASS' if check['passed'] else 'FAIL'} | "
            f"{check.get('reason') or ''} |"
        )
    lines.append("")

    lines.append("## Environment")
    lines.append("")
    for key, value in environment.items():
        lines.append(f"- `{key}`: `{value}`")
    lines.append("")

    hashes = report.get("hashes_sha256", {})
    if hashes:
        lines.append("<details>")
        lines.append("<summary>SHA-256 provenance hashes</summary>")
        lines.append("")
        lines.append("| File | SHA-256 |")
        lines.append("|---|---|")
        for path, digest in hashes.items():
            lines.append(f"| `{path}` | `{digest}` |")
        lines.append("")
        lines.append("</details>")
        lines.append("")

    lines.append("## Limitations")
    lines.append("")
    for limitation in report.get("limitations", []):
        lines.append(f"- {limitation}")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify the frozen Layer 2 dataset used by Phases 2-4."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=C.PHASE1_REPORT_DIR / "dataset_verification.json",
        help="Path for the JSON report.",
    )
    parser.add_argument(
        "--markdown",
        type=Path,
        default=None,
        help="Path for the Markdown summary (defaults next to the JSON).",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Only print the final status line.",
    )
    args = parser.parse_args(argv)

    C.ensure_output_dirs()
    report = validate_dataset()

    output_path = args.output
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    markdown_path = args.markdown or output_path.with_suffix(".md")
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(_markdown_report(report), encoding="utf-8")

    summary = report["summary"]
    if not args.quiet:
        print("GridGuard LSTM-VAE - Phase 1 dataset verification")
        print(f"Dataset: {report['dataset'].get('dataset_dir')}")
        print(
            f"Status: {report['status'].upper()} "
            f"({summary['critical_passed']}/{summary['critical_checks']} "
            "critical checks passed)"
        )
        splits = report["dataset"].get("splits", {})
        for split in C.SPLIT_ORDER:
            info = splits.get(split)
            if not info:
                print(f"  {split:<12} NOT VALIDATED")
                continue
            print(
                f"  {split:<12} rows={info['raw_rows']:>5} "
                f"windows={info['windows']:>4} "
                f"segments={info['segments']:>3} "
                f"eligible={info['eligible_segments']:>2} "
                f"endpoints={info['endpoint_min']} .. {info['endpoint_max']}"
            )
        calibration = report.get("calibration_diagnostics", {})
        if calibration:
            largest = calibration.get("largest_segment", {})
            print(
                "  calibration  "
                f"{calibration['windows']} windows / "
                f"{calibration['contributing_segments']} segments / "
                f"largest share {largest.get('share_pct', 0):.1f}% / "
                f"{calibration['scored_endpoint_hours']} endpoint-hours"
            )
        if summary["critical_failed"]:
            print("Failed checks:")
            for check in report["checks"]:
                if check["critical"] and not check["passed"]:
                    print(f"  FAIL {check['name']}: {check.get('reason')}")
        print(f"JSON report: {output_path}")
        print(f"Markdown:    {markdown_path}")
    else:
        print(f"{report['status'].upper()} - {output_path}")

    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
