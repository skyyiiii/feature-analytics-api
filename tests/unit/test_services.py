"""Unit tests for services"""
import pytest
from datetime import datetime

from app.services.event_service import EventService
from app.models.events import Event


class TestEventService:
    """Tests for EventService"""

    def test_hash_user_id(self):
        """Test user_id hashing"""
        service = EventService()
        hash1 = service._hash_user_id("user-123")
        hash2 = service._hash_user_id("user-123")
        hash3 = service._hash_user_id("user-456")

        # Same input produces same hash
        assert hash1 == hash2

        # Different input produces different hash
        assert hash1 != hash3

        # Hash is SHA-256 (64 hex chars)
        assert len(hash1) == 64
        assert all(c in "0123456789abcdef" for c in hash1)

    def test_extract_metadata_dimensions(self):
        """Test metadata dimension extraction"""
        service = EventService()

        # With both dimensions
        plan, device = service._extract_metadata_dimensions({
            "plan": "pro",
            "device": "mobile",
            "extra": "data"
        })
        assert plan == "pro"
        assert device == "mobile"

        # With missing dimensions
        plan, device = service._extract_metadata_dimensions({
            "extra": "data"
        })
        assert plan is None
        assert device is None

        # With null values
        plan, device = service._extract_metadata_dimensions({
            "plan": None,
            "device": "desktop"
        })
        assert plan is None
        assert device == "desktop"

    @pytest.mark.asyncio
    async def test_ingest_events_success(self, test_db):
        """Test successful event ingestion"""
        service = EventService()

        events = [
            Event(
                timestamp=datetime.utcnow(),
                user_id="user-1",
                feature="test_feature",
                metadata={"plan": "pro"}
            )
        ]

        response = await service.ingest_events(events)

        assert response.accepted == 1
        assert response.rejected == 0
        assert len(response.results) == 1
        assert response.results[0].status == "accepted"


class TestCacheService:
    """Tests for CacheService"""

    @pytest.mark.asyncio
    async def test_cache_set_and_get(self):
        """Test cache set and get"""
        from app.services.cache_service import CacheService

        cache = CacheService()
        await cache.set("test_key", "test_value")

        value = await cache.get("test_key")
        assert value == "test_value"

    @pytest.mark.asyncio
    async def test_cache_miss(self):
        """Test cache miss"""
        from app.services.cache_service import CacheService

        cache = CacheService()
        value = await cache.get("nonexistent_key")
        assert value is None

    @pytest.mark.asyncio
    async def test_cache_clear(self):
        """Test cache clear"""
        from app.services.cache_service import CacheService

        cache = CacheService()
        await cache.set("test_key", "test_value")
        await cache.clear()

        value = await cache.get("test_key")
        assert value is None
