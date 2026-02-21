"""Integration tests for events API"""
import pytest
from datetime import datetime, timedelta


@pytest.mark.asyncio
class TestEventsAPI:
    """Integration tests for /v1/events endpoint"""

    async def test_health_check_no_auth(self, client_no_auth):
        """Test health check endpoint doesn't require auth"""
        response = await client_no_auth.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"

    async def test_ingest_single_event_success(self, client, sample_event):
        """Test ingesting a single event returns 201"""
        response = await client.post("/v1/events", json=sample_event)
        assert response.status_code == 201

        data = response.json()
        assert data["accepted"] == 1
        assert data["rejected"] == 0
        assert len(data["results"]) == 1
        assert data["results"][0]["status"] == "accepted"
        assert data["results"][0]["index"] == 0

    async def test_ingest_batch_events_success(self, client, sample_events):
        """Test ingesting batch of events returns 200"""
        response = await client.post("/v1/events", json=sample_events)
        assert response.status_code == 200  # Batch returns 200, not 201

        data = response.json()
        assert data["accepted"] == len(sample_events)
        assert data["rejected"] == 0
        assert len(data["results"]) == len(sample_events)

        # Verify all accepted
        for result in data["results"]:
            assert result["status"] == "accepted"

    async def test_ingest_invalid_timestamp_format(self, client):
        """Test ingesting event with invalid timestamp format"""
        invalid_event = {
            "timestamp": "not-a-timestamp",
            "user_id": "user-123",
            "feature": "test",
            "metadata": {}
        }

        response = await client.post("/v1/events", json=invalid_event)
        assert response.status_code == 422  # Pydantic validation error

    async def test_ingest_future_timestamp(self, client):
        """Test ingesting event with future timestamp"""
        future_event = {
            "timestamp": (datetime.utcnow() + timedelta(hours=1)).isoformat() + "Z",
            "user_id": "user-123",
            "feature": "test",
            "metadata": {}
        }

        response = await client.post("/v1/events", json=future_event)
        assert response.status_code == 422
        # Error message is now a string, not array
        assert "future" in response.json()["detail"].lower()

    async def test_ingest_old_timestamp(self, client):
        """Test ingesting event with very old timestamp"""
        old_event = {
            "timestamp": (datetime.utcnow() - timedelta(days=60)).isoformat() + "Z",
            "user_id": "user-123",
            "feature": "test",
            "metadata": {}
        }

        response = await client.post("/v1/events", json=old_event)
        assert response.status_code == 422
        # Error message is now a string, not array
        assert "too old" in response.json()["detail"].lower()

    async def test_batch_size_limit_exceeded(self, client, sample_event):
        """Test batch size limit enforcement"""
        from app.config import settings

        # Create batch exceeding limit
        large_batch = [sample_event.copy() for _ in range(settings.MAX_BATCH_SIZE + 1)]

        response = await client.post("/v1/events", json=large_batch)
        assert response.status_code == 400
        assert "exceeds maximum" in response.json()["detail"].lower()

    async def test_user_id_is_hashed(self, client, sample_event, test_db):
        """Test that user_id is hashed before storage, not stored raw"""
        import hashlib

        response = await client.post("/v1/events", json=sample_event)
        assert response.status_code == 201

        # Verify in database
        event_row = await test_db.fetch_one("SELECT user_id_hash FROM events")

        # Calculate expected hash
        expected_hash = hashlib.sha256(sample_event["user_id"].encode()).hexdigest()

        assert event_row["user_id_hash"] == expected_hash
        assert event_row["user_id_hash"] != sample_event["user_id"]

    async def test_received_at_is_stored(self, client, sample_event, test_db):
        """Test that received_at timestamp is stored"""
        before = datetime.utcnow()
        response = await client.post("/v1/events", json=sample_event)
        after = datetime.utcnow()

        assert response.status_code == 201

        # Verify received_at is in database
        event_row = await test_db.fetch_one("SELECT received_at, timestamp FROM events")

        assert event_row["received_at"] is not None
        assert event_row["timestamp"] is not None

        # received_at should be server time (roughly now)
        received_at = datetime.fromisoformat(event_row["received_at"].replace("Z", ""))
        assert before <= received_at <= after

    async def test_metadata_extraction(self, client, sample_event, test_db):
        """Test that plan and device are extracted from metadata"""
        response = await client.post("/v1/events", json=sample_event)
        assert response.status_code == 201

        # Verify extracted fields
        event_row = await test_db.fetch_one("SELECT plan, device, metadata_json FROM events")
        assert event_row["plan"] == sample_event["metadata"]["plan"]
        assert event_row["device"] == sample_event["metadata"]["device"]

        # Verify full metadata is stored as JSON
        import json
        metadata = json.loads(event_row["metadata_json"])
        assert metadata == sample_event["metadata"]

    async def test_event_persistence_complete(self, client, sample_event, test_db):
        """Test that all fields are persisted correctly"""
        response = await client.post("/v1/events", json=sample_event)
        assert response.status_code == 201

        # Verify all fields
        event_row = await test_db.fetch_one("SELECT * FROM events")
        assert event_row["feature"] == sample_event["feature"]
        assert event_row["plan"] == sample_event["metadata"]["plan"]
        assert event_row["device"] == sample_event["metadata"]["device"]
        assert event_row["timestamp"] is not None
        assert event_row["received_at"] is not None
        assert event_row["user_id_hash"] is not None
        assert event_row["metadata_json"] is not None
        assert event_row["created_at"] is not None


