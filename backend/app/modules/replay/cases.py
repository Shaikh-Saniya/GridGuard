from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any


_REPO_ROOT = Path(__file__).resolve().parents[4]
_DEMO_PATH = _REPO_ROOT / "baseline_precheck" / "phase6_25_case_demo.json"
_NORMAL_CASES_PATH = _REPO_ROOT / "baseline_precheck" / "normal_cases.json"
_SYNTHETIC_SOURCE_MANIFEST = (
    _REPO_ROOT / "baseline_precheck" / "synthetic_sensor_sources" / "manifest.json"
)
_DATASET_ROOT = (
    _REPO_ROOT
    / "ml"
    / "conditional_lstm_vae"
    / "layer2"
    / "gridguard_layer2"
    / "backend"
    / "data"
    / "processed"
    / "model_ready"
)
_REQUIRED_COLUMNS = (
    "DeviceTimeStamp",
    "ATI",
    "OTI",
    "OTI_ATI_DIFF",
    "CURRENT_AGG",
    "VOLTAGE_AGG",
)


class CaseSourceError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class CaseSource:
    case_id: str
    source_file: str
    path: Path
    start: str | None = None
    end: str | None = None
    source_type: str = "AUTHENTIC"
    source_note: str | None = None


def load_case_inventory() -> list[dict[str, Any]]:
    try:
        payload = json.loads(_DEMO_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CaseSourceError("case_inventory_unavailable", f"Cannot load case inventory: {exc}") from exc
    cases = payload.get("cases") if isinstance(payload, dict) else None
    if not isinstance(cases, list):
        raise CaseSourceError("case_inventory_invalid", "Case inventory must contain a cases array")
    inventory = [dict(case) for case in cases if isinstance(case, dict)]

    # Append every permanently registered user upload (CASE-26, CASE-27, ...)
    # without touching the original 25 configured cases.
    from app.modules.replay.uploads import list_uploaded_cases  # local import avoids a cycle

    for uploaded in list_uploaded_cases():
        inventory.append(
            {
                "case_id": uploaded["case_id"],
                "group": uploaded.get("group", "user_upload"),
                "title": uploaded.get("title", f"{uploaded['case_id']} — User Uploaded Telemetry"),
                "expected": {},
                "uploaded_at": uploaded.get("uploaded_at"),
                "original_filename": uploaded.get("original_filename"),
                "stored_filename": uploaded.get("stored_filename"),
                "checksum_sha256": uploaded.get("checksum_sha256"),
                "reading_count": uploaded.get("reading_count"),
                "validation_status": uploaded.get("validation_status", "VALID"),
                "replay_status": uploaded.get("replay_status", "NOT_RUN"),
            }
        )
    return inventory


def _case_source_record(case_id: str) -> dict[str, Any] | None:
    from app.modules.replay.uploads import get_uploaded_case  # local import avoids a cycle

    uploaded = get_uploaded_case(case_id)
    if uploaded is not None:
        return {
            "source_type": "USER_UPLOAD",
            "path": uploaded.get("stored_path", ""),
            "start": None,
            "end": None,
            "filename": uploaded.get("original_filename"),
        }

    try:
        normal_payload = json.loads(_NORMAL_CASES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CaseSourceError("case_source_config_unavailable", f"Cannot load normal-case mapping: {exc}") from exc
    for case in normal_payload.get("cases", []):
        if case.get("case_id") == case_id:
            return {
                "partition": str(case["source_partition"]),
                "start": str(case["source_start"]),
                "end": str(case["source_end"]),
                "filename": f"{case['source_partition']}.csv",
            }

    case_number = int(case_id.removeprefix("CASE-")) if case_id.startswith("CASE-") else 0
    if case_number in (11, 12):
        partition = "validation" if case_number == 11 else "calibration"
        segment_id = 247 if case_number == 11 else 260
        manifest_path = _DATASET_ROOT / "segment_manifest.csv"
        if not manifest_path.is_file():
            raise CaseSourceError("case_source_unavailable", f"Missing segment manifest: {manifest_path}")
        with manifest_path.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if int(row.get("manifest_segment_id", -1)) == segment_id:
                    return {
                        "filename": f"{partition}.csv",
                        "partition": partition,
                        "start": str(row["start"]),
                        "end": str(row["end"]),
                    }
        raise CaseSourceError(
            "case_source_unavailable",
            f"Configured source segment {segment_id} for {case_id} is absent from the manifest",
        )

    try:
        source_manifest = json.loads(
            _SYNTHETIC_SOURCE_MANIFEST.read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise CaseSourceError(
            "case_source_config_unavailable",
            f"Cannot load synthetic source manifest: {exc}",
        ) from exc
    sources = source_manifest.get("cases") if isinstance(source_manifest, dict) else None
    if not isinstance(sources, list):
        raise CaseSourceError(
            "case_source_config_invalid",
            "Synthetic source manifest must contain a cases array",
        )
    return next(
        (dict(source) for source in sources if source.get("case_id") == case_id),
        None,
    )


def resolve_case_source(case_id: str) -> CaseSource:
    if not any(case.get("case_id") == case_id for case in load_case_inventory()):
        raise CaseSourceError("unknown_case", f"Unknown replay case: {case_id}")
    record = _case_source_record(case_id)
    if record is None:
        raise CaseSourceError(
            "case_source_unavailable",
            f"{case_id} has no case-specific sensor source mapping; run it through its defined scenario test",
        )
    if record.get("source_type") == "USER_UPLOAD":
        path = Path(str(record.get("path") or "")).resolve()
    elif record.get("source_type") == "SYNTHETIC":
        path = (_REPO_ROOT / str(record["path"])).resolve()
    else:
        path = (_DATASET_ROOT / record["filename"]).resolve()
    if not path.is_relative_to(_REPO_ROOT.resolve()):
        raise CaseSourceError("invalid_case_path", f"Configured source path escapes the repository: {path}")
    if not path.is_file():
        raise CaseSourceError("case_source_missing", f"Configured source CSV does not exist: {path}")
    return CaseSource(
        case_id=case_id,
        source_file=str(path.relative_to(_REPO_ROOT.resolve())),
        path=path,
        start=str(record["start"]) if record.get("start") else None,
        end=str(record["end"]) if record.get("end") else None,
        source_type=str(record.get("source_type") or "AUTHENTIC"),
        source_note=str(record["source_note"]) if record.get("source_note") else None,
    )


def load_case_rows(source: CaseSource) -> list[dict[str, str]]:
    try:
        with source.path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            columns = set(reader.fieldnames or [])
            missing = [column for column in _REQUIRED_COLUMNS if column not in columns]
            if missing:
                raise CaseSourceError(
                    "case_source_invalid",
                    f"{source.source_file} is missing required columns: {', '.join(missing)}",
                )
            rows = list(reader)
    except OSError as exc:
        raise CaseSourceError("case_source_unreadable", f"Cannot read {source.path}: {exc}") from exc

    if source.start is not None and source.end is not None:
        rows = [
            row
            for row in rows
            if source.start <= str(row.get("DeviceTimeStamp") or "") <= source.end
        ]
    if not rows:
        raise CaseSourceError("case_source_empty", f"No source readings are available for {source.case_id}")
    return rows


def case_inventory_with_sources() -> list[dict[str, Any]]:
    cases = load_case_inventory()
    reading_counts: dict[tuple[str, str | None, str | None], int] = {}
    for case in cases:
        case_id = str(case.get("case_id") or "")
        try:
            source = resolve_case_source(case_id)
        except CaseSourceError as exc:
            case["replayable"] = False
            case["source_status"] = "BLOCKED"
            case["execution_category"] = "scenario_test"
            case["source_error"] = {"code": exc.code, "message": str(exc)}
            continue
        case["replayable"] = True
        case["source_status"] = "AVAILABLE"
        case["execution_category"] = "sensor_replay"
        case["source_file"] = source.source_file
        case["source_type"] = source.source_type
        if source.source_type == "USER_UPLOAD":
            case["source_note"] = (
                "User-uploaded dataset validated by the backend (96 readings, one full "
                "96-step window); replayed through the unchanged existing pipeline."
            )
        elif source.source_note:
            case["source_note"] = source.source_note
        case_number = int(case_id.removeprefix("CASE-")) if case_id.startswith("CASE-") else 0
        if 2 <= case_number <= 5:
            case["source_note"] = (
                "Reuses the same approved Baseline A segment as CASE-01; "
                "this is not an independent historical dataset."
            )
        elif case_number in (11, 12):
            case["source_note"] = (
                "Uses the source partition and segment selected by the existing Layer 2 demo; "
                "these rejected segments are demonstrations, not independent validation."
            )
        elif not case.get("source_note"):
            case["source_note"] = (
                "Authentic model-ready historical sensor source; it is a replay fixture, "
                "not independent hardware validation."
            )
        try:
            cache_key = (source.source_file, source.start, source.end)
            if cache_key not in reading_counts:
                reading_counts[cache_key] = len(load_case_rows(source))
            case["source_readings"] = reading_counts[cache_key]
        except CaseSourceError as exc:
            case["replayable"] = False
            case["source_status"] = "INVALID"
            case["source_error"] = {"code": exc.code, "message": str(exc)}
    return cases


def parse_feature(row: dict[str, str], name: str) -> float | None:
    raw = row.get(name)
    if raw is None or raw.strip() == "":
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None
