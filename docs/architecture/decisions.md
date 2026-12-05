# Architecture Decisions

Status vocabulary: **Accepted**, **Superseded**, **Historical**.

## ADR-001: Keep motor and transformer data separate

**Status:** Accepted

The motor implementation uses a dedicated `app/modules/motor/` package and
`motor_*` database tables. It does not import or write transformer sensor/ML
models, and isolation tests enforce the boundary.

## ADR-002: Motor thresholds have one source of truth

**Status:** Accepted

All motor thresholds and weights are loaded from
`backend/app/modules/motor/motor_config.yaml` through the typed `config.py`
loader.

## ADR-003: Existing transformer behaviour is protected

**Status:** Accepted

Motor work may add narrowly scoped shared wiring only. It must not alter
existing transformer routes or prediction behaviour.

## ADR-004: Modular monolith instead of microservices

**Status:** Accepted (2026-12-06)

The backend stays a single deployable FastAPI process. Domains are separated by
package boundaries (`app/modules/<domain>/`) and a single router composition
point, not by network hops. This keeps transactions, local development and the
existing API contract simple while allowing a domain to be extracted later.

## ADR-005: Feature-based frontend structure

**Status:** Accepted (2026-12-06)

Route screens live under `frontend/src/features/<feature>/pages`, with
feature-specific services beside them. Shared visual primitives stay in
`components/`, cross-feature state in `contexts/`, and HTTP/WebSocket clients in
`services/`. Composition is centralised in `src/app/`.

## ADR-006: One configured ML artifact directory

**Status:** Accepted (2026-12-06)

`ML_ARTIFACT_DIR` selects exactly one artifact set. The loader does not search
multiple fallback paths. Ambiguous discovery makes it impossible to state which
model is serving traffic, and silent fallback can hide a production outage.

## ADR-007: Explicit ML modes and labelled fallback

**Status:** Accepted (2026-12-06)

`ML_MODE=mock` is a deterministic development heuristic and is labelled in the
response. `ML_MODE=production` fails loudly when artifacts are unavailable.
`ML_MODE=auto` uses real artifacts when valid and otherwise returns the
labelled heuristic. Production never silently serves heuristic scores.

## ADR-008: Alembic owns the schema; seeding is opt-in

**Status:** Accepted (2026-12-06)

Application startup no longer calls `create_all()`. Migrations are applied by
`alembic upgrade head` (including the Docker entrypoint). Demo data is seeded
only when `SEED_DEMO_DATA=true`, and the seeder is idempotent.

## ADR-009: Auth is wired but development-optional

**Status:** Accepted (2026-12-06)

Protected routers are always declared with `Depends(require_auth)`. The
dependency is a no-op while `AUTH_REQUIRED=false`, so local development keeps
working, but turning the flag on enforces JWTs without changing route code.
Production must set `AUTH_REQUIRED=true`.

## ADR-010: Preserve historical training artifacts verbatim

**Status:** Accepted (2026-12-06)

The Colab notebook and training script were moved without edits. Extracted
helpers live in `ml/training/src/gridguard_ml/` and mirror the script. The
legacy ETTm1 Dense model is preserved but not promoted; the deployed 3-feature
LSTM remains authoritative.

## Historical decisions

The original motor implementation plan and phase records are preserved under
[`../project/implementation-plan.md`](../project/implementation-plan.md),
[`../phases/`](../phases/) and [`../session-handoffs/`](../session-handoffs/).
They describe how the motor module was built and are retained for traceability.
