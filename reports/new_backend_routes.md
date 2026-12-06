# New Transformer Backend Routes

- `GET /api/v1/transformer/health`
- `GET /api/v1/transformer/rules/status`
- `GET /api/v1/transformer/model/status`
- `GET /api/v1/transformer/incidents`
- `GET /api/v1/transformer/incidents/{incident_id}`
- `POST /api/v1/transformer/demo/run`
- `GET /api/v1/transformer/demo/run/{run_id}`
- `POST /api/v1/transformer/demo/pause`
- `POST /api/v1/transformer/demo/resume`
- `POST /api/v1/transformer/demo/stop`
- `POST /api/v1/transformer/demo/step`
- `POST /api/v1/transformer/demo/reset`
- `GET /api/v1/transformer/demo/cases`

The routes reuse existing Layer 3 persistence models and the independent rule-deduction configuration. They do not expose summed or combined deductions.
