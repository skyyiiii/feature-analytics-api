"""Analytics query service"""
import logging
from typing import Any

from app.models.analytics import (
    UsageStats,
    UniqueUsersStats,
    TopFeaturesResponse,
    FeatureCount,
    BreakdownResponse,
    BreakdownItem
)
from app.repositories.analytics_repository import AnalyticsRepository
from app.services.cache_service import CacheService

logger = logging.getLogger(__name__)


class AnalyticsService:
    """Service for analytics query logic"""

    def __init__(self):
        self.repository = AnalyticsRepository()
        self.cache = CacheService()

    def _filter_none_values(self, filters: dict[str, Any]) -> dict[str, Any]:
        """Remove None values from filters dict"""
        return {k: v for k, v in filters.items() if v is not None}

    def _build_cache_key(self, prefix: str, filters: dict[str, Any]) -> str:
        """Build cache key from prefix and filters"""
        clean_filters = self._filter_none_values(filters)
        # Sort for consistent keys
        filter_str = "_".join(f"{k}:{v}" for k, v in sorted(clean_filters.items()))
        return f"{prefix}:{filter_str}" if filter_str else prefix

    async def get_usage_stats(self, filters: dict[str, Any]) -> UsageStats:
        """Get total event count for filters"""
        cache_key = self._build_cache_key("usage", filters)

        # Try cache
        cached = await self.cache.get(cache_key)
        if cached is not None:
            logger.debug(f"Cache hit for {cache_key}")
            return UsageStats(
                total_events=cached,
                filters=self._filter_none_values(filters)
            )

        # Query database
        total = await self.repository.get_event_count(filters)

        # Cache result
        await self.cache.set(cache_key, total)

        return UsageStats(
            total_events=total,
            filters=self._filter_none_values(filters)
        )

    async def get_unique_users(self, filters: dict[str, Any]) -> UniqueUsersStats:
        """Get unique user count for filters"""
        cache_key = self._build_cache_key("unique_users", filters)

        # Try cache
        cached = await self.cache.get(cache_key)
        if cached is not None:
            logger.debug(f"Cache hit for {cache_key}")
            return UniqueUsersStats(
                unique_users=cached,
                filters=self._filter_none_values(filters)
            )

        # Query database
        count = await self.repository.get_unique_user_count(filters)

        # Cache result
        await self.cache.set(cache_key, count)

        return UniqueUsersStats(
            unique_users=count,
            filters=self._filter_none_values(filters)
        )

    async def get_top_features(
        self,
        filters: dict[str, Any],
        limit: int
    ) -> TopFeaturesResponse:
        """Get top N features by event count"""
        cache_key = self._build_cache_key(f"top_features:{limit}", filters)

        # Try cache
        cached = await self.cache.get(cache_key)
        if cached is not None:
            logger.debug(f"Cache hit for {cache_key}")
            return TopFeaturesResponse(
                features=[FeatureCount(**item) for item in cached],
                limit=limit,
                filters=self._filter_none_values(filters)
            )

        # Query database
        results = await self.repository.get_top_features(filters, limit)

        # Convert to response models
        features = [
            FeatureCount(
                feature=row["feature"],
                count=row["count"],
                unique_users=row["unique_users"]
            )
            for row in results
        ]

        # Cache result (as dicts for JSON serialization)
        await self.cache.set(cache_key, [f.model_dump() for f in features])

        return TopFeaturesResponse(
            features=features,
            limit=limit,
            filters=self._filter_none_values(filters)
        )

    async def get_breakdown(
        self,
        dimension: str,
        filters: dict[str, Any]
    ) -> BreakdownResponse:
        """Get breakdown by metadata dimension"""
        cache_key = self._build_cache_key(f"breakdown:{dimension}", filters)

        # Try cache
        cached = await self.cache.get(cache_key)
        if cached is not None:
            logger.debug(f"Cache hit for {cache_key}")
            return BreakdownResponse(
                dimension=dimension,
                breakdown=[BreakdownItem(**item) for item in cached],
                filters=self._filter_none_values(filters)
            )

        # Query database
        results = await self.repository.get_breakdown(dimension, filters)

        # Convert to response models
        breakdown = [
            BreakdownItem(
                value=row["value"],
                count=row["count"],
                unique_users=row["unique_users"]
            )
            for row in results
        ]

        # Cache result
        await self.cache.set(cache_key, [b.model_dump() for b in breakdown])

        return BreakdownResponse(
            dimension=dimension,
            breakdown=breakdown,
            filters=self._filter_none_values(filters)
        )
