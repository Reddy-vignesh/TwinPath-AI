"""
Decision Twin AI — Application Lifespan Manager.

Handles startup and shutdown lifecycle events:
- Startup: verify DB connection, log configuration
- Shutdown: dispose DB engine, cleanup resources

ML models and vector indexes will be loaded here in Phase 3.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

import structlog

from app.config import get_settings
from app.core.disposable_email import load_blocklist
from app.core.logging_config import configure_logging
from app.db.session import dispose_engine, get_engine

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from fastapi import FastAPI

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    Application lifespan context manager.

    Executes startup logic before the app begins serving requests,
    and shutdown logic after the app stops.

    Startup:
    - Configure structured logging
    - Verify database connectivity
    - Log application configuration
    - (Phase 3) Load ML models and FAISS index

    Shutdown:
    - Dispose database engine and connection pool
    - (Phase 3) Cleanup ML resources
    """
    settings = get_settings()

    # ── Startup ────────────────────────────────────────────────
    configure_logging(settings.log_level)
    logger.info(
        "Starting TwinPath AI",
        version=settings.app_version,
        environment=settings.app_env,
        debug=settings.app_debug,
    )

    # Verify database connection
    try:
        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(__import__("sqlalchemy").text("SELECT 1"))
        logger.info("Database connection verified", host=settings.postgres_host)
    except Exception as exc:
        if not (settings.is_development and settings.allow_sqlite_fallback):
            await dispose_engine()
            raise RuntimeError("Configured database is unavailable; startup aborted.") from exc
        logger.warning(
            "PostgreSQL connection unavailable, initializing local SQLite database fallback",
            error=str(exc),
        )
        from app.db.session import set_sqlite_engine

        engine = await set_sqlite_engine()
        try:
            async with engine.begin() as conn:
                from app import models  # noqa: F401
                from app.models.base import Base

                await conn.run_sync(
                    lambda sync_conn: Base.metadata.create_all(sync_conn, checkfirst=True)
                )
            logger.info("Local SQLite database initialized and schema verified")
        except Exception as schema_err:
            await dispose_engine()
            raise RuntimeError("SQLite fallback schema initialization failed.") from schema_err

    from app.db.catalog import (
        build_seed_manifest_chunks,
        seed_careers,
        seed_interests,
        seed_skills_with_report,
    )
    from app.db.session import get_session_factory

    try:
        async with get_session_factory().begin() as session:
            careers = await seed_careers(session)
            interests_added = await seed_interests(session)
            skill_report = await seed_skills_with_report(session)
        logger.info(
            "Catalogs ready",
            careers=careers,
            interests_added=interests_added,
            skills_added=skill_report["inserted_count"],
            skill_categories_updated=len(skill_report["updated_categories"]),
        )
        if skill_report["inserted_skill_ids"] or skill_report["updated_categories"]:
            summary, chunks = build_seed_manifest_chunks(skill_report)
            logger.info("Catalog seed change manifest summary", **summary)
            for chunk in chunks:
                logger.info("Catalog seed change manifest chunk", **chunk)
    except Exception:
        await dispose_engine()
        raise

    # Phase 3: Load ML models into app.state
    # app.state.career_ranker = load_career_ranker()
    # app.state.faiss_index = load_faiss_index()
    # app.state.salary_predictor = load_salary_predictor()

    # Load disposable email blocklist into memory
    load_blocklist()

    logger.info("Application startup complete")
    try:
        yield
    finally:
        logger.info("Shutting down Decision Twin AI")
        await dispose_engine()
        logger.info("Database engine disposed, shutdown complete")
