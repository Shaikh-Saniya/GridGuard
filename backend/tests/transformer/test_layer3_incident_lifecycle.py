from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.base import Base, load_models
from app.modules.incidents.adapters import (
    layer1_alert_to_snapshot,
)
from app.modules.incidents.engine import AssociationContext, Layer3DecisionEngine
from app.modules.incidents.models.incident_critical_episode import (
    IncidentCriticalEpisode,
)
from app.modules.incidents.models.layer_source_event import LayerSourceEvent
from app.modules.incidents.models.unified_incident import UnifiedIncident
from app.modules.incidents.schemas import SourceEventSnapshotIn


def test_critical_episode_closes_on_downgrade_without_decrementing_history_count(tmp_path):
    load_models()
    engine = create_engine(f"sqlite:///{tmp_path}/critical_episode.db")
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    decision_engine = Layer3DecisionEngine(db)
    timestamp = datetime(2026, 12, 7, tzinfo=timezone.utc)

    def snapshot(severity, at):
        return SourceEventSnapshotIn(
            source_layer="LAYER1",
            device_id="TX-CASE-18",
            demo_run_id="critical-episode-lifecycle",
            source_event_id="L1-CASE-18",
            event_start_at_utc=timestamp,
            source_status="ACTIVE",
            source_severity=severity,
            severity_origin="LAYER1_AUTHORITY",
            confirmed_at_utc=timestamp,
            snapshot_at_utc=at,
        )

    try:
        critical = decision_engine.ingest(snapshot("CRITICAL", timestamp))
        downgraded = decision_engine.ingest(
            snapshot("WARNING", timestamp + timedelta(seconds=1))
        )

        episode = db.query(IncidentCriticalEpisode).one()
        assert critical.critical_episode_count == 1
        assert downgraded.unified_severity == "WARNING"
        assert downgraded.critical_episode_count == 1
        assert episode.exited_at_utc == (timestamp + timedelta(seconds=1)).replace(
            tzinfo=None
        )
    finally:
        db.close()
        engine.dispose()


def test_invalid_layer2_input_stays_unavailable_and_suspension_is_unreliable(tmp_path):
    load_models()
    db_engine = create_engine(f"sqlite:///{tmp_path}/layer2_data_quality.db")
    Base.metadata.create_all(bind=db_engine)
    db = sessionmaker(bind=db_engine)()
    decision_engine = Layer3DecisionEngine(db)
    device_id = f"TX-DQ-{uuid4().hex[:8]}"
    run_id = f"layer2-dq-{uuid4().hex[:8]}"
    timestamp = datetime.fromisoformat("2026-12-08T00:00:00+00:00")

    try:
        unavailable = decision_engine.ingest_layer2_output(
            {
                "device_id": device_id,
                "timestamp": timestamp.isoformat(),
                "inference_status": "invalid_input",
                "layer2_available": False,
                "detail": {"reason": "missing feature CURRENT_AGG"},
            },
            demo_run_id=run_id,
            source_timezone="UTC",
        )
        unreliable = decision_engine.ingest_layer2_output(
            {
                "device_id": device_id,
                "timestamp": (timestamp + timedelta(minutes=15)).isoformat(),
                "inference_status": "ok",
                "layer2_available": True,
                "overall_score": 1.5,
                "threshold": 1.0,
                "detail": {
                    "event_state": "confirmation_suspended",
                    "confirmation_suspended": True,
                    "reliability_state": "UNRELIABLE",
                },
            },
            demo_run_id=run_id,
            source_timezone="UTC",
        )

        assert unavailable.source_status == "UNAVAILABLE"
        assert unavailable.unified_data_quality_status == "UNAVAILABLE"
        assert unavailable.ignored and not unavailable.unified_incident_id
        assert unreliable.source_status == "UNRELIABLE"
        assert unreliable.unified_data_quality_status == "UNRELIABLE"
        assert unreliable.ignored and not unreliable.unified_incident_id

        persisted = (
            db.query(LayerSourceEvent)
            .filter(
                LayerSourceEvent.device_id == device_id,
                LayerSourceEvent.demo_run_id == run_id,
            )
            .order_by(LayerSourceEvent.snapshot_at_utc.asc())
            .all()
        )
        assert [row.source_status for row in persisted] == [
            "UNAVAILABLE",
            "UNRELIABLE",
        ]
        assert (
            db.query(UnifiedIncident)
            .filter(
                UnifiedIncident.device_id == device_id,
                UnifiedIncident.demo_run_id == run_id,
            )
            .count()
            == 0
        )
    finally:
        db.close()
        db_engine.dispose()


