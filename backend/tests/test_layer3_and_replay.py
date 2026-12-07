"""Layer 3 lifecycle and Replay system integration tests."""

import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pandas as pd
from fastapi.testclient import TestClient

from app.database.base import Base, load_models
from app.database.session import SessionLocal, engine
from app.main import app
from app.modules.incidents.adapters import layer1_alert_to_snapshot, layer2_output_to_snapshot
from app.modules.incidents.engine import AssociationContext, Layer3DecisionEngine
from app.modules.incidents.models.incident_severity_history import IncidentSeverityHistory
from app.modules.incidents.models.layer_source_event import LayerSourceEvent
from app.modules.incidents.models.unified_incident import UnifiedIncident
from app.modules.replay.models import ReplayEvent, ReplayRun
from app.modules.replay.worker import _playback_delay


def test_layer3_lifecycle_creation_escalation_recovery_and_isolation():
    load_models()
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        l3 = Layer3DecisionEngine(db)
        dev_a = f"T_L3_A_{uuid4().hex[:6]}"
        dev_b = f"T_L3_B_{uuid4().hex[:6]}"
        run_id = f"run_{uuid4().hex[:6]}"
        t0 = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)

        # 1. Layer 1 WARNING creates incident for dev_a
        snap1 = layer1_alert_to_snapshot(
            {
                "alert_id": f"al_{uuid4().hex[:6]}",
                "device_id": dev_a,
                "rule_id": "L1_OTI_WARNING",
                "status": "ACTIVE",
                "current_severity": "warning",
                "timestamp_utc": t0.isoformat(),
            },
            demo_run_id=run_id,
            snapshot_at_utc=t0,
        )
        res1 = l3.ingest(snap1)
        assert res1.unified_incident_id is not None
        assert res1.unified_severity == "WARNING"

        # 2. Layer 1 CRITICAL escalates same incident
        snap2 = layer1_alert_to_snapshot(
            {
                "alert_id": snap1.source_event_id,
                "device_id": dev_a,
                "rule_id": "L1_OTI_WARNING",
                "status": "ACTIVE",
                "current_severity": "critical",
                "timestamp_utc": (t0 + timedelta(minutes=15)).isoformat(),
            },
            demo_run_id=run_id,
            snapshot_at_utc=t0 + timedelta(minutes=15),
        )
        res2 = l3.ingest(snap2)
        assert res2.unified_incident_id == res1.unified_incident_id
        assert res2.unified_severity == "CRITICAL"
        assert res2.critical_episode_count == 1
        persisted_incident = db.get(UnifiedIncident, res1.unified_incident_id)
        assert persisted_incident is not None
        assert persisted_incident.status == "ACTIVE"
        assert persisted_incident.severity == "CRITICAL"
        severity_history = (
            db.query(IncidentSeverityHistory)
            .filter(IncidentSeverityHistory.incident_id == res1.unified_incident_id)
            .order_by(IncidentSeverityHistory.changed_at_utc.asc())
            .all()
        )
        assert [item.severity for item in severity_history] == ["WARNING", "CRITICAL"]
        assert (
            db.query(LayerSourceEvent)
            .filter(
                LayerSourceEvent.device_id == dev_a,
                LayerSourceEvent.demo_run_id == run_id,
                LayerSourceEvent.source_event_id == snap1.source_event_id,
            )
            .count()
            == 1
        )
        identity_completed = l3.ingest(
            layer1_alert_to_snapshot(
                {
                    "alert_id": snap1.source_event_id,
                    "device_id": dev_a,
                    "rule_id": "L1_OTI_WARNING",
                    "status": "ACTIVE",
                    "current_severity": "critical",
                    "started_at": t0.isoformat(),
                },
                demo_run_id=run_id,
                snapshot_at_utc=t0 + timedelta(minutes=30),
            )
        )
        assert identity_completed.unified_incident_id == res1.unified_incident_id
        assert identity_completed.unified_severity == "CRITICAL"
        persisted_source = (
            db.query(LayerSourceEvent)
            .filter(
                LayerSourceEvent.device_id == dev_a,
                LayerSourceEvent.demo_run_id == run_id,
                LayerSourceEvent.source_event_id == snap1.source_event_id,
            )
            .one()
        )
        assert persisted_source.event_start_at_utc == t0.replace(tzinfo=None)
        assert persisted_source.snapshot_at_utc == (t0 + timedelta(minutes=30)).replace(
            tzinfo=None
        )

        # 3. Device isolation: dev_b gets its own independent incident
        snap_b = layer1_alert_to_snapshot(
            {
                "alert_id": f"al_b_{uuid4().hex[:6]}",
                "device_id": dev_b,
                "rule_id": "L1_ATI_HIGH",
                "status": "ACTIVE",
                "severity": "warning",
                "timestamp_utc": t0.isoformat(),
            },
            demo_run_id=run_id,
        )
        res_b = l3.ingest(snap_b)
        assert res_b.unified_incident_id != res1.unified_incident_id
    finally:
        db.close()


