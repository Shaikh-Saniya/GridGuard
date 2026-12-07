# Part 2 — Motor final summary

## Status

**PARTIALLY VERIFIED for the available software/test scope.** The backend Motor suite passes, but this is not hardware certification or browser-to-live-device proof.

## Actual architecture and calculations

Motor processing is based on validation, state, features, physics, and R1–R7 rules. No separate trained Motor ML artifact was found; do not describe the rule/physics path as a neural-network inference.

- Validation enforces configured ranges, finite values, DS18B20 sentinel handling, spike/flatline checks, timeout checks, and increasing timestamps.
- Basic features: ambient/humidity rolling medians; motor-temperature EMA; current/voltage rolling means; `delta_t = t_motor - t_amb`; derived power `V * I_mA / 1000` (device power is accepted when within 5% of the derived value).
- Rise rate is an OLS slope in degC/min. Cooling time constant fits `ln(t_motor - t_amb)` against time and returns `-1/slope` for a negative slope with enough usable samples.
- Steady expected temperature: `t_amb + R_th * power_W`. Transient expected temperature: `t_amb + R_th * R_w * current_A^2 * (1 - exp(-elapsed_s / tau_s))`.
- Residual is measured minus expected temperature; EWMA uses lambda 0.10; positive/negative CUSUM each clamp at zero. Degree-minutes integrate temperature excess above 55 degC using trapezoidal area divided by 60.
- Health score is `clamp(100 - sum(rule_weight * severity_factor), 0, 100)`. R1's penalty is suppressed when R2 is warning/critical. A protective trip forces score 0.
- Configured persistence is two warning / three critical readings and five clear readings. Protective casing trip is 85 degC for three samples; current trip is 1.5x rated for two samples and latches until safe reset.

Thresholds and sampling settings remain defined in [motor_config.yaml](backend/app/modules/motor/motor_config.yaml).

## Tests and implementation status

- `python -m pytest backend/tests/motor -q`: **61 passed, 0 failed**. Covers feature calculations, validity, state transitions, R1–R7, protective latching, persisted ingestion/API, source isolation, replay, simulation, and WebSocket broadcast helpers.
- FE12 production build passed; the current FE12 suite passed **12/12**, including workspace-header and Transformer dashboard data regressions.
- Motor API endpoints and source channels match the FE12 Motor client by code inspection and the Motor API test suite.
- Browser verification displayed actual Motor overview/readings, calculated features, and R1–R7 results; the Motor WebSocket handshake succeeded.

## Remaining limitations

- No trained Motor model or hardware-connected sensor validation was run.
- A newly persisted Motor event pushed over WebSocket and matched to its rendered value was not exercised; no telemetry write was sent to the already-running local backend.
- Motor replay is the existing run-to-run background playback model; no claim is made that it implements Transformer-style pause/step/worker-recovery controls.
- Industrial protection thresholds require domain/hardware validation before operational use.