@pytest.mark.parametrize(
    ("layer1_severity", "layer2_anomaly", "expected_count", "expected_severity"),
    [
        (None, False, 0, None),
        ("WARNING", False, 1, "WARNING"),
        ("CRITICAL", False, 1, "CRITICAL"),
        (None, True, 1, "WARNING"),
        ("WARNING", True, 1, "WARNING"),
        ("CRITICAL", True, 1, "CRITICAL"),
    ],
)
def test_layer3_layer1_layer2_combinations_persist_expected_decision(
    tmp_path, layer1_severity, layer2_anomaly, expected_count, expected_severity
):
    load_models()
    db_engine = create_engine(f"sqlite:///{tmp_path}/layer_combinations.db")
    Base.metadata.create_all(bind=db_engine)
    session_factory = sessionmaker(bind=db_engine)
    db = session_factory()
    decision_engine = Layer3DecisionEngine(db)
    device_id = f"TX-COMBINATION-{uuid4().hex[:8]}"
    run_id = f"layer-combination-{uuid4().hex[:8]}"
    start = datetime(2026, 12, 7, tzinfo=timezone.utc)
    association = AssociationContext(association_rule="approved-layer-correlation")
    layer1_incident_id = None

    def layer1_snapshot(at):
        return layer1_alert_to_snapshot(
            {
                "alert_id": "layer1-event",
                "device_id": device_id,
                "rule_id": "L1_OTI_WARNING",
                "status": "ACTIVE",
                "current_severity": layer1_severity.lower(),
                "started_at": start.isoformat(),
                "timestamp_utc": at.isoformat(),
            },
            demo_run_id=run_id,
            snapshot_at_utc=at,
        )

    def layer2_output(at):
        return {
            "device_id": device_id,
            "timestamp": at.isoformat(),
            "endpoint_timestamp": at.isoformat(),
            "inference_status": "ok",
            "layer2_available": True,
            "detail": {
                "event_state": "event_exceedance",
                "event_id": "layer2-event",
                "event_confirmed": {
                    "event_id": "layer2-event",
                    "event_start_timestamp": start.isoformat(),
                    "confirmation_timestamp": at.isoformat(),
                },
            },
        }

    try:
        if layer1_severity:
            initial = decision_engine.ingest(layer1_snapshot(start))
            layer1_incident_id = initial.unified_incident_id
            decision_engine.ingest(layer1_snapshot(start + timedelta(seconds=60)))

        if layer2_anomaly:
            at = start + timedelta(seconds=120)
            result = decision_engine.ingest_layer2_output(
                layer2_output(at),
                demo_run_id=run_id,
                association=association if layer1_severity else None,
            )
            if layer1_severity:
                assert result.unified_incident_id == layer1_incident_id
                assert result.association_used == "approved-layer-correlation"
            repeated = decision_engine.ingest_layer2_output(
                layer2_output(at),
                demo_run_id=run_id,
                association=association if layer1_severity else None,
            )
            assert repeated.unified_incident_id == result.unified_incident_id
        else:
            decision_engine.ingest_layer2_state(
                "NORMAL",
                device_id=device_id,
                demo_run_id=run_id,
                snapshot_at_utc=(start + timedelta(seconds=120)).isoformat(),
            )

        db.commit()
        persisted_db = session_factory()
        try:
            incidents = (
                persisted_db.query(UnifiedIncident)
                .filter(
                    UnifiedIncident.device_id == device_id,
                    UnifiedIncident.demo_run_id == run_id,
                )
                .all()
            )
            assert len(incidents) == expected_count
            if expected_count:
                assert incidents[0].status == "ACTIVE"
                assert incidents[0].severity == expected_severity
                assert incidents[0].severity_origin == (
                    "LAYER1_AUTHORITY" if layer1_severity else "LAYER3_DEFAULT"
                )
            source_layers = {
                source.source_layer
                for source in persisted_db.query(LayerSourceEvent)
                .filter(
                    LayerSourceEvent.device_id == device_id,
                    LayerSourceEvent.demo_run_id == run_id,
                )
                .all()
            }
            if layer1_severity:
                assert "LAYER1" in source_layers
            if layer2_anomaly:
                assert "LAYER2" in source_layers
            assert (
                persisted_db.query(LayerSourceEvent)
                .filter(
                    LayerSourceEvent.device_id == device_id,
                    LayerSourceEvent.demo_run_id == run_id,
                    LayerSourceEvent.source_layer == "LAYER2",
                )
                .count()
                == 1
            )
        finally:
            persisted_db.close()
    finally:
        db.close()
        db_engine.dispose()


