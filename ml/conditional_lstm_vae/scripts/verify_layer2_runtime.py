"""Phase 5 - standalone Layer 2 runtime verification.

Verifies, with saved evidence:

1. Frozen artifact loading and hash validation.
2. Tracker/batch event-state equivalence (shared event-state implementation).
3. Warm-up: 95 valid readings return WARMING_UP with no score; the 96th
   produces a deterministic score.
4. Invalid input never enters the buffer and never produces a score.
5. A timestamp gap clears the buffer and requires a fresh warm-up.
6. Multi-device isolation.
7. Repeatability: identical readings produce identical outputs.
8. Health/readiness reporting.

Writes ``artifacts/reports/phase5/layer2_standalone_verification.json``.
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
from gridguard_lstm_vae import data as D  # noqa: E402
from gridguard_lstm_vae.events import EndpointEventTracker, EventPolicy, run_event_logic  # noqa: E402
from gridguard_lstm_vae.layer2_runtime import STATUS_WARMING_UP, Layer2Runtime  # noqa: E402


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, np.bool_):
        return bool(value)
    return value


def _reading(ts: str, ati=30.0, oti=36.0, current=100.0, voltage=240.0) -> dict[str, Any]:
    return {
        "timestamp": ts,
        "ATI": ati,
        "OTI": oti,
        "OTI_ATI_DIFF": oti - ati,
        "CURRENT_AGG": current,
        "VOLTAGE_AGG": voltage,
    }


def main() -> int:
    C.ensure_output_dirs()
    report_dir = C.PHASE4_REPORT_DIR.parent / "phase5"
    report_dir.mkdir(parents=True, exist_ok=True)
    checks: list[dict[str, Any]] = []

    def add_check(name: str, passed: bool, details: Any = None) -> None:
        checks.append({"name": name, "passed": bool(passed), "details": _jsonable(details)})

    runtime = Layer2Runtime(device="cpu")

    # 1. Artifact loading and integrity.
    add_check(
        "frozen_artifacts_loaded",
        runtime.ready,
        {
            "checkpoint": runtime.artifacts["checkpoint"],
            "threshold": runtime.artifacts["threshold"],
            "errors": runtime.artifacts["errors"],
        },
    )

    # 2. Tracker/batch equivalence on a stochastic stream with gaps and NaNs.
    rng = np.random.default_rng(11)
    scores = rng.gamma(2.0, 0.4, size=400).tolist()
    scores[50] = np.nan
    timestamps = pd.date_range("2020-03-01", periods=len(scores), freq="15min").tolist()
    timestamps = [ts + pd.Timedelta(hours=2) if index == 200 else ts for index, ts in enumerate(timestamps)]
    policy = EventPolicy(
        entry_threshold=runtime.threshold_value,
        exit_ratio=runtime.policy.exit_ratio,
        n_enter=runtime.policy.n_enter,
        n_exit=runtime.policy.n_exit,
    )
    tracker = EndpointEventTracker(policy, event_prefix="EQ")
    tracker_confirmations = []
    tracker_states = []
    for ts, score in zip(timestamps, scores):
        decision = tracker.update(pd.Timestamp(ts), score)
        tracker_states.append(decision["event_state"])
        if decision["event_confirmed"]:
            tracker_confirmations.append(decision["event_confirmed"]["event_start_timestamp"])
    frame = pd.DataFrame(
        {"endpoint_timestamp": timestamps, "segment_index": 1, "anomaly_score": scores}
    )
    batch_events, batch_annotated = run_event_logic(frame, policy, event_prefix="EQ")
    batch_states = batch_annotated["event_state"].tolist()
    batch_confirmations = (
        batch_events["event_start_timestamp"].tolist()
        if not batch_events.empty
        else []
    )
    states_match = tracker_states == batch_states
    confirmations_match = tracker_confirmations == batch_confirmations
    add_check(
        "tracker_matches_batch_event_logic",
        states_match and confirmations_match,
        {
            "states_match": states_match,
            "confirmations_match": confirmations_match,
            "tracker_events": len(tracker_confirmations),
            "batch_events": len(batch_confirmations),
        },
    )

    # 3. Warm-up with real cadence from one contiguous segment.
    test_raw = D.load_raw_split("test")
    segmented = D.with_segment_ids(test_raw)
    segment_sizes = segmented.groupby("segment_index").size().sort_values(ascending=False)
    largest_segment = int(segment_sizes.index[0])
    if int(segment_sizes.iloc[0]) < 100:
        raise RuntimeError("largest test segment has fewer than 100 rows; cannot verify warm-up")
    feed = segmented.loc[segmented["segment_index"] == largest_segment].iloc[:96]
    outputs = []
    for _, row in feed.iterrows():
        outputs.append(
            runtime.feed_reading(
                "T1",
                row["ts"].strftime("%Y-%m-%dT%H:%M:%S"),
                {feature: float(row[feature]) for feature in C.FEATURE_COLUMNS},
            )
        )
    warming = all(
        output.inference_status == "warming_up" and output.overall_score is None
        for output in outputs[:95]
    )
    final_ready = (
        outputs[95].inference_status == "ok"
        and outputs[95].overall_score is not None
        and outputs[95].window_start is not None
    )
    add_check(
        "warm_up_requires_96_consecutive_valid_readings",
        warming and final_ready,
        {
            "first_95_warming": warming,
            "96th_scored": final_ready,
            "score_96": outputs[95].overall_score,
            "window_start": outputs[95].window_start,
            "window_end": outputs[95].window_end,
        },
    )

    # 4. Invalid input never produces a score.
    invalid = runtime.feed_reading("T1", "2020-03-01T00:00:00", {"ATI": 30.0, "OTI": float("nan")})
    add_check(
        "invalid_input_rejected_without_score",
        invalid.inference_status == "invalid_input" and invalid.overall_score is None,
        {"reason": invalid.detail.get("reason")},
    )

    # 5. Gap clears the buffer and forces a fresh warm-up.
    runtime_gap = Layer2Runtime(device="cpu")
    for _, row in feed.iterrows():
        runtime_gap.feed_reading(
            "T1",
            row["ts"].strftime("%Y-%m-%dT%H:%M:%S"),
            {feature: float(row[feature]) for feature in C.FEATURE_COLUMNS},
        )
    gap_time = (feed.iloc[95]["ts"] + pd.Timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M:%S")
    after_gap = runtime_gap.feed_reading(
        "T1", gap_time, {feature: float(feed.iloc[0][feature]) for feature in C.FEATURE_COLUMNS}
    )
    add_check(
        "gap_clears_buffer_and_resets_warmup",
        after_gap.inference_status == "warming_up"
        and after_gap.detail.get("buffer_level") == 1
        and runtime_gap.buffers["T1"].gap_reset_count == 1,
        {
            "inference_status": after_gap.inference_status,
            "buffer_level": after_gap.detail.get("buffer_level"),
            "gap_reset_count": runtime_gap.buffers["T1"].gap_reset_count,
        },
    )

    # 6. Multi-device isolation.
    runtime_multi = Layer2Runtime(device="cpu")
    for index, (_, row) in enumerate(feed.iloc[:50].iterrows()):
        ts = row["ts"].strftime("%Y-%m-%dT%H:%M:%S")
        runtime_multi.feed_reading(
            "A", ts, {feature: float(row[feature]) for feature in C.FEATURE_COLUMNS}
        )
        runtime_multi.feed_reading(
            "B", ts, {feature: float(row[feature]) + 1.0 for feature in C.FEATURE_COLUMNS}
        )
    levels = {
        device: runtime_multi.buffers[device].raw_values[-1]
        for device in ("A", "B")
    }
    isolated = levels["A"] != levels["B"] and len(runtime_multi.buffers) == 2
    add_check(
        "multi_device_buffers_isolated",
        isolated,
        {"device_a_last": _jsonable(levels["A"]), "device_b_last": _jsonable(levels["B"])},
    )

    # 7. Repeatability.
    runtime_repeat_a = Layer2Runtime(device="cpu")
    runtime_repeat_b = Layer2Runtime(device="cpu")
    last_a = last_b = None
    for runtime_repeat, sink in ((runtime_repeat_a, "a"), (runtime_repeat_b, "b")):
        for _, row in feed.iterrows():
            output = runtime_repeat.feed_reading(
                "T1",
                row["ts"].strftime("%Y-%m-%dT%H:%M:%S"),
                {feature: float(row[feature]) for feature in C.FEATURE_COLUMNS},
            )
            if sink == "a":
                last_a = output
            else:
                last_b = output
    repeatable = (
        runtime_repeat_a.buffers["T1"].windows_scored == 1
        and runtime_repeat_b.buffers["T1"].windows_scored == 1
        and last_a is not None
        and last_b is not None
        and last_a.overall_score == last_b.overall_score
        and last_a.feature_errors == last_b.feature_errors
    )
    add_check(
        "repeated_inference_is_reproducible",
        repeatable,
        {"windows_scored_each": 1, "score": last_a.overall_score if last_a else None},
    )

    # 8. Health.
    health = runtime.health()
    add_check(
        "health_and_readiness_reported",
        health["status"] in ("READY", "DEGRADED")
        and health["window_size"] == 96
        and "T1" in health["devices"],
        {"status": health["status"], "devices": list(health["devices"])},
    )

    all_passed = all(check["passed"] for check in checks)
    report = {
        "report_type": "phase5_layer2_standalone_verification",
        "generated_at_utc": D.utc_now_iso(),
        "status": "passed" if all_passed else "failed",
        "health": _jsonable(health),
        "checks": checks,
        "limitations": [
            "The runtime is an offline standalone module; no live feed exists.",
            "It performs no Layer 3 logic and never modifies frozen artifacts.",
        ],
    }
    output = report_dir / "layer2_standalone_verification.json"
    output.write_text(
        json.dumps(_jsonable(report), indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"{'PASSED' if all_passed else 'FAILED'} - {len(checks)} checks; report: {output}")
    for check in checks:
        if not check["passed"]:
            print(f"  FAIL {check['name']}: {json.dumps(check['details'])[:200]}")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
