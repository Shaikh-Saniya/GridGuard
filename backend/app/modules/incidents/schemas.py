"""Pydantic contracts for Layer 3 source events and unified incidents.

Timestamps are normalized to UTC at this integration boundary. The original
timestamp text and source timezone name travel alongside as audit fields; the
normalized UTC value is what Layer 3 compares and stores.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.incidents.constants import (
    INCIDENT_CONTRACT_VERSION,
    SEVERITY_ORIGINS,
    SOURCE_EVENT_CONTRACT_VERSION,
    SOURCE_LAYERS,
    SOURCE_STATUSES,
    UNIFIED_INCIDENT_SEVERITIES,
    UNIFIED_INCIDENT_STATUSES,
)

SourceLayer = Literal["LAYER1", "LAYER2"]
UnifiedStatus = Literal["ACTIVE", "RECOVERING", "STALE", "CLOSED"]
Severity = Literal["WARNING", "CRITICAL"]
SeverityOrigin = Literal["LAYER1_AUTHORITY", "LAYER3_DEFAULT"]


def _as_utc(value: datetime | None) -> datetime | None:
    """Normalize a datetime to timezone-aware UTC.

    Naive values are interpreted as UTC rather than silently assuming a local
    zone. This is the single normalization point for Layer 3 inputs.
    """

    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class SourceEventSnapshotIn(BaseModel):
    """Normalized source-event snapshot accepted by Layer 3.

    Used for Layer 1 alerts/events, Layer 2 confirmed events, and Layer 2
    state-only snapshots (``CANDIDATE``, ``UNRELIABLE``, ``UNAVAILABLE``, ...).
    """

    model_config = ConfigDict(extra="forbid")

    contract_version: str = SOURCE_EVENT_CONTRACT_VERSION
    source_layer: SourceLayer
    device_id: str
    demo_run_id: str | None = None
    source_event_id: str | None = None
    event_start_at_utc: datetime | None = None

    source_status: str
    source_severity: Severity | None = None
    severity_origin: SeverityOrigin | None = None
    rule_id: str | None = None
    individual_deduction: int | None = None
    confirmed_at_utc: datetime | None = None
    event_end_at_utc: datetime | None = None
    close_reason: str | None = None

    original_start_timestamp_text: str | None = None
    original_timezone_name: str | None = None
    snapshot_at_utc: datetime
    payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("event_start_at_utc", "confirmed_at_utc", "event_end_at_utc", "snapshot_at_utc")
    @classmethod
    def _normalize_timestamps(cls, value: datetime | None) -> datetime | None:
        return _as_utc(value)

    @field_validator("source_status")
    @classmethod
    def _validate_source_status(cls, value: str) -> str:
        if value not in SOURCE_STATUSES:
            raise ValueError(
                f"source_status {value!r} is not one of {SOURCE_STATUSES}"
            )
        return value

    @field_validator("source_layer")
    @classmethod
    def _validate_source_layer(cls, value: str) -> str:
        if value not in SOURCE_LAYERS:
            raise ValueError(f"source_layer {value!r} is not one of {SOURCE_LAYERS}")
        return value

    @field_validator("source_severity")
    @classmethod
    def _validate_severity(cls, value: str | None) -> str | None:
        if value is not None and value not in UNIFIED_INCIDENT_SEVERITIES:
            raise ValueError(f"source_severity {value!r} is not WARNING/CRITICAL")
        return value


class SourceEventSnapshotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    source_fingerprint: str
    demo_run_id: str | None = None
    source_layer: str
    device_id: str
    source_event_id: str | None = None
    event_start_at_utc: datetime | None = None
    is_confirmed_event: bool
    source_status: str
    source_severity: str | None = None
    severity_origin: str | None = None
    rule_id: str | None = None
    individual_deduction: int | None = None
    confirmed_at_utc: datetime | None = None
    event_end_at_utc: datetime | None = None
    close_reason: str | None = None
    original_start_timestamp_text: str | None = None
    original_timezone_name: str | None = None
    snapshot_at_utc: datetime
    first_seen_at_utc: datetime
    last_seen_at_utc: datetime
    payload: dict[str, Any]
    contract_version: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class UnifiedIncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    incident_key: str
    demo_run_id: str | None = None
    device_id: str
    status: str
    severity: str
    severity_origin: str
    max_severity: str
    critical_episode_count: int
    primary_source_layer: str | None = None
    association_policy_version: str
    data_quality_status: str
    data_quality_reason: str | None = None
    first_detected_at_utc: datetime
    last_updated_at_utc: datetime
    closed_at_utc: datetime | None = None
    close_reason: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    contract_version: str = INCIDENT_CONTRACT_VERSION


class IncidentSourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    incident_id: str
    source_event_row_id: str
    association_rule: str
    linked_at_utc: datetime
    created_at: datetime | None = None


class SeverityHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    incident_id: str
    severity: str
    severity_origin: str
    reason: str
    changed_at_utc: datetime
    history_fingerprint: str
    created_at: datetime | None = None


class EventHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    incident_id: str
    from_status: str | None = None
    to_status: str
    reason: str
    occurred_at_utc: datetime
    history_fingerprint: str
    created_at: datetime | None = None


class CriticalEpisodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    incident_id: str
    episode_index: int
    entered_at_utc: datetime
    exited_at_utc: datetime | None = None
    trigger_source_event_id: str | None = None
    episode_fingerprint: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class IncidentDetailOut(UnifiedIncidentOut):
    sources: list[IncidentSourceOut] = Field(default_factory=list)
    severity_history: list[SeverityHistoryOut] = Field(default_factory=list)
    event_history: list[EventHistoryOut] = Field(default_factory=list)
    critical_episodes: list[CriticalEpisodeOut] = Field(default_factory=list)


class DedupeResult(BaseModel):
    """Result of an idempotent snapshot/link/append operation."""

    created: bool
    row_id: str


# Referenced for documentation/static checks; keeps literals in one place.
__all__ = [
    "SourceLayer",
    "UnifiedStatus",
    "Severity",
    "SeverityOrigin",
    "SourceEventSnapshotIn",
    "SourceEventSnapshotOut",
    "UnifiedIncidentOut",
    "IncidentSourceOut",
    "SeverityHistoryOut",
    "EventHistoryOut",
    "CriticalEpisodeOut",
    "IncidentDetailOut",
    "DedupeResult",
    "INCIDENT_CONTRACT_VERSION",
    "SEVERITY_ORIGINS",
    "UNIFIED_INCIDENT_STATUSES",
]
