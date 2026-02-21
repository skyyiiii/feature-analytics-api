"""Unit tests for cache service"""
import pytest
import asyncio
import time
from unittest.mock import patch

from app.services.cache_service import CacheService


@pytest.mark.asyncio
class TestCacheService:
    """Tests for CacheService"""

    async def test_cache_hit_and_miss(self):
        """Test basic cache hit/miss tracking"""
        cache = CacheService()

        # Miss - key doesn't exist
        result = await cache.get("test_key")
        assert result is None

        # Set a value
        await cache.set("test_key", "test_value")

        # Hit - key exists
        result = await cache.get("test_key")
        assert result == "test_value"

        # Check stats
        stats = await cache.get_stats()
        assert stats["hits"] == 1
        assert stats["misses"] == 1
        assert stats["hit_rate_pct"] == 50.0

    async def test_cache_expiration(self):
        """Test that expired entries are not returned"""
        with patch('app.services.cache_service.settings') as mock_settings:
            mock_settings.CACHE_TTL_SECONDS = 1  # 1 second TTL
            mock_settings.CACHE_MAX_SIZE = 100

            cache = CacheService()

            # Set a value
            await cache.set("test_key", "test_value")

            # Should be available immediately
            result = await cache.get("test_key")
            assert result == "test_value"

            # Wait for expiration
            await asyncio.sleep(1.1)

            # Should be expired
            result = await cache.get("test_key")
            assert result is None

            # Check expiration was tracked
            stats = await cache.get_stats()
            assert stats["expirations"] == 1

    async def test_cache_lru_eviction(self):
        """Test LRU eviction when cache is full"""
        with patch('app.services.cache_service.settings') as mock_settings:
            mock_settings.CACHE_TTL_SECONDS = 300
            mock_settings.CACHE_MAX_SIZE = 3  # Small cache

            cache = CacheService()

            # Fill cache to capacity
            await cache.set("key1", "value1")
            await cache.set("key2", "value2")
            await cache.set("key3", "value3")

            # Add one more - should evict oldest (key1)
            await cache.set("key4", "value4")

            # key1 should be evicted
            result = await cache.get("key1")
            assert result is None

            # Others should still exist
            assert await cache.get("key2") == "value2"
            assert await cache.get("key3") == "value3"
            assert await cache.get("key4") == "value4"

            # Check eviction was tracked
            stats = await cache.get_stats()
            assert stats["evictions"] == 1

    async def test_cache_cleanup_expired(self):
        """Test manual cleanup of expired entries"""
        with patch('app.services.cache_service.settings') as mock_settings:
            mock_settings.CACHE_TTL_SECONDS = 1
            mock_settings.CACHE_MAX_SIZE = 100

            cache = CacheService()

            # Add some entries
            await cache.set("key1", "value1")
            await cache.set("key2", "value2")
            await cache.set("key3", "value3")

            # Wait for expiration
            await asyncio.sleep(1.1)

            # Cleanup should remove all expired entries
            removed = await cache.cleanup_expired()
            assert removed == 3

            # Cache should be empty
            stats = await cache.get_stats()
            assert stats["size"] == 0

    async def test_cache_invalidate_pattern(self):
        """Test pattern-based cache invalidation"""
        cache = CacheService()

        # Add entries with different prefixes
        await cache.set("usage:filter1", "data1")
        await cache.set("usage:filter2", "data2")
        await cache.set("top_features:filter1", "data3")

        # Invalidate all "usage:" entries
        await cache.invalidate_pattern("usage")

        # Usage entries should be gone
        assert await cache.get("usage:filter1") is None
        assert await cache.get("usage:filter2") is None

        # Other entries should remain
        assert await cache.get("top_features:filter1") == "data3"

    async def test_cache_clear(self):
        """Test clearing entire cache"""
        cache = CacheService()

        # Add some entries
        await cache.set("key1", "value1")
        await cache.set("key2", "value2")

        # Clear cache
        await cache.clear()

        # All entries should be gone
        assert await cache.get("key1") is None
        assert await cache.get("key2") is None

        stats = await cache.get_stats()
        assert stats["size"] == 0

    async def test_cache_stats(self):
        """Test that cache statistics are accurate"""
        cache = CacheService()

        # Perform various operations
        await cache.set("key1", "value1")
        await cache.get("key1")  # hit
        await cache.get("key2")  # miss
        await cache.get("key1")  # hit

        stats = await cache.get_stats()

        assert stats["size"] == 1
        assert stats["hits"] == 2
        assert stats["misses"] == 1
        assert stats["hit_rate_pct"] == 66.67  # 2/3 * 100
