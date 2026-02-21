"""Unit tests for Pydantic models"""
import pytest
from datetime import datetime, timedelta
from pydantic import ValidationError

from app.models.events import Event, EventBatch
from app.models.analytics import AnalyticsFilters


class TestEventModel:
    """Tests for Event model"""

    def test_valid_event(self):
        """Test creating valid event"""
        event = Event(
            timestamp=datetime.utcnow(),
            user_id="user-123",
            feature="sidebar_search",
            metadata={"plan": "pro"}
        )
        assert event.user_id == "user-123"
        assert event.feature == "sidebar_search"
        assert event.metadata["plan"] == "pro"

    def test_future_timestamp_rejected(self):
        """Test that future timestamps are rejected"""
        future = datetime.utcnow() + timedelta(hours=1)
        with pytest.raises(ValidationError) as exc_info:
            Event(
                timestamp=future,
                user_id="user-123",
                feature="test",
                metadata={}
            )
        assert "future" in str(exc_info.value).lower()

    def test_old_timestamp_rejected(self):
        """Test that very old timestamps are rejected"""
        old = datetime.utcnow() - timedelta(days=60)
        with pytest.raises(ValidationError) as exc_info:
            Event(
                timestamp=old,
                user_id="user-123",
                feature="test",
                metadata={}
            )
        assert "too old" in str(exc_info.value).lower()

    def test_invalid_feature_name(self):
        """Test that invalid feature names are rejected"""
        with pytest.raises(ValidationError):
            Event(
                timestamp=datetime.utcnow(),
                user_id="user-123",
                feature="invalid feature!",  # spaces and special chars
                metadata={}
            )

    def test_metadata_too_many_keys(self):
        """Test that metadata with too many keys is rejected"""
        large_metadata = {f"key_{i}": f"value_{i}" for i in range(51)}
        with pytest.raises(ValidationError) as exc_info:
            Event(
                timestamp=datetime.utcnow(),
                user_id="user-123",
                feature="test",
                metadata=large_metadata
            )
        assert "50 keys" in str(exc_info.value)


class TestAnalyticsFilters:
    """Tests for AnalyticsFilters model"""

    def test_valid_filters(self):
        """Test creating valid filters"""
        from datetime import date
        filters = AnalyticsFilters(
            feature="test",
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 31),
            plan="pro"
        )
        assert filters.feature == "test"
        assert filters.plan == "pro"

    def test_invalid_date_range(self):
        """Test that end_date before start_date is rejected"""
        from datetime import date
        with pytest.raises(ValidationError) as exc_info:
            AnalyticsFilters(
                start_date=date(2025, 1, 31),
                end_date=date(2025, 1, 1)
            )
        assert "end_date" in str(exc_info.value).lower()

    def test_invalid_time_format(self):
        """Test that invalid time format is rejected"""
        with pytest.raises(ValidationError):
            AnalyticsFilters(time_start="25:00")  # Invalid hour
