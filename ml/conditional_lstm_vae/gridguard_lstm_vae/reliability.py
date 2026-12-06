"""Work 7 — reliability and drift monitoring (separate from the threshold).

The monitor NEVER modifies the anomaly threshold. Cut-offs are derived from
inner out-of-fold month-block evidence only; when the evidence is too weak the
monitor reports ``INSUFFICIENT_EVIDENCE`` instead of inventing cut-offs.
"""

from __future__ import annotations

from collections import deque
from typing import Any

import numpy as np

NORMAL = "NORMAL"
WATCH = "WATCH"
DEGRADED = "DEGRADED"
UNRELIABLE = "UNRELIABLE"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"

STATE_ORDER = {NORMAL: 0, WATCH: 1, DEGRADED: 2, UNRELIABLE: 3}


def derive_reliability_rule(block_rates: dict[str, float]) -> dict[str, Any]:
    """Evaluate the P90 / max / twice-max candidate rules on month blocks.

    A rule set is only accepted when at least 5 contributing blocks exist and
    the block rates are not dominated by a single outlier month; otherwise the
    derivation reports ``INSUFFICIENT_EVIDENCE``.
    """

    rates = {str(k): float(v) for k, v in block_rates.items() if np.isfinite(v)}
    values = list(rates.values())
    evidence: dict[str, Any] = {
        "contributing_blocks": len(values),
        "block_rates": rates,
        "median": float(np.median(values)) if values else None,
        "p90": float(np.percentile(values, 90)) if values else None,
        "max": float(np.max(values)) if values else None,
        "mean": float(np.mean(values)) if values else None,
        "std": float(np.std(values, ddof=0)) if len(values) > 1 else None,
    }
    if len(values) < 5:
        evidence["verdict"] = INSUFFICIENT_EVIDENCE
        evidence["reason"] = (
            f"only {len(values)} inner month blocks available; a defensible cut-off "
            "needs at least 5. No cut-offs invented."
        )
        return {"status": INSUFFICIENT_EVIDENCE, "cut_offs": None, "evidence": evidence}

    p90 = float(np.percentile(values, 90))
    maximum = float(np.max(values))
    twice_max = 2.0 * maximum
    sorted_values = sorted(values, reverse=True)
    single_month_dominance = len(values) >= 2 and sorted_values[0] > 3 * max(sorted_values[1:], default=0.0)
    evidence["candidates"] = {
        "p90": p90,
        "max": maximum,
        "twice_max": twice_max,
        "single_month_dominance": single_month_dominance,
        "second_highest": sorted_values[1],
    }
    # Freeze decision: accept the P90/max/twice-max ladder only when the inner
    # blocks are not dominated by a single month; otherwise insufficient.
    if single_month_dominance:
        evidence["verdict"] = INSUFFICIENT_EVIDENCE
        evidence["reason"] = "a single unusual month dominates the block-rate distribution"
        return {"status": INSUFFICIENT_EVIDENCE, "cut_offs": None, "evidence": evidence}

    evidence["verdict"] = "DERIVED"
    evidence["reason"] = (
        f"{len(values)} inner month blocks; ladder WATCH>{p90:.3f}%, "
        f"DEGRADED>{maximum:.3f}%, UNRELIABLE>{twice_max:.3f}% (exceedance % per month block)"
    )
    return {
        "status": "DERIVED",
        "cut_offs": {"watch": p90, "degraded": maximum, "unreliable": twice_max},
        "evidence": evidence,
    }


class ReliabilityMonitor:
    """Rolling exceedance-rate reliability monitor with hysteresis.

    Persistence rules: a state escalation requires ``confirm`` consecutive
    updates beyond the target cut-off; recovery requires ``recover``
    consecutive updates below the cut-off of the current state. The monitor
    never modifies any threshold.
    """

    def __init__(
        self,
        rule: dict[str, Any],
        *,
        window: int = 192,
        confirm: int = 12,
        recover: int = 96,
    ) -> None:
        self.rule = rule
        self.window = window
        self.confirm = confirm
        self.recover = recover
        self.recent: deque[bool] = deque(maxlen=window)
        self.state = NORMAL if rule.get("status") == "DERIVED" else INSUFFICIENT_EVIDENCE
        self.reason = "monitor initialised"
        self._pending_state = self.state
        self._pending_count = 0

    def _rate(self) -> float:
        if not self.recent:
            return 0.0
        return 100.0 * sum(self.recent) / len(self.recent)

    def _target_state(self, rate: float) -> str:
        if self.rule.get("status") != "DERIVED":
            return INSUFFICIENT_EVIDENCE
        cut_offs = self.rule["cut_offs"]
        if rate > cut_offs["unreliable"]:
            return UNRELIABLE
        if rate > cut_offs["degraded"]:
            return DEGRADED
        if rate > cut_offs["watch"]:
            return WATCH
        return NORMAL

    def update(self, combined_score: float | None, threshold: float | None,
               *, valid: bool = True) -> dict[str, Any]:
        if not valid or combined_score is None or threshold is None:
            self.reason = "invalid or missing score; state held"
            return self._snapshot(exceeds=None)
        exceeds = float(combined_score) > float(threshold)
        self.recent.append(exceeds)
        rate = self._rate()
        target = self._target_state(rate)

        # Persistence/hysteresis on transitions.
        if target == self.state:
            self._pending_state, self._pending_count = self.state, 0
        elif STATE_ORDER.get(target, 0) > STATE_ORDER.get(self.state, 0):
            needed = self.confirm
            if target == UNRELIABLE:
                needed = max(1, self.confirm // 2)  # escalate faster than recover
            self._pending_count = self._pending_count + 1 if self._pending_state == target else 1
            self._pending_state = target
            if self._pending_count >= needed:
                self.reason = f"rolling exceedance {rate:.2f}% sustained for {self._pending_count} updates"
                self.state = target
                self._pending_count = 0
        else:
            needed = self.recover if STATE_ORDER.get(target, 0) < STATE_ORDER.get(self.state, 0) else self.confirm
            self._pending_count = self._pending_count + 1 if self._pending_state == target else 1
            self._pending_state = target
            if self._pending_count >= needed:
                self.reason = f"rolling exceedance {rate:.2f}% recovered for {self._pending_count} updates"
                self.state = target
                self._pending_count = 0

        if self.state == UNRELIABLE:
            self.reason = self.reason or "rolling exceedance beyond unreliable cut-off"
        return self._snapshot(exceeds=exceeds, rate=rate, target=target)

    def _snapshot(self, *, exceeds: bool | None, rate: float | None = None,
                  target: str | None = None) -> dict[str, Any]:
        return {
            "state": self.state,
            "reason": self.reason,
            "rolling_exceedance_pct": rate if rate is not None else self._rate(),
            "window": len(self.recent),
            "exceeds_entry_this_update": exceeds,
            "threshold_modified": False,
            "calibrated": self.rule.get("status") == "DERIVED",
            "evidence": self.rule.get("evidence"),
        }

    def snapshot(self) -> dict[str, Any]:
        return self._snapshot(exceeds=None)
