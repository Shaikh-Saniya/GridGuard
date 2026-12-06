from dataclasses import dataclass, field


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
    raw_level: str | None = field(default=None)

    def __post_init__(self) -> None:
        if self.raw_level is None:
            self.raw_level = self.level
