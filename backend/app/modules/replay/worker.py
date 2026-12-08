"""Isolated replay execution through the production Transformer pipelines."""

from __future__ import annotations

import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from fastapi.encoders import jsonable_encoder

from app.database.session import SessionLocal
from app.ml.frozen_layer2 import evaluate_frozen_layer2, reset_frozen_layer2_device
from app.modules.incidents.adapters import layer1_alert_to_snapshot, layer2_output_to_snapshot
from app.modules.incidents.engine import Layer3DecisionEngine
from app.modules.replay.cases import CaseSourceError, load_case_rows, parse_feature, resolve_case_source
from app.modules.replay.models import ReplayEvent, ReplayRun
from app.modules.transformer.layer1_adapter import _load_rule_set, evaluate_layer1

_BASE_REPLAY_SECONDS_PER_SOURCE_INTERVAL = 1.0
_SOURCE_INTERVAL_SECONDS = 900.0
_SPEED_MULTIPLIERS = {
    "0.5x": 0.5,
    "1x": 1.0,
    "2x": 2.0,
    "5x": 5.0,
}
_RUN_LOCKS: dict[str, threading.Lock] = {}
_RUN_THREADS: dict[str, threading.Thread] = {}
_RUN_SIGNALS: dict[str, threading.Event] = {}
_LOCKS_GUARD = threading.Lock()
_SQLITE_WRITE_LOCK = threading.RLock()


@contextmanager
def replay_database_write_lock(db: Any) -> Iterator[None]:
    if db.get_bind().dialect.name == "sqlite":
        with _SQLITE_WRITE_LOCK:
            yield
    else:
        yield


def _run_lock(run_id: str) -> threading.Lock:
    with _LOCKS_GUARD:
        return _RUN_LOCKS.setdefault(run_id, threading.Lock())


def _run_signal(run_id: str) -> threading.Event:
    with _LOCKS_GUARD:
        return _RUN_SIGNALS.setdefault(run_id, threading.Event())


def is_worker_running(run_id: str) -> bool:
    with _LOCKS_GUARD:
        worker = _RUN_THREADS.get(run_id)
        return worker is not None and worker.is_alive()


def wake_replay_worker(run_id: str) -> None:
    _run_signal(run_id).set()


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.strip())
    except ValueError:
        return None


def _playback_delay(
    current_source_timestamp: str | None,
    next_source_timestamp: str | None,
    speed: str,
) -> float:
    if speed == "fast":
        return 0.0

    multiplier = _SPEED_MULTIPLIERS[speed]
    current = _parse_timestamp(current_source_timestamp)
    following = _parse_timestamp(next_source_timestamp)
    interval_seconds = _SOURCE_INTERVAL_SECONDS
    if current is not None and following is not None:
        try:
            source_delta = (following - current).total_seconds()
        except TypeError:
            source_delta = 0.0
        if source_delta > 0:
            interval_seconds = source_delta
        else:
            return 0.0

    return (
        interval_seconds
        / _SOURCE_INTERVAL_SECONDS
        * _BASE_REPLAY_SECONDS_PER_SOURCE_INTERVAL
        / multiplier
    )


def _invalid_numeric_fields(row: dict[str, str]) -> list[str]:
    fields = ("ATI", "OTI", "OTI_ATI_DIFF", "CURRENT_AGG", "VOLTAGE_AGG")
    invalid = []
    for field in fields:
        raw = row.get(field)
        if raw is not None and raw.strip() and parse_feature(row, field) is None:
            invalid.append(field)
    return invalid


def _record_replay_event(
    db: Any,
    run: ReplayRun,
    *,
    source_timestamp: str | None,
    row_index: int,
    device_id: str,
    payload: dict[str, Any],
    layer_source: str,
) -> None:
    run.last_seq += 1
    run.current_index += 1
    run.processed_readings += 1
    run.current_source_timestamp = source_timestamp
    run.last_heartbeat_at = datetime.now(timezone.utc)
    db.add(
        ReplayEvent(
            run_id=run.run_id,
            seq=run.last_seq,
            case_id=run.case_id,
            device_id=device_id,
            source_row_index=row_index,
            event_type="REPLAY_TICK",
            source_timestamp=source_timestamp,
            processed_at=datetime.now(timezone.utc),
            layer_source=layer_source,
            payload=jsonable_encoder(payload),
        )
    )
    try:
        from app.api.v1.ws import schedule_replay_broadcast

        schedule_replay_broadcast(
            {
                "type": "replay_tick",
                "run_id": run.run_id,
                "seq": run.last_seq,
                "case_id": run.case_id,
                "device_id": device_id,
                "status": run.status,
                "processed_readings": run.processed_readings,
                "total_readings": run.total_readings,
                "valid_readings": run.valid_readings,
                "source_timestamp": source_timestamp,
                "payload": jsonable_encoder(payload),
            }
        )
    except Exception:
        pass


