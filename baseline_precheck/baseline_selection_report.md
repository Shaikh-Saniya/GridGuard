# Baseline pre-check report

Generated: `2026-12-06T10:28:52+00:00`

## Scope and method

The exact continuous historical segments from `segment_manifest.csv` were replayed through the real `layer1_safety` `SafetyEngine` and the real frozen `gridguard_lstm_vae` `Layer2Runtime`. No rules, thresholds, weights, scaler values, or event-policy values were changed.

Layer 1 used an isolated temporary SQLite database per segment; the live Layer 1 database was not touched. Layer 2 used a fresh runtime instance per segment, so warm-up and event state did not carry between segments.

## Frozen artifact verification

| Artifact | SHA256 before | SHA256 after | Unchanged |
|---|---|---|---|
| `checkpoint` | `fdc80189587c6620940dd962e20afad207fbe96630aecbfbdb2a48076cbfa05d` | `fdc80189587c6620940dd962e20afad207fbe96630aecbfbdb2a48076cbfa05d` | yes |
| `scaler` | `345d14eaa1e67c1eac7c917eac984d5ec053dd385856ac926da9710052f727ef` | `345d14eaa1e67c1eac7c917eac984d5ec053dd385856ac926da9710052f727ef` | yes |
| `threshold` | `4ee455a82cd1cfe682deb4c17a583d1ddb9630dc202e5b936627abb5fc38fa14` | `4ee455a82cd1cfe682deb4c17a583d1ddb9630dc202e5b936627abb5fc38fa14` | yes |
| `model_metadata` | `e1e348a81d40cb9bfdf8439c88e95c429a92c5c60965ff56a2fb39bffab21b8f` | `e1e348a81d40cb9bfdf8439c88e95c429a92c5c60965ff56a2fb39bffab21b8f` | yes |
| `segment_manifest` | `e8866aee6441adcdf1d6612d9a7e1c3fcb0d9330497fdbf477990777778b04ab` | `e8866aee6441adcdf1d6612d9a7e1c3fcb0d9330497fdbf477990777778b04ab` | yes |

## Segment results

| Segment | Partition | Manifest ID | Readings | L1 alerts | L2 windows | L2 warm-up | L2 score mean | L2 score max | Threshold | Exceedances | Longest streak | L2 events | Data quality | Approved |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| A | validation | 230 | 413 | 0 | 318 | 95 | 0.7233763176793392 | 0.9557933430674268 | 1.2131887987199024 | 0 | 0 | 0 | pass | yes |
| B | validation | 247 | 362 | 0 | 267 | 95 | 1.1485713274748235 | 1.6835649187594839 | 1.2131887987199024 | 124 | 66 | 1 | pass | NO |
| C | calibration | 260 | 360 | 0 | 265 | 95 | 0.9044052710070523 | 1.2473068433466568 | 1.2131887987199024 | 10 | 10 | 1 | pass | NO |

## Approval decisions

### Baseline A - Dec 2019

- Approved for normal demo: **yes**
- Exact range: `2019-12-01T02:00:00` to `2019-12-05T09:00:00`
- Readings: 413; expected windows: 318
- Layer 1 alerts: 0
- Layer 2 valid scored windows: 318
- Layer 2 confirmed events: 0
- Caveat: validation partition; used during model selection/development
- Caveat: final_segment_id is reused in the manifest; the exact manifest id and timestamp range were used instead.

### Baseline B - Jan 2020

- Approved for normal demo: **no**
- Exact range: `2020-01-19T17:45:00` to `2020-01-23T12:00:00`
- Readings: 362; expected windows: 267
- Layer 1 alerts: 0
- Layer 2 valid scored windows: 267
- Layer 2 confirmed events: 1
- Failed criteria: no_layer2_confirmed_events
- Caveat: validation partition; used during model selection/development
- Caveat: Layer 2 confirmed event L2-E001 from 2020-01-22T00:45:00 to segment end (still active at segment end). The segment is rejected as a normal baseline; the event was not suppressed or relabelled.

### Baseline C - Feb 2020

- Approved for normal demo: **no**
- Exact range: `2020-02-04T16:15:00` to `2020-02-08T10:00:00`
- Readings: 360; expected windows: 265
- Layer 1 alerts: 0
- Layer 2 valid scored windows: 265
- Layer 2 confirmed events: 1
- Failed criteria: no_layer2_confirmed_events
- Caveat: calibration partition; used for threshold selection. This is a demonstration segment, not independent evidence.
- Caveat: Calibration data was used to select the frozen threshold; Baseline C is not independent evidence of normal behaviour.
- Caveat: Layer 2 confirmed event L2-E001 from 2020-02-07T05:45:00 to 2020-02-07T13:15:00 (closed by exit_rule). The segment is rejected as a normal baseline; the event was not suppressed or relabelled.

