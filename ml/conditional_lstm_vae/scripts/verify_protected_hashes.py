"""Recompute and compare SHA-256 hashes of the protected baseline artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify protected artifact hashes.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument(
        "--baseline",
        type=Path,
        default=Path(__file__).resolve().parents[1]
        / "experiments"
        / "post_impl_v1"
        / "hashes"
        / "protected_baseline_hashes.json",
    )
    args = parser.parse_args(argv)

    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    result = {
        "report_type": "protected_artifact_hash_comparison",
        "baseline_file": str(args.baseline).replace("\\", "/"),
        "unchanged": [],
        "changed": [],
        "missing": [],
    }
    for relative, metadata in baseline["artifacts"].items():
        path = args.root / relative
        if not path.exists():
            result["missing"].append({"path": relative, "expected_sha256": metadata["sha256"]})
            continue
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual == metadata["sha256"]:
            result["unchanged"].append(relative)
        else:
            result["changed"].append(
                {"path": relative, "expected_sha256": metadata["sha256"], "actual_sha256": actual}
            )
    result["summary"] = {
        "total": len(baseline["artifacts"]),
        "unchanged": len(result["unchanged"]),
        "changed": len(result["changed"]),
        "missing": len(result["missing"]),
    }
    output = args.baseline.parent / "protected_artifact_hash_comparison.json"
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result["summary"], indent=2))
    print(f"report: {output}")
    return 0 if not result["changed"] and not result["missing"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
