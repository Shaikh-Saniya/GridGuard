"""FastAPI application factory and assembly."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.api.v1.ws import router as transformer_ws_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.lifespan import lifespan
from app.modules.motor.ws import router as motor_ws_router

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        description=(
            "AI-Based Predictive Maintenance for Power Grid Infrastructure "
            "under El Niño-Induced Thermal Stress"
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in settings.CORS_ORIGINS.split(",") if origin.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    app.include_router(api_router, prefix=settings.API_V1_STR)
    app.include_router(transformer_ws_router)
    app.include_router(motor_ws_router)

    @app.get("/", tags=["System"])
    def root():
        return {
            "app": settings.PROJECT_NAME,
            "version": settings.VERSION,
            "status": "Online",
            "docs": "/docs",
            "api_v1": settings.API_V1_STR,
        }

    @app.get("/health", tags=["System"])
    def health():
        return {"status": "ok", "env": settings.ENV, "version": settings.VERSION}

    return app


app = create_app()
