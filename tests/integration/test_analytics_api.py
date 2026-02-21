"""Integration tests for analytics API"""
import pytest
from datetime import datetime, timedelta, date


@pytest.mark.asyncio
class TestAnalyticsAPI:
    """Integration tests for /v1/analytics endpoints"""

    async def test_get_usage_empty(self, client):
        """Test usage stats with no events"""
        response = await client.get("/v1/analytics/usage")
        assert response.status_code == 200

        data = response.json()
        assert data["total_events"] == 0
        assert "filters" in data

    async def test_get_usage_with_events(self, client, sample_events):
        """Test usage stats after ingesting events"""
        # Ingest events
        await client.post("/v1/events", json=sample_events)

        # Get usage
        response = await client.get("/v1/analytics/usage")
        assert response.status_code == 200

        data = response.json()
        assert data["total_events"] == len(sample_events)

    async def test_get_usage_with_feature_filter(self, client, sample_events):
        """Test usage stats with feature filter"""
        # Ingest events
        await client.post("/v1/events", json=sample_events)

        # Get usage for specific feature
        response = await client.get("/v1/analytics/usage?feature=sidebar_search")
        assert response.status_code == 200

        data = response.json()
        # Count events with this feature in sample data
        expected_count = sum(1 for e in sample_events if e["feature"] == "sidebar_search")
        assert data["total_events"] == expected_count

    async def test_get_unique_users(self, client, sample_events):
        """Test unique users count"""
        # Ingest events (sample_events has 3 unique users)
        await client.post("/v1/events", json=sample_events)

        response = await client.get("/v1/analytics/unique-users")
        assert response.status_code == 200

        data = response.json()
        assert data["unique_users"] == 3

    async def test_get_top_features(self, client, sample_events):
        """Test top features endpoint"""
        # Ingest events
        await client.post("/v1/events", json=sample_events)

        response = await client.get("/v1/analytics/top-features?limit=5")
        assert response.status_code == 200

        data = response.json()
        assert "features" in data
        assert data["limit"] == 5
        assert len(data["features"]) <= 5

        # Verify features are sorted by count
        if len(data["features"]) > 1:
            assert data["features"][0]["count"] >= data["features"][1]["count"]

    async def test_get_breakdown_by_plan(self, client, sample_events):
        """Test breakdown by plan dimension"""
        # Ingest events
        await client.post("/v1/events", json=sample_events)

        response = await client.get("/v1/analytics/breakdown?dimension=plan")
        assert response.status_code == 200

        data = response.json()
        assert data["dimension"] == "plan"
        assert "breakdown" in data
        assert len(data["breakdown"]) > 0

        # Verify breakdown items have required fields
        for item in data["breakdown"]:
            assert "value" in item
            assert "count" in item
            assert "unique_users" in item

    async def test_get_breakdown_by_device(self, client, sample_events):
        """Test breakdown by device dimension"""
        # Ingest events
        await client.post("/v1/events", json=sample_events)

        response = await client.get("/v1/analytics/breakdown?dimension=device")
        assert response.status_code == 200

        data = response.json()
        assert data["dimension"] == "device"

    async def test_breakdown_invalid_dimension(self, client):
        """Test breakdown with invalid dimension"""
        response = await client.get("/v1/analytics/breakdown?dimension=invalid")
        assert response.status_code == 400
        assert "plan" in response.json()["detail"].lower()

    async def test_analytics_with_date_filters(self, client, sample_events):
        """Test analytics with date range filters"""
        # Ingest events
        await client.post("/v1/events", json=sample_events)

        # Query with date range
        from datetime import date, timedelta
        end_date = date.today()
        start_date = end_date - timedelta(days=7)

        response = await client.get(
            f"/v1/analytics/usage?start_date={start_date}&end_date={end_date}"
        )
        assert response.status_code == 200

        data = response.json()
        assert "filters" in data
        assert "start_date" in data["filters"]

    async def test_analytics_with_metadata_filters(self, client, sample_events):
        """Test analytics with metadata dimension filters"""
        # Ingest events
        await client.post("/v1/events", json=sample_events)

        # Query with plan filter
        response = await client.get("/v1/analytics/usage?plan=pro")
        assert response.status_code == 200

        data = response.json()
        # Count expected events
        expected = sum(1 for e in sample_events if e["metadata"].get("plan") == "pro")
        assert data["total_events"] == expected

    async def test_top_features_limit_validation(self, client):
        """Test top features limit validation"""
        # Test with limit too high
        response = await client.get("/v1/analytics/top-features?limit=101")
        assert response.status_code == 422  # Validation error

        # Test with limit too low
        response = await client.get("/v1/analytics/top-features?limit=0")
        assert response.status_code == 422


