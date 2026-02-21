"""Analytics query endpoints"""
import logging
import time
from typing import Literal
from fastapi import APIRouter, HTTPException, Query, Request, status
from datetime import date

from app.models.analytics import (
    UsageStats,
    UniqueUsersStats,
    TopFeaturesResponse,
    BreakdownResponse,
    AnalyticsFilters
)
from app.services.analytics_service import AnalyticsService

logger = logging.getLogger(__name__)
router = APIRouter()
analytics_service = AnalyticsService()


def _log_analytics_query(
    request: Request,
    endpoint: str,
    filters: dict,
    result_count: int | None,
    duration: float
):
    """
    Log analytics query for audit/monitoring.

    Logs normalized filters and performance metrics without sensitive data.
    """
    request_id = getattr(request.state, "request_id", "unknown")
    api_key = getattr(request.state, "api_key", None)
    api_key_prefix = api_key[:8] + "..." if api_key and len(api_key) > 8 else None

    logger.info(
        f"Analytics query: {endpoint}",
        extra={
            "request_id": request_id,
            "api_key_prefix": api_key_prefix,
            "endpoint": endpoint,
            "filters": filters,
            "result_count": result_count,
            "duration_seconds": round(duration, 3),
            "query_type": "analytics"
        }
    )


@router.get(
    "/usage",
    response_model=UsageStats,
    summary="Get usage statistics",
    description="Get total event count for specified filters"
)
async def get_usage(
    request: Request,
    day_range: Literal["last_7d", "last_30d"] | None = Query(None, description="Convenience: last_7d or last_30d"),
    feature: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    time_start: str | None = Query(None, pattern=r"^([0-1][0-9]|2[0-3]):[0-5][0-9]$", description="Daily window start (UTC HH:MM)"),
    time_end: str | None = Query(None, pattern=r"^([0-1][0-9]|2[0-3]):[0-5][0-9]$", description="Daily window end (UTC HH:MM)"),
    plan: str | None = None,
    device: str | None = None
) -> UsageStats:
    """
    Get total event count for the specified filters.

    **Query Parameters (all optional):**
    - day_range: Convenience filter (last_7d, last_30d) - overridden by explicit dates
    - feature: Filter by feature name
    - start_date: Start date (inclusive) in UTC, format: YYYY-MM-DD (takes precedence over day_range)
    - end_date: End date (inclusive) in UTC, format: YYYY-MM-DD (takes precedence over day_range)
    - time_start: Daily time window start in UTC, format: HH:MM (e.g., 06:00)
    - time_end: Daily time window end in UTC, format: HH:MM (e.g., 08:00)
    - plan: Filter by plan metadata dimension
    - device: Filter by device metadata dimension

    **Note:** All timestamps are interpreted in UTC timezone.
    **Time Window:** Applies to every day in the date range (e.g., 06:00-08:00 UTC daily)
    """
    start_time = time.time()
    try:
        # Build and validate filters
        filter_model = AnalyticsFilters(
            day_range=day_range,
            feature=feature,
            start_date=start_date,
            end_date=end_date,
            time_start=time_start,
            time_end=time_end,
            plan=plan,
            device=device
        )
        filters = filter_model.model_dump_filters()

        result = await analytics_service.get_usage_stats(filters)

        # Log query
        duration = time.time() - start_time
        _log_analytics_query(request, "usage", filters, result.total_events, duration)

        return result

    except ValueError as e:
        logger.warning(f"Invalid filters: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Error getting usage stats: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error"
        )


@router.get(
    "/unique-users",
    response_model=UniqueUsersStats,
    summary="Get unique user count",
    description="Get unique user count for specified filters (exact distinct in SQLite)"
)
async def get_unique_users(
    request: Request,
    day_range: Literal["last_7d", "last_30d"] | None = Query(None, description="Convenience: last_7d or last_30d"),
    feature: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    time_start: str | None = Query(None, pattern=r"^([0-1][0-9]|2[0-3]):[0-5][0-9]$", description="Daily window start (UTC HH:MM)"),
    time_end: str | None = Query(None, pattern=r"^([0-1][0-9]|2[0-3]):[0-5][0-9]$", description="Daily window end (UTC HH:MM)"),
    plan: str | None = None,
    device: str | None = None
) -> UniqueUsersStats:
    """
    Get count of unique users for the specified filters.

    **MVP:** Uses exact COUNT(DISTINCT user_id_hash) in SQLite.
    **Production:** Consider HyperLogLog for approximate distinct at scale.

    Query parameters same as /usage endpoint.
    """
    start_time = time.time()
    try:
        # Build and validate filters
        filter_model = AnalyticsFilters(
            day_range=day_range,
            feature=feature,
            start_date=start_date,
            end_date=end_date,
            time_start=time_start,
            time_end=time_end,
            plan=plan,
            device=device
        )
        filters = filter_model.model_dump_filters()

        result = await analytics_service.get_unique_users(filters)

        # Log query
        duration = time.time() - start_time
        _log_analytics_query(request, "unique-users", filters, result.unique_users, duration)

        return result

    except ValueError as e:
        logger.warning(f"Invalid filters: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Error getting unique users: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error"
        )


