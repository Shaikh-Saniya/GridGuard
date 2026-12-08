"""Application startup and shutdown lifecycle."""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.ws import set_main_loop as set_transformer_ws_loop
from app.core.config import settings
from app.core.logging import configure_logging
from app.modules.motor.ws import set_main_loop as set_motor_ws_loop

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    loop = asyncio.get_running_loop()
    set_transformer_ws_loop(loop)
    set_motor_ws_loop(loop)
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

    try:
        from app.modules.motor.replay import ACTIVE_REPLAYS, _replay_lock
        from app.modules.motor.simulation import ACTIVE_SIMULATION_RUNS, _simulation_lock

        with _simulation_lock:
            for item in ACTIVE_SIMULATION_RUNS.values():
                item["running"] = False
        with _replay_lock:
            for item in ACTIVE_REPLAYS.values():
                item["running"] = False
    except Exception:
        logger.exception("Failed to stop active motor workers on shutdown")

    logger.info("Shutting down %s", settings.PROJECT_NAME)
