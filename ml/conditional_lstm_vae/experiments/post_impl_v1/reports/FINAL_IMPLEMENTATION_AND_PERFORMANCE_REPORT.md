# GridGuard AI — Final Post-Implementation Correction and Verification Report

**Label for all month-held-out results:** `RETROSPECTIVE_MONTH_HELD_OUT_CROSS_VALIDATION`
**Selection-conditioned:** yes — the architecture was pre-selected on the existing validation set.
**Test set status:** already inspected; it is **not** untouched.

This report separates **Implementation verification** from **Performance evidence**.
A passing implementation test does not establish successful anomaly detection.

---

## 1. What changed

| Work | Change | Artifact |
|---|---|---|
| 1 | Layer 1 append-only severity history, `max_severity`, idempotent `critical_episode_count`, migration, restore | `layer1_safety/models/alert.py`, `engine/alert_manager.py`, `persistence/*`, `tests/test_severity_history.py` |
| 2 | Original 0/29 preserved verbatim; corrected label `NOT_EVALUABLE_SATURATED`; implementation/performance separation | `reports/work2_evaluation_status_correction.json`, `reports/WORK2_EVALUATION_STATUS_CORRECTION.md` |
| 3 | Fault-injection protocol v2: paired clean/injected, five features, grounded vs synthetic stress, placements, seeds, full measurements | `gridguard_lstm_vae/injection_v2.py`, `scripts/run_injection_v2.py`, `experiments/post_impl_v1/injection_v2/` |
| 4 | Calendar-month-blocked outer CV, 96-reading purge both sides, per-fold scalers, inner leave-one-month-out OOF, seeds 42/43/44 | `gridguard_lstm_vae/cv.py`, `scripts/run_month_cv.py`, `experiments/post_impl_v1/cv/` |
| 5 | Robust feature scales (`median`, `MAD×1.4826`, IQR/floor fallback), score versions A/B/C, `S_max` primary / `S_mean` alternative | `gridguard_lstm_vae/scoring_versions.py`, `scripts/analyze_cv_results.py` |
| 6 | One combined threshold per version calibrated on the combined score (no OR-of-five) | `experiments/post_impl_v1/thresholds/` |
| 7 | Reliability monitor `NORMAL/WATCH/DEGRADED/UNRELIABLE/INSUFFICIENT_EVIDENCE`, no threshold auto-adjustment | `gridguard_lstm_vae/reliability.py`, `experiments/post_impl_v1/reliability/` |
| 8 | Retrospective month-held-out evaluation with frozen inner-derived values | `experiments/post_impl_v1/month_held_out/`, `reports/work8_retrospective_month_held_out_summary.json` |
| 9 | Event settings verified (`N_ENTER=9`, `EXIT_RATIO=0.80`, `N_EXIT=3`); fragmentation reported; no merge policy invented | `scripts/verify_event_config.py`, `reports/work9_event_configuration_verification.json` |
| 10 | Layer 2 contract extension (score version, normalised features, ATI novelty, provenance, reliability, warm-up/validity) | `gridguard_lstm_vae/layer2_runtime.py`, `reports/WORK10_LAYER2_CONTRACT.md` |

## 2. What did **not** change

* Frozen Phase 2 checkpoint, Phase 3 threshold `1.2131887987199024`, calibration/validation/test scores.
* Original Phase 4 report and plots, including the 0/29 injection result.
* Original datasets and preprocessing outputs.
* Layer 1 thresholds, rule logic and escalation criteria.
* Layer 2 event settings: no `N_EXIT=4`, no 120-minute hold, no 240-minute merge gap.
* Layer 3 was **not** implemented.
* No protected artifact was edited. Hash comparison: **27/27 unchanged, 0 changed, 0 missing**.

## 3. Implementation verification — PASSED

