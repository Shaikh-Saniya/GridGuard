"""Work 6 - supplementary threshold evidence.

Documents, from already-saved CV outputs:
  * candidate threshold statistics (median, MAD, percentiles),
  * leave-one-inner-month-out sensitivity of the combined threshold,
  * outer month-block exceedance and seed variation,
  * per-segment outer exceedance for the selected primary version (C_max).

No threshold is selected or changed here; the frozen inner-derived thresholds are
used as-is.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from gridguard_lstm_vae import config as C  # noqa: E402
from gridguard_lstm_vae.scoring_versions import (  # noqa: E402
    aggregate,
    derive_feature_scales,
    normalize_errors,
    score_A,
    score_B,
    score_C,
)

FEATURES = list(C.FEATURE_COLUMNS)
TRANSFORMER = [f for f in FEATURES if f != "ATI"]


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def _segments(timestamps: pd.Series) -> np.ndarray:
    ts = pd.to_datetime(timestamps).reset_index(drop=True)
    segment = np.zeros(len(ts), dtype=int)
    current = 0
    for i in range(1, len(ts)):
        if ts.iloc[i] - ts.iloc[i - 1] != pd.Timedelta(minutes=C.SAMPLING_INTERVAL_MINUTES):
            current += 1
        segment[i] = current
    return segment


def main() -> int:
    exp = PROJECT_DIR / "experiments" / "post_impl_v1"
    manifest = json.loads((exp / "cv" / "cv_manifest.json").read_text(encoding="utf-8"))
    report: dict[str, Any] = {
        "report_type": "work6_threshold_evidence",
        "note": "Supplementary evidence only; no threshold was changed after viewing outer results.",
        "folds": {},
    }
    for fold, info in manifest["folds"].items():
        if info.get("status") != "OK":
            report["folds"][fold] = {"status": "INSUFFICIENT_EVIDENCE", "reason": info.get("reason")}
            continue
        threshold_payload = json.loads(
            (exp / "thresholds" / f"fold_{fold}_thresholds.json").read_text(encoding="utf-8")
        )
        scales = json.loads(
            (exp / "feature_scales" / f"fold_{fold}_scales.json").read_text(encoding="utf-8")
        )["scales"]

        # Rebuild inner OOF scores for leave-one-month-out threshold sensitivity.
        frames = []
        for month in info["train_months"]:
            path = exp / "cv" / f"outer_{fold}" / "inner" / f"heldout_{month}" / "inner_oof_scores.csv"
            if path.exists():
                frame = pd.read_csv(path)
                frame["inner_month"] = month
                frames.append(frame)
        inner = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        sensitivity: dict[str, Any] = {}
        if not inner.empty:
            errors = inner[[f"feature_mse_{f}" for f in FEATURES]].to_numpy(dtype=float)
            z = normalize_errors(errors, scales, FEATURES)
            versions = {
                "A": score_A(errors),
                "B_max": aggregate(z, FEATURES, FEATURES, "max"),
                "B_mean": score_B(z, FEATURES),
                "C_max": aggregate(z, FEATURES, TRANSFORMER, "max"),
                "C_mean": score_C(z, FEATURES)[0],
            }
            for version, scores in versions.items():
                full = float(np.percentile(scores, 97.5))
                loo = []
                for month in inner["inner_month"].unique():
                    subset = scores[inner["inner_month"].to_numpy() != month]
                    if len(subset):
                        loo.append(float(np.percentile(subset, 97.5)))
                sensitivity[version] = {
                    "full_threshold_p97_5": full,
                    "leave_one_month_out_min": float(np.min(loo)) if loo else None,
                    "leave_one_month_out_max": float(np.max(loo)) if loo else None,
                    "leave_one_month_out_range": float(np.max(loo) - np.min(loo)) if loo else None,
                }

        # Per-segment outer exceedance for C_max, per seed.
        per_seed = {}
        for seed_dir in sorted((exp / "cv" / f"outer_{fold}").glob("seed_*")):
            seed = seed_dir.name.split("_")[1]
            scores = pd.read_csv(seed_dir / "heldout_scores.csv", parse_dates=["endpoint_timestamp"])
            errors = scores[[f"feature_mse_{f}" for f in FEATURES]].to_numpy(dtype=float)
            z = normalize_errors(errors, scales, FEATURES)
            combined = aggregate(z, FEATURES, TRANSFORMER, "max")
            threshold = float(
                threshold_payload["thresholds"]["C_max"]["threshold"]["threshold_value"]
            )
            segments = _segments(scores["endpoint_timestamp"])
            rates = {}
            for segment in np.unique(segments):
                mask = segments == segment
                rates[str(int(segment))] = float((combined[mask] > threshold).mean() * 100.0)
            per_seed[seed] = {
                "overall_exceedance_pct": float((combined > threshold).mean() * 100.0),
                "per_segment_exceedance_pct": rates,
                "segments": int(len(rates)),
            }

        report["folds"][fold] = {
            "status": "EVALUATED",
            "threshold_candidates": {
                version: threshold_payload["thresholds"][version]["threshold"]
                for version in ("A", "B_max", "B_mean", "C_max", "C_mean")
            },
            "leave_one_inner_month_out_sensitivity": sensitivity,
            "outer_C_max_per_seed": per_seed,
        }

    out = exp / "reports" / "work6_threshold_evidence.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(_jsonable(report), indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"report: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