def _process_row(
    db: Any,
    run: ReplayRun,
    row: dict[str, str],
    row_index: int,
    source_device_id: str,
) -> bool:
    source_timestamp = row.get("DeviceTimeStamp")
    timestamp = _parse_timestamp(source_timestamp)
    values = {name: parse_feature(row, name) for name in (
        "ATI",
        "OTI",
        "OTI_ATI_DIFF",
        "CURRENT_AGG",
        "VOLTAGE_AGG",
    )}
    invalid_fields = _invalid_numeric_fields(row)
    isolated_device_id = f"{source_device_id}::replay::{run.run_id}::attempt::{run.attempt}"
    layer1: dict[str, Any]
    layer2: dict[str, Any]
    layer3_results: list[dict[str, Any]] = []
    duplicate = False

    if timestamp is None:
        layer1 = {
            "status": "skipped_invalid_input",
            "error_code": "invalid_timestamp",
            "source_timestamp": source_timestamp,
        }
        layer2 = {
            "layer2_available": False,
            "inference_status": "skipped_invalid_input",
            "error": "Source timestamp is missing or invalid",
        }
        run.invalid_readings += 1
    elif invalid_fields:
        layer1 = {
            "status": "skipped_invalid_input",
            "error_code": "invalid_numeric_sensor_value",
            "invalid_fields": invalid_fields,
        }
        layer2 = {
            "layer2_available": False,
            "inference_status": "skipped_invalid_input",
            "error": f"Invalid numeric values in: {', '.join(invalid_fields)}",
        }
        run.invalid_readings += 1
        result = Layer3DecisionEngine(db).ingest_layer2_state(
            "UNAVAILABLE",
            device_id=isolated_device_id,
            demo_run_id=f"{run.run_id}:attempt:{run.attempt}",
            snapshot_at_utc=timestamp.isoformat(),
            payload=layer2,
        )
        layer3_results.append(result.__dict__)
    else:
        layer1 = evaluate_layer1(
            db=db,
            device_id=isolated_device_id,
            timestamp=timestamp,
            ati=values["ATI"],
            oti=values["OTI"],
            oti_ati_diff=values["OTI_ATI_DIFF"],
            current_agg=values["CURRENT_AGG"],
            voltage_agg=values["VOLTAGE_AGG"],
            derive_difference=False,
        )
        duplicate = bool(layer1.get("duplicate_ignored"))
        if duplicate:
            layer2 = {
                "layer2_available": False,
                "inference_status": "skipped_duplicate",
            }
        elif layer1.get("status") != "accepted":
            layer2 = {
                "layer2_available": False,
                "inference_status": "skipped_layer1_rejection",
                "error": layer1.get("error_code"),
            }
            run.invalid_readings += 1
        elif any(value != "VALID" for value in layer1.get("parameter_quality", {}).values()):
            layer2 = {
                "layer2_available": False,
                "inference_status": "skipped_invalid_input",
                "error": "Layer 1 marked one or more model features as non-valid",
            }
            run.invalid_readings += 1
        else:
            run.valid_readings += 1
            layer2 = evaluate_frozen_layer2(
                device_id=isolated_device_id,
                timestamp=timestamp,
                ati=values["ATI"],
                oti=values["OTI"],
                oti_ati_diff=values["OTI_ATI_DIFF"],
                current_agg=values["CURRENT_AGG"],
                voltage_agg=values["VOLTAGE_AGG"],
                derive_difference=False,
            )
            if not layer2.get("layer2_available") and layer2.get("inference_status") == "unavailable":
                run.error_message = str(layer2.get("error") or "Frozen Layer 2 artifacts or inference are unavailable; continuing Layer 1 and Layer 3 replay.")

        if not duplicate:
            engine = Layer3DecisionEngine(db)
            for alert in layer1.get("alerts") or []:
                result = engine.ingest(
                    layer1_alert_to_snapshot(
                        alert,
                        demo_run_id=f"{run.run_id}:attempt:{run.attempt}",
                        source_timezone="Asia/Kolkata",
                        snapshot_at_utc=timestamp,
                    )
                )
                layer3_results.append(result.__dict__)
            if layer2.get("inference_status") in ("unavailable", "invalid_input", "skipped_invalid_input"):
                result = engine.ingest_layer2_state(
                    "UNAVAILABLE",
                    device_id=isolated_device_id,
                    demo_run_id=f"{run.run_id}:attempt:{run.attempt}",
                    snapshot_at_utc=timestamp.isoformat(),
                    payload=layer2,
                )
                layer3_results.append(result.__dict__)
            elif layer2.get("inference_status") not in (
                "skipped_duplicate",
                "warming_up",
                "skipped_layer1_rejection",
                "unavailable",
                "invalid_input",
                "skipped_invalid_input",
            ):
                result = engine.ingest(
                    layer2_output_to_snapshot(
                        {
                            **layer2,
                            "device_id": isolated_device_id,
                            "timestamp": timestamp.isoformat(),
                        },
                        demo_run_id=f"{run.run_id}:attempt:{run.attempt}",
                        source_timezone="Asia/Kolkata",
                    )
                )
                layer3_results.append(result.__dict__)

    _record_replay_event(
        db,
        run,
        source_timestamp=source_timestamp,
        row_index=row_index,
        device_id=isolated_device_id,
        layer_source="LAYER1,LAYER2,LAYER3",
        payload={
            "source_values": values,
            "layer1": layer1,
            "layer2": layer2,
            "layer3": layer3_results,
            "duplicate_ignored": duplicate,
        },
    )
    return True


