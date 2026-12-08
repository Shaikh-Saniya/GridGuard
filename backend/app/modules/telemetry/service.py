from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.ml.frozen_layer2 import (
    evaluate_frozen_layer2,
    evaluate_frozen_layer2_bootstrap,
)
from app.ml.frozen_summary import summarize_frozen_layer2
from app.modules.alerts.service import AlertService
from app.modules.anomaly.models import AnomalyResult
from app.modules.anomaly.repository import AnomalyResultRepository
from app.modules.dashboard.models import HealthScore
from app.modules.dashboard.repository import HealthScoreRepository
from app.modules.dashboard.service import get_health_status
from app.modules.incidents.adapters import layer1_alert_to_snapshot, layer2_output_to_snapshot
from app.modules.incidents.engine import Layer3DecisionEngine
from app.modules.maintenance.models import MaintenanceRecommendation
from app.modules.maintenance.repository import MaintenanceRepository
from app.modules.maintenance.service import MaintenanceRecommendationService
from app.modules.telemetry.models import SensorReading
from app.modules.telemetry.schemas import TelemetryPayload
from app.modules.thermal_stress.service import ThermalStressService
from app.modules.transformer.layer1_adapter import evaluate_layer1
from app.modules.transformer.layer1_adapter import device_processing_lock
from app.modules.transformer.models import Transformer
from app.modules.transformer.repository import TransformerRepository