@pytest.mark.asyncio
class TestEventsAPIPartialValidation:
    """Test partial validation for batch ingestion"""

    async def test_mixed_batch_returns_200_with_per_item_results(self, client, sample_event):
        """Test that batch with both valid and invalid items returns 200"""
        valid_event = sample_event.copy()
        invalid_event_future = sample_event.copy()
        invalid_event_future["timestamp"] = (datetime.utcnow() + timedelta(hours=1)).isoformat() + "Z"
        invalid_event_missing_field = {"timestamp": valid_event["timestamp"], "user_id": "user-1"}  # Missing feature

        batch = [valid_event, invalid_event_future, invalid_event_missing_field]

        response = await client.post("/v1/events", json=batch)

        # Should return 200, not 422
        assert response.status_code == 200

        data = response.json()
        assert data["accepted"] == 1  # Only first event valid
        assert data["rejected"] == 2  # Two invalid
        assert len(data["results"]) == 3

        # Check individual results
        assert data["results"][0]["index"] == 0
        assert data["results"][0]["status"] == "accepted"

        assert data["results"][1]["index"] == 1
        assert data["results"][1]["status"] == "rejected"
        assert "future" in data["results"][1]["error"].lower() or "timestamp" in data["results"][1]["error"].lower()

        assert data["results"][2]["index"] == 2
        assert data["results"][2]["status"] == "rejected"
        assert "feature" in data["results"][2]["error"].lower()

    async def test_mixed_batch_persists_only_valid_items(self, client, sample_event, test_db):
        """Test that only valid items from mixed batch are persisted"""
        valid_event1 = sample_event.copy()
        valid_event2 = sample_event.copy()
        valid_event2["user_id"] = "user-999"
        invalid_event = sample_event.copy()
        invalid_event["feature"] = "invalid feature!"  # Invalid pattern

        batch = [valid_event1, invalid_event, valid_event2]

        response = await client.post("/v1/events", json=batch)
        assert response.status_code == 200

        data = response.json()
        assert data["accepted"] == 2
        assert data["rejected"] == 1

        # Verify only 2 events in database
        count_row = await test_db.fetch_one("SELECT COUNT(*) as count FROM events")
        assert count_row["count"] == 2

        # Verify the correct events were persisted
        events = await test_db.fetch_all("SELECT feature FROM events ORDER BY id")
        assert len(events) == 2
        assert all(e["feature"] == sample_event["feature"] for e in events)

    async def test_batch_with_missing_required_field_does_not_422(self, client):
        """Test that batch with item missing required field doesn't fail entire batch"""
        valid_event = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "user_id": "user-1",
            "feature": "test_feature",
            "metadata": {}
        }
        invalid_event = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "user_id": "user-2"
            # Missing 'feature' field
        }

        batch = [valid_event, invalid_event]

        response = await client.post("/v1/events", json=batch)

        # Should return 200, not 422
        assert response.status_code == 200

        data = response.json()
        assert data["accepted"] == 1
        assert data["rejected"] == 1
        assert data["results"][0]["status"] == "accepted"
        assert data["results"][1]["status"] == "rejected"
        assert "feature" in data["results"][1]["error"].lower()

    async def test_all_invalid_batch_returns_200_with_all_rejected(self, client):
        """Test that batch with all invalid items returns 200 with all rejected"""
        invalid_events = [
            {"timestamp": (datetime.utcnow() + timedelta(hours=1)).isoformat() + "Z", "user_id": "u1", "feature": "f1", "metadata": {}},
            {"timestamp": (datetime.utcnow() + timedelta(hours=2)).isoformat() + "Z", "user_id": "u2", "feature": "f2", "metadata": {}},
        ]

        response = await client.post("/v1/events", json=invalid_events)

        assert response.status_code == 200
        data = response.json()
        assert data["accepted"] == 0
        assert data["rejected"] == 2
        assert all(r["status"] == "rejected" for r in data["results"])

    async def test_malformed_top_level_payload_returns_400(self, client):
        """Test that malformed top-level payload returns 400"""
        # Not an object or array - a string
        response = await client.post(
            "/v1/events",
            content='"invalid"',
            headers={"Content-Type": "application/json", "X-API-Key": "dev-key-12345"}
        )
        assert response.status_code == 400
        assert "must be" in response.json()["detail"].lower() or "object" in response.json()["detail"].lower()

    async def test_malformed_json_returns_400(self, client):
        """Test that malformed JSON returns 400"""
        response = await client.post(
            "/v1/events",
            content='{"invalid json',
            headers={"Content-Type": "application/json", "X-API-Key": "dev-key-12345"}
        )
        assert response.status_code == 400
        assert "json" in response.json()["detail"].lower()

    async def test_single_invalid_event_returns_422(self, client):
        """Test that single invalid event returns 422"""
        invalid_event = {
            "timestamp": (datetime.utcnow() + timedelta(hours=1)).isoformat() + "Z",
            "user_id": "user-1",
            "feature": "test",
            "metadata": {}
        }

        response = await client.post("/v1/events", json=invalid_event)
        assert response.status_code == 422
        assert "timestamp" in response.json()["detail"].lower() or "future" in response.json()["detail"].lower()

    async def test_single_valid_event_still_returns_201(self, client, sample_event):
        """Test that single valid event still returns 201"""
        response = await client.post("/v1/events", json=sample_event)
        assert response.status_code == 201
        data = response.json()
        assert data["accepted"] == 1
        assert data["rejected"] == 0


