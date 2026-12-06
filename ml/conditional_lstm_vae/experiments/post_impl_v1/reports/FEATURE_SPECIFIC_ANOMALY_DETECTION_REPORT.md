# Feature-Specific Anomaly Detection - Version D (`D_featurewise_v1`)

**Evidence label:** `RETROSPECTIVE_MONTH_HELD_OUT_CROSS_VALIDATION`  
**Selection-conditioned:** yes - the base architecture was pre-selected on the existing validation set.  
**Independent validation:** no. The test partition was already inspected in earlier work.  
**Production runtime connected:** no - the runtime default remains score version A.  

This report compares a new, versioned scoring path (`D_featurewise_v1`) against the
existing `C_max` baseline. It does not overwrite, replace, or connect any frozen artifact.

---

## 1. What the new path does

- Scores four transformer-fault channels **independently**: `OTI`, `OTI_ATI_DIFF`,
  `CURRENT_AGG`, `VOLTAGE_AGG`.
- `ATI` is **context novelty only** and never receives an alert threshold.
- Each feature keeps its **own reconstruction error**, its **own threshold**, its
  **own anomaly flag**, and its **own event state machine**. One feature crossing
  cannot be hidden by another feature's score.
- The union view is the logical OR of the four independent feature events.
- The frozen event policy is unchanged: `N_ENTER=9`, `EXIT_RATIO=0.80`, `N_EXIT=3`.

### Threshold policy (pre-registered)

- Family-wise target: **2.5%** split across the four alert channels (Bonferroni).
- Threshold family / policy: `per_feature_empirical_percentile` / `bonferroni_familywise_2_5pct`.
- Per-feature percentile: `99.375`th percentile per feature.
- Calibrated from **inner out-of-fold normal reconstruction errors only**.
- No outer held-out month is used for threshold selection.

The per-feature threshold is a design choice, not a value selected from outer results.
An empirical percentile does **not** guarantee a false-alarm rate, and the OR-union
of four channels is **not** a calibrated probability.

### Frozen invariants (verified)

- 27/27 protected artifacts unchanged, 0 changed, 0 missing.
- Frozen production threshold `selected_threshold.json` remains
  `1.2131887987199024` with event policy `N_ENTER=9`, `EXIT_RATIO=0.80`, `N_EXIT=3`.
- `C_max`, frozen scales, frozen thresholds, and the production runtime default are untouched.

---

## 2. Per-feature thresholds (frozen model, calibration partition)

The injection run uses the frozen production model. Its feature thresholds are derived
from the 378-window calibration partition, which is held out
for the frozen model, so these are leakage-free for that model.

| Feature | Threshold (Z units) | Calibration windows |
|---|---|---|
| OTI | 1.143 | 378 |
| OTI_ATI_DIFF | 3.293 | 378 |
| CURRENT_AGG | 2.997 | 378 |
| VOLTAGE_AGG | 3.139 | 378 |

Frozen-model `C_max` baseline threshold: `3.238`.

Per-fold thresholds used for the month-held-out evaluation:

| Fold | OTI | OTI_ATI_DIFF | CURRENT_AGG | VOLTAGE_AGG | C_max threshold |
|---|---|---|---|---|---|
| 2019-07 | 4.724 | 24.018 | 4.838 | 3.594 | 14.321 |
| 2019-08 | 2.776 | 10.867 | 9.461 | 4.570 | 10.194 |
| 2019-09 | 3.242 | 22.370 | 9.029 | 3.243 | 13.408 |
| 2019-10 | 2.617 | 14.797 | 12.035 | 3.200 | 10.608 |
| 2019-11 | 3.367 | 16.650 | 3.854 | 1.347 | 9.514 |
| 2019-12 | 1.862 | 18.936 | 3.677 | 1.527 | 11.092 |
| 2020-01 | 2.184 | 17.267 | 3.772 | 1.510 | 9.979 |
| 2020-02 | 2.879 | 16.217 | 4.262 | 1.842 | 9.246 |
| 2020-03 | 7.009 | 22.293 | 4.530 | 13.180 | 13.558 |
| 2020-04 | 5.596 | 15.076 | 2.537 | 5.928 | 7.718 |

