"""Pydantic schemas for request and response validation."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class CustomSimulationRequest(BaseModel):
    """Input parameters for the custom scenario time-series generator."""

    name: Optional[str] = Field(default=None, max_length=120)
    starting_ambient: float = Field(default=28.0, ge=-5.0, le=65.0)
    starting_current: float = Field(default=85.0, ge=0.0, le=350.0)
    starting_voltage: float = Field(default=240.0, ge=120.0, le=300.0)
    profile: Literal[
        "normal",
        "mild_temperature_rise",
        "high_temperature",
        "current_overload",
        "voltage_abnormality",
        "combined_abnormality",
        "custom_variation",
    ] = "normal"
    duration_hours: int = Field(default=36, ge=24, le=168)
    start_timestamp: Optional[str] = Field(default=None)
    ambient_delta: float = Field(default=0.0, ge=-20.0, le=30.0)
    current_delta: float = Field(default=0.0, ge=-100.0, le=180.0)
    voltage_delta: float = Field(default=0.0, ge=-80.0, le=50.0)
    seed: int = Field(default=42, ge=0, le=999999)


class ReplayStartRequest(BaseModel):
    case_id: str
    speed: Literal["1x", "2x", "5x", "10x", "Fast"] = "5x"


class ReplaySpeedRequest(BaseModel):
    speed: Literal["1x", "2x", "5x", "10x", "Fast"]


class RuleThresholdUpdate(BaseModel):
    enabled: Optional[bool] = None
    on_threshold: Optional[float] = None
    off_threshold: Optional[float] = None
    persistence_steps: Optional[int] = Field(default=None, ge=1, le=20)
    min_hold_steps: Optional[int] = Field(default=None, ge=1, le=20)
    recovery_steps: Optional[int] = Field(default=None, ge=1, le=20)
    severity: Optional[Literal["WARNING", "HIGH", "CRITICAL"]] = None


class Layer1ConfigUpdate(BaseModel):
    ambient_warning: Optional[RuleThresholdUpdate] = None
    ambient_critical: Optional[RuleThresholdUpdate] = None
    current_overload: Optional[RuleThresholdUpdate] = None
    current_critical: Optional[RuleThresholdUpdate] = None
    voltage_low: Optional[RuleThresholdUpdate] = None
    voltage_high: Optional[RuleThresholdUpdate] = None


class Layer3ConfigUpdate(BaseModel):
    tau_on: Optional[float] = Field(default=None, gt=0.0, lt=5.0)
    tau_off: Optional[float] = Field(default=None, gt=0.0, lt=5.0)
    n_enter: Optional[int] = Field(default=None, ge=1, le=20)
    n_exit: Optional[int] = Field(default=None, ge=1, le=20)
    min_hold_steps: Optional[int] = Field(default=None, ge=1, le=20)
    merge_gap_steps: Optional[int] = Field(default=None, ge=0, le=20)
    allow_rule_only: Optional[bool] = None
    allow_ai_only: Optional[bool] = None
    escalate_combined_severity: Optional[bool] = None


class ReplayConfigUpdate(BaseModel):
    default_speed: Optional[Literal["1x", "2x", "5x", "10x", "Fast"]] = None
    base_interval_seconds: Optional[float] = Field(default=None, ge=0.05, le=5.0)


class SystemConfigUpdateRequest(BaseModel):
    layer1: Optional[Layer1ConfigUpdate] = None
    layer3: Optional[Layer3ConfigUpdate] = None
    replay: Optional[ReplayConfigUpdate] = None
