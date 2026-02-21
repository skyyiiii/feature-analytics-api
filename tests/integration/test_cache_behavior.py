"""Integration tests for analytics cache behavior"""
import pytest
from datetime import datetime


@pytest.mark.asyncio
class TestCacheBehavior:
    """Tests for analytics cache hit/miss behavior"""

    async def test_cache_hit_on_repeated_query(self, client, sample_events):
        """Test that repeated identical queries use cache"""
        # Ingest events
        await client.post("/v1/events", json=sample_events)

        # First request - should be cache miss
        response1 = await client.get("/v1/analytics/usage")
        assert response1.status_code == 200
        data1 = response1.json()
        total_events = data1["total_events"]
        assert total_events == len(sample_events)

        # Second identical request - should be cache hit
        # (returns same result without hitting DB)
        response2 = await client.get("/v1/analytics/usage")
        assert response2.status_code == 200
        data2 = response2.json()

        # Should return same count
        assert data2["total_events"] == total_events

    async def test_cache_ttl_allows_stale_data(self, client, sample_events):
        """Test that TTL-only caching allows stale data (no write invalidation)"""
        # Ingest initial events
        await client.post("/v1/events", json=sample_events[:5])

        # Query analytics - will be cached
        response1 = await client.get("/v1/analytics/usage")
        assert response1.status_code == 200
        initial_count = response1.json()["total_events"]
        assert initial_count == 5

        # Ingest more events - cache NOT invalidated (TTL-only strategy)
        await client.post("/v1/events", json=sample_events[5:])

        # Query again - should see STALE cached value (expected behavior)
        # This is acceptable for analytics with 10s cache TTL
        response2 = await client.get("/v1/analytics/usage")
        assert response2.status_code == 200
        cached_count = response2.json()["total_events"]
        # Cache still returns old value (5) until TTL expires
        assert cached_count == initial_count  # Still 5, not 10

    async def test_cache_per_filter_combination(self, client, sample_events):
        """Test that different filter combinations create separate cache entries"""
        # Ingest events
        await client.post("/v1/events", json=sample_events)

        # Query with no filters
        response1 = await client.get("/v1/analytics/usage")
        total_all = response1.json()["total_events"]

        # Query with plan filter
        response2 = await client.get("/v1/analytics/usage?plan=pro")
        total_pro = response2.json()["total_events"]

        # Query with device filter
        response3 = await client.get("/v1/analytics/usage?device=mobile")
        total_mobile = response3.json()["total_events"]

        # All three should have different results (different cache keys)
        assert total_all == len(sample_events)
        assert total_pro < total_all  # Only pro plan events
        assert total_mobile < total_all  # Only mobile events

    async def test_cache_top_features(self, client):
        """Test caching for top-features endpoint"""
        # Ingest events with different features
        events = [
            {
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "user_id": f"user-{i}",
                "feature": "feature_a" if i % 2 == 0 else "feature_b",
                "metadata": {}
            }
            for i in range(10)
        ]
        await client.post("/v1/events", json=events)

        # First request
        response1 = await client.get("/v1/analytics/top-features?limit=5")
        assert response1.status_code == 200
        data1 = response1.json()

        # Second identical request - should be cached
        response2 = await client.get("/v1/analytics/top-features?limit=5")
        assert response2.status_code == 200
        data2 = response2.json()

        # Should return same results
        assert data1["features"] == data2["features"]

    async def test_cache_breakdown(self, client):
        """Test caching for breakdown endpoint"""
        # Ingest events with different plans
        events = [
            {
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "user_id": f"user-{i}",
                "feature": "test",
                "metadata": {"plan": "pro" if i % 2 == 0 else "free"}
            }
            for i in range(10)
        ]
        await client.post("/v1/events", json=events)

        # First request
        response1 = await client.get("/v1/analytics/breakdown?dimension=plan")
        assert response1.status_code == 200
        data1 = response1.json()

        # Second identical request - should be cached
        response2 = await client.get("/v1/analytics/breakdown?dimension=plan")
        assert response2.status_code == 200
        data2 = response2.json()

        # Should return same results
        assert data1["breakdown"] == data2["breakdown"]
