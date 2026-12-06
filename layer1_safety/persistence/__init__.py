"""Layer 1 persistence (Stage 5 / implementation part L1-2).

The engine itself keeps authoritative in-memory state; this package adds:

* ``database``   - SQLite connection management (WAL, busy_timeout).
* ``repositories`` - durable reading identity, rule state and alert records.
* ``retry_manager`` - bounded retry behaviour with ``MONITORING_FAILED``.

Until Stage 5 is wired in, the engine runs with ``persisted=None`` results and
in-memory state only.
"""
