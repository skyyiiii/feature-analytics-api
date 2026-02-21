"""Event ingestion service"""
import hashlib
import json
import logging
from typing import Any

from app.models.events import Event, IngestResponse, EventResult
from app.repositories.event_repository import EventRepository

logger = logging.getLogger(__name__)


class EventService:
    """Service for event ingestion logic"""

    def __init__(self):
        self.repository = EventRepository()

    def _hash_user_id(self, user_id: str) -> str:
        """Hash user_id using SHA-256 for PII protection"""
        return hashlib.sha256(user_id.encode()).hexdigest()

    def _extract_metadata_dimensions(self, metadata: dict[str, Any]) -> tuple[str | None, str | None]:
        """Extract hot dimensions from metadata for indexing"""
        plan = metadata.get("plan")
        device = metadata.get("device")
        return (
            str(plan) if plan is not None else None,
            str(device) if device is not None else None
        )

    async def ingest_events(self, events: list[Event]) -> IngestResponse:
        """
        Ingest a batch of events with per-event validation and error handling.

        Returns IngestResponse with accepted/rejected counts and per-event results.
        """
        from datetime import datetime

        results: list[EventResult] = []
        accepted_events = []
        received_at = datetime.utcnow().isoformat()

        for idx, event in enumerate(events):
            try:
                # Hash user_id for PII protection (SHA-256 for MVP)
                # Production: Use HMAC-SHA256 with secret key
                user_id_hash = self._hash_user_id(event.user_id)

                # Extract hot dimensions
                plan, device = self._extract_metadata_dimensions(event.metadata)

                # Serialize metadata to JSON
                metadata_json = json.dumps(event.metadata)

                # Prepare event data
                event_data = {
                    "timestamp": event.timestamp.isoformat(),
                    "received_at": received_at,
                    "user_id_hash": user_id_hash,
                    "feature": event.feature,
                    "plan": plan,
                    "device": device,
                    "metadata_json": metadata_json
                }

                accepted_events.append(event_data)
                results.append(EventResult(index=idx, status="accepted"))

            except Exception as e:
                logger.warning(f"Event {idx} rejected: {e}")
                results.append(
                    EventResult(
                        index=idx,
                        status="rejected",
                        error=str(e)
                    )
                )

        # Bulk insert accepted events
        if accepted_events:
            try:
                await self.repository.insert_events(accepted_events)
                logger.info(
                    f"Successfully persisted {len(accepted_events)} events",
                    extra={"accepted": len(accepted_events), "rejected": len(events) - len(accepted_events)}
                )
            except Exception as e:
                logger.error(f"Failed to persist events: {e}")
                # Mark all as rejected if DB insert fails
                for i, result in enumerate(results):
                    if result.status == "accepted":
                        results[i] = EventResult(
                            index=i,
                            status="rejected",
                            error="Database insertion failed"
                        )
                return IngestResponse(
                    accepted=0,
                    rejected=len(events),
                    results=results
                )

        return IngestResponse(
            accepted=len(accepted_events),
            rejected=len(events) - len(accepted_events),
            results=results
        )