def test_simultaneous_layer1_rules_create_independent_incidents(tmp_path):
    load_models()
    db_engine = create_engine(f"sqlite:///{tmp_path}/simultaneous_layer1.db")
    Base.metadata.create_all(bind=db_engine)
    db = sessionmaker(bind=db_engine)()
    decision_engine = Layer3DecisionEngine(db)
    device_id = f"TX-MULTI-RULE-{uuid4().hex[:8]}"
    run_id = f"multi-rule-{uuid4().hex[:8]}"
    at = datetime(2026, 12, 7, tzinfo=timezone.utc)

    try:
        results = []
        for rule_id in ("L1_ATI_HIGH", "L1_CURRENT_HIGH"):
            results.append(
                decision_engine.ingest(
                    layer1_alert_to_snapshot(
                        {
                            "alert_id": f"event-{rule_id}",
                            "device_id": device_id,
                            "rule_id": rule_id,
                            "status": "ACTIVE",
                            "current_severity": "warning",
                            "started_at": at.isoformat(),
                        },
                        demo_run_id=run_id,
                        snapshot_at_utc=at,
                    )
                )
            )

        assert all(result.unified_incident_id for result in results)
        assert results[0].unified_incident_id != results[1].unified_incident_id
        db.commit()
        assert (
            db.query(UnifiedIncident)
            .filter(
                UnifiedIncident.device_id == device_id,
                UnifiedIncident.demo_run_id == run_id,
            )
            .count()
            == 2
        )
    finally:
        db.close()
        db_engine.dispose()


