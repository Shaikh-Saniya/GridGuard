"""Application startup and shutdown lifecycle."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import settings
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    logger.info("Starting %s v%s (env=%s)", settings.PROJECT_NAME, settings.VERSION, settings.ENV)

    # Schema creation is owned by Alembic (`alembic upgrade head`). Startup only
    # seeds demonstration data when explicitly enabled.
    if settings.SEED_DEMO_DATA:
        from scripts.seed import seed_demo_data

        try:
            seed_demo_data()
        except Exception:
            logger.exception("Demo data seeding failed; application will continue")

    yield

    logger.info("Shutting down %s", settings.PROJECT_NAME)
