"""Event repository for database operations"""
import logging
from typing import Any

from app.database import db

logger = logging.getLogger(__name__)


class EventRepository:
    """Repository for event CRUD operations"""

    async def insert_events(self, events: list[dict[str, Any]]) -> None:
        """
        Bulk insert events into database.

        Args:
            events: List of event dicts with keys:
                - timestamp, received_at, user_id_hash, feature, plan, device, metadata_json
        """
        query = """
            INSERT INTO events (
                timestamp, received_at, user_id_hash, feature, plan, device, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """

        params_list = [
            (
                event["timestamp"],
                event["received_at"],
                event["user_id_hash"],
                event["feature"],
                event.get("plan"),
                event.get("device"),
                event["metadata_json"]
            )
            for event in events
        ]

        await db.executemany(query, params_list)
        logger.info(f"Inserted {len(events)} events")

    async def get_event_by_id(self, event_id: int) -> dict | None:
        """Get single event by ID"""
        query = "SELECT * FROM events WHERE id = ?"
        row = await db.fetch_one(query, (event_id,))
        return dict(row) if row else None

    async def delete_old_events(self, days: int) -> int:
        """
        Delete events older than specified days.

        Returns number of deleted events.
        """
        query = """
            DELETE FROM events
            WHERE created_at < datetime('now', ? || ' days')
        """
        cursor = await db.execute(query, (f"-{days}",))
        deleted = cursor.rowcount
        logger.info(f"Deleted {deleted} events older than {days} days")
        return deleted
