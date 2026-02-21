"""FastAPI application entry point"""
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse

from app.config import settings
from app.database import db
from app.routers import events, analytics, health
from app.middleware.request_id import RequestIDMiddleware
from app.middleware.auth import AuthMiddleware
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.logging_middleware import LoggingMiddleware
from app.worker import CacheMaintenanceWorker

# Configure logging
logging.basicConfig(
    level=settings.LOG_LEVEL,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifecycle manager"""
    # Startup
    logger.info("Starting Feature Usage Analytics API")
    await db.connect()
    logger.info(f"Database connected: {settings.DB_PATH}")

    # Start background worker
    worker = CacheMaintenanceWorker(analytics.analytics_service.cache)
    await worker.start()

    # Store worker reference for health checks
    app.state.worker = worker

    yield

    # Shutdown
    logger.info("Shutting down API")
    await worker.stop()
    await db.disconnect()


def create_app(include_lifespan: bool = True) -> FastAPI:
    """
    Application factory for creating FastAPI instances.

    Args:
        include_lifespan: If False, skips lifespan (useful for tests where DB is managed separately)

    Returns:
        Configured FastAPI application
    """
    app_instance = FastAPI(
        title="Feature Usage Analytics API",
        version="1.0.0",
        description="REST API for ingesting and analyzing feature usage events",
        lifespan=lifespan if include_lifespan else None
    )

    # Add middleware (order matters: last added is executed first)
    # Execution order: RequestID -> Auth -> RateLimit -> Logging -> Endpoint
    app_instance.add_middleware(LoggingMiddleware)
    app_instance.add_middleware(RateLimitMiddleware)
    app_instance.add_middleware(AuthMiddleware)
    app_instance.add_middleware(RequestIDMiddleware)

    # Exception handler for Python 3.11+ ExceptionGroup
    # When rate limiting raises HTTPException under high concurrency,
    # it can get wrapped in ExceptionGroup, which FastAPI converts to 500
    @app_instance.exception_handler(ExceptionGroup)
    async def exception_group_handler(request: Request, exc: ExceptionGroup):
        """Extract HTTPException from ExceptionGroup and return proper status code"""
        # Find first HTTPException in the group
        for err in exc.exceptions:
            if isinstance(err, HTTPException):
                return JSONResponse(
                    status_code=err.status_code,
                    content={"detail": err.detail},
                    headers=err.headers or {}
                )
        # If no HTTPException found, return 500
        logger.error(f"Unhandled ExceptionGroup: {exc}")
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"}
        )

    # Include routers with versioning
    app_instance.include_router(events.router, prefix="/v1", tags=["events"])
    app_instance.include_router(analytics.router, prefix="/v1/analytics", tags=["analytics"])
    app_instance.include_router(health.router, tags=["health"])

    # Add health check endpoint
    @app_instance.get("/health")
    async def health_check():
        """Health check endpoint"""
        try:
            # Test database connection
            await db.fetch_one("SELECT 1")
            return {
                "status": "healthy",
                "version": "1.0.0",
                "database": "connected"
            }
        except Exception as e:
            logger.error(f"Health check failed: {e}")
            return JSONResponse(
                status_code=503,
                content={
                    "status": "unhealthy",
                    "version": "1.0.0",
                    "error": str(e)
                }
            )

    return app_instance


# Create default app instance for production
app = create_app(include_lifespan=True)


@app.get("/")
async def root():
    """API root"""
    return {
        "name": "Feature Usage Analytics API",
        "version": "1.0.0",
        "endpoints": {
            "events": "/v1/events",
            "analytics": "/v1/analytics/*",
            "health": "/health",
            "docs": "/docs"
        }
    }
