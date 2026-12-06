# PowerSentinel AI — Deep Limitation Analysis and Improvement Plan

**Document type:** Investigation and planning report (analysis only — **nothing was implemented,
modified, retuned or overwritten**; all repository artifacts remain at their frozen baseline
values, and every number below was re-derived read-only from the repository).

**Date:** 2026-12-06
**Scope of evidence:** Layer 1 (`layer1_safety/`), Layer 2 (`ml/conditional_lstm_vae/`), the
Layer 2 preprocessing dataset (`layer2/.../model_ready/`), all frozen evaluation reports under
`ml/conditional_lstm_vae/artifacts/` and `layer1_safety/reports/`, plus new **read-only**
diagnostic computations performed for this report (scratch scripts in the system temp directory;
no repository file was created or changed except this document).

---

## 1. Executive summary

All five limitations were traced to root causes with repository evidence. The single most
important discovery is that **Limitations 1, 2 and 3 share one underlying cause**: the
transformer operated in regimes whose *joint* feature combinations were never observed during
training, and every frozen artifact (global scaler, global score threshold, single event policy)
assumes one stationary regime.

**Confirmed findings (with the strongest evidence):**

1. **The test period is a mixed regime never seen in training.** March/April 2020 has
   summer-like temperatures (ATI 28.97/30.81 °C, OTI 30.95/32.72 °C — comparable to July:
   ATI 29.59, OTI 32.78) **combined with winter-like electrical load** (CURRENT 63.3/61.0 A —
   comparable to January: 59.4 A; VOLTAGE 246.2/246.4 V — comparable to December: 246.9 V).
   Training data has CURRENT↔OTI correlation **+0.554** and CURRENT↔VOLTAGE **−0.766**: high
   load always co-occurred with high temperatures. Summer-temperature + winter-load is a jointly
   out-of-distribution combination, which is why the frozen LSTM-VAE scores the whole test period
   high (mean 1.212 vs calibration 0.888) — **not** because of any fault.
2. **The injection magnitudes are seasonally in-distribution.** "+3σ of the global training
   distribution" is a weak perturbation for this dataset: CURRENT +3σ = 201.7 A, but training
   July max = 213.6 A and August max = 223.0 A; VOLTAGE −3σ = 211.6 V vs training October min
   = 211.3 V and July/August minima of 159.9/150.2 V; OTI +3σ = 47.8 °C vs training max 54.0 °C.
   Only the *joint* inconsistency (e.g., OTI 47.8 °C with 61 A load, where training rows with
   OTI ≥ 45 °C average 109.9 A) explains why temperature injections still register.
3. **The event layer was fully saturated during evaluation:** a read-only census of the test
   partition under the frozen policy shows **10 of 452 endpoints in `normal` state** (2 runs,
   maximum length 9 — that is why the automated quiet-point search found nothing), 4 confirmed
   events covering 2020-03-29 → 2020-04-11, and the last event (E004) covering the *entire*
   largest test segment where all 29 injections were placed. Zero new-event detections is
   therefore a **confirmed consequence of saturation + evaluation placement**, not evidence that
   the model cannot respond: score-level uplift for temperature injections reaches +0.94.
4. **The score is structurally insensitive to current/voltage at the total-score level, for two
   compounding reasons:** (a) injected electrical values are seasonally in-distribution (item 2);
   (b) the total score is the *mean of five feature errors*, so an electrical feature-error
   change of +0.02 (current sustained) contributes only +0.004 to the total, while
   OTI_ATI_DIFF moves +1.53 under an OTI injection. Per-feature evidence exists (the runtime
   already computes it) but was not used as a detection signal.
5. **The Layer 1 "OTI critical 2 vs ~7" difference is a counting-definition artifact.** The
   frozen engine produced **6 critical episodes (1 direct + 5 escalations)** — matching the
   reference "~7" — but only **2 alerts retain a critical severity field** because downgrades
   reset `current_severity`. The implementation matches its written specification (§6.4 of the
   Layer 1 spec) and its 134 tests; no correction to the rules is warranted.

The recommended path (Section 9/13) is deliberately layered: **P0** items need no retraining and
no threshold change (drift detection, per-feature electrical sub-scores, saturation monitoring,
a corrected injection evaluation protocol); **P1** items require a new documented model version;
**P2** items require additional data that the current dataset cannot provide.

