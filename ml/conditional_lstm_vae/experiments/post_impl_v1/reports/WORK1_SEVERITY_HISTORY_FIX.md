# Work 1 — Layer 1 severity-history correction

## What changed

`layer1_safety/models/alert.py`, `layer1_safety/engine/alert_manager.py`,
`layer1_safety/persistence/database.py`, `layer1_safety/persistence/repositories.py`.

New append-only alert fields:

* `severity_history` — every severity transition, append-only; downgrades never delete
  earlier entries.
* `initial_severity` — preserved forever.
* `severity_changed_at` — timestamp of the most recent transition.
* `max_severity` — highest severity ever reached.
* `critical_episode_count` — incremented exactly once per entry into CRITICAL.

Idempotent transition helpers (`record_severity`, `enter_critical`) ensure duplicate
readings, persistence retries and restarts cannot double-count episodes. A STALE alert
resuming at the same severity is not a new episode. `CRITICAL → WARNING → CRITICAL`
counts as two episodes.

Database migration adds the columns without deleting existing alert history; repository
upsert/restore paths round-trip the new fields.

## What did **not** change

Layer 1 severity thresholds, rule-evaluation logic, escalation criteria and API semantics
are unchanged. Layer 1 remains independent of Layer 2.

## Verification

`layer1_safety/tests/test_severity_history.py` covers direct CRITICAL creation,
`WARNING → CRITICAL`, `CRITICAL → WARNING → CRITICAL`, `CRITICAL → STALE → CRITICAL`
resume, duplicate reading, duplicate persistence retry, restart/restore, and multi-device
isolation. Full Layer 1 suite: **144 passed**.