@pytest.mark.asyncio
class TestAnalyticsDayRange:
    """Test day_range convenience filters"""

    async def test_day_range_last_7d(self, client, sample_events):
        """Test last_7d convenience filter"""
        # Ingest events
        await client.post("/v1/events", json=sample_events)

        # Query with day_range
        response = await client.get("/v1/analytics/usage?day_range=last_7d")
        assert response.status_code == 200

        data = response.json()
        assert "total_events" in data
        assert "filters" in data
        # Should have computed start_date and end_date
        assert "start_date" in data["filters"]
        assert "end_date" in data["filters"]

    async def test_day_range_last_30d(self, client, sample_events):
        """Test last_30d convenience filter"""
        await client.post("/v1/events", json=sample_events)

        response = await client.get("/v1/analytics/usage?day_range=last_30d")
        assert response.status_code == 200

        data = response.json()
        assert "filters" in data
        assert "start_date" in data["filters"]
        assert "end_date" in data["filters"]

    async def test_explicit_dates_override_day_range(self, client, sample_events):
        """Test that explicit dates take precedence over day_range"""
        await client.post("/v1/events", json=sample_events)

        # Use both day_range and explicit dates
        today = date.today()
        yesterday = today - timedelta(days=1)

        response = await client.get(
            f"/v1/analytics/usage?day_range=last_30d&start_date={yesterday}&end_date={today}"
        )
        assert response.status_code == 200

        data = response.json()
        # Should use explicit dates, not last_30d
        assert data["filters"]["start_date"] == str(yesterday)
        assert data["filters"]["end_date"] == str(today)


@pytest.mark.asyncio
class TestAnalyticsTimeFilters:
    """Test time-based filters"""

    async def test_date_range_filter(self, client):
        """Test filtering by date range"""
        # Create events with specific dates
        events = [
            {
                "timestamp": (datetime.utcnow() - timedelta(days=5)).isoformat() + "Z",
                "user_id": "user-1",
                "feature": "test",
                "metadata": {}
            },
            {
                "timestamp": (datetime.utcnow() - timedelta(days=15)).isoformat() + "Z",
                "user_id": "user-2",
                "feature": "test",
                "metadata": {}
            }
        ]
        await client.post("/v1/events", json=events)

        # Query for last 7 days
        start_date = (date.today() - timedelta(days=7)).isoformat()
        end_date = date.today().isoformat()

        response = await client.get(
            f"/v1/analytics/usage?start_date={start_date}&end_date={end_date}"
        )
        assert response.status_code == 200

        data = response.json()
        # Should only include event from 5 days ago
        assert data["total_events"] == 1

    async def test_daily_time_window_filter(self, client):
        """Test filtering by daily time window"""
        # Create events at different times
        base_date = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        events = [
            {
                "timestamp": base_date.replace(hour=7).isoformat() + "Z",  # 07:00 UTC
                "user_id": "user-1",
                "feature": "morning",
                "metadata": {}
            },
            {
                "timestamp": base_date.replace(hour=14).isoformat() + "Z",  # 14:00 UTC
                "user_id": "user-2",
                "feature": "afternoon",
                "metadata": {}
            }
        ]
        await client.post("/v1/events", json=events)

        # Query for 06:00-08:00 window
        response = await client.get("/v1/analytics/usage?time_start=06:00&time_end=08:00")
        assert response.status_code == 200

        data = response.json()
        # Should only include morning event
        assert data["total_events"] == 1

    async def test_time_window_requires_both_params(self, client):
        """Test that time_start and time_end must both be provided"""
        # Only time_start
        response = await client.get("/v1/analytics/usage?time_start=06:00")
        assert response.status_code == 400
        assert "time_start and time_end" in response.json()["detail"].lower()

        # Only time_end
        response = await client.get("/v1/analytics/usage?time_end=08:00")
        assert response.status_code == 400
        assert "time_start and time_end" in response.json()["detail"].lower()