---

## 2. Repository files and modules inspected

**Code (read):**
- `ml/conditional_lstm_vae/gridguard_lstm_vae/`: `config.py`, `data.py`, `model.py`,
  `training.py`, `scoring.py`, `events.py`, `thresholds.py`, `analysis.py`,
  `layer_integration.py`, `baseline.py`, `injection.py`, `robustness.py`, `performance.py`,
  `layer2_runtime.py`, `contracts.py`, `plots.py`
- `ml/conditional_lstm_vae/scripts/`: `calibrate_thresholds.py`, `evaluate_model.py`,
  `train_lstm_vae.py`, `verify_*.py`, `test_phase3_logic.py`, `test_contracts.py`
- `layer1_safety/`: `config/rules.json`, `config/settings.json`, `engine/*` (validator,
  state_machine, stale_manager, alert_manager, safety_engine), `persistence/*`, `replay/*`,
  `README.md`

**Frozen reports (read, unmodified):**
- `artifacts/reports/phase1/dataset_verification.json`
- `artifacts/reports/phase2/phase2_training_report.json`, `model_reload_verification.json`
- `artifacts/reports/phase3/phase3_calibration_report.json`, `seasonal_investigation.json`,
  `feature_dominance_report.json`
- `artifacts/reports/phase4/phase4_evaluation_report.json`
- `artifacts/reports/phase5/layer2_standalone_verification.json`
- `artifacts/scores/{calibration,test}_scores.csv`, `baseline_scores.csv`,
  `artifacts/evaluation/{threshold_comparison,parameter_sensitivity,fault_injection_results,
  baseline_comparison}.csv`, `artifacts/evaluation/selected_threshold.json`
- `layer1_safety/reports/layer1_replay_report.json`
- `docs/AUTONOMOUS_IMPLEMENTATION_PROGRESS.md`, `docs/FINAL_IMPLEMENTATION_REPORT.md`

**Data (read-only):**
- `training_ready.csv` (17,164 rows), `scaled/train_scaled.csv`, split CSVs,
  `windows/*.npz` shapes, `scaler.json`, `window_counts.json`, `segment_manifest.csv`,
  `evaluation_pool.csv` (189 rows — confirmed untouched).

**New read-only diagnostics performed for this report** (scratch scripts in the system temp
directory; outputs quoted below): monthly raw-feature statistics over the full timeline; monthly
min/max for CURRENT/VOLTAGE; injection values mapped to raw units vs per-month training ranges;
within-segment vs total scaled variance; train cross-feature correlation matrix; per-feature
reconstruction error per split; score-vs-level correlations; calibration/test score quantiles;
a census of the test event layer under the frozen policy; a joint-plausibility analysis of the
injection magnitudes; per-feature injection error deltas; rolling-Z and fixed-reference-Z
distributions on calibration/test; and a Layer 1 OTI severity re-derivation on the same replay.

---

## 3–4. Root-cause analysis and evidence (per limitation)

### Limitation 1 — Threshold transfer failure

**Root cause classification: CONFIRMED (mechanism), with one LIKELY contributing factor.**

**Confirmed mechanism — non-stationary joint operating regime.** Monthly raw means across the
timeline:

| Month | ATI | OTI | CURRENT | VOLTAGE |
|---|---:|---:|---:|---:|
| 2019-07 | 29.59 | 32.78 | 90.8 | 233.6 |
| 2019-08 | 30.19 | 34.62 | 100.4 | 230.8 |
| 2019-11 | 25.85 | 27.33 | 71.5 | 244.0 |
| 2020-01 | 19.86 | 21.68 | 59.4 | 249.4 |
| 2020-02 (calibration) | 22.43 | 24.16 | 60.2 | 248.2 |
| 2020-03 (test) | 28.97 | 30.95 | 63.3 | 246.2 |
| 2020-04 (test) | 30.81 | 32.72 | 61.0 | 246.4 |

