"""Layer 1 API routes (§14).

The engine is stored on ``app.state.engine``; a reading that the engine
rejected is returned with its true HTTP status (409/422/503) and a structured
body - never a silent 200.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from ..engine.safety_engine import SafetyEngine
from .schemas import BatchIn, BatchItemResult, BatchOut, ReadingIn

router = APIRouter(prefix="/layer1", tags=["Layer 1 Safety"])


def _engine(request: Request) -> SafetyEngine:
    engine = getattr(request.app.state, "engine", None)
    if engine is None:
        raise HTTPException(status_code=503, detail={"error_code": "engine_unavailable"})
    return engine


@router.get("/health")
def layer1_health(request: Request) -> dict[str, Any]:
    return _engine(request).health()


@router.get("/devices/{device_id}/health")
def device_health(device_id: str, request: Request) -> dict[str, Any]:
    engine = _engine(request)
    health = engine.device_health(device_id)
    if health is None:
        raise HTTPException(status_code=404, detail={"error_code": "unknown_device"})
    return health


@router.post("/readings")
def post_reading(reading: ReadingIn, request: Request) -> JSONResponse:
    engine = _engine(request)
    result = engine.process_reading(reading.model_dump())
    return JSONResponse(status_code=result.http_status, content=result.to_dict())


@router.post("/readings/batch")
def post_reading_batch(batch: BatchIn, request: Request) -> BatchOut:
    engine = _engine(request)
    items = list(enumerate(batch.readings))

    # Per-device timestamp ordering while preserving original input positions (§14.2).
    def sort_key(item: tuple[int, ReadingIn]) -> tuple[str, str, int]:
        _, reading = item
        return (reading.device_id, reading.timestamp, str(item[0]))

    ordered = sorted(items, key=sort_key)

    results: list[BatchItemResult] = []
    processed = 0
    rejected = 0
    for original_index, reading in ordered:
        result = engine.process_reading(reading.model_dump())
        if result.status in ("accepted", "duplicate_ignored") and result.http_status == 200:
            processed += 1
        else:
            rejected += 1
        results.append(
            BatchItemResult(
                original_index=original_index,
                device_id=result.device_id or reading.device_id,
                http_status=result.http_status,
                body=result.to_dict(),
            )
        )
    results.sort(key=lambda item: item.original_index)
    return BatchOut(results=results, processed=processed, rejected=rejected)


@router.get("/alerts")
def list_alerts(
    request: Request,
    device_id: str | None = Query(default=None),
    rule_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    engine = _engine(request)
    alerts = engine.list_alerts(device_id=device_id, rule_id=rule_id, status=status)
    return {"count": len(alerts), "alerts": alerts}


@router.get("/alerts/{alert_id}")
def get_alert(alert_id: str, request: Request) -> dict[str, Any]:
    engine = _engine(request)
    alert = engine.get_alert(alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail={"error_code": "unknown_alert"})
    return alert


@router.post("/alerts/{alert_id}/reset")
def reset_alert(alert_id: str, request: Request) -> dict[str, Any]:
    engine = _engine(request)
    alert = engine.administrative_reset(alert_id, ts_utc=datetime.now(timezone.utc))
    if alert is None:
        raise HTTPException(status_code=404, detail={"error_code": "unknown_alert"})
    return alert
