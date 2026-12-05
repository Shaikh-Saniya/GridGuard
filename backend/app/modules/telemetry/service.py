from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.ml.inference import get_ml_service
from app.modules.alerts.service import AlertService
from app.modules.anomaly.models import AnomalyResult
from app.modules.anomaly.repository import AnomalyResultRepository
from app.modules.dashboard.models import HealthScore
from app.modules.dashboard.repository import HealthScoreRepository
from app.modules.dashboard.service import get_health_status
from app.modules.maintenance.models import MaintenanceRecommendation
from app.modules.maintenance.repository import MaintenanceRepository
from app.modules.maintenance.service import MaintenanceRecommendationService
from app.modules.telemetry.models import SensorReading
from app.modules.telemetry.repository import SensorReadingRepository
from app.modules.telemetry.schemas import TelemetryPayload
from app.modules.thermal_stress.service import ThermalStressService
from app.modules.transformer.models import Transformer
from app.modules.transformer.repository import TransformerRepository


class TelemetryService:
    @staticmethod
    def process_telemetry(db: Session, payload: TelemetryPayload) -> dict[str, Any]:
        transformers = TransformerRepository(db)
        readings = SensorReadingRepository(db)
        anomalies = AnomalyResultRepository(db)
        health_scores = HealthScoreRepository(db)
        maintenance = MaintenanceRepository(db)

        # 1. Resolve transformer by code or id, creating it when unknown.
        transformer = transformers.get(payload.transformer_id)
        if not transformer:
            transformer = transformers.create(
                Transformer(
                    transformer_code=payload.transformer_id,
                    name=f"Transformer {payload.transformer_id}",
                    location="Main Substation Bay 1",
                    capacity="100 MVA",
                    status="Normal",
                )
            )

        timestamp = payload.timestamp or datetime.utcnow()
        ambient_temp = (
            payload.ambient_temperature
            if payload.ambient_temperature is not None
            else 32.7
        )

        # 2. Store sensor reading.
        readings.add(
            SensorReading(
                transformer_id=transformer.id,
                timestamp=timestamp,
                temperature=payload.temperature,
                ambient_temperature=ambient_temp,
                humidity=payload.humidity,
                vibration=payload.vibration,
                current=payload.current,
                voltage=payload.voltage or 230.0,
                load=payload.load or payload.current,
                power_factor=payload.power_factor or 0.95,
            )
        )

        # 3. Thermal stress.
        stress_index = ThermalStressService.calculate_stress_index(
            payload.temperature, ambient_temp
        )
        stress_level = ThermalStressService.get_stress_level(stress_index)

        # 4. Inference.
        sensor_dict = {
            "temperature": payload.temperature,
            "ambient_temperature": ambient_temp,
            "humidity": payload.humidity,
            "vibration": payload.vibration,
            "current": payload.current,
            "voltage": payload.voltage or 230.0,
        }
        ml_result = get_ml_service().predict(sensor_dict)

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
        db.commit()

        # 6. Alert evaluation.
        AlertService.process_telemetry_alerts(
            db=db,
            transformer_id=transformer.id,
            sensor_data=sensor_dict,
            thermal_stress=stress_index,
            is_anomaly=ml_result["is_anomaly"],
        )

        return {
            "transformer_id": transformer.transformer_code,
            "timestamp": timestamp.isoformat(),
            "status": transformer.status,
            "health_score": ml_result["health_score"],
            "thermal_stress_index": stress_index,
            "thermal_stress_level": stress_level,
            "anomaly": ml_result,
        }