@pytest.mark.asyncio
class TestEventsAPIAuth:
    """Test authentication for events API"""

    async def test_missing_api_key(self, client_no_auth, sample_event):
        """Test that requests without API key are rejected"""
        response = await client_no_auth.post("/v1/events", json=sample_event)
        assert response.status_code == 401
        assert "X-API-Key" in response.json()["detail"]

    async def test_invalid_api_key(self, client_invalid_auth, sample_event):
        """Test that requests with invalid API key are rejected"""
        response = await client_invalid_auth.post("/v1/events", json=sample_event)
        assert response.status_code == 401
        assert "Invalid API key" in response.json()["detail"]

    async def test_valid_api_key(self, client, sample_event):
        """Test that requests with valid API key succeed"""
        response = await client.post("/v1/events", json=sample_event)
        assert response.status_code == 201


@pytest.mark.asyncio
class TestEventsAPIRateLimiting:
    """Test rate limiting for events API"""

    async def test_rate_limit_headers_present(self, client, sample_event):
        """Test that rate limit headers are included in response"""
        response = await client.post("/v1/events", json=sample_event)
        assert response.status_code == 201

        # Check rate limit headers
        assert "X-RateLimit-Limit" in response.headers
        assert "X-RateLimit-Remaining" in response.headers

        limit = int(response.headers["X-RateLimit-Limit"])
        remaining = int(response.headers["X-RateLimit-Remaining"])

        assert limit > 0
        assert remaining >= 0

    async def test_request_id_header(self, client, sample_event):
        """Test that request ID is included in response"""
        response = await client.post("/v1/events", json=sample_event)
        assert "X-Request-ID" in response.headers

    async def test_custom_request_id_preserved(self, test_db, sample_event):
        """Test that custom X-Request-ID header is preserved"""
        from httpx import AsyncClient, ASGITransport
        from app.main import app

        custom_request_id = "custom-test-id-123"

        transport = ASGITransport(app=app)
        async with AsyncClient(
            transport=transport,
            base_url="http://test",
            headers={
                "X-API-Key": "dev-key-12345",
                "X-Request-ID": custom_request_id
            }
        ) as client:
            response = await client.post("/v1/events", json=sample_event)
            assert response.headers["X-Request-ID"] == custom_request_id