Training couples load with temperature (CURRENT↔OTI r = +0.554, CURRENT↔VOLTAGE r = −0.766).
The test period combines July-like temperatures with January-like load — a joint regime with no
training analogue. The frozen model reconstructs this badly *by design of its training
distribution*, so the score distribution shifts: calibration mean 0.888 / max 1.247 / skew −0.03
versus test mean 1.212 / max 1.355 / **skew −1.64** (the test scores pile up against a soft
ceiling: p95 = 1.281, p99 = 1.319). The frozen P97.5 = 1.21319 therefore sits at the *median* of
the test distribution (48.9% exceedance). Which feature breaks first is also confirmed: ATI
reconstruction error explodes out-of-season (train 0.797 → calibration 2.098 → test 2.133) while
VOLTAGE stays low (0.379 → 0.237 → 0.984) and score-vs-level correlations on validation are
ATI −0.817 / VOLTAGE +0.611.

**Likely contributing factor — single global threshold for one non-stationary process.** A
single scalar T fitted on one month cannot represent a process whose input distribution moves by
≈0.5–1.5 σ across months. This is a property of the *policy*, not of the data alone.

**Not the cause:** event-logic defects (the census shows the tracker behaves exactly as
specified); scaler errors (Phase 1 verified the scaler equals train-only statistics to 0.0);
data corruption (Phase 1: 149/149 checks, concat/hash evidence).

**Additional evidence:** a fixed-reference Z-score (train μ/σ, max over features) gives
calibration mean 2.00 / p95 3.41 vs test mean 1.67 / p95 3.11 — a *fixed* global reference flags
the winter calibration period *more* than the test period. This proves that neither a global
threshold nor a fixed global reference solves seasonality; the reference must be
condition-consistent.

### Limitation 2 — ATI-dominated score; weak current/voltage sensitivity

**Root cause classification: CONFIRMED (two compounding mechanisms), with a LIKELY
architecture/dilution factor.**

1. **CONFIRMED — injected electrical values are seasonally in-distribution.** Injection levels
   are defined as multiples of the *global* training σ, but the seasonal ranges are far wider:

   | Injection | Raw value | Training seasonal evidence |
   |---|---:|---|
   | CURRENT +3σ | 201.7 A | July max 213.6, Aug max 223.0, Sep max 200.4 |
   | VOLTAGE −3σ | 211.6 V | Oct min 211.3; Jul min 159.9; Aug min 150.2 |
   | OTI +3σ | 47.8 °C | training max 54.0 (99.0% of rows below) |
   | ATI −3σ (diff pattern) | 32.6/28.6 °C | training min 12.0 |

   A VAE trained across all seasons treats a 201.7 A current or a 211.6 V sag as *plausible
   summer behavior* and reconstructs it well.

2. **CONFIRMED — total-score dilution.** The score is the mean of five feature errors
   (S = Σ_f e_f / 5). Per-feature error deltas (injected − clean, whole-segment means):
   `oti_sudden`: **OTI_ATI_DIFF +1.53**, OTI +0.21, VOLTAGE +0.37 → total uplift +0.72;
   `current_sustained`: CURRENT **+0.022** → total +0.004; `voltage_sustained`: VOLTAGE
   **+0.078** → total +0.016. The model *does* respond to electrical injections at the
   feature level, but the mean washes a 5–20× smaller signal into the total.
   (A LIKELY additional factor: VOLTAGE has the lowest within-segment variability
   — within/total σ = 0.508 vs 0.638–0.751 for the others — so the LSTM decoder reconstructs
   it from context easily, further damping its error response.)

3. **Why temperature injections still register — joint implausibility.** Training rows with
   OTI ≥ 45 °C average **109.9 A** load and 39.2 °C ambient; the test segment context is ~61 A
   and ~30 °C. OTI 47.8 °C + 61 A is jointly out-of-distribution (the model has learned the
   CURRENT↔OTI coupling), so reconstruction fails — but *only through the joint structure*, not
   because 47.8 °C is unprecedented.