def _restore_layer2_state(
    db: Any,
    run: ReplayRun,
    source_device_id: str,
) -> None:
    if run.current_index == 0:
        return

    isolated_device_id = f"{source_device_id}::replay::{run.run_id}::attempt::{run.attempt}"
    reset_frozen_layer2_device(isolated_device_id)
    persisted_events = (
        db.query(ReplayEvent)
        .filter(ReplayEvent.run_id == run.run_id)
        .order_by(ReplayEvent.seq.asc())
        .limit(run.current_index)
        .all()
    )
    if len(persisted_events) != run.current_index:
        raise RuntimeError(
            "Cannot recover replay: persisted event count does not match the saved reading position"
        )

    feature_names = ("ATI", "OTI", "OTI_ATI_DIFF", "CURRENT_AGG", "VOLTAGE_AGG")
    for index, event in enumerate(persisted_events):
        if event.seq != index + 1 or event.source_row_index != index:
            raise RuntimeError(
                "Cannot recover replay: persisted event sequence does not match source row order"
            )
        payload = event.payload or {}
        layer1 = payload.get("layer1") or {}
        quality = layer1.get("parameter_quality") or {}
        if (
            payload.get("duplicate_ignored")
            or layer1.get("status") != "accepted"
            or any(quality.get(name) != "VALID" for name in feature_names)
        ):
            continue

        prior_layer2 = payload.get("layer2") or {}
        if prior_layer2.get("inference_status") not in ("warming_up", "ok"):
            continue
        timestamp = _parse_timestamp(event.source_timestamp)
        source_values = payload.get("source_values") or {}
        values = {name: source_values.get(name) for name in feature_names}
        if timestamp is None or any(
            not isinstance(value, (int, float)) for value in values.values()
        ):
            raise RuntimeError(
                "Cannot recover replay: a persisted valid reading has incomplete feature data"
            )
        restored = evaluate_frozen_layer2(
            device_id=isolated_device_id,
            timestamp=timestamp,
            ati=values["ATI"],
            oti=values["OTI"],
            oti_ati_diff=values["OTI_ATI_DIFF"],
            current_agg=values["CURRENT_AGG"],
            voltage_agg=values["VOLTAGE_AGG"],
            derive_difference=False,
        )
        if restored.get("inference_status") != prior_layer2.get("inference_status"):
            raise RuntimeError(
                "Cannot recover replay: frozen Layer 2 state does not match persisted inference history"
            )


def _wait_for_control(run_id: str, delay: float) -> None:
    if delay <= 0:
        return
    _run_signal(run_id).wait(delay)
    _run_signal(run_id).clear()


def _heartbeat_loop(run_id: str, stop_event: threading.Event, interval_seconds: float = 5.0) -> None:
    """Periodically update last_heartbeat_at independent of the reading loop."""
    while not stop_event.wait(interval_seconds):
        hb_db = SessionLocal()
        try:
            with replay_database_write_lock(hb_db):
                run = hb_db.query(ReplayRun).filter(ReplayRun.run_id == run_id).first()
                if run is None or run.status not in ("RUNNING", "PAUSED", "STEPPING"):
                    break
                run.last_heartbeat_at = datetime.now(timezone.utc)
                hb_db.commit()
        except Exception:
            hb_db.rollback()
        finally:
            hb_db.close()


