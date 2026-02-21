"""Analytics query models"""
from datetime import date, datetime, timedelta
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator, model_validator


class AnalyticsFilters(BaseModel):
    """Common filters for analytics queries

    All timestamps and date ranges are interpreted in UTC.
    time_start/time_end define a daily window (e.g., 06:00-08:00 UTC).
    """
    # Convenience day range filter
    day_range: Literal["last_7d", "last_30d"] | None = Field(
        default=None,
        description="Convenience filter for common date ranges (last_7d, last_30d)"
    )

    # Explicit date range (takes precedence over day_range)
    feature: str | None = Field(
        default=None,
        description="Filter by feature name"
    )
    start_date: date | None = Field(
        default=None,
        description="Start date (inclusive) in UTC - takes precedence over day_range"
    )
    end_date: date | None = Field(
        default=None,
        description="End date (inclusive) in UTC - takes precedence over day_range"
    )

    # Daily time window (UTC)
    time_start: str | None = Field(
        default=None,
        pattern=r"^([0-1][0-9]|2[0-3]):[0-5][0-9]$",
        description="Daily time window start in UTC (HH:MM format, e.g., '06:00')"
    )
    time_end: str | None = Field(
        default=None,
        pattern=r"^([0-1][0-9]|2[0-3]):[0-5][0-9]$",
        description="Daily time window end in UTC (HH:MM format, e.g., '08:00')"
    )

    # Metadata dimension filters
    plan: str | None = Field(
        default=None,
        description="Filter by plan metadata dimension"
    )
    device: str | None = Field(
        default=None,
        description="Filter by device metadata dimension"
    )

    @model_validator(mode='after')
    def apply_day_range_and_validate(self) -> 'AnalyticsFilters':
        """
        Apply day_range if no explicit dates provided, then validate.

        Precedence: Explicit start_date/end_date > day_range

        day_range semantics (INCLUSIVE on both ends):
        - last_7d: today - 7 days to today (8 days total)
          Example: If today is 2025-01-20, range is 2025-01-13 to 2025-01-20 inclusive
        - last_30d: today - 30 days to today (31 days total)
          Example: If today is 2025-01-20, range is 2024-12-21 to 2025-01-20 inclusive
        """
        # If day_range provided and no explicit dates, compute dates
        if self.day_range and not (self.start_date or self.end_date):
            today = datetime.utcnow().date()
            if self.day_range == "last_7d":
                self.start_date = today - timedelta(days=7)
                self.end_date = today
            elif self.day_range == "last_30d":
                self.start_date = today - timedelta(days=30)
                self.end_date = today

        # Validate date range
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValueError("end_date must be >= start_date")

        # Validate time window
        if self.time_start and self.time_end:
            # Both provided - valid
            pass
        elif self.time_start or self.time_end:
            # Only one provided - invalid
            raise ValueError("time_start and time_end must both be provided or both omitted")

        return self

    def model_dump_filters(self) -> dict[str, Any]:
        """Return only non-None filters as dict (excluding day_range after resolution)"""
        return {
            k: v for k, v in self.model_dump().items()
            if v is not None and k != "day_range"  # Exclude day_range from output
        }


class UsageStats(BaseModel):
    """Usage statistics response"""
    total_events: int = Field(description="Total number of events")
    filters: dict[str, Any] = Field(description="Applied filters")


class UniqueUsersStats(BaseModel):
    """Unique users statistics response"""
    unique_users: int = Field(description="Count of unique users")
    filters: dict[str, Any] = Field(description="Applied filters")


class FeatureCount(BaseModel):
    """Feature count with details"""
    feature: str = Field(description="Feature name")
    count: int = Field(description="Event count")
    unique_users: int = Field(description="Unique user count")


class TopFeaturesResponse(BaseModel):
    """Top N features response"""
    features: list[FeatureCount] = Field(description="Top features by count")
    limit: int = Field(description="Requested limit")
    filters: dict[str, Any] = Field(description="Applied filters")


class BreakdownItem(BaseModel):
    """Single item in dimension breakdown"""
    value: str | None = Field(description="Dimension value (null for missing)")
    count: int = Field(description="Event count")
    unique_users: int = Field(description="Unique user count")


class BreakdownResponse(BaseModel):
    """Breakdown by metadata dimension response"""
    dimension: str = Field(description="Dimension name (plan or device)")
    breakdown: list[BreakdownItem] = Field(description="Breakdown by dimension value")
    filters: dict[str, Any] = Field(description="Applied filters")
