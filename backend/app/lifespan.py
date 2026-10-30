from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.cache.redis_client import RedisClient
from app.core.config import settings
from app.core.logging import logger, setup_logging
from app.core.production_check import validate_production_environment
from app.db.init_db import init_db
from app.db.session import SessionLocal, engine
from app.llm.adapters import close_all_persistent_clients
from app.monitoring.tracing import TracingService


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Manages application startup lifecycle initialization and shutdown disposal."""
    # 1. Setup structured logging
    setup_logging()
    logger.info(f"Starting {settings.PROJECT_NAME} in '{settings.ENVIRONMENT}' environment...")

    # 1b. Fail fast on unsafe/incomplete production configuration (variable names only, no values)
    if settings.ENVIRONMENT == "production":
        report = validate_production_environment(settings)
        for message in report.warnings:
            logger.warning(f"Production config warning: {message}")
        if not report.ok:
            for message in report.errors:
                logger.error(f"Production config error: {message}")
            raise RuntimeError(
                f"Invalid production configuration ({len(report.errors)} error(s)); "
                "see preceding log lines. See backend/RENDER_ENV_SETUP.md."
            )

    # 2. Setup tracing
    TracingService.setup_tracing()

    # 3. Initialize database tables & seed initial development records (strictly non-production)
    if settings.ENVIRONMENT in ("development", "testing"):
        try:
            with SessionLocal() as db:
                init_db(db)
            logger.info("Database initialized successfully.")
        except Exception as exc:
            logger.warning(
                f"Database initialization warning (will retry on incoming requests): {exc}"
            )
    else:
        logger.info("Skipping runtime schema creation and development seeding in production.")

    # 4. Initialize Redis cache connection
    try:
        RedisClient.get_client()
    except Exception as exc:
        logger.warning(f"Background Redis cache unavailable: {exc}")

    yield

    # Shutdown lifecycle
    logger.info("Shutting down RecoverySim AI backend...")
    close_all_persistent_clients()
    logger.info("Persistent LLM adapter clients closed.")
    engine.dispose()
    logger.info("Database connection pools disposed.")
