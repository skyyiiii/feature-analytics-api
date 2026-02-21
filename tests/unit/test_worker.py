"""Unit tests for background worker"""
import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock

from app.worker import CacheMaintenanceWorker


@pytest.mark.asyncio
class TestCacheMaintenanceWorker:
    """Tests for cache maintenance worker"""

    async def test_worker_starts_and_stops(self):
        """Test worker lifecycle"""
        cache_mock = AsyncMock()
        cache_mock.cleanup_expired = AsyncMock(return_value=0)
        cache_mock.get_stats = AsyncMock(return_value={
            "size": 10,
            "hit_rate_pct": 75.5
        })

        worker = CacheMaintenanceWorker(cache_mock)
        worker.interval = 0.1  # Short interval for testing

        # Worker should not be running initially
        assert not worker.is_running()

        # Start worker
        await worker.start()
        assert worker.is_running()

        # Wait a bit for worker to run
        await asyncio.sleep(0.3)

        # Stop worker
        await worker.stop()
        assert not worker.is_running()

        # Cleanup should have been called at least once
        assert cache_mock.cleanup_expired.call_count >= 1

    async def test_worker_graceful_degradation_on_error(self):
        """Test that worker continues running despite errors"""
        cache_mock = AsyncMock()
        cache_mock.cleanup_expired = AsyncMock(side_effect=Exception("Test error"))
        cache_mock.get_stats = AsyncMock(return_value={"size": 0, "hit_rate_pct": 0})

        worker = CacheMaintenanceWorker(cache_mock)
        worker.interval = 0.1

        await worker.start()
        assert worker.is_running()

        # Wait for worker to attempt cleanup
        await asyncio.sleep(0.3)

        # Worker should still be running despite error
        assert worker.is_running()

        await worker.stop()

    async def test_worker_disabled_via_config(self):
        """Test that worker respects enabled flag"""
        cache_mock = AsyncMock()

        worker = CacheMaintenanceWorker(cache_mock)
        worker.enabled = False

        await worker.start()

        # Worker should not start when disabled
        assert not worker.is_running()
        cache_mock.cleanup_expired.assert_not_called()
