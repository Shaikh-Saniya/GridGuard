# Work 10 — Layer 2 / Layer 3 integration readiness

Layer 3 is **not implemented**. Only the Layer 2 output contract and integration
preparation are maintained and verified.

## Layer 2 output contract (`Layer2Output.to_dict()`)

| Field | Meaning |
|---|---|
| `device_id`, `timestamp`, `window_start`, `window_end`, `endpoint_timestamp`, `segment_id` | Identity and window metadata |
| `overall_score` | Raw overall reconstruction score for the selected score version |
| `score_version` | Identifier of the score version (frozen runtime default: `A_original_five_feature_mean`) |
| `feature_errors` | Five raw per-feature reconstruction errors in fixed order ATI, OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG |
| `feature_scores_normalized` | Five normalised feature scores when inner-derived scales are attached, otherwise `null` |
| `ati_context_novelty` | ATI context-novelty score; explicitly `transformer_fault_channel: false` |
| `combined_score` | Combined score used for event confirmation |
| `threshold`, `threshold_status`, `threshold_version` | Operating threshold and provenance |
| `triggered_features` | Transformer-variable features above the operating threshold |
| `checkpoint_sha256`, `model_version` | Model provenance |
| `scaler_version` | SHA-256 of the fitted scaler |
| `reliability_state`, `reliability_reason` | Reliability/drift state and reason |
| `warmup_status`, `inference_validity`, `layer2_available` | Warm-up, validity and availability |
| `anomaly_status`, `inference_status`, `detail` | Event/inference state and diagnostics |

## Behavioural guarantees

* **Frozen runtime uses score version A.** Normalised versions B/C are enabled only when
  explicit inner-derived feature scales are supplied. Nothing is switched silently.
* **ATI is never a transformer-fault alert channel.** ATI is reported as context novelty.
* **Reliability never modifies the threshold.** `health()` reports
  `threshold_modified_by_reliability: false`.
* **UNRELIABLE suspends Layer 2 event confirmation only.** Raw scores and feature errors are
  preserved, `anomaly_status` becomes `confirmation_suspended`, and the absence of an event
  is never presented as normal operation.
* **Layer 1 remains independent and authoritative.** The runtime never imports or calls
  Layer 1; degraded/unavailable Layer 2 is explicitly represented, never as a normal score.
* **Warm-up and gaps are explicit.** A valid score requires 96 consecutive valid readings;
  cadence breaks reset the buffer and event tracker.

## Verification

`ml/conditional_lstm_vae/scripts/test_post_impl_verification.py` covers contract fields,
warm-up, invalid input, UNRELIABLE suspension without threshold change, and
Layer 2 availability flags. The existing Phase 5 runtime verification remains applicable.