| Check | Result |
|---|---|
| Layer 1 severity history append-only, episode counting, stale/resume, duplicate/retry, restart, multi-device | **PASS** (144 Layer 1 tests) |
| Original 0/29 preserved verbatim and labelled `NOT_EVALUABLE_SATURATED` | **PASS** |
| Fault-injection v2 reproducible, all five features, grounded/synthetic separation | **PASS** |
| 10 outer month folds, 90 inner models, 3 seeds, purge ≥96 readings, per-fold scalers | **PASS** |
| Inner-derived scales/thresholds frozen before outer evaluation; no outer-month use | **PASS** |
| Score versions A/B/C and `S_max`/`S_mean` preserved; selection inner-only | **PASS** |
| ATI-only injections labelled context novelty, never transformer-fault detections | **PASS** |
| Reliability cut-offs evidence-derived or `INSUFFICIENT_EVIDENCE`; threshold never auto-adjusted | **PASS** |
| `UNRELIABLE` suspends Layer 2 confirmation; raw scores preserved; Layer 1 independent | **PASS** |
| Event settings verified; forbidden settings absent; spans 120 min / 30 min | **PASS** |
| Layer 2 contract fields and warm-up/invalid-input behaviour | **PASS** (8 Phase 5 checks + acceptance tests) |
| Protected artifacts unchanged | **PASS** |
| Full test suites | **247 passed** (Layer 1 144, ML 48, backend 55) |

## 4. Performance evidence — measured, mixed, and partly not evaluable

### 4.1 Month-held-out exceedance (retrospective, selection-conditioned)

Outer aggregate across 10 months × 3 seeds:

| Version | Mean exceedance | Max exceedance | Mean score |
|---|---:|---:|---:|
| A (original five-feature mean) | 2.08% | 37.81% | 1.113 |
| B_max (five-feature normalised, max) | 3.95% | 53.97% | 3.041 |
| B_mean | 2.58% | 51.23% | 0.965 |
| **C_max (selected, four transformer variables, max)** | **3.95%** | **53.97%** | **2.708** |
| C_mean (alternative) | 1.15% | 9.35% | 0.956 |

**Selection:** `C_max` was selected on inner OOF evidence only, because A and B include ATI
in the alert score and C excludes it. `C_mean` is reported but was **not** selected after
viewing held-out results.

**Failure reported, not hidden:** C_max exceedance is 18.5–23.7% in 2019-08 and 53.97% for
seed 44 in 2020-04. The March–April regime remains poorly represented. C_mean happens to
perform better on 2020-04 (7.67–9.35%), but using that to switch versions would be
outer-fold selection and is therefore not done.

### 4.2 Reliability

* **9 of 10 folds:** `INSUFFICIENT_EVIDENCE` because one inner month dominates the
  block-rate distribution. No cut-offs were invented.
* **2020-04:** cut-offs `DERIVED`; final state `NORMAL`.
* Reliability cut-offs are therefore **not** established for operational use.

### 4.3 Fault-injection protocol v2 (synthetic stress, frozen model, test partition)

24 scenario/placement rows (12 scenarios × 2 usable zones): 9 before-open, 438 during-event,
5 after-close, 0 cooldown, 0 normal (the partition has only 10 strictly normal endpoints).

| Category / family | Mean score uplift (version A units) |
|---|---:|
| Historically grounded — temperature | +0.263 |
| Historically grounded — combined (OTI+current, OTI+voltage) | +0.432 |
| Historically grounded — current | +0.014 |
| Historically grounded — voltage | −0.019 |
| Synthetic stress — combined | +1.280 |
| Synthetic stress — context-inconsistent | +1.143 |
| Synthetic stress — temperature | +1.119 |
| Synthetic stress — current | +0.099 |
| Synthetic stress — voltage | +0.051 |
| ATI-only context novelty | +0.194 (never a fault detection) |

Per-version uplift is also recorded in the results (`score_uplift_by_version`). Normalised
versions (B/C) are on a different scale and are not directly comparable in absolute units.

Detection status: 21 new events, 2 context-novelty-only, 1 `NOT_EVALUABLE_SATURATED`.
New-event attribution is impossible for most placements because the frozen test partition is
dominated by open events; **score-level uplift is the valid sensitivity evidence**, and
event-level detection/delay is **NOT EVALUABLE** there. Synthetic stress scenarios are not
proven physical faults.

### 4.4 Event fragmentation

Frozen baseline test partition: 4 events, 0 re-openings within 240 minutes, 0.85 events/24h.
Retrospective C_max folds: fragmentation is reported per fold/seed in
`work9_event_configuration_verification.json`; no merge policy exists or was invented.

