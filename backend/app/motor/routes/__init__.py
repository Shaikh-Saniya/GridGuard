from fastapi import APIRouter

from app.motor.routes.config_route import router as config_router

motor_router = APIRouter()
motor_router.include_router(config_router)
