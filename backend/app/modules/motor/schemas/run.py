from datetime import datetime
from typing import Any

from pydantic import BaseModel


class MotorRunResponse(BaseModel):
    run_id: str
    original_run_id: str | None = None
    motor_id: str
    source: str
    started_at: datetime
    ended_at: datetime | None = None
    scenario: str | None = None
    speed_multiplier: float = 1.0
    status: str
    baseline_snapshot: dict[str, Any] | None = None
    runtime_state_snapshot: dict[str, Any] | None = None

    model_config = {"from_attributes": True}
