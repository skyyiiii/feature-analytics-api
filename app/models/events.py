"""Event ingestion models"""
from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field, field_validator


class Event(BaseModel):
    """Single feature usage event

    All timestamps must be in UTC ISO 8601 format.
    user_id will be hashed before storage (SHA-256).
    """
    timestamp: datetime = Field(
        description="Event timestamp in UTC ISO 8601 format"
    )
    user_id: str = Field(
        min_length=1,
        max_length=256,
        description="User identifier (will be hashed before storage)"
    )
    feature: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"^[a-zA-Z0-9_]+$",
        description="Feature name (alphanumeric + underscore)"
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Additional metadata (max 50 keys)"
    )

    @field_validator("timestamp")
    @classmethod
    def validate_timestamp(cls, v: datetime) -> datetime:
        """Ensure timestamp is not in the future and not too old"""
        from datetime import timezone
        # Make now timezone-aware for comparison
        now = datetime.now(timezone.utc)

        # Ensure v is timezone-aware (Pydantic may have parsed it as naive)
        if v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)

        if v > now:
            raise ValueError("Timestamp cannot be in the future")

        # Check if event is too old (configurable)
        from app.config import settings
        max_age_days = settings.MAX_EVENT_AGE_DAYS
        if (now - v).days > max_age_days:
            raise ValueError(f"Event is too old (max age: {max_age_days} days)")

        return v

    @field_validator("metadata")
    @classmethod
    def validate_metadata(cls, v: dict[str, Any]) -> dict[str, Any]:
        """Validate metadata constraints"""
        if len(v) > 50:
            raise ValueError("Metadata cannot have more than 50 keys")

        for key, value in v.items():
            if len(str(key)) > 1024:
                raise ValueError(f"Metadata key too long: {key}")
            if len(str(value)) > 1024:
                raise ValueError(f"Metadata value too long for key: {key}")

        return v


class EventBatch(BaseModel):
    """Batch of events for bulk ingestion"""
    events: list[Event] = Field(description="List of events to ingest")

    @field_validator("events")
    @classmethod
    def validate_batch_size(cls, v: list[Event]) -> list[Event]:
        """Ensure batch size is within limits"""
        from app.config import settings
        if len(v) > settings.MAX_BATCH_SIZE:
            raise ValueError(
                f"Batch size exceeds maximum of {settings.MAX_BATCH_SIZE}"
            )
        if len(v) == 0:
            raise ValueError("Batch cannot be empty")
        return v


class EventResult(BaseModel):
    """Result for a single event in a batch"""
    index: int = Field(description="Index of event in batch")
    status: str = Field(description="'accepted' or 'rejected'")
    error: str | None = Field(
        default=None,
        description="Error message if rejected"
    )


class IngestResponse(BaseModel):
    """Response for event ingestion"""
    accepted: int = Field(description="Number of events accepted")
    rejected: int = Field(description="Number of events rejected")
    results: list[EventResult] = Field(
        description="Per-event results for batch ingestion"
    )
