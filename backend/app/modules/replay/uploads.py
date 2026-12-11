"""Upload, validate, and register user CSVs as Transformer replay cases.

Every successful upload receives a permanent, sequential case ID starting at
CASE-26 (CASE-26, CASE-27, CASE-28, ...). Previously registered uploads are
never overwritten or deleted; each keeps its own stored CSV, checksum, and
metadata, and each is replayed through the unchanged existing pipeline
(Layer 1 -> frozen Layer 2 -> Layer 3).

Registry: ``baseline_precheck/uploaded_cases.json`` with the shape
``{"cases": [entry, ...]}``. The pre-existing single CASE-26 entry written by
the earlier implementation is kept as-is (same shape, so no data migration is
needed). Registry writes are serialised with a process lock so simultaneous
upload requests cannot corrupt the file or race the case-number assignment.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[4]
_UPLOAD_DIR = _REPO_ROOT / "backend" / "uploads" / "replay_cases"
_REGISTRY_PATH = _REPO_ROOT / "baseline_precheck" / "uploaded_cases.json"
_FIRST_UPLOADED_CASE_NUMBER = 26
_REGISTRY_LOCK = threading.Lock()

REQUIRED_COLUMNS = (
    "DeviceTimeStamp",
    "ATI",
    "OTI",
    "OTI_ATI_DIFF",
    "CURRENT_AGG",
    "VOLTAGE_AGG",
)
REQUIRED_ROW_COUNT = 96
_DIFF_TOLERANCE = 0.01  # same tolerance Layer 1 uses for OTI_ATI_DIFF consistency
# Physical plausibility bounds (the project defines no explicit transformer
# sensor-range table; these bounds only reject impossible sensor values and
# never alter passing readings).
FEATURE_RANGES = {
    "ATI": (-40.0, 80.0),
    "OTI": (-40.0, 140.0),
    "OTI_ATI_DIFF": (-60.0, 140.0),
    "CURRENT_AGG": (0.0, 3000.0),
    "VOLTAGE_AGG": (0.0, 1000.0),
}
_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$")
_CASE_ID_RE = re.compile(r"^CASE-(\d+)$")


class UploadValidationError(ValueError):
    """Raised when an uploaded CSV fails validation; carries fielded errors."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors[:5]))
        self.errors = errors


def _read_registry() -> dict[str, Any]:
    if not _REGISTRY_PATH.is_file():
        return {"cases": []}
    try:
        payload = json.loads(_REGISTRY_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"cases": []}
    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        return {"cases": []}
    return payload


def _write_registry(payload: dict[str, Any]) -> None:
    _REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    _REGISTRY_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _next_case_number(cases: list[dict[str, Any]]) -> int:
    """Next sequential number derived from registered cases (never hardcoded)."""
    highest = _FIRST_UPLOADED_CASE_NUMBER - 1
    for case in cases:
        match = _CASE_ID_RE.match(str(case.get("case_id") or ""))
        if match:
            highest = max(highest, int(match.group(1)))
    return highest + 1


def list_uploaded_cases() -> list[dict[str, Any]]:
    """All registered uploaded cases whose stored CSV still exists."""
    cases = _read_registry().get("cases", [])
    return [case for case in cases if Path(str(case.get("stored_path", ""))).is_file()]


def get_uploaded_case(case_id: str) -> dict[str, Any] | None:
    """One registered uploaded case by case_id (file must still exist)."""
    return next(
        (case for case in list_uploaded_cases() if case.get("case_id") == case_id),
        None,
    )


def is_uploaded_case(case_id: str) -> bool:
    return get_uploaded_case(case_id) is not None


