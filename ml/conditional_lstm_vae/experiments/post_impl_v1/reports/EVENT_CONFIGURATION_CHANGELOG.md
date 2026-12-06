# Layer 2 event-configuration changelog

## Approved settings (verified, unchanged)

| Setting | Value | Source |
|---|---|---|
| `N_ENTER` | **9** | `gridguard_lstm_vae/config.py`, `artifacts/evaluation/selected_threshold.json` |
| `EXIT_RATIO` | **0.80** | same |
| `N_EXIT` | **3** | same |
| Sampling interval | 15 minutes | same |

At 15-minute sampling:

* 9 consecutive readings span **120 minutes** from the first to the ninth reading.
* 3 consecutive readings span **30 minutes** from the first to the third reading.

## Version history

| Version | Status | Notes |
|---|---|---|
| `phase3_event_policy_v1` | approved / frozen | Current shared policy used by calibration replay and the Phase 5 runtime. `n_enter=9`, `exit_ratio=0.80`, `n_exit=3`. |
| `post_impl_v1` | verification only | Re-verified the approved values; no value changed. |

The operating threshold itself remains **provisional** (`phase3_threshold_v1`,
P97.5 = `1.2131887987199024`). Event settings and threshold are separate versions.

## Forbidden / non-existent settings

The following older or unapproved settings are **not present** and were not reintroduced:

* `N_EXIT = 4`
* 120-minute minimum event hold
* 240-minute event merge gap

There is **no approved merge-gap setting**. Re-openings within 240 minutes are reported as
fragmentation evidence only; they are never merged.

## Verification evidence

`work9_event_configuration_verification.json` records:

* `values_match_approved: true`,
* `n_exit_equals_4: false`, `minimum_hold_120min: false`, `merge_gap_240min: false`,
* baseline frozen test partition: 4 events, 0 re-openings within 240 minutes,
* per-fold/seed fragmentation for the retrospective C_max evaluation.

Calibration and runtime event-state logic share one implementation
(`gridguard_lstm_vae/events.py`); Phase 5 verifies tracker/batch equivalence.