def _run_worker(run_id: str, case_id: str, device_id: str) -> None:
    lock = _run_lock(run_id)
    if not lock.acquire(blocking=False):
        return
    worker_id = f"worker_{uuid.uuid4().hex}"
    hb_stop = threading.Event()
    hb_thread = threading.Thread(
        target=_heartbeat_loop,
        args=(run_id, hb_stop, 5.0),
        name=f"replay-hb-{run_id}",
        daemon=True,
    )
    hb_thread.start()
    db = SessionLocal()
    try:
        source = resolve_case_source(case_id)
        readings = load_case_rows(source)
        run = db.query(ReplayRun).filter(ReplayRun.run_id == run_id).first()
        if run is None:
            return
        if run.source_file and run.source_file != source.source_file:
            raise CaseSourceError("invalid_case_path", "Stored replay source does not match the configured case source")
        _restore_layer2_state(db, run, device_id)
        run.worker_id = worker_id
        run.source_file = source.source_file
        run.total_readings = len(readings)
        run.last_heartbeat_at = datetime.now(timezone.utc)
        with replay_database_write_lock(db):
            db.commit()
        signal = _run_signal(run_id)
        signal.clear()

        while True:
            db.refresh(run)
            if run.status in ("STOPPED", "COMPLETED", "FAILED", "FAILED(worker_lost)"):
                break
            if run.status in ("PAUSED", "IDLE"):
                run.last_heartbeat_at = datetime.now(timezone.utc)
                with replay_database_write_lock(db):
                    db.commit()
                signal.wait(0.5)
                signal.clear()
                continue
            if run.status not in ("RUNNING", "STEPPING"):
                raise RuntimeError(f"Unexpected replay state: {run.status}")
            if run.current_index >= len(readings):
                run.status = "COMPLETED"
                run.completed_at = datetime.now(timezone.utc)
                run.last_heartbeat_at = run.completed_at
                db.commit()
                break

            index = run.current_index
            with replay_database_write_lock(db):
                keep_running = _process_row(db, run, readings[index], index, device_id)
                if not keep_running:
                    run.status = "FAILED"
                    run.completed_at = datetime.now(timezone.utc)
                elif run.status == "STEPPING":
                    run.status = "PAUSED"
                    run.paused_at = datetime.now(timezone.utc)
                elif run.current_index >= len(readings):
                    run.status = "COMPLETED"
                    run.completed_at = datetime.now(timezone.utc)
                db.commit()

            if run.status in ("FAILED", "PAUSED", "COMPLETED"):
                continue
            next_index = run.current_index
            next_source_timestamp = (
                readings[next_index].get("DeviceTimeStamp")
                if next_index < len(readings)
                else None
            )
            _wait_for_control(
                run_id,
                _playback_delay(
                    readings[index].get("DeviceTimeStamp"),
                    next_source_timestamp,
                    run.speed,
                ),
            )
    except Exception as exc:
        db.rollback()
        run = db.query(ReplayRun).filter(ReplayRun.run_id == run_id).first()
        if run is not None:
            run.status = "FAILED"
            run.error_code = getattr(exc, "code", "worker_error")
            run.error_message = str(exc)
            run.completed_at = datetime.now(timezone.utc)
            run.last_heartbeat_at = run.completed_at
            with replay_database_write_lock(db):
                db.commit()
    finally:
        hb_stop.set()
        hb_thread.join(timeout=2.0)
        db.close()
        lock.release()
        with _LOCKS_GUARD:
            if _RUN_THREADS.get(run_id) is threading.current_thread():
                _RUN_THREADS.pop(run_id, None)


def start_replay_worker(run_id: str, case_id: str, device_id: str) -> None:
    with _LOCKS_GUARD:
        existing = _RUN_THREADS.get(run_id)
        if existing is not None and existing.is_alive():
            _RUN_SIGNALS.setdefault(run_id, threading.Event()).set()
            return
        signal = _RUN_SIGNALS.setdefault(run_id, threading.Event())
        signal.set()
        worker = threading.Thread(
            target=_run_worker,
            args=(run_id, case_id, device_id),
            name=f"replay-{run_id}",
            daemon=True,
        )
        _RUN_THREADS[run_id] = worker
        worker.start()