**Not the cause:** feature mis-normalization (scaler verified; all features are ~unit-variance
globally); missing training data for current/voltage (25 rows ≥190 A, 63 rows ≤215 V exist);
an architecture that cannot represent electrical features (per-feature CURRENT error on train is
0.820 — comparable to ATI's 0.797).

### Limitation 3 — Zero new-event detections across 29 injections

**Root cause classification: CONFIRMED (evaluation-design interaction with saturation); the
event tracker's single-event design is CONFIRMED as fit-for-spec but insufficient for this
question.**

- The frozen test census shows only **10 `normal` endpoints out of 452** (2 runs, max length 9),
  so the automated quiet-point search (`select_injection_point` requires 12 consecutive normal
  endpoints) legitimately failed and fell back to the largest test segment (57: 2020-04-09 →
  04-11, 206 windows) — which lies **entirely inside confirmed event E004** (106 anomalous
  endpoints, censored at data end). All 29 injections therefore started inside an open event;
  the tracker (per Phase 3 spec §3.9) has exactly one active event per continuous run, no
  escalation concept, and no secondary-alert concept, so no *new* event can begin.
- This is **not** evidence of weak anomaly detection: the same runs show clean score uplift up to
  +0.94 and OTI_ATI_DIFF error deltas of +1.53 — the *scoring* layer responded strongly.

### Limitation 4 — Rolling Z-score vs LSTM-VAE

**Root cause classification: CONFIRMED (mathematical property of the causal rolling estimator);
the comparison itself was fair within its documented caveats.**

- With a causal window w = 96 readings, a sustained level shift δ stops influencing Z after the
  window refills: E[Z] returns toward ≈1 within 24 h. Seasonal shifts act over weeks/months, so
  the rolling baseline is *structurally blind to them* — evidenced by test rolling-Z p95 = 2.32,
  p99 = 3.09, max = 4.16 against the frozen 2.289 threshold: exceedances exist (~5%) but never
  persist 9 consecutive readings → 0 events.
- Fairness: both detectors were calibrated on calibration data only and frozen before test
  evaluation; but they score different units (2,576 reading-endpoints vs 452 24-h window
  endpoints) and different quantities (per-reading max-Z vs mean window MSE) — event counts alone
  are a weak comparison metric, as the report itself stated.
- A *fixed* train reference is not the alternative: fixed-reference Z gives calibration mean
  2.00 vs test 1.67 — it merely inverts which period looks anomalous.

### Limitation 5 — Layer 1 OTI critical count (2 vs ~7)

**Root cause classification: CONFIRMED (counting definition), no defect.**

Same-replay re-derivation (read-only): 43 OTI alerts; 21 alerts peaked ≥50 °C; **6 critical
episodes (1 direct-critical + 5 escalations)**; only **2 alerts retain a critical severity
field** because §6.4 downgrades reset `current_severity` and closures finalize it. The reference
diagnostic ("approximately 7 critical alerts") is consistent with counting critical *episodes*
(6 ≈ 7). The implementation matches its own specification and test suite; the differences are:
(1) episode vs final-state counting, (2) spec-consecutive-rule vs peak-based severity. Both are
documented in `layer1_safety/reports/layer1_replay_report.json`.

---

## 5–8. Possible solutions, mathematics, advantages, disadvantages, leakage risks

### Limitation 1 approaches

**A. Seasonal (month/season-conditioned) thresholds.**
Math: for each month m (or season), fit T_m = Q_p({S_i : i ∈ training-era scores of month m});
at runtime select T by current month. Because score quantiles move with the regime, this tracks
the location shift. Advantage: simple, interpretable, no runtime adaptation. Disadvantages: the
dataset contains each calendar month **once** (train Jul–Nov 2019; validation Dec–Feb 2020;
calibration Feb 2020; test Mar–Apr 2020), so month-quantiles for Mar/Apr cannot be fitted from
independent normal data — **requires additional data**; fitting on the model's own training-
partition scores leaks the training residuals (the model overfits train → artificially low
scores → thresholds too tight). Leakage risk: HIGH if fitted on train-partition scores; medium
if fitted on validation+calibration (covers only Dec–Feb). Validation requirement: ≥2 seasonal
cycles of verified-normal data; backtesting with expanding-window quantiles.

**B. Rolling percentile threshold.**
Math: T_t = Q_p({S_i : t−L ≤ i ≤ t−Δ}) over the trailing L scored endpoints, excluding a guard
window Δ (and robustly trimming the top (1−p) fraction so the quantile is not inflated by the
exceedances it is supposed to detect). Advantage: causal, no retraining, self-adjusting to slow
regime change. Disadvantages: (i) during a genuine anomaly the trailing window is contaminated —
the guard Δ must exceed the expected event duration; (ii) it will *absorb* a permanent regime
change, hiding a genuine seasonal anomaly after L endpoints; (iii) needs L ≥ several hundred
endpoints for a stable P97.5 (≈400 for ±0.5% quantile error). Leakage risk: LOW (strictly
causal). Validation: inject synthetic level shifts of known duration and measure detection half-
life vs threshold adaptation half-life.

**C. Adaptive (EWMA-of-quantile) threshold.**
Math: T_{t+1} = (1−α)·T_t + α·Q_p(recent window), update suppressed while an event is active.
Same risks as B with faster adaptation (larger α ⇒ faster hiding of persistent anomalies).
Leakage: LOW. Complexity: low. Not preferred over B without a drift gate.

**D. Context-conditioned (residual) threshold.**
Math: fit a location model Ŝ = g(x) of the expected score on observable context (month index /
sin-cos season encoding / mean scaled ATI, CURRENT, VOLTAGE of the window) using **calibration +
validation scores only** (never train-partition scores, never test); threshold the residual
R = S − Ŝ at Q_p(R). This directly addresses the confirmed mechanism: the test shift is
predictable from context (score-vs-level correlations: validation ATI −0.817, VOLTAGE +0.611).
Advantage: handles *joint* regimes (summer-temp + winter-load) that month-index thresholds miss.
Disadvantages: only 378 + 918 calibration/validation windows exist, and they cover Feb/Dec–Feb
contexts — g extrapolates to Mar/Apr; extrapolation must be validated, not assumed. Leakage
risk: MEDIUM if g is fitted on test (forbidden); LOW with calibration-only fitting and
pre-registered functional form. Validation: leave-one-month-out refits; residual quantile
stability; verify test-residual exceedance returns to ≈(1−p) *without* using test labels.

**E. Drift detection with gated recalibration.**
Math: Population Stability Index on trailing input windows vs the calibration reference,
PSI = Σ_bins (q_i − p_i)·ln(q_i/p_i) (per feature and jointly), plus a two-sample KS test on the
score distribution. Trip when PSI > 0.25 (standard rule of thumb) on any input feature or the
score distribution (KS p < 0.01 with Bonferroni-style guarding for repeated looks). Advantage:
directly detects the confirmed mechanism (input-distribution movement), cheap, causal. Disadvantages: needs a policy for what happens on trip. Leakage: none (reference fitted on
calibration only).

**F. Normalization / distribution alignment (input-side).**
Math: replace the global scaler with a season/load-conditioned scaler (e.g., per month-of-year
μ_m, σ_m; or residualize CURRENT on its temperature regression before scaling). This attacks the
root cause (the *joint* regime) rather than the symptom. Requires **retraining a new model
version** — out of scope for the frozen artifact, and the current dataset cannot supply
winter-load + summer-temperature training examples (they were never observed). Leakage risk:
LOW (per-condition statistics from historical data), but the *joint* gap remains unfilled by
reweighting alone.

**Recommended combination for Limitation 1:** E (drift gate) + D (context-conditioned residual
threshold, calibration-only fit) + B (rolling percentile as fallback while drifted) + an explicit
**unreliable-threshold behavior**: on drift trip, the runtime raises monitoring status to
`DRIFTED`, suspends *event confirmation* (scores remain computed and logged as evidence), keeps
Layer 1 fully authoritative, and requires a human-approved recalibration on freshly declared
normal data. Selection is explicitly **not** based on producing fewer alerts; validation criteria
are in Section 12.

### Limitation 2 approaches

**A. Promote per-feature errors to first-class signals.** Already computed everywhere; requires
per-feature thresholds T_f = Q_{p_f}(e_f on calibration) and family rules
(e.g., electrical alert when e_CURRENT > T_CURRENT OR e_VOLTAGE > T_VOLTAGE with persistence).
Advantage: zero retraining; directly exploits the measured per-feature response (VOLTAGE +0.078,
CURRENT +0.022 under sustained injections — small but *consistent and signed*). Disadvantage:
the electrical response is tiny relative to each feature's own error variability — the SNR must
be measured before trusting it (validation requirement: per-feature error distributions on
clean calibration/test copies, then per-feature uplift SNR on the 29 frozen scenarios as a
*descriptive* check — never as tuning).

**B. Post-hoc weighted total score.** Math: S_w = Σ_f w_f·e_f with w fixed a priori (e.g.,
w ∝ 1/μ_f from calibration means) or explicitly re-weighting the electrical features. No
retraining needed. Disadvantage: weighting amplifies noise exactly as much as signal; it cannot
create separability that the per-feature errors lack; choosing w by test performance is tuning
(forbidden). Verdict: only acceptable with weights fixed from calibration data and validated on
synthetic injections *after* freezing.

**C. Separate temperature and electrical sub-scores.** Math: S_temp = mean(e_ATI, e_OTI,
e_DIFF), S_elec = mean(e_CURRENT, e_VOLTAGE), each with its own calibrated threshold and event
policy; the runtime emits both (the output contract already carries `feature_errors`). Advantage:
matches the confirmed physics of the failure (two different sensitivity regimes); keeps the
frozen total score intact for comparability. Disadvantage: doubles the calibration burden with
only 378 calibration windows; needs the same drift gate.

**D. Multivariate (Mahalanobis) score.** Math: with calibration error-vector mean μ_e and
covariance Σ_e, D_M = sqrt((e−μ_e)ᵀ Σ_e⁻¹ (e−μ_e)). Advantage: uses the measured error
correlations (e.g., the DIFF↔VOLTAGE co-movement visible in the injection deltas) instead of
treating features independently. Disadvantages: Σ_e from 378 windows is estimable but
ill-conditioned (shrinkage required); still inherits the regime problem — under drift both μ_e
and Σ_e move.

**E. Retraining-side changes (seasonal scaler, engineered load-temperature residual features,
weighted training loss).** All require a **new documented model version** (spec: any correction
creates a new version and a fresh evaluation) and, for the joint-regime gap, **additional data**.
Not available today.

**Recommended combination for Limitation 2:** A + C on the frozen model (electrical sub-score
with its own provisional threshold + drift gate), D as a research branch, E deferred to a new
model version with more data. Layer 1 remains the authoritative electrical-anomaly detector in
the interim (its 150/135 A and 220/223 V rules already cover the injected electrical ranges).

### Limitation 3 approaches (evaluation redesign + event semantics)

**Event semantics (runtime, later):** keep the single open event per run (spec), but add
*(i)* **escalation detection**: while an event is active, if the running peak is exceeded by a
documented margin δ for k consecutive endpoints → emit a *secondary* alert tied to the parent
event (`parent_event_id`, `sequence`); *(ii)* **re-onset**: inside an open event, if the score
falls below the entry threshold for ≥ m consecutive endpoints and then produces a fresh
≥ n_enter_short (documented, smaller) exceedance run → secondary event; *(iii)* **cooldown** C
endpoints after closure before a new event ID may be confirmed, to prevent chattering. All three
parameters must be calibrated on calibration data only and documented; none exist today
(confirmed by `events.py` — one active event, no secondary concept).

**Injection evaluation protocol v2 (separate from the frozen 29-scenario baseline, which stays
immutable):**
1. *Placement-aware scenarios*: (a) quiet-context injection (precondition: ≥12 consecutive clean
   non-event endpoints — impossible on this test partition today, so evaluated on calibration
   windows or on a future recalibrated configuration); (b) inside-open-event injection (current
   design) scored by **score-level uplift and escalation metrics**, not new-event counts;
   (c) immediately after closure; (d) during cooldown; (e) severity ladders (1σ→3σ within one
   scenario); (f) family-specific (temperature-only, current-only, voltage-only, combined).
2. *Metrics*: new-event detection rate; anomaly-detection rate at score level (per-scenario
   uplift SNR = mean_uplift / std of clean scores in the same window); escalation-detection rate
   (for in-event injections); detection delay (confirmation − onset, only for genuine new
   events); duplicate-alert rate (secondary alerts per ground-truth episode); false-positive rate
   on matched clean counterparts (clean windows paired by context, not by count).
3. *Honesty rule:* the frozen 29-scenario result (0/29) is preserved verbatim as the baseline
   evidence; protocol v2 results are reported side-by-side with the placement/saturation context.

### Limitation 4 approaches

Metrics beyond event counts: score-distribution shift (KS statistic between clean and injected
score populations), uplift SNR per family, calibration-vs-test quantile transfer error, and
detection half-life for sustained shifts. Baseline options: (i) longer rolling window
(L = 672 ≈ 1 week) — delays adaptation but still absorbs seasonal shifts eventually;
(ii) fixed reference — demonstrated unfit (flags winter more than test); (iii) seasonal
reference Z (per month-of-year from multi-year data) — mathematically the right robust baseline
but **requires additional data** (each month exists once); (iv) hybrid: use the rolling-Z as an
independent evidence channel combined with the VAE sub-scores via the existing layer-integration
pattern (OR of independent detectors, sources preserved). Recommendation: keep the rolling-Z as
a *complementary channel* with a longer window and report distributional metrics; do not replace
the VAE with it.

### Limitation 5 resolution

Report both counts side-by-side (episodes: 1 direct + 5 escalations = 6 ≈ reference ~7;
final-severity fields: 2). The specification (§6.4) is the source of truth; the implementation
passed all §18.2 tests. No rule changes. Optionally, a future Layer 1 config version could add
`critical_episodes` to its replay report for continuity with the historical diagnostics.

---

## 9. Recommended solution and justification

| Priority | Action | Why this one (evidence) |
|---|---|---|
| **P0-a** | Drift detector (PSI/KS on inputs + score distribution, reference = calibration only) | Directly detects the *confirmed* mechanism; causal; no retraining |
| **P0-b** | Saturation guard in the runtime: track 28-day exceedance rate; if it exceeds ~10× its calibration value (2.65% → trip ≈ 26%), set `threshold_status = "unreliable"` and suspend event confirmation (scores still logged) | The census proves saturation is observable in real time (10/452 normal) |
| **P0-c** | Electrical sub-score (S_elec = mean(e_CURRENT, e_VOLTAGE)) with its own provisional threshold, plus per-feature errors as first-class outputs | Confirmed per-feature response (VOLTAGE +0.078, CURRENT +0.022) currently diluted by the 5-feature mean; Layer 1 remains authoritative for electrical safety |
| **P0-d** | Injection evaluation protocol v2 (placement-aware + uplift-SNR + escalation metrics); preserve the 0/29 baseline | Confirmed that the current design cannot attribute events under saturation |
| **P0-e** | Report both Layer 1 severity metrics (episodes + final fields) | Reconciles 6 ≈ ~7 with the reference without touching rules |
| **P1** | Context-conditioned residual threshold (fit on calibration+validation only, pre-registered form) + rolling-percentile fallback, behind the P0-a drift gate | Addresses the confirmed location shift; leakage-controlled; no retraining |
| **P2** | New model version: season/load-conditioned scaler and features; weighted/multivariate training loss; secondary-event policy after threshold stabilization | Attacks the joint-regime root cause; requires new-version governance per spec §6 |

**Why not the alternatives first:** seasonal month-quantiles and adaptive thresholds alone either
lack data (one observation per month) or hide persistent anomalies; a fixed global reference was
*empirically shown* here to flag winter more than the shifted test period; retraining without
joint-regime data cannot fix the current/voltage blindness.

## 10. Required code modules and files (for the future implementation — not modified now)

- `gridguard_lstm_vae/drift.py` (new): PSI/KS detectors, reference persistence.
- `gridguard_lstm_vae/thresholds.py`: context-conditioned residual threshold + rolling-percentile
  fallback + contamination guard; `selected_threshold.json` schema gains
  `threshold_mode`, `drift_policy`.
- `gridguard_lstm_vae/layer2_runtime.py` + `events.py`: saturation guard, `unreliable` threshold
  status, escalation/re-onset/cooldown parameters in `EventPolicy` (calibrated on calibration
  data only); output contract gains `threshold_reliability` and `parent_event_id`/`sequence`
  fields (minor version bump).
- `gridguard_lstm_vae/scoring.py`: sub-score helpers (`S_temp`, `S_elec`, per-feature
  thresholds, Mahalanobis research path).
- `ml/conditional_lstm_vae/contracts/*.schema.json`: minor-version additions.
- `scripts/evaluate_model.py` / new `scripts/evaluate_injections_v2.py`: protocol v2.
- `layer1_safety/replay/csv_replay_adapter.py`: add `critical_episodes` to the replay report
  (optional, additive).
- Untouched: frozen checkpoints, `selected_threshold.json` v1, all existing reports.

## 11. New tests and experiments required

1. Drift-detector unit tests: synthetic mean-shift/variance-shift streams; trip/no-trip bounds;
   reference-fitting leakage guard (reference = calibration only).
2. Saturation-guard tests: replay the frozen test scores through the guard → must trip
   (48.9% ≫ 26%) while calibration replay must not (2.65%).
3. Sub-score calibration tests: per-feature thresholds from calibration; SNR measurement on the
   29 frozen scenarios (descriptive); electrical sub-score must not fire on clean calibration
   beyond its nominal rate.
4. Protocol-v2 injection suite: quiet/during/after/cooldown placements × severity ladders ×
   families, with paired clean counterparts and the metrics of §Limitation 3.
5. Context-conditioned threshold validation: leave-one-month-out refits; test-residual
   exceedance ≈ nominal rate (label-free check); extrapolation audit for Mar/Apr contexts.
6. Tracker equivalence tests extended to escalation/re-onset/cooldown.
7. End-to-end regression: all existing suites must remain green; frozen-hash checks unchanged.

## 12. Acceptance criteria and success metrics

- Drift gate: trips on the known shifted test stream; silent on calibration; no false trips on
  the validation stream. (Label-free, verifiable today.)
- Sub-scores: electrical sub-score exceeds its provisional threshold in ≥ the sustained
  voltage/current level-3 scenarios **at the feature level** with uplift SNR ≥ 2 (descriptive
  evidence from the frozen scenarios), without raising the total-score alert rate on clean
  calibration.
- Protocol v2: reports new-event detection, uplift SNR, escalation rate, duplicate-alert rate
  and clean-counterpart FPR for every placement zone; the 0/29 baseline remains reproducible.
- Threshold reliability: the runtime demonstrably enters `unreliable`/`DRIFTED` under the frozen
  test stream and demonstrably stays `provisional/reliable` on calibration.
- No acceptance criterion may be satisfied by tuning against the test partition; test-derived
  numbers may only be used as *descriptive* evidence.

## 13. Prioritized implementation roadmap

1. **P0 (no frozen-artifact changes; ~smallest safe increment):** P0-a drift detector → P0-b
   saturation guard → P0-c electrical sub-score → P0-e dual severity reporting. Each lands with
   its own tests and evidence files; the frozen threshold and model remain untouched.
2. **P0-d:** injection evaluation protocol v2 as a *separate* evaluation track.
3. **P1:** context-conditioned residual threshold + rolling fallback behind the drift gate
   (new threshold config version; calibration/validation-only fitting; full leakage audit).
4. **P2 (gated on data):** new model version with conditioned scaler/features and multivariate
   training objective; seasonal month-quantile thresholds (needs ≥2 seasonal cycles); secondary
   event policy rollout after the threshold is stable.
5. **Continuous:** preserve every existing report as immutable baseline; new evaluations are
   always additive and version-tagged.

## 14. Limitations that cannot be solved reliably with the current dataset

1. **Month-specific thresholds for March/April (and any month with a single observation).**
   Quantiles need repeated seasonal samples; the dataset contains each month exactly once.
   → Requires additional data (≥2 seasonal cycles).
2. **Genuine fault labels.** Without verified labels, no false-positive rate, recall, precision
   or "correct" sensitivity level can be established — only synthetic-scenario and
   label-free-consistency evidence. → Requires additional data (operational logs / inspection
   records).
3. **The joint regime gap (summer-temperature + winter-load, and other unobserved
   combinations).** No reweighting of the existing 17,164 rows can teach the VAE a combination
   it has never seen; the injection study proves the sensitivity boundary quantitatively.
   → Requires additional data spanning the joint regimes.
4. **Validation of adaptive-threshold false-alarm behavior on real anomalies.** Adaptive
   policies can be validated for *behavioral* properties (causality, contamination guards, trip
   logic) on current data, but their real false-alarm characteristics cannot be established
   without labels or a longer anomaly-free history. → Requires additional data.
5. **Deployment-grade claims of any kind.** No live feed, no hardware, no certified limits —
   the system remains a historical-data prototype with provisional thresholds, as documented in
   every frozen report.

---

*Immutability statement: during this investigation no code, model, threshold, dataset, frozen
artifact or existing report was modified. All diagnostic computations were performed read-only
with scratch scripts outside the repository; this document is the only new file.*