@pytest.mark.asyncio
class TestAnalyticsMetadataFilters:
    """Test metadata dimension filters"""

    async def test_filter_by_plan(self, client):
        """Test filtering by plan dimension"""
        events = [
            {
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "user_id": "user-1",
                "feature": "test",
                "metadata": {"plan": "pro"}
            },
            {
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "user_id": "user-2",
                "feature": "test",
                "metadata": {"plan": "free"}
            }
        ]
        await client.post("/v1/events", json=events)

        # Filter for pro plan
        response = await client.get("/v1/analytics/usage?plan=pro")
        assert response.status_code == 200

        data = response.json()
        assert data["total_events"] == 1

    async def test_filter_by_device(self, client):
        """Test filtering by device dimension"""
        events = [
            {
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "user_id": "user-1",
                "feature": "test",
                "metadata": {"device": "mobile"}
            },
            {
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "user_id": "user-2",
                "feature": "test",
                "metadata": {"device": "desktop"}
            }
        ]
        await client.post("/v1/events", json=events)

        # Filter for mobile
        response = await client.get("/v1/analytics/usage?device=mobile")
        assert response.status_code == 200

        data = response.json()
        assert data["total_events"] == 1

    async def test_filter_by_feature(self, client, sample_events):
        """Test filtering by feature name"""
        await client.post("/v1/events", json=sample_events)

        # Filter for specific feature
        response = await client.get("/v1/analytics/usage?feature=sidebar_search")
        assert response.status_code == 200

        data = response.json()
        # Count events with this feature in sample data
        expected_count = sum(1 for e in sample_events if e["feature"] == "sidebar_search")
        assert data["total_events"] == expected_count


@pytest.mark.asyncio
class TestAnalyticsTopFeatures:
    """Test top-features endpoint"""

    async def test_top_features_basic(self, client):
        """Test basic top features query"""
        events = [
            {"timestamp": datetime.utcnow().isoformat() + "Z", "user_id": "u1", "feature": "feature_a", "metadata": {}},
            {"timestamp": datetime.utcnow().isoformat() + "Z", "user_id": "u2", "feature": "feature_a", "metadata": {}},
            {"timestamp": datetime.utcnow().isoformat() + "Z", "user_id": "u3", "feature": "feature_b", "metadata": {}},
        ]
        await client.post("/v1/events", json=events)

        response = await client.get("/v1/analytics/top-features?limit=5")
        assert response.status_code == 200

        data = response.json()
        assert "features" in data
        assert len(data["features"]) == 2  # Two unique features
        assert data["limit"] == 5

        # Should be sorted by count
        assert data["features"][0]["count"] >= data["features"][1]["count"]
        assert data["features"][0]["feature"] == "feature_a"
        assert data["features"][0]["count"] == 2
        assert data["features"][0]["unique_users"] == 2

    async def test_top_features_limit(self, client):
        """Test limit parameter"""
        events = [
            {"timestamp": datetime.utcnow().isoformat() + "Z", "user_id": f"u{i}", "feature": f"f{i}", "metadata": {}}
            for i in range(20)
        ]
        await client.post("/v1/events", json=events)

        response = await client.get("/v1/analytics/top-features?limit=10")
        assert response.status_code == 200

        data = response.json()
        assert len(data["features"]) == 10  # Limited to 10


@pytest.mark.asyncio
class TestAnalyticsBreakdown:
    """Test breakdown endpoint"""

    async def test_breakdown_by_plan(self, client):
        """Test breakdown by plan dimension"""
        events = [
            {"timestamp": datetime.utcnow().isoformat() + "Z", "user_id": "u1", "feature": "test", "metadata": {"plan": "pro"}},
            {"timestamp": datetime.utcnow().isoformat() + "Z", "user_id": "u2", "feature": "test", "metadata": {"plan": "pro"}},
            {"timestamp": datetime.utcnow().isoformat() + "Z", "user_id": "u3", "feature": "test", "metadata": {"plan": "free"}},
        ]
        await client.post("/v1/events", json=events)

        response = await client.get("/v1/analytics/breakdown?dimension=plan")
        assert response.status_code == 200

        data = response.json()
        assert data["dimension"] == "plan"
        assert len(data["breakdown"]) >= 2  # At least pro and free

        # Find pro breakdown
        pro_breakdown = next((b for b in data["breakdown"] if b["value"] == "pro"), None)
        assert pro_breakdown is not None
        assert pro_breakdown["count"] == 2
        assert pro_breakdown["unique_users"] == 2

    async def test_breakdown_by_device(self, client):
        """Test breakdown by device dimension"""
        events = [
            {"timestamp": datetime.utcnow().isoformat() + "Z", "user_id": "u1", "feature": "test", "metadata": {"device": "mobile"}},
            {"timestamp": datetime.utcnow().isoformat() + "Z", "user_id": "u2", "feature": "test", "metadata": {"device": "desktop"}},
        ]
        await client.post("/v1/events", json=events)

        response = await client.get("/v1/analytics/breakdown?dimension=device")
        assert response.status_code == 200

        data = response.json()
        assert data["dimension"] == "device"
        assert len(data["breakdown"]) >= 2

    async def test_breakdown_invalid_dimension(self, client):
        """Test that invalid dimension returns 400"""
        response = await client.get("/v1/analytics/breakdown?dimension=invalid")
        assert response.status_code == 400
        assert "plan" in response.json()["detail"].lower() or "device" in response.json()["detail"].lower()