def test_layer2_anomaly_recovery_closes_persisted_incident(tmp_path):
    load_models()
    db_engine = create_engine(f"sqlite:///{tmp_path}/layer2_recovery.db")
    Base.metadata.create_all(bind=db_engine)
    session_factory = sessionmaker(bind=db_engine)
    db = session_factory()
    decision_engine = Layer3DecisionEngine(db)
    device_id = f"TX-L2-RECOVERY-{uuid4().hex[:8]}"
    run_id = f"layer2-recovery-{uuid4().hex[:8]}"
    start = datetime(2026, 12, 7, tzinfo=timezone.utc)
    event_id = "recovering-layer2-event"

    def output(at, event_state, **event_fields):
        return {
            "device_id": device_id,
            "timestamp": at.isoformat(),
            "endpoint_timestamp": at.isoformat(),
            "inference_status": "ok",
            "layer2_available": True,
            "detail": {
                "event_state": event_state,
                "event_id": event_id,
                **event_fields,
            },
        }

    try:
        confirmed_at = start + timedelta(minutes=2)
        active = decision_engine.ingest_layer2_output(
            output(
                confirmed_at,
                "event_exceedance",
                event_confirmed={
                    "event_id": event_id,
                    "event_start_timestamp": start.isoformat(),
                    "confirmation_timestamp": confirmed_at.isoformat(),
                },
            ),
            demo_run_id=run_id,
        )
        recovering_at = start + timedelta(minutes=3)
        recovering = decision_engine.ingest_layer2_output(
            output(recovering_at, "exit_counting"),
            demo_run_id=run_id,
            event_start_at_utc=start.isoformat(),
        )
        assert recovering.unified_incident_id == active.unified_incident_id
        assert recovering.unified_status == "RECOVERING"

        closed_at = start + timedelta(minutes=4)
        closed = decision_engine.ingest_layer2_output(
            output(
                closed_at,
                "closed",
                event_closed={
                    "event_id": event_id,
                    "event_start_timestamp": start.isoformat(),
                    "event_end_timestamp": closed_at.isoformat(),
                    "end_status": "recovered",
                },
            ),
            demo_run_id=run_id,
        )
        assert closed.unified_incident_id == active.unified_incident_id
        assert closed.unified_status == "CLOSED"

        db.commit()
        persisted_db = session_factory()
        try:
            incident = (
                persisted_db.query(UnifiedIncident)
                .filter(
                    UnifiedIncident.device_id == device_id,
                    UnifiedIncident.demo_run_id == run_id,
                )
                .one()
            )
            assert incident.status == "CLOSED"
            assert (
                persisted_db.query(LayerSourceEvent)
                .filter(
                    LayerSourceEvent.device_id == device_id,
                    LayerSourceEvent.demo_run_id == run_id,
                    LayerSourceEvent.source_event_id == event_id,
                )
                .count()
                == 1
            )
        finally:
            persisted_db.close()
    finally:
        db.close()
        db_engine.dispose()


def test_layer1_recovery_closes_incident_and_new_event_reactivates_separately(tmp_path):
    load_models()
    db_engine = create_engine(f"sqlite:///{tmp_path}/layer1_recovery.db")
    Base.metadata.create_all(bind=db_engine)
    session_factory = sessionmaker(bind=db_engine)
    db = session_factory()
    decision_engine = Layer3DecisionEngine(db)
    device_id = f"TX-RECOVERY-{uuid4().hex[:8]}"
    run_id = f"recovery-{uuid4().hex[:8]}"
    start = datetime(2026, 12, 7, tzinfo=timezone.utc)

    def snapshot(event_id, status, at, **extra):
        return layer1_alert_to_snapshot(
            {
                "alert_id": event_id,
                "device_id": device_id,
                "rule_id": "L1_ATI_HIGH",
                "status": status,
                "current_severity": "warning",
                "started_at": extra.get("started_at", start.isoformat()),
                "timestamp_utc": at.isoformat(),
                **extra,
            },
            demo_run_id=run_id,
            snapshot_at_utc=at,
        )

    try:
        active = decision_engine.ingest(snapshot("first-event", "ACTIVE", start))
        closed_at = start + timedelta(minutes=10)
        recovered = decision_engine.ingest(
            snapshot(
                "first-event",
                "CLOSED",
                closed_at,
                started_at=start.isoformat(),
                closed_at=closed_at.isoformat(),
                closure_reason="recovered",
            )
        )
        assert recovered.unified_incident_id == active.unified_incident_id
        assert recovered.unified_status == "CLOSED"

        next_start = start + timedelta(minutes=20)
        reactivated = decision_engine.ingest(
            snapshot(
                "second-event",
                "ACTIVE",
                next_start,
                started_at=next_start.isoformat(),
            )
        )
        assert reactivated.unified_incident_id != active.unified_incident_id

        db.commit()
        persisted_db = session_factory()
        try:
            incidents = (
                persisted_db.query(UnifiedIncident)
                .filter(
                    UnifiedIncident.device_id == device_id,
                    UnifiedIncident.demo_run_id == run_id,
                )
                .all()
            )
            assert len(incidents) == 2
            assert sorted(incident.status for incident in incidents) == ["ACTIVE", "CLOSED"]
        finally:
            persisted_db.close()
    finally:
        db.close()
        db_engine.dispose()
