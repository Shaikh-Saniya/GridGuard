"""Pydantic request/response schemas for the Layer 1 API (§14)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ReadingIn(BaseModel):
    device_id: str = Field(min_length=1)
    timestamp: str
    ATI: float | None = None
    OTI: float | None = None
    OTI_ATI_DIFF: float | None = None
    CURRENT_AGG: float | None = None
    VOLTAGE_AGG: float | None = None


class BatchIn(BaseModel):
    readings: list[ReadingIn] = Field(max_length=500)


class BatchItemResult(BaseModel):
    original_index: int
    device_id: str | None = None
    http_status: int
    body: dict[str, Any]


class BatchOut(BaseModel):
    results: list[BatchItemResult]
    processed: int
    rejected: int