---

## 3. Normal-period false alarms on held-out months

Each held-out month has **no verified fault labels** and is treated as a normal
reference period. Event counts below are therefore normal-period false alarms, not
missed detections.

| Held-out month | Union exceedance % (s42/s43/s44) | C_max exceedance % (s42/s43/s44) | Mean union / C_max % | Union events (s42/s43/s44) | C_max events (s42/s43/s44) |
|---|---|---|---|---|---|
| 2019-07 | 0.00% / 0.00% / 0.00% | 0.00% / 0.00% / 0.00% | 0.00 / 0.00 | 0 / 0 / 0 | 0 / 0 / 0 |
| 2019-08 | 17.61% / 18.70% / 15.87% | 22.39% / 23.70% / 18.48% | 17.39 / 21.52 | 3 / 4 / 3 | 4 / 4 / 4 |
| 2019-09 | 0.00% / 0.00% / 0.00% | 0.00% / 0.00% / 0.00% | 0.00 / 0.00 | 0 / 0 / 0 | 0 / 0 / 0 |
| 2019-10 | 0.00% / 0.00% / 0.00% | 0.00% / 0.00% / 0.00% | 0.00 / 0.00 | 0 / 0 / 0 | 0 / 0 / 0 |
| 2019-11 | 0.00% / 0.00% / 0.00% | 0.00% / 0.00% / 0.00% | 0.00 / 0.00 | 0 / 0 / 0 | 0 / 0 / 0 |
| 2019-12 | 0.00% / 0.00% / 0.00% | 0.00% / 0.00% / 0.00% | 0.00 / 0.00 | 0 / 0 / 0 | 0 / 0 / 0 |
| 2020-01 | 0.00% / 0.00% / 0.00% | 0.00% / 0.00% / 0.00% | 0.00 / 0.00 | 0 / 0 / 0 | 0 / 0 / 0 |
| 2020-02 | 0.00% / 0.00% / 0.00% | 0.00% / 0.00% / 0.00% | 0.00 / 0.00 | 0 / 0 / 0 | 0 / 0 / 0 |
| 2020-03 | 0.00% / 0.00% / 0.00% | 0.00% / 0.00% / 0.00% | 0.00 / 0.00 | 0 / 0 / 0 | 0 / 0 / 0 |
| 2020-04 | 0.00% / 2.74% / 78.90% | 0.00% / 0.00% / 53.97% | 27.21 / 17.99 | 0 / 1 / 9 | 0 / 0 / 8 |

### Per-feature false alarms (30 fold-seed runs)

| Channel | Mean exceedance % | Max exceedance % | Confirmed events (30 fold-seed runs) |
|---|---|---|---|
| OTI | 2.09% | 40.55% | 8 |
| OTI_ATI_DIFF | 1.74% | 18.70% | 10 |
| CURRENT_AGG | 0.00% | 0.00% | 0 |
| VOLTAGE_AGG | 1.28% | 38.36% | 5 |
| Union (OR of the four) | 4.46% | 78.90% | 20 |
| C_max baseline | 3.95% | 53.97% | 20 |

**What the false-alarm evidence shows:**

- Eight of ten held-out months produce **zero** exceedances for both methods.
- `2019-08`: union mean 17.39% (driven by `OTI_ATI_DIFF` at 17.39%), while `C_max` is higher at 21.52%.
- `2020-04`: union mean 27.21% vs `C_max` 17.99%; worst seed 78.90% vs 53.97%.
- `CURRENT_AGG` produces **zero** false alarms in every held-out month, but Section 6
  shows its reconstruction response is also the weakest, so this is partly low sensitivity.
