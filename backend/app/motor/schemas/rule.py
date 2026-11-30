from typing import Any

from pydantic import BaseModel


class RuleResultResponse(BaseModel):
    rule_id: str
    status: str
    level: str | None = None
    value: float | None = None
    threshold: float | None = None
    reason: str
    reason_code: str
    requires: list[str]
    source: str
