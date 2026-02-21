"""Health check endpoints"""
import logging
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.database import db
from app.routers.analytics import analytics_service

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/health/live")
async def liveness():
    """
    Liveness probe - simple check that app is running.

    No external dependencies checked. Used by orchestrators
    to determine if app should be restarted.

    Returns:
        200: Application is alive
    """
    return {"status": "ok"}


@router.get("/health/ready")
async def readiness(request: Request):
    """
    Readiness probe - check if app is ready to serve traffic.

    Checks:
    - Database connectivity (lightweight query)
    - Cache service status
    - Worker status (if enabled)

    Returns:
        200: Application is ready to serve traffic
        503: Application is not ready (degraded state)
    """
    checks = {}
    overall_status = "ok"

    # Check database
    try:
        await db.fetch_one("SELECT 1")
        checks["db"] = "ok"
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        checks["db"] = "degraded"
        overall_status = "degraded"

    # Check cache
    try:
        stats = await analytics_service.cache.get_stats()
        checks["cache"] = "ok"
        checks["cache_size"] = stats["size"]
        checks["cache_hit_rate"] = stats["hit_rate_pct"]
    except Exception as e:
        logger.error(f"Cache health check failed: {e}")
        checks["cache"] = "degraded"
        overall_status = "degraded"

    # Check worker (if available)
    try:
        if hasattr(request.app.state, "worker"):
            worker = request.app.state.worker
            if worker.is_running():
                checks["worker"] = "ok"
            else:
                checks["worker"] = "stopped"
                # Worker stopped is degraded but not critical
                if overall_status == "ok":
                    overall_status = "degraded"
        else:
            checks["worker"] = "not_available"
    except Exception as e:
        logger.error(f"Worker health check failed: {e}")
        checks["worker"] = "error"

    response_data = {
        "status": overall_status,
        "checks": checks
    }

    # Return 503 if degraded, 200 if ok
    status_code = 503 if overall_status == "degraded" else 200

    return JSONResponse(
        status_code=status_code,
        content=response_data
    )
