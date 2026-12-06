"""Work 3 runner — fault-injection protocol v2 on the frozen production model.

Uses frozen-model robust scales derived from calibration errors (calibration is
held-out for the frozen model, so the scales are leakage-free). The original
Phase 4 injection results are never modified.
"""

from __future__ import annotations

import argparse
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
from gridguard_lstm_vae import data as D  # noqa: E402
from gridguard_lstm_vae.events import EventPolicy, run_event_logic  # noqa: E402
from gridguard_lstm_vae.injection_v2 import run_injection_v2  # noqa: E402
from gridguard_lstm_vae.model import load_model_from_checkpoint, resolve_device  # noqa: E402
from gridguard_lstm_vae.scoring_versions import derive_feature_scales  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fault-injection protocol v2.")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--out", type=Path,
                        default=PROJECT_DIR / "experiments" / "post_impl_v1" / "injection_v2")
    args = parser.parse_args(argv)

    args.out.mkdir(parents=True, exist_ok=True)
    device = resolve_device(args.device)
    checkpoint_path = C.MODELS_DIR / "lstm_vae_best.pt"
    model, _ = load_model_from_checkpoint(checkpoint_path, device)
    threshold_config = json.loads((C.EVALUATION_DIR / "selected_threshold.json").read_text(encoding="utf-8"))
    policy = EventPolicy(
        entry_threshold=float(threshold_config["threshold_value"]),
        exit_ratio=float(threshold_config["event_policy"]["exit_ratio"]),
        n_enter=int(threshold_config["event_policy"]["n_enter"]),
        n_exit=int(threshold_config["event_policy"]["n_exit"]),
    )

    # Frozen-model robust scales from calibration errors (held-out for this model).
    calibration = pd.read_csv(C.SCORES_DIR / "calibration_scores.csv")
    error_columns = [f"feature_mse_{f}" for f in C.FEATURE_COLUMNS]
    scales = derive_feature_scales(calibration[error_columns].to_numpy(dtype=float), list(C.FEATURE_COLUMNS))
    (args.out / "frozen_model_scales.json").write_text(
        json.dumps({"derived_from": "frozen model calibration errors (held-out for the frozen model)",
                    "scales": scales}, indent=2), encoding="utf-8")

    test_frame = pd.read_csv(C.SCORES_DIR / "test_scores.csv", parse_dates=["endpoint_timestamp"])
    output = run_injection_v2(model, device=device, policy=policy,
                              feature_scales=scales, test_frame=test_frame)

    frame = pd.DataFrame(output["results"])
    frame.to_csv(args.out / "injection_v2_results.csv", index=False, float_format="%.10g")
    summary = {
        "protocol": "fault-injection v2",
        "model": "frozen production checkpoint (sha256 verified by phase scripts)",
        "scenarios": int(len(frame)),
        "placements": output["zone_endpoint_counts"],
        "categories": {str(key): int(value) for key, value in
                       frame["category"].value_counts().items()},
        "by_detection_status": {str(key): int(value) for key, value in
                                frame["detection_status"].value_counts().items()},
        "interpretation": {
            "new_event_detected": "a new confirmed event started at/after the injection onset",
            "NOT_EVALUABLE_SATURATED": "injection inside an already-open event: new-event "
                                       "attribution impossible; score-level uplift is the evidence",
            "not_detected": "no new event and no escalation evidence",
        },
        "seed": 42,
    }
    (args.out / "injection_v2_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps({k: summary[k] for k in ("scenarios", "placements", "by_detection_status")}, indent=2))
    print(f"results: {args.out / 'injection_v2_results.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
