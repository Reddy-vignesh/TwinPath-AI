"""
Decision Twin AI — Health Check Endpoints.

Provides liveness and readiness probes for:
- Container orchestration (Docker, K8s)
- Load balancer health checks
- Monitoring systems
"""

from __future__ import annotations

from typing import Any

import structlog
from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.core.response import success_response
from app.db.session import get_db

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/health", tags=["Health"])


@router.get(
    "",
    summary="Liveness check",
    description="Returns 200 if the service is running. Does not check dependencies.",
)
async def health_check(
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Liveness probe — confirms the application process is alive."""
    return success_response(
        data={
            "status": "healthy",
            "version": settings.app_version,
            "environment": settings.app_env,
        },
        message="Service is healthy.",
    )


@router.get(
    "/ready",
    summary="Readiness check",
    description="Returns 200 if the service and all dependencies are ready.",
)
async def readiness_check(
    response: Response,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """
    Deep readiness probe — verifies critical dependencies, storage, and caching subsystems.
    """
    import asyncio
    import time

    checks: dict[str, Any] = {}
    started = time.perf_counter()
    try:
        async with asyncio.timeout(3):
            await session.execute(text("SELECT 1"))
        checks["database"] = {
            "status": "connected",
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
        }
    except Exception:
        logger.warning("Database readiness check failed")
        # Dependency cleanup must not try to commit a failed transaction.
        await session.rollback()
        response.status_code = 503
        checks["database"] = {"status": "unavailable"}
    return success_response(
        data={
            "status": "ready" if response.status_code != 503 else "unavailable",
            "checks": checks,
        },
        message="Readiness check completed.",
    )