## Confirmed Layer 2 event investigation

| Segment | Event | Start | End | Status | Scored windows | Max score | Mean score | Exceedances | Longest streak | Dominant reconstruction feature |
|---|---|---|---|---|---:|---:|---:|---:|---:|---|
| B | L2-E001 | 2020-01-22T00:45:00 | segment end | active at end | 142 | 1.6835649187594839 | 1.3902637569531804 | 124 | 66 | ATI |
| C | L2-E001 | 2020-02-07T05:45:00 | 2020-02-07T13:15:00 | closed by exit_rule | 31 | 1.2473068433466568 | 1.109255135346378 | 10 | 10 | ATI |

These events are actual frozen-policy outputs. The pre-check does not suppress them, does not relabel them as normal, and does not change the threshold to make the segment pass. A segment with a confirmed event is rejected for the five no-unified-incident normal cases.

## Cross-check against frozen evaluation artifacts

| Check | Runtime | Recorded | Difference | Passed |
|---|---:|---:|---:|---|
| A maximum Layer 2 score vs validation_scores.csv | 0.9557933430674268 | 0.9557933394 | 3.6674268066860805e-09 | yes |
| B maximum Layer 2 score vs validation_scores.csv | 1.6835649187594839 | 1.68356525 | 3.3124051612709593e-07 | yes |
| C event start timestamp vs calibration_events.csv | 2020-02-07T05:45:00 | 2020-02-07T05:45:00 | exact | yes |
| C event confirmation timestamp vs calibration_events.csv | 2020-02-07T07:45:00 | 2020-02-07T07:45:00 | exact | yes |
| C event peak score vs calibration_events.csv | 1.2473068433466568 | 1.24730686 | 1.66533431489313e-08 | yes |

- C reproduces the single calibration event: start 2020-02-07T05:45:00, confirmation 2020-02-07T07:45:00, peak score 1.247307. The batch calibration artifact records last-active 2020-02-07T12:30:00 and close 2020-02-07T13:15:00; the runtime tracker records the close timestamp as the event end. This event-end convention difference is recorded for Layer 3.

## Case mapping

| Case | Source segment | Source readings | Device ID | Run ID | Reused source | Expected L1 alerts | Expected L2 events |
|---|---|---:|---|---|---|---:|---:|
| CASE-01 | A (Baseline A - Dec 2019) | 413 | `TX-NORMAL-A-01` | `normal-a-01` | no | 0 | 0 |
| CASE-02 | A (Baseline A - Dec 2019) | 413 | `TX-NORMAL-A-02` | `normal-a-02` | yes | 0 | 0 |
| CASE-03 | A (Baseline A - Dec 2019) | 413 | `TX-NORMAL-A-03` | `normal-a-03` | yes | 0 | 0 |
| CASE-04 | A (Baseline A - Dec 2019) | 413 | `TX-NORMAL-A-04` | `normal-a-04` | yes | 0 | 0 |
| CASE-05 | A (Baseline A - Dec 2019) | 413 | `TX-NORMAL-A-05` | `normal-a-05` | yes | 0 | 0 |

## Interpretation limits

- Baselines A and B come from the validation partition; Baseline C comes from the calibration partition used for threshold selection.
- These are demonstrations of observed system behaviour, not independent evidence of generalisation.
- Layer 2 scores are mean squared reconstruction errors in scaled units, not probabilities or percentages.
- The frozen threshold is provisional; it was not changed to make any segment pass.
- Overlapping stride-1 windows are not independent observations.

## Detail files

- `baseline_A_dec_2019.json`; Layer 1 CSV: `baseline_A_dec_2019_layer1_readings.csv`; Layer 2 CSV: `baseline_A_dec_2019_layer2_windows.csv`
- `baseline_B_jan_2020.json`; Layer 1 CSV: `baseline_B_jan_2020_layer1_readings.csv`; Layer 2 CSV: `baseline_B_jan_2020_layer2_windows.csv`
- `baseline_C_feb_2020.json`; Layer 1 CSV: `baseline_C_feb_2020_layer1_readings.csv`; Layer 2 CSV: `baseline_C_feb_2020_layer2_windows.csv`