- Aggregate union mean exceedance 4.46% vs `C_max` 3.95%; union max 78.90% vs `C_max` 53.97%.
- Both methods create the **same total** of 20 events.

---

## 4. Fault-injection detection

Protocol v2 injects on copies of the scaled test rows; the original dataset is untouched.
Each scenario has a paired clean counterpart. New-event attribution is only valid for
placements outside an already-open event; `during_event` placements are marked
`NOT_EVALUABLE_SATURATED`.

| Union detection status | Scenarios |
|---|---|
| NOT_EVALUABLE_SATURATED | 11 |
| new_event_detected | 11 |
| context_novelty_only | 2 |

- Scenarios: **24**; fault rows: **22**; evaluable fault rows: **11**.
- Feature-flag detection: **100.00%**.
- Feature-event detection: **100.00%**.
- `C_max` event detection: **100.00%**.

All three rates are identical on the evaluable rows, so **detection rate does not
discriminate the methods**. The discrimination question is specificity and delay, below.

### Per-family and per-expected-feature detection

| Family | Rows | Evaluable | Feature flag % | Feature event % | C_max event % |
|---|---|---|---|---|---|
| combined | 6 | 3 | 100.00% | 100.00% | 100.00% |
| context_inconsistent | 2 | 1 | 100.00% | 100.00% | 100.00% |
| context_novelty | 2 | 0 | n/a | n/a | n/a |
| current | 4 | 2 | 100.00% | 100.00% | 100.00% |
| temperature | 6 | 3 | 100.00% | 100.00% | 100.00% |
| voltage | 4 | 2 | 100.00% | 100.00% | 100.00% |

| Expected feature | Evaluable rows | Own flag % | Own event % |
|---|---|---|---|
| OTI | 7 | 100.00% | 71.43% |
| OTI_ATI_DIFF | 7 | 100.00% | 100.00% |
| CURRENT_AGG | 5 | 100.00% | 100.00% |
| VOLTAGE_AGG | 4 | 100.00% | 100.00% |

`OTI` own-event detection is lower than its own-flag detection: the feature flags in
100% of cases, but a confirmed `OTI` event forms in only 5/7 evaluable rows. In the
other two, the event is attributed to another channel. This is an attribution
limitation, not a miss at the flag level.

---

## 5. Feature attribution (does the right feature fire?)

Per-feature flags are **not specific**. In the evaluable rows, the injected feature is
detected, but unrelated channels also fire. This is the central weakness of the new path.

| Scenario | Family | Expected feature(s) | Flagged features | Event features | Unexpected flags |
|---|---|---|---|---|---|
| V2-001 | temperature | OTI, OTI_ATI_DIFF | OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG | OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG | CURRENT_AGG, VOLTAGE_AGG |
| V2-002 | current | CURRENT_AGG | OTI, CURRENT_AGG, VOLTAGE_AGG | OTI, CURRENT_AGG, VOLTAGE_AGG | OTI, VOLTAGE_AGG |
| V2-003 | voltage | VOLTAGE_AGG | OTI, CURRENT_AGG, VOLTAGE_AGG | OTI, CURRENT_AGG, VOLTAGE_AGG | OTI, CURRENT_AGG |
| V2-004 | temperature | OTI, OTI_ATI_DIFF | OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG | OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG | CURRENT_AGG, VOLTAGE_AGG |
| V2-005 | combined | OTI, OTI_ATI_DIFF, CURRENT_AGG | OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG | OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG | VOLTAGE_AGG |
| V2-006 | combined | OTI, OTI_ATI_DIFF, VOLTAGE_AGG | OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG | OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG | CURRENT_AGG |
| V2-007 | temperature | OTI, OTI_ATI_DIFF | OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG | OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG | CURRENT_AGG, VOLTAGE_AGG |
| V2-008 | current | CURRENT_AGG | OTI, CURRENT_AGG, VOLTAGE_AGG | OTI, CURRENT_AGG, VOLTAGE_AGG | OTI, VOLTAGE_AGG |
| V2-009 | voltage | VOLTAGE_AGG | OTI, CURRENT_AGG, VOLTAGE_AGG | CURRENT_AGG, VOLTAGE_AGG | OTI, CURRENT_AGG |
| V2-011 | context_inconsistent | OTI, OTI_ATI_DIFF, CURRENT_AGG | OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG | OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG | VOLTAGE_AGG |
| V2-012 | combined | OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG | OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG | OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG | - |

Total unexpected feature flags across evaluable rows: **17**.

Concrete patterns:

- Current-only rows flag `OTI` and `VOLTAGE_AGG` as well as `CURRENT_AGG`.
- Voltage-only rows flag `OTI` and `CURRENT_AGG` as well as `VOLTAGE_AGG`.
- Temperature rows flag `CURRENT_AGG` and `VOLTAGE_AGG` as well as `OTI`/`OTI_ATI_DIFF`.

The model's reconstruction errors co-move across features, so independent thresholds
separate the *scores* but not the *cause*. Independent per-feature flags improve
observability but do not by themselves deliver fault-type attribution.

---

## 6. Reconstruction-response sufficiency per feature

A high normalised Z can look alarming while the raw reconstruction error barely moves,
because the frozen robust scale for that feature is small. Both are reported below.

| Scenario | Family | Expected | Raw delta (expected) | Norm. delta (expected) | Raw delta CURRENT | Norm. delta CURRENT | Raw delta VOLTAGE | Norm. delta VOLTAGE |
|---|---|---|---|---|---|---|---|---|
| V2-001 | temperature | OTI | -0.055 | -0.17 | 0.246 | 4.31 | 0.876 | 10.61 |
| V2-002 | current | CURRENT_AGG | -0.035 | -1.07 | -0.035 | -1.07 | -0.049 | -0.52 |
| V2-003 | voltage | VOLTAGE_AGG | -0.046 | -0.54 | 0.039 | 0.43 | -0.046 | -0.54 |
| V2-004 | temperature | OTI | -0.060 | -0.18 | 0.093 | 1.84 | 0.244 | 2.98 |
| V2-005 | combined | OTI | 0.025 | 0.08 | 0.149 | 2.30 | 0.679 | 8.35 |
| V2-006 | combined | OTI | -0.167 | -0.51 | 0.357 | 5.93 | 0.939 | 11.19 |
| V2-007 | temperature | OTI | 0.155 | 0.47 | 0.421 | 6.69 | 1.196 | 14.35 |
| V2-008 | current | CURRENT_AGG | 0.348 | 3.67 | 0.348 | 3.67 | -0.069 | -0.75 |
| V2-009 | voltage | VOLTAGE_AGG | 0.399 | 4.39 | 0.192 | 2.20 | 0.399 | 4.39 |
| V2-011 | context_inconsistent | OTI | 0.144 | 0.44 | 0.551 | 8.96 | 1.214 | 14.54 |
| V2-012 | combined | OTI | 0.106 | 0.32 | 0.862 | 14.00 | 1.581 | 18.91 |

Findings:

- `CURRENT_AGG` raw response is weak and sometimes **negative** (e.g. V2-002 raw
  `CURRENT_AGG` delta `-0.035`; V2-003 raw `VOLTAGE_AGG` delta `-0.046`).
- Normalised Z can still be large for weak raw responses because the robust scale is
  small. This is why raw and normalised evidence must be reported separately.
- Temperature and combined scenarios produce larger raw responses, so their detection
  is better grounded than current-only or voltage-only.

**Insufficient reconstruction response:** for current-only and voltage-only scenarios,
the frozen model's reconstruction response is not consistently strong enough to treat
those detections as physically meaningful. They are reported as **weak / not established**.

---

## 7. Detection delay

Delay is measured from injection onset to the first confirmation timestamp of a new event,
on the evaluable (new-event) rows only.

