"""Input validation: timestamps, timezone, numeric values, duplicates, ordering.

Implements §8 (timestamps, intervals, duplicates) and §10 (missing/invalid
parameters, derived difference validation). Validation failures raise typed
errors carrying the HTTP status the API layer must return.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from ..models.reading import (
    PARAMETERS,
    QUALITY_INVALID,
    QUALITY_MISSING,
    QUALITY_UNKNOWN,
    QUALITY_VALID,
    ParsedReading,
)
from ..models.rule import Settings


class ValidationError(Exception):
    """Invalid request data -> HTTP 422 (§10.3, §14.1)."""

    http_status = 422

    def __init__(self, error_code: str, message: str) -> None:
        self.error_code = error_code
        self.http_status = 422
        super().__init__(f"{error_code}: {message}")


class ConflictError(Exception):
    """Conflicting duplicate / out-of-order / too-close -> HTTP 409 (§8.3)."""

    http_status = 409

    def __init__(self, error_code: str, message: str) -> None:
        self.error_code = error_code
        self.http_status = 409
        super().__init__(f"{error_code}: {message}")


def parse_timestamp(
    text: Any, source_tz: ZoneInfo
) -> tuple[datetime, datetime, bool]:
    """Parse a timestamp according to §8.1.

    Returns ``(source_timestamp, utc_timestamp, offset_mismatch)``.
    Naive timestamps are interpreted in ``source_tz``; timestamps carrying an
    explicit offset are respected as supplied and checked for consistency with
    the configured source convention (flagged, never silently reinterpreted).
    """

    if not isinstance(text, str) or not text.strip():
        raise ValidationError("invalid_timestamp", "timestamp must be a non-empty ISO 8601 string")
    try:
        parsed = datetime.fromisoformat(text.strip())
    except ValueError as exc:
        raise ValidationError("invalid_timestamp", f"unparseable timestamp {text!r}: {exc}") from exc

    mismatch = False
    if parsed.tzinfo is None:
        source = parsed.replace(tzinfo=source_tz)
    else:
        source = parsed
        supplied_offset = parsed.utcoffset()
        expected_offset = source_tz.utcoffset(parsed.replace(tzinfo=None))
        if supplied_offset is not None and expected_offset is not None and supplied_offset != expected_offset:
            mismatch = True
    utc = source.astimezone(timezone.utc)
    return source, utc, mismatch


def compute_payload_hash(values: dict[str, float | None]) -> str:
    """Stable reading-identity payload hash (§8.3)."""

    canonical = {
        parameter: (None if values.get(parameter) is None else float(values[parameter]))
        for parameter in PARAMETERS
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def validate_payload(raw: Any, settings: Settings) -> ParsedReading:
    """Validate one raw reading dict and return a :class:`ParsedReading`."""

    if not isinstance(raw, dict):
        raise ValidationError("invalid_payload", "reading must be a JSON object")

    device_id = raw.get("device_id")
    if not isinstance(device_id, str) or not device_id.strip():
        raise ValidationError("invalid_device_id", "device_id must be a non-empty string")

    source_dt, utc_dt, mismatch = parse_timestamp(raw.get("timestamp"), settings.source_timezone)

    values: dict[str, float | None] = {}
    quality: dict[str, str] = {}
    for parameter in PARAMETERS:
        value = raw.get(parameter)
        if value is None:
            values[parameter] = None
            quality[parameter] = QUALITY_MISSING
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValidationError(
                "invalid_parameter_value",
                f"{parameter} must be a number or null, got {type(value).__name__}",
            )
        number = float(value)
        if not math.isfinite(number):
            raise ValidationError("non_finite_value", f"{parameter} must be finite, got {value!r}")
        values[parameter] = number
        quality[parameter] = QUALITY_VALID

    # Derived temperature-difference validation (§10.2).
    ati = values["ATI"]
    oti = values["OTI"]
    diff = values["OTI_ATI_DIFF"]
    if quality["OTI_ATI_DIFF"] == QUALITY_VALID:
        if quality["ATI"] != QUALITY_VALID or quality["OTI"] != QUALITY_VALID:
            quality["OTI_ATI_DIFF"] = QUALITY_UNKNOWN
        else:
            expected = (oti or 0.0) - (ati or 0.0)
            if abs((diff or 0.0) - expected) > settings.diff_validation_tolerance:
                quality["OTI_ATI_DIFF"] = QUALITY_INVALID

    return ParsedReading(
        device_id=device_id.strip(),
        source_timestamp_text=str(raw.get("timestamp")),
        source_timestamp=source_dt,
        timestamp_utc=utc_dt,
        values=values,
        parameter_quality=quality,
        payload_hash=compute_payload_hash(values),
        timezone_offset_mismatch=mismatch,
    )


def check_ordering_and_interval(
    runtime_last_accepted_ts: datetime | None,
    reading_utc: datetime,
    settings: Settings,
) -> None:
    """Reject out-of-order and too-close readings with HTTP 409 (§8.2, §8.3)."""

    if runtime_last_accepted_ts is None:
        return
    delta = (reading_utc - runtime_last_accepted_ts).total_seconds()
    if delta < 0:
        raise ConflictError(
            "out_of_order_reading",
            f"timestamp {reading_utc.isoformat()} is older than the last accepted "
            f"{runtime_last_accepted_ts.isoformat()}",
        )
    if delta < settings.interval_min_seconds:
        raise ConflictError(
            "irregular_interval",
            f"interval {delta:.0f}s is below the accepted minimum of "
            f"{settings.interval_min_seconds}s",
        )