class TelemetryService:
    @staticmethod
    def process_telemetry(db: Session, payload: TelemetryPayload) -> dict[str, Any]:
        try:
            with device_processing_lock(payload.transformer_id):
                return TelemetryService._process_telemetry_locked(db, payload)
        except Exception:
            db.rollback()
            raise

    @staticmethod
    def _process_telemetry_locked(db: Session, payload: TelemetryPayload) -> dict[str, Any]:
        transformers = TransformerRepository(db)
        anomalies = AnomalyResultRepository(db)
        health_scores = HealthScoreRepository(db)
        maintenance = MaintenanceRepository(db)

        # 1. Resolve transformer by code or id, creating it when unknown.
        transformer = transformers.get(payload.transformer_id)
        if not transformer:
            transformer = Transformer(
                transformer_code=payload.transformer_id,
                name=f"Transformer {payload.transformer_id}",
                location="Main Substation Bay 1",
                capacity="100 MVA",
                status="Normal",
            )
            db.add(transformer)
            db.flush()

        timestamp = payload.timestamp or datetime.utcnow()
        fields_set = payload.model_fields_set
        layer1_ati = payload.ambient_temperature if "ambient_temperature" in fields_set else None
        layer1_voltage = payload.voltage if "voltage" in fields_set else None
        ambient_temp = (
            payload.ambient_temperature
            if payload.ambient_temperature is not None
            else 32.7
        )
        voltage = payload.voltage if payload.voltage is not None else 230.0

        # 2. Layer 1 Safety Engine (6-rule protection).
        layer1_result = evaluate_layer1(
            db=db,
            device_id=transformer.transformer_code,
            timestamp=timestamp,
            ati=layer1_ati,
            oti=payload.temperature,
            current_agg=payload.current,
            voltage_agg=layer1_voltage,
        )
        if layer1_result.get("duplicate_ignored"):
            db.rollback()
            return {
                "transformer_id": transformer.transformer_code,
                "timestamp": timestamp.isoformat(),
                "status": "DUPLICATE_IGNORED",
                "health_score": None,
                "thermal_stress_index": None,
                "thermal_stress_level": None,
                "layer1": layer1_result,
                "layer2": {
                    "inference_status": "skipped_duplicate",
                    "layer2_available": False,
                    "overall_score": None,
                    "threshold": None,
                },
                "layer3_incident_ids": [],
                "anomaly": None,
            }
        if layer1_result["status"] == "rejected" or layer1_result.get("persisted") is False:
            raise RuntimeError(
                "Layer 1 did not accept and persist this telemetry reading: "
                f"{layer1_result.get('error_code') or layer1_result.get('status')}"
            )

        # 3. Store the source reading in the same transaction as Layer 1 and Layer 3.
        db.add(
            SensorReading(
                transformer_id=transformer.id,
                timestamp=timestamp,
                temperature=payload.temperature,
                ambient_temperature=ambient_temp,
                humidity=payload.humidity,
                vibration=payload.vibration,
                current=payload.current,
                voltage=voltage,
                load=payload.load if payload.load is not None else payload.current,
                power_factor=payload.power_factor if payload.power_factor is not None else 0.95,
            )
        )

        # 3b. Thermal stress.
        stress_index = ThermalStressService.calculate_stress_index(
            payload.temperature, ambient_temp
        )
        stress_level = ThermalStressService.get_stress_level(stress_index)

        # 4. Frozen Layer 2 inference is the single authoritative AI model.
        #    While the device is warming up, a cold-start estimate is produced
        #    from the approved normal reference window so a single extreme
        #    reading is not silently reported as normal. The frozen checkpoint,
        #    scaler and threshold are used unchanged in both paths.
        layer2_result = evaluate_frozen_layer2(
            device_id=transformer.transformer_code,
            timestamp=timestamp,
            ati=layer1_ati,
            oti=payload.temperature,
            current_agg=payload.current,
            voltage_agg=layer1_voltage,
        )
        layer2_summary_input = layer2_result
        if layer2_result.get("inference_status") == "warming_up":
            bootstrap = evaluate_frozen_layer2_bootstrap(
                ati=layer1_ati,
                oti=payload.temperature,
                current_agg=payload.current,
                voltage_agg=layer1_voltage,
                oti_ati_diff=(payload.temperature - layer1_ati)
                if layer1_ati is not None
                else None,
            )
            if bootstrap.get("overall_score") is not None:
                layer2_summary_input = {
                    **layer2_result,
                    "overall_score": bootstrap["overall_score"],
                    "feature_errors": bootstrap.get("feature_errors"),
                    "inference_status": "ok",
                    "anomaly_status": bootstrap.get("anomaly_status"),
                    "layer2_available": True,
                    "detail": {**layer2_result.get("detail", {}), "bootstrap": True},
                }
        sensor_dict = {
            "temperature": payload.temperature,
            "ambient_temperature": ambient_temp,
            "humidity": payload.humidity,
            "vibration": payload.vibration,
            "current": payload.current,
            "voltage": voltage,
        }
        ml_result = summarize_frozen_layer2(
            layer2_summary_input,
            thermal_stress=stress_index,
            sensor_data=sensor_dict,
        )

        anomalies.add(
            AnomalyResult(
                transformer_id=transformer.id,
                timestamp=timestamp,
                anomaly_score=ml_result["anomaly_score"],
                reconstruction_error=ml_result["reconstruction_error"],
                threshold=ml_result["threshold"],
                is_anomaly=ml_result["is_anomaly"],
                status=ml_result["status"],
                explanation=ml_result["explanation"],
                raw_features=sensor_dict,
            )
        )

        health_scores.add(
            HealthScore(
                transformer_id=transformer.id,
                timestamp=timestamp,
                health_score=ml_result["health_score"],
                status=get_health_status(ml_result["health_score"]),
                trend="degrading" if ml_result["is_anomaly"] else "stable",
            )
        )

        # 5. Maintenance recommendation.
        maint_eval = MaintenanceRecommendationService.evaluate(
            sensor_data=sensor_dict,
            thermal_stress=stress_index,
            is_anomaly=ml_result["is_anomaly"],
            health_score=ml_result["health_score"],
        )
        maintenance.add(
            MaintenanceRecommendation(
                transformer_id=transformer.id,
                timestamp=timestamp,
                risk_level=maint_eval["risk_level"],
                risk_score=maint_eval["risk_score"],
                recommended_actions=maint_eval["recommended_actions"],
                reasons=maint_eval["reasons"],
                suggested_timeframe=maint_eval["suggested_timeframe"],
            )
        )

        transformer.status = get_health_status(ml_result["health_score"])
        transformer.updated_at = timestamp
        # 6. Layer 3 unified incident evaluation.
        layer3_results = []
        l3_engine = Layer3DecisionEngine(db)
        for al in layer1_result.get("alerts") or []:
            snap = layer1_alert_to_snapshot(
                al,
                source_timezone="Asia/Kolkata",
                demo_run_id="live",
                snapshot_at_utc=timestamp,
            )
            l3_res = l3_engine.ingest(snap)
            if l3_res.unified_incident_id:
                layer3_results.append(l3_res.unified_incident_id)
        snap2 = layer2_output_to_snapshot(
            layer2_result,
            source_timezone="Asia/Kolkata",
            demo_run_id="live",
        )
        l3_res2 = l3_engine.ingest(snap2)
        if l3_res2.unified_incident_id:
            layer3_results.append(l3_res2.unified_incident_id)

        # 7. Alert evaluation.
        AlertService.process_telemetry_alerts(
            db=db,
            transformer_id=transformer.id,
            sensor_data=sensor_dict,
            thermal_stress=stress_index,
            is_anomaly=ml_result["is_anomaly"],
            commit=False,
        )
        db.commit()

        return {
            "transformer_id": transformer.transformer_code,
            "timestamp": timestamp.isoformat(),
            "status": transformer.status,
            "health_score": ml_result["health_score"],
            "thermal_stress_index": stress_index,
            "thermal_stress_level": stress_level,
            "layer1": layer1_result,
            "layer2": layer2_result,
            "layer3_incident_ids": [i for i in layer3_results if i],
            "anomaly": ml_result,
        }
