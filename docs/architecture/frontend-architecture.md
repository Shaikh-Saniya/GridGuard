# Frontend Architecture

The frontend is a React 19 single-page application built with Vite, styled with
Tailwind CSS v4 and visualised with Recharts. It is organised by feature so a
page, its local state and its feature-specific API client live together.

## Source map

```
frontend/src/
├── app/
│   ├── App.jsx              # BrowserRouter -> providers -> router
│   ├── providers.jsx         # Auth, Transformer and SampleData providers
│   └── router.jsx            # all application routes
├── components/
│   ├── alerts/               # alert rows
│   ├── cards/                # sensor and statistic cards
│   ├── charts/               # trend, scatter and SST charts
│   ├── gauges/               # thermal and risk gauges
│   ├── layout/               # Layout, Sidebar, Header, TopBar
│   └── visualization/        # Transformer3DView, Motor3DView
├── contexts/
│   ├── AuthContext.jsx
│   ├── TransformerContext.jsx
│   └── SampleDataContext.jsx # ported from the documentation copy
├── features/
│   ├── dashboard/pages/      # Home, Dashboard
│   ├── telemetry/pages/      # LiveMonitoring
│   ├── anomaly/pages/        # AIAnomalyDetection
│   ├── maintenance/pages/    # PredictiveMaintenance
│   ├── alerts/pages/         # AlertsReports
│   ├── simulation/pages/     # DataSimulation
│   ├── environment/pages/    # ElNinoMonitor
│   ├── thermal-stress/pages/ # ThermalStress
│   ├── motor/pages/          # Monitor, Rules
│   ├── motor/services/       # motorApi, motorWebSocket
│   ├── devices/pages/        # DevicesSensors
│   └── settings/pages/       # Settings
├── services/
│   ├── apiClient.js          # shared REST client (api object)
│   └── websocketClient.js    # transformer telemetry WebSocket
├── App.css
├── index.css                 # global design tokens and utility surfaces
└── main.jsx
```

## Composition

`src/app/App.jsx` is deliberately small:

```jsx
<BrowserRouter>
  <Providers>
    <AppRouter />
  </Providers>
</BrowserRouter>
```

- `Providers` nests `AuthProvider`, `TransformerProvider` and
  `SampleDataProvider` in that order.
- `AppRouter` maps every route to a page wrapped in the persistent `Layout`.
  The landing page (`/`) is intentionally standalone.

## Routes

| Path | Page |
|---|---|
| `/` | Home |
| `/dashboard` | Dashboard |
| `/live-monitoring` | LiveMonitoring |
| `/el-nino-monitor` | ElNinoMonitor |
| `/thermal-stress` | ThermalStress |
| `/ai-anomaly-detection` | AIAnomalyDetection |
| `/predictive-maintenance` | PredictiveMaintenance |
| `/simulation` | DataSimulation |
| `/alerts-reports` | AlertsReports |
| `/monitor` | Motor monitor |
| `/monitor/rules` | Motor rules |
| `/devices-sensors` | Devices & Sensors |
| `/settings` | Settings |

The first eleven routes are the original application surface. The last two
were ported from the documentation copy of the UI; their unique components
(`TopBar`, `Motor3DView`, `SampleDataContext`) are now part of the canonical
app. The duplicate nested application under `docs/frontend` was removed.

## Data access

- `services/apiClient.js` owns the base URL (`VITE_API_BASE_URL`, default
  `/api/v1`), bearer token handling and error normalisation.
- `features/motor/services/motorApi.js` owns motor-specific endpoints.
- `services/websocketClient.js` connects to `/ws/transformers/{id}`.
- `features/motor/services/motorWebSocket.js` connects to `/ws/motor`.

Components never construct URLs by hand.

## State

- `AuthContext` persists the JWT and current user.
- `TransformerContext` tracks the selected transformer (`TX-101`/`TX-102`).
- `SampleDataContext` supplies demo assets, alerts, calibration and sample-mode
  toggles used by the ported pages and `TopBar`.
- Page-local state is used for forms, charts and stream buffers.

## Styling

- Tailwind utilities are the default.
- `index.css` defines the dark control-room tokens, glow utilities, scrollbars
  and the small `gg-*` surface classes used by the ported Devices and Settings
  views.
- No component library or CSS-in-JS runtime is added.

## Build and test

```bash
cd frontend
npm ci
npm run lint     # oxlint, exits 0 with warnings
npm test         # vitest smoke tests
npm run build    # production bundle in dist/
```

The bundle is currently a single chunk (~793 kB minified). This is a pre-existing
scale concern, not a behaviour change; route-level code splitting is a sensible
future improvement.