def test_layer2_non_inference_states_are_not_normalized_as_healthy():
    warming = layer2_output_to_snapshot(
        {
            "device_id": "T_L2_STATE",
            "timestamp": "2026-01-01T00:00:00",
            "inference_status": "warming_up",
            "layer2_available": False,
            "detail": {},
        },
        demo_run_id="run-l2-state",
        source_timezone="Asia/Kolkata",
    )
    unavailable = layer2_output_to_snapshot(
        {
            "device_id": "T_L2_STATE",
            "timestamp": "2026-01-01T00:15:00",
            "inference_status": "unavailable",
            "layer2_available": False,
            "detail": {},
        },
        demo_run_id="run-l2-state",
        source_timezone="Asia/Kolkata",
    )
    invalid = layer2_output_to_snapshot(
        {
            "device_id": "T_L2_STATE",
            "timestamp": "2026-01-01T00:30:00",
            "inference_status": "invalid_input",
            "layer2_available": False,
            "detail": {},
        },
        demo_run_id="run-l2-state",
        source_timezone="Asia/Kolkata",
    )
    confirmation_suspended = layer2_output_to_snapshot(
        {
            "device_id": "T_L2_STATE",
            "timestamp": "2026-01-01T00:45:00",
            "inference_status": "ok",
            "layer2_available": True,
            "detail": {
                "event_state": "confirmation_suspended",
                "confirmation_suspended": True,
                "reliability_state": "UNRELIABLE",
            },
        },
        demo_run_id="run-l2-state",
        source_timezone="Asia/Kolkata",
    )
    assert warming.source_status == "UNAVAILABLE"
    assert unavailable.source_status == "UNAVAILABLE"
    assert invalid.source_status == "UNAVAILABLE"
    assert confirmation_suspended.source_status == "UNRELIABLE"


def test_layer2_snapshot_payload_serializes_pandas_timestamps():
    timestamp = pd.Timestamp("2026-01-01T00:15:00Z")
    snapshot = layer2_output_to_snapshot(
        {
            "device_id": "T_L2_TIMESTAMP",
            "timestamp": timestamp,
            "inference_status": "ok",
            "layer2_available": True,
            "detail": {
                "event_closed": {
                    "event_id": "L2-E001",
                    "last_active_ts": timestamp,
                }
            },
        }
    )

    encoded_payload = json.dumps(snapshot.payload)
    assert "2026-01-01T00:15:00+00:00" in encoded_payload


def test_unrelated_nonoverlapping_sources_on_same_device_do_not_merge():
    load_models()
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        engine = Layer3DecisionEngine(db)
        device_id = f"T_L3_NONOVERLAP_{uuid4().hex[:6]}"
        run_id = f"run_{uuid4().hex[:6]}"
        start = datetime(2026, 1, 2, tzinfo=timezone.utc)

        first = engine.ingest(
            layer1_alert_to_snapshot(
                {
                    "alert_id": f"first_{uuid4().hex[:6]}",
                    "device_id": device_id,
                    "rule_id": "L1_ATI_HIGH",
                    "status": "ACTIVE",
                    "current_severity": "warning",
                    "started_at": start.isoformat(),
                },
                demo_run_id=run_id,
                snapshot_at_utc=start,
            )
        )
        second_start = start + timedelta(hours=2)
        second = engine.ingest(
            layer1_alert_to_snapshot(
                {
                    "alert_id": f"second_{uuid4().hex[:6]}",
                    "device_id": device_id,
                    "rule_id": "L1_CURRENT_HIGH",
                    "status": "ACTIVE",
                    "current_severity": "warning",
                    "started_at": second_start.isoformat(),
                },
                demo_run_id=run_id,
                snapshot_at_utc=second_start,
            ),
            association=AssociationContext(association_rule="explicit-but-nonoverlapping"),
        )

        assert first.unified_incident_id is not None
        assert second.unified_incident_id is not None
        assert second.unified_incident_id != first.unified_incident_id
        assert db.get(UnifiedIncident, first.unified_incident_id).status == "ACTIVE"
        assert db.get(UnifiedIncident, second.unified_incident_id).status == "ACTIVE"
    finally:
        db.close()


def test_replay_speeds_and_after_seq_catchup():
    Base.metadata.create_all(bind=engine, tables=[ReplayRun.__table__, ReplayEvent.__table__])
    client = TestClient(app)
    for spd in ("0.5x", "1x", "2x", "5x", "fast"):
        dev = f"T_SPD_{spd}_{uuid4().hex[:6]}"
        r = client.post("/api/v1/replay/start", json={"case_id": "CASE-01", "device_id": dev, "speed": spd})
        assert r.status_code == 200
        run_id = r.json()["run_id"]
        st = client.get(f"/api/v1/replay/{run_id}/status")
        assert st.status_code == 200
        assert st.json()["speed"] == spd
        ev = client.get(f"/api/v1/replay/{run_id}/events?after_seq=0")
        assert ev.status_code == 200
        assert "events" in ev.json()
        client.post(f"/api/v1/replay/{run_id}/stop")


def test_replay_speed_scales_source_timestamp_intervals():
    current = "2026-01-01T00:00:00+00:00"
    fifteen_minutes = "2026-01-01T00:15:00+00:00"
    thirty_minutes = "2026-01-01T00:30:00+00:00"

    assert _playback_delay(current, fifteen_minutes, "0.5x") == 2.0
    assert _playback_delay(current, fifteen_minutes, "1x") == 1.0
    assert _playback_delay(current, fifteen_minutes, "2x") == 0.5
    assert _playback_delay(current, fifteen_minutes, "5x") == 0.2
    assert _playback_delay(current, fifteen_minutes, "fast") == 0.0
    assert _playback_delay(current, thirty_minutes, "1x") == 2.0