## 5. Performance status (explicit)

| Criterion | Status |
|---|---|
| Normal-condition score distributions | **MEASURED** |
| Threshold exceedance / regime transfer | **FAILED** for 2019-08 and 2020-04 (C_max) |
| Fault-injection score response | **MEASURED** (synthetic stress; uplift evidence) |
| New-event detection / detection delay | **NOT EVALUABLE** (saturated test partition) |
| False-alarm rate / precision / recall | **NOT EVALUABLE** (no fault ground truth) |
| Seasonal/regime stability | **FAILED** for the March–April regime |
| Feature sensitivity | **MEASURED** — temperature/combined respond; current/voltage weak |
| Reliability-state calibration | **INSUFFICIENT_EVIDENCE** in 9/10 folds |
| Certified operational false-alarm limit | **NOT EVALUABLE** |

## 6. Does the available data support the claimed operating behaviour?

**No certified operational claim is supported.** The data supports:

* a reproducible implementation,
* a leakage-controlled retrospective evaluation,
* evidence that temperature/combined abnormalities raise the score,
* evidence that the frozen threshold transfers poorly to March–April,
* evidence that current/voltage sensitivity is weak.

It does **not** support a guaranteed false-alarm rate, month-specific thresholds, real-world
fault recall, or independent validation of architecture selection. Additional representative
normal data and verified fault labels are required.

## 7. Reproduction commands

Run from the repository root (`C:\Grid-Guard-Ai-main (1)\Grid-Guard-Ai-main`).
Run the three test suites **separately**: `layer1_safety/tests` and `backend/tests` contain
same-named test modules (`test_validity.py`, `test_ws_broadcast.py`, ...), so a single
combined pytest invocation collides at collection time. Individually all suites pass.

```powershell
# 1. Layer 1 severity-history and regression tests
python -m pytest layer1_safety/tests -q

# 2. New post-implementation acceptance tests (Works 2-10)
python -m pytest ml/conditional_lstm_vae/scripts/test_post_impl_verification.py -q

# 3. Existing ML contract/event-logic tests
python -m pytest ml/conditional_lstm_vae/scripts -q

# 4. Backend regression tests
python -m pytest backend/tests -q

# 5. Full 120-run month-held-out CV (10 outer months x 3 seeds + 90 inner models; ~45 min CPU)
python ml/conditional_lstm_vae/scripts/run_month_cv.py

# 6. Post-process CV: scales, score versions A/B/C, combined thresholds, reliability, outer evaluation
python ml/conditional_lstm_vae/scripts/analyze_cv_results.py

# 7. Fault-injection protocol v2
python ml/conditional_lstm_vae/scripts/run_injection_v2.py

# 7b. Supplementary threshold evidence (candidate stats, leave-one-month-out sensitivity)
python ml/conditional_lstm_vae/scripts/report_threshold_evidence.py

# 8. Event configuration + fragmentation verification
python ml/conditional_lstm_vae/scripts/verify_event_config.py

# 9. Phase 5 Layer 2 runtime verification
python ml/conditional_lstm_vae/scripts/verify_layer2_runtime.py

# 10. Protected-artifact hash comparison (must report 27/27 unchanged)
python ml/conditional_lstm_vae/scripts/verify_protected_hashes.py
```

## 8. Artifact index

* `experiments/post_impl_v1/cv/` — 10 outer folds, per-fold scalers, 90 inner OOF files, 30 outer models.
* `experiments/post_impl_v1/feature_scales/` — per-fold inner-derived robust scales.
* `experiments/post_impl_v1/thresholds/` — per-fold combined thresholds for A/B/C × max/mean.
* `experiments/post_impl_v1/reliability/` — per-fold reliability rule evidence.
* `experiments/post_impl_v1/month_held_out/` — outer evaluation and reliability timelines.
* `experiments/post_impl_v1/injection_v2/` — protocol v2 results and summary.
* `experiments/post_impl_v1/reports/` — Work 1, 2, 6, 8, 9, 10, the event-configuration
  changelog and this final report.
* `experiments/post_impl_v1/hashes/` — baseline inventory and comparison.
