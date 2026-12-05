from dataclasses import dataclass


@dataclass
class RuleResult:
    rule_id: str
    status: str
    level: str | None
    value: float | None
    threshold: float | None
    reason: str
    reason_code: str
    requires: list[str]
    source: str