@router.get(
    "/top-features",
    response_model=TopFeaturesResponse,
    summary="Get top N features",
    description="Get top N features by event count with unique user counts"
)
async def get_top_features(
    request: Request,
    limit: int = Query(10, ge=1, le=100, description="Number of top features to return (default: 10, max: 100)"),
    day_range: Literal["last_7d", "last_30d"] | None = Query(None, description="Convenience: last_7d or last_30d"),
    feature: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    time_start: str | None = Query(None, pattern=r"^([0-1][0-9]|2[0-3]):[0-5][0-9]$", description="Daily window start (UTC HH:MM)"),
    time_end: str | None = Query(None, pattern=r"^([0-1][0-9]|2[0-3]):[0-5][0-9]$", description="Daily window end (UTC HH:MM)"),
    plan: str | None = None,
    device: str | None = None
) -> TopFeaturesResponse:
    """
    Get top N features by event count, including unique user count per feature.

    **Query Parameters:**
    - limit: Number of top features to return (default: 10, max: 100)
    - day_range: Convenience filter (last_7d, last_30d)
    - Other filters same as /usage endpoint

    **Response:**
    - Features sorted by event count (descending)
    - Includes unique_users count per feature
    """
    start_time = time.time()
    try:
        # Build and validate filters
        filter_model = AnalyticsFilters(
            day_range=day_range,
            feature=feature,
            start_date=start_date,
            end_date=end_date,
            time_start=time_start,
            time_end=time_end,
            plan=plan,
            device=device
        )
        filters = filter_model.model_dump_filters()

        result = await analytics_service.get_top_features(filters, limit)

        # Log query
        duration = time.time() - start_time
        _log_analytics_query(request, "top-features", filters, len(result.features), duration)

        return result

    except ValueError as e:
        logger.warning(f"Invalid filters: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Error getting top features: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error"
        )


@router.get(
    "/breakdown",
    response_model=BreakdownResponse,
    summary="Get breakdown by dimension",
    description="Get event breakdown by metadata dimension (plan or device)"
)
async def get_breakdown(
    request: Request,
    dimension: str = Query(..., description="Dimension to group by (plan or device)"),
    day_range: Literal["last_7d", "last_30d"] | None = Query(None, description="Convenience: last_7d or last_30d"),
    feature: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    time_start: str | None = Query(None, pattern=r"^([0-1][0-9]|2[0-3]):[0-5][0-9]$", description="Daily window start (UTC HH:MM)"),
    time_end: str | None = Query(None, pattern=r"^([0-1][0-9]|2[0-3]):[0-5][0-9]$", description="Daily window end (UTC HH:MM)"),
    plan: str | None = None,
    device: str | None = None
) -> BreakdownResponse:
    """
    Get breakdown of events by metadata dimension.

    **Query Parameters:**
    - dimension: Dimension to group by (currently supports: "plan" or "device")
    - day_range: Convenience filter (last_7d, last_30d)
    - Other filters same as /usage endpoint

    **Response:**
    - breakdown: List of {value, count, unique_users} for each dimension value
    - Includes null values for events missing the dimension
    - Sorted by count (descending)

    **MVP Limitation:** Only plan and device dimensions supported (extracted columns).
    **Production:** Add dimensions table or use JSON1 extension for arbitrary metadata filtering.
    """
    start_time = time.time()
    try:
        # Validate dimension
        if dimension not in ["plan", "device"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Dimension must be 'plan' or 'device'. Production: extend to support arbitrary metadata dimensions."
            )

        # Build and validate filters
        filter_model = AnalyticsFilters(
            day_range=day_range,
            feature=feature,
            start_date=start_date,
            end_date=end_date,
            time_start=time_start,
            time_end=time_end,
            plan=plan,
            device=device
        )
        filters = filter_model.model_dump_filters()

        result = await analytics_service.get_breakdown(dimension, filters)

        # Log query
        duration = time.time() - start_time
        _log_analytics_query(request, f"breakdown:{dimension}", filters, len(result.breakdown), duration)

        return result

    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Invalid filters: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Error getting breakdown: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error"
        )
