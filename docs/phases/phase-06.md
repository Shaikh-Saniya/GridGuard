# Phase 06 — Motor Frontend

## Objective

Add `/monitor` and `/monitor/rules` with motor-only API/WS clients and a source-isolated control room UI.

## Status

COMPLETE

## Files created

- `frontend/src/pages/motor/Monitor.jsx`
- `frontend/src/pages/motor/Rules.jsx`
- `frontend/src/services/motor_api.js`
- `frontend/src/services/motor_ws.js`

## Files modified

- `frontend/src/App.jsx`
- `frontend/src/components/layout/Sidebar.jsx`

## Implementation

- Added motor navigation and routes.
- Added sticky source banner for LIVE, DUMMY, RECORDED, and REPLAY.
- Added health, DQ, state, highest severity, live values, R1-R7 tiles, runs, alerts, and scenario controls.
- Added a motor rules explainer page backed by `/api/v1/motor/config`.
- Motor pages contain no transformer API calls.

## Tests

- `npm ci`: restored 85 frontend packages.
- `npm run build`: passed; 2495 modules transformed.
- `npm run lint`: passed with warnings, including existing repository warnings and motor effect warnings.
- Static motor path search: no transformer endpoint references in motor frontend files.

## Known issue

- `npm ci` reported 2 high-severity dependency vulnerabilities. No dependency upgrades were applied
  automatically because they may affect existing transformer UI behavior.