| Detector | Rows | Mean delay (min) | Min (min) | Max (min) |
|---|---|---|---|---|
| Union feature event | 11 | 132.3 | 120.0 | 195.0 |
| C_max event | 11 | 145.9 | 120.0 | 195.0 |

With `N_ENTER=9` at 15-minute sampling, the minimum possible confirmation delay is
roughly 2 hours (120 minutes). Both detectors sit at or above that floor.

---

## 8. Limitations and insufficient evidence

- **No independent validation.** The test partition was already inspected; every
  month-held-out result is retrospective and selection-conditioned.
- **No verified fault labels.** Held-out months are treated as normal reference periods.
- **Small evaluable injection set.** 11 of 22 fault rows are evaluable; 11 are saturated.
- **Synthetic stress is not a physical fault.** Half the scenarios are deliberately
  outside historical ranges.
- **Feature attribution is not established.** Unrelated channels fire on single-feature
  injections, so the new path is not a fault-type classifier.
- **Current/voltage response is weak.** Zero current false alarms is partly low sensitivity.
- **Single frozen model.** No seed variation is available for the frozen-model injection run.
- **Regime instability.** `2020-04` shows a large seed-dependent false-alarm spike for
  both methods, so neither is regime-stable on that month.

---

## 9. Comparison against `C_max`

| Criterion | D_featurewise_v1 | C_max | Reading |
|---|---|---|---|
| Mean normal-period exceedance | 4.46% | 3.95% | C_max slightly lower |
| Max normal-period exceedance | 78.90% | 53.97% | C_max lower |
| Total normal-period events | 20 | 20 | tie |
| Evaluable fault detection | 100.00% | 100.00% | tie (both 100%) |
| Mean detection delay | 132.3 min | 145.9 min | feature-wise faster |
| Fault-type attribution | not established | not applicable (single score) | neither is specific |
| Per-feature observability | yes (4 channels) | no (one max score) | feature-wise clearer |

The worst case is `2020-04` seed 44: union 78.90% exceedance with 9 events vs `C_max` 53.97% with 8 events. On that month the new path is clearly worse.

On `2019-08` the new path is better (union mean 17.39% vs `C_max` 21.52%). The advantage is not stable across months.

---

## 10. Recommendation

**Do not connect `D_featurewise_v1` to the production runtime yet.** Keep the frozen
`C_max` / score-version-A path as the production default.

Rationale:

1. It does not improve normal-period false alarms; it is worse on the worst month and
   worse on the max exceedance, with the same total event count.
2. It does not improve fault detection rate (both are 100% on evaluable rows).
3. Feature flags are not specific: unrelated channels fire on single-feature injections.
4. Current/voltage reconstruction response is weak, so those channels are not yet
   trustworthy as independent alarms.

What it *does* add, and is worth keeping as an offline diagnostic:

- Per-feature observability and per-feature evidence, which `C_max` cannot show.
- A slightly faster mean detection delay on the evaluable injection rows.
- A clean, versioned implementation that leaves frozen artifacts untouched.

Conditions before any production consideration:

- Reduce cross-feature false attribution (e.g. conditional or residual-based features,
  or require the expected channel to lead the event).
- Establish a genuine current/voltage reconstruction response before trusting those
  channels.
- Re-evaluate on a truly independent, labelled period.
- Stabilise the `2020-04` regime false-alarm spike.

---

## 11. Artifacts

- `gridguard_lstm_vae/feature_scoring.py` - `D_featurewise_v1` calibration, flags,
  per-feature event logic, union events, incremental tracker.
- `scripts/analyze_feature_scoring.py` - month-held-out evaluation.
- `scripts/run_feature_injection.py` - frozen-model injection evaluation.
- `scripts/test_feature_scoring.py` - unit, integration, regression tests.
- `experiments/post_impl_v1/feature_scoring/` - all new evidence.
- `experiments/post_impl_v1/hashes/protected_artifact_hash_comparison.json` - hash check.

No frozen artifact, existing threshold, existing scale, `C_max` result, or production
runtime default was modified.
