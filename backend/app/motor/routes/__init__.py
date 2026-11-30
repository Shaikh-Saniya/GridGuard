from fastapi import APIRouter

from app.motor.routes.config_route import router as config_router
from app.motor.routes.ingest import router as ingest_router
from app.motor.routes.scenario import router as scenario_router
from app.motor.routes.replay_route import router as replay_router

motor_router = APIRouter()
motor_router.include_router(config_router)
motor_router.include_router(ingest_router)
motor_router.include_router(scenario_router)
motor_router.include_router(replay_router)
