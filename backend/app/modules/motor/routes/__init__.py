from fastapi import APIRouter

from app.modules.motor.routes.alerts import router as alerts_router
from app.modules.motor.routes.config_route import router as config_router
from app.modules.motor.routes.dev_token import router as dev_token_router
from app.modules.motor.routes.dq_route import router as dq_router
from app.modules.motor.routes.events import router as events_router
from app.modules.motor.routes.devices import router as devices_router
from app.modules.motor.routes.health_route import router as health_route_router
from app.modules.motor.routes.ingest import router as ingest_router
from app.modules.motor.routes.readings import router as readings_router
from app.modules.motor.routes.replay_route import router as replay_router
from app.modules.motor.routes.rules_status import router as rules_status_router
from app.modules.motor.routes.runs import router as runs_router
from app.modules.motor.routes.scenario import router as scenario_router
from app.modules.motor.routes.simulation import router as simulation_router
from app.modules.motor.routes.state import router as state_router
from app.modules.motor.routes.overview import router as overview_router
from app.modules.motor.routes.simulate import router as simulate_router

motor_router = APIRouter()
motor_router.include_router(config_router)
motor_router.include_router(ingest_router)
motor_router.include_router(scenario_router)
motor_router.include_router(replay_router)
motor_router.include_router(alerts_router)
motor_router.include_router(runs_router)
motor_router.include_router(readings_router)
motor_router.include_router(events_router)
motor_router.include_router(rules_status_router)
motor_router.include_router(health_route_router)
motor_router.include_router(state_router)
motor_router.include_router(dq_router)
motor_router.include_router(dev_token_router)
motor_router.include_router(simulation_router)
motor_router.include_router(overview_router)
motor_router.include_router(simulate_router)
motor_router.include_router(devices_router)
