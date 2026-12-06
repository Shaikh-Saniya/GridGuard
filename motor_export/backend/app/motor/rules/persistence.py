"""Stateful rule persistence, debounce, and clear-confirmation tracking."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.motor.rules.types import RuleResult


def apply_rule_persistence(
    rule_results: list[RuleResult],
    rule_state: dict[str, Any] | None,
    cfg,
) -> tuple[list[RuleResult], dict[str, Any]]:
    """Apply persistence_warn_n, persistence_crit_n, and clear_n hysteresis to R1-R7.

    SKIPPED and UNAVAILABLE evaluations preserve existing debounce counters byte-for-byte.
    """
    warn_n = int(cfg.rules["persistence_warn_n"])
    crit_n = int(cfg.rules["persistence_crit_n"])
    clear_n = int(cfg.rules["clear_n"])

    next_state: dict[str, Any] = deepcopy(rule_state or {})
    updated: list[RuleResult] = []

    for rule in rule_results:
        rid = rule.rule_id
        entry = dict(
            next_state.get(
                rid,
                {
                    "active_level": "Normal",
                    "warn_streak": 0,
                    "crit_streak": 0,
                    "clear_streak": 0,
                    "raw_level": "Normal",
                },
            )
        )

        if rule.status in ("SKIPPED", "UNAVAILABLE"):
            # Preserve debounce state untouched when skipped/unavailable
            next_state[rid] = entry
            updated.append(rule)
            continue

        raw_level = rule.level or "Normal"
        entry["raw_level"] = raw_level
        active_level = entry.get("active_level", "Normal")

        if raw_level == "Critical":
            entry["crit_streak"] = int(entry.get("crit_streak", 0)) + 1
            entry["warn_streak"] = int(entry.get("warn_streak", 0)) + 1
            entry["clear_streak"] = 0
        elif raw_level == "Warning":
            entry["crit_streak"] = 0
            entry["warn_streak"] = int(entry.get("warn_streak", 0)) + 1
            entry["clear_streak"] = 0
        else:
            entry["crit_streak"] = 0
            entry["warn_streak"] = 0
            entry["clear_streak"] = int(entry.get("clear_streak", 0)) + 1

        if entry["crit_streak"] >= crit_n:
            active_level = "Critical"
        elif entry["warn_streak"] >= warn_n and active_level != "Critical":
            active_level = "Warning"
        elif raw_level == "Normal" and entry["clear_streak"] >= clear_n:
            active_level = "Normal"

        entry["active_level"] = active_level
        next_state[rid] = entry

        effective_status = "TRIGGERED" if active_level in ("Warning", "Critical") else "OK"
        reason = rule.reason
        if raw_level in ("Warning", "Critical") and active_level == "Normal":
            reason = f"{rule.reason} (pending persistence {entry['warn_streak']}/{warn_n})"
        elif raw_level == "Normal" and active_level in ("Warning", "Critical"):
            reason = f"held {active_level} pending recovery ({entry['clear_streak']}/{clear_n})"

        updated.append(
            RuleResult(
                rule_id=rule.rule_id,
                status=effective_status,
                level=active_level,
                value=rule.value,
                threshold=rule.threshold,
                reason=reason,
                reason_code=rule.reason_code if effective_status == "TRIGGERED" else "OK",
                requires=rule.requires,
                source=rule.source,
                raw_level=raw_level,
            )
        )

    return updated, next_state
