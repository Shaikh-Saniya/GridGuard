# GridGuard AI — Frontend

React 19 + Vite single-page application for the GridGuard AI platform.

## Quick start

```bash
npm ci
npm run dev
```

Vite serves `http://localhost:3000` and proxies `/api` and `/ws` to the backend
at `http://localhost:8000`.

## Scripts

| Script | Purpose |
|---|---|
| `npm run dev` | Development server with HMR |
| `npm run build` | Production build to `dist/` |
| `npm run preview` | Preview the production build |
| `npm run lint` | Oxlint (exits 0 with existing warnings) |
| `npm test` | Vitest smoke suite |

## Structure

```
src/
├── app/          # App shell, router, providers
├── components/   # shared cards, charts, gauges, layout, 3D views
├── contexts/     # Auth, Transformer, SampleData
├── features/     # dashboard, telemetry, anomaly, maintenance, alerts,
│                 # simulation, environment, thermal-stress, motor,
│                 # devices, settings
└── services/     # shared API and WebSocket clients
```

Routes and architecture are documented in
[`../docs/architecture/frontend-architecture.md`](../docs/architecture/frontend-architecture.md).

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | `/api/v1` | REST base URL |

The production image builds static assets and serves them with Nginx, which also
proxies `/api/` and `/ws/` to the backend container.

## Notes

- The production bundle is currently a single chunk (~793 kB minified); route
  level code splitting is a future improvement, not a behaviour change.
- Oxlint currently reports pre-existing warnings (unused imports, hook
  dependencies). The command exits successfully and CI treats it as a gate.
