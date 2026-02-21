"""Analytics repository for optimized queries"""
import logging
from typing import Any
from datetime import date

from app.database import db

logger = logging.getLogger(__name__)


class AnalyticsRepository:
    """Repository for analytics queries"""

    def _build_where_clause(self, filters: dict[str, Any]) -> tuple[str, list]:
        """
        Build SQL WHERE clause from filters.

        Returns (where_clause, params)
        """
        conditions = []
        params = []

        # Feature filter
        if filters.get("feature"):
            conditions.append("feature = ?")
            params.append(filters["feature"])

        # Date range filter
        if filters.get("start_date"):
            conditions.append("date(timestamp) >= ?")
            params.append(filters["start_date"].isoformat() if isinstance(filters["start_date"], date) else filters["start_date"])

        if filters.get("end_date"):
            conditions.append("date(timestamp) <= ?")
            params.append(filters["end_date"].isoformat() if isinstance(filters["end_date"], date) else filters["end_date"])

        # Time window filter (HH:MM format)
        if filters.get("time_start") and filters.get("time_end"):
            conditions.append("time(timestamp) BETWEEN ? AND ?")
            params.extend([filters["time_start"], filters["time_end"]])

        # Metadata dimension filters
        if filters.get("plan"):
            conditions.append("plan = ?")
            params.append(filters["plan"])

        if filters.get("device"):
            conditions.append("device = ?")
            params.append(filters["device"])

        where_clause = " AND ".join(conditions) if conditions else "1=1"
        return where_clause, params

    async def get_event_count(self, filters: dict[str, Any]) -> int:
        """Get total event count for filters"""
        where_clause, params = self._build_where_clause(filters)

        query = f"""
            SELECT COUNT(*) as count
            FROM events
            WHERE {where_clause}
        """

        row = await db.fetch_one(query, tuple(params))
        return row["count"] if row else 0

    async def get_unique_user_count(self, filters: dict[str, Any]) -> int:
        """Get unique user count for filters"""
        where_clause, params = self._build_where_clause(filters)

        query = f"""
            SELECT COUNT(DISTINCT user_id_hash) as count
            FROM events
            WHERE {where_clause}
        """

        row = await db.fetch_one(query, tuple(params))
        return row["count"] if row else 0

    async def get_top_features(
        self,
        filters: dict[str, Any],
        limit: int
    ) -> list[dict[str, Any]]:
        """
        Get top N features by event count.

        Returns list of dicts with: feature, count, unique_users
        Ordering: count DESC, feature ASC (deterministic tie-breaking)
        """
        where_clause, params = self._build_where_clause(filters)

        query = f"""
            SELECT
                feature,
                COUNT(*) as count,
                COUNT(DISTINCT user_id_hash) as unique_users
            FROM events
            WHERE {where_clause}
            GROUP BY feature
            ORDER BY count DESC, feature ASC
            LIMIT ?
        """

        params.append(limit)
        rows = await db.fetch_all(query, tuple(params))

        return [
            {
                "feature": row["feature"],
                "count": row["count"],
                "unique_users": row["unique_users"]
            }
            for row in rows
        ]

    async def get_breakdown(
        self,
        dimension: str,
        filters: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """
        Get breakdown by metadata dimension.

        Args:
            dimension: Column name to group by (plan or device)
            filters: Additional filters

        Returns list of dicts with: value, count, unique_users
        Ordering: count DESC, value ASC with nulls last (deterministic)
        """
        # Validate dimension (SQL injection prevention - no user input in column name)
        if dimension not in ["plan", "device"]:
            raise ValueError(f"Invalid dimension: {dimension}")

        where_clause, params = self._build_where_clause(filters)

        query = f"""
            SELECT
                {dimension} as value,
                COUNT(*) as count,
                COUNT(DISTINCT user_id_hash) as unique_users
            FROM events
            WHERE {where_clause}
            GROUP BY {dimension}
            ORDER BY count DESC, value ASC NULLS LAST
        """

        rows = await db.fetch_all(query, tuple(params))

        return [
            {
                "value": row["value"],
                "count": row["count"],
                "unique_users": row["unique_users"]
            }
            for row in rows
        ]
