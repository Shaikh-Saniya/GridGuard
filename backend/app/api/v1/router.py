"""Versioned API router.

Every domain module exposes an ``APIRouter``; this module is the single place
where they are composed under ``/api/v1``. Endpoint paths are unchanged from
the pre-refactor application.
"""

from fastapi import APIRouter, Depends

from app.api.deps import require_auth
from app.modules.alerts.router import router as alerts_router
from app.modules.anomaly.router import router as anomaly_router
from app.modules.auth.router import router as auth_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.environment.router import router as environment_router
from app.modules.maintenance.router import router as maintenance_router
from app.modules.motor.routes import motor_router
from app.modules.replay.router import router as replay_router
from app.modules.reports.router import router as reports_router
from app.modules.simulation.router import router as simulation_router
from app.modules.simulation.simulator_router import router as simulator_router
from app.modules.telemetry.router import router as telemetry_router
from app.modules.thermal_stress.router import router as thermal_stress_router
from app.modules.transformer.router import router as transformer_router
from app.modules.transformer.demo_router import router as transformer_demo_router

api_router = APIRouter()

# Public endpoints: authentication and environmental context.
api_router.include_router(auth_router)
api_router.include_router(environment_router)

# Protected operational endpoints. ``require_auth`` is a no-op until
# AUTH_REQUIRED=true, which is the documented production setting.
protected = [Depends(require_auth)]
api_router.include_router(transformer_router, dependencies=protected)
api_router.include_router(transformer_demo_router, dependencies=protected)
api_router.include_router(telemetry_router, dependencies=protected)
api_router.include_router(dashboard_router, dependencies=protected)
api_router.include_router(thermal_stress_router, dependencies=protected)
api_router.include_router(anomaly_router, dependencies=protected)
api_router.include_router(maintenance_router, dependencies=protected)
api_router.include_router(alerts_router, dependencies=protected)
api_router.include_router(reports_router, dependencies=protected)
api_router.include_router(simulator_router, dependencies=protected)
api_router.include_router(simulation_router, dependencies=protected)
api_router.include_router(motor_router, dependencies=protected)
api_router.include_router(replay_router, dependencies=protected)