@pytest.mark.asyncio
class TestAnalyticsAuth:
    """Test authentication for analytics endpoints"""

    async def test_analytics_requires_auth(self, client_no_auth):
        """Test that analytics endpoints require authentication"""
        response = await client_no_auth.get("/v1/analytics/usage")
        assert response.status_code == 401

    async def test_analytics_with_valid_auth(self, client):
        """Test that analytics work with valid API key"""
        response = await client.get("/v1/analytics/usage")
        assert response.status_code == 200


@pytest.mark.asyncio
class TestAnalyticsDeterministicOrdering:
    """Test deterministic ordering for tied results"""

    async def test_top_features_deterministic_ordering(self, client):
        """Test that top features with same count have deterministic ordering"""
        # Create events with same count for different features
        events = [
            {"timestamp": datetime.utcnow().isoformat() + "Z", "user_id": "u1", "feature": "feature_z", "metadata": {}},
            {"timestamp": datetime.utcnow().isoformat() + "Z", "user_id": "u2", "feature": "feature_a", "metadata": {}},
            {"timestamp": datetime.utcnow().isoformat() + "Z", "user_id": "u3", "feature": "feature_m", "metadata": {}},
        ]
        await client.post("/v1/events", json=events)

        # Query multiple times
        response1 = await client.get("/v1/analytics/top-features?limit=10")
        response2 = await client.get("/v1/analytics/top-features?limit=10")

        assert response1.status_code == 200
        assert response2.status_code == 200

        data1 = response1.json()
        data2 = response2.json()

        # Should be same order both times (alphabetical by feature for ties)
        assert data1["features"] == data2["features"]
        # Should be alphabetically sorted (all have count=1)
        feature_names = [f["feature"] for f in data1["features"]]
        assert feature_names == sorted(feature_names)

    async def test_breakdown_deterministic_ordering(self, client):
        """Test that breakdown with same count has deterministic ordering"""
        # Create events with same count for different plans
        events = [
            {"timestamp": datetime.utcnow().isoformat() + "Z", "user_id": "u1", "feature": "test", "metadata": {"plan": "enterprise"}},
            {"timestamp": datetime.utcnow().isoformat() + "Z", "user_id": "u2", "feature": "test", "metadata": {"plan": "basic"}},
        ]
        await client.post("/v1/events", json=events)

        # Query multiple times
        response1 = await client.get("/v1/analytics/breakdown?dimension=plan")
        response2 = await client.get("/v1/analytics/breakdown?dimension=plan")

        assert response1.status_code == 200
        assert response2.status_code == 200

        data1 = response1.json()
        data2 = response2.json()

        # Should be same order both times
        assert data1["breakdown"] == data2["breakdown"]

    async def test_day_range_exact_semantics(self, client):
        """Test exact day_range date calculation"""
        from datetime import date, timedelta

        # Test last_7d
        response = await client.get("/v1/analytics/usage?day_range=last_7d")
        assert response.status_code == 200

        data = response.json()
        today = date.today()
        expected_start = today - timedelta(days=7)

        # Verify dates
        assert data["filters"]["start_date"] == expected_start.isoformat()
        assert data["filters"]["end_date"] == today.isoformat()

        # Verify it's 8 days total (inclusive both ends)
        start = date.fromisoformat(data["filters"]["start_date"])
        end = date.fromisoformat(data["filters"]["end_date"])
        days_included = (end - start).days + 1  # +1 because both inclusive
        assert days_included == 8


@pytest.mark.asyncio
class TestAnalyticsEmptyResults:
    """Test empty result behavior"""

    async def test_usage_empty_result(self, client):
        """Test usage with no matching events"""
        response = await client.get("/v1/analytics/usage?feature=nonexistent")
        assert response.status_code == 200

        data = response.json()
        assert data["total_events"] == 0

    async def test_unique_users_empty_result(self, client):
        """Test unique users with no matching events"""
        response = await client.get("/v1/analytics/unique-users?feature=nonexistent")
        assert response.status_code == 200

        data = response.json()
        assert data["unique_users"] == 0

    async def test_top_features_empty_result(self, client):
        """Test top features with no events"""
        response = await client.get("/v1/analytics/top-features")
        assert response.status_code == 200

        data = response.json()
        assert data["features"] == []

    async def test_breakdown_empty_result(self, client):
        """Test breakdown with no events"""
        response = await client.get("/v1/analytics/breakdown?dimension=plan")
        assert response.status_code == 200

        data = response.json()
        assert data["breakdown"] == []