def _parse_and_validate(content: str, errors: list[str]) -> tuple[list[dict[str, str]], dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(content))
    columns = list(reader.fieldnames or [])
    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    if missing:
        errors.append(f"Missing required columns: {', '.join(missing)}")
        raise UploadValidationError(errors)
    extra = [c for c in columns if c not in REQUIRED_COLUMNS]
    rows: list[dict[str, str]] = []
    for line_no, row in enumerate(reader, start=2):
        if all((value or "").strip() == "" for value in row.values()):
            errors.append(f"Line {line_no}: completely empty row")
            continue
        rows.append({key: (row.get(key) or "").strip() for key in REQUIRED_COLUMNS})

    if len(rows) != REQUIRED_ROW_COUNT:
        errors.append(
            f"Dataset must contain exactly {REQUIRED_ROW_COUNT} readings (one full 96-step window); found {len(rows)}"
        )

    timestamps: list[datetime] = []
    previous_ts: datetime | None = None
    intervals: set[float] = set()
    for index, row in enumerate(rows, start=1):
        raw_ts = row["DeviceTimeStamp"]
        if not _TIMESTAMP_RE.match(raw_ts):
            errors.append(
                f"Row {index}: timestamp '{raw_ts}' is not in the required ISO format YYYY-MM-DDTHH:MM:SS"
            )
            timestamps.append(datetime.min)
            continue
        try:
            parsed = datetime.fromisoformat(raw_ts)
        except ValueError:
            errors.append(f"Row {index}: timestamp '{raw_ts}' could not be parsed")
            timestamps.append(datetime.min)
            continue
        if previous_ts is not None:
            if parsed == previous_ts:
                errors.append(f"Row {index}: duplicate timestamp {raw_ts}")
            elif parsed < previous_ts:
                errors.append(
                    f"Row {index}: timestamp {raw_ts} is not in chronological order (previous {previous_ts.isoformat()})"
                )
            else:
                intervals.add((parsed - previous_ts).total_seconds())
        timestamps.append(parsed)
        previous_ts = parsed

    feature_values: dict[str, list[float]] = {name: [] for name in REQUIRED_COLUMNS[1:]}
    for index, row in enumerate(rows, start=1):
        oti: float | None = None
        ati: float | None = None
        for name in REQUIRED_COLUMNS[1:]:
            raw = row[name]
            if raw == "":
                errors.append(f"Row {index}: {name} is blank")
                feature_values[name].append(float("nan"))
                continue
            try:
                value = float(raw)
            except ValueError:
                errors.append(f"Row {index}: {name} value '{raw}' is not numeric")
                feature_values[name].append(float("nan"))
                continue
            if not math.isfinite(value):
                errors.append(f"Row {index}: {name} value '{raw}' is NaN or infinite")
                feature_values[name].append(float("nan"))
                continue
            low, high = FEATURE_RANGES[name]
            if not low <= value <= high:
                errors.append(
                    f"Row {index}: {name} value {value} is outside the plausible sensor range [{low}, {high}]"
                )
            feature_values[name].append(value)
            if name == "OTI":
                oti = value
            elif name == "ATI":
                ati = value
        if oti is not None and ati is not None:
            declared = feature_values["OTI_ATI_DIFF"][index - 1]
            if math.isfinite(declared) and abs(declared - (oti - ati)) > _DIFF_TOLERANCE:
                errors.append(
                    f"Row {index}: OTI_ATI_DIFF {declared} does not match OTI - ATI ({round(oti - ati, 4)}) "
                    f"within the Layer 1 tolerance of {_DIFF_TOLERANCE}"
                )

    stats: dict[str, Any] = {}
    for name in REQUIRED_COLUMNS[1:]:
        values = [v for v in feature_values[name] if math.isfinite(v)]
        stats[name] = {
            "min": round(min(values), 4) if values else None,
            "max": round(max(values), 4) if values else None,
        }

    interval_s: float | None = None
    if intervals:
        if len(intervals) > 1:
            sorted_unique = sorted(intervals)
            span = sorted_unique[-1] - sorted_unique[0]
            if span > 1.0:
                errors.append(
                    "Sampling intervals are not uniform: detected gaps of "
                    f"{sorted(intervals)} seconds between consecutive readings"
                )
        interval_s = float(sorted(intervals)[0])

    return rows, {
        "start": timestamps[0].isoformat() if timestamps and timestamps[0] != datetime.min else None,
        "end": timestamps[-1].isoformat() if timestamps and timestamps[-1] != datetime.min else None,
        "interval_s": interval_s,
        "feature_summary": stats,
    }


def register_upload(original_filename: str, content: str) -> dict[str, Any]:
    """Validate an uploaded CSV; on success store it and register the next case.

    The case number is assigned only after validation passes (a failed upload
    never consumes a number) and is derived from the already-registered cases.
    Existing entries are never overwritten.
    """
    errors: list[str] = []
    if not (original_filename or "").lower().endswith(".csv"):
        errors.append("File must be a .csv file")
    if not content or not content.strip():
        errors.append("File is empty")
    if errors:
        raise UploadValidationError(errors)

    rows, stats = _parse_and_validate(content, errors)
    if errors:
        raise UploadValidationError(errors)

    checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()
    _UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    with _REGISTRY_LOCK:
        registry = _read_registry()
        cases = registry.get("cases", [])

        case_number = _next_case_number(cases)
        case_id = f"CASE-{case_number}"
        stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%S%f")
        stored_name = f"{case_id}_{checksum[:10]}_{stamp}.csv"
        stored_path = _UPLOAD_DIR / stored_name
        stored_path.write_text(content, encoding="utf-8")

        entry = {
            "case_id": case_id,
            "case_number": case_number,
            "title": f"{case_id} — User Uploaded Telemetry",
            "group": "user_upload",
            "original_filename": original_filename,
            "stored_filename": stored_name,
            "stored_path": str(stored_path),
            "uploaded_at": datetime.utcnow().isoformat() + "Z",
            "reading_count": len(rows),
            "window_steps": 96,
            "interval_s": stats["interval_s"],
            "first_timestamp": stats["start"],
            "last_timestamp": stats["end"],
            "feature_summary": stats["feature_summary"],
            "checksum_sha256": checksum,
            "validation_status": "VALID",
            "replay_status": "NOT_RUN",
            "source_type": "USER_UPLOAD",
        }
        registry["cases"] = [*cases, entry]
        _write_registry(registry)

    return {**entry, "errors": []}


def mark_replay_status(case_id: str, replay_status: str) -> None:
    """Record a replay outcome on the matching uploaded case (display only)."""
    with _REGISTRY_LOCK:
        registry = _read_registry()
        changed = False
        for case in registry.get("cases", []):
            if case.get("case_id") == case_id:
                if case.get("replay_status") != replay_status:
                    case["replay_status"] = replay_status
                    changed = True
                break
        if changed:
            _write_registry(registry)
