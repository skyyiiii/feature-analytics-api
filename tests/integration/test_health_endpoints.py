"""Integration tests for health endpoints"""
import pytest


@pytest.mark.asyncio
class TestHealthEndpoints:
    """Tests for health check endpoints"""

    async def test_health_live(self, client):
        """Test liveness endpoint"""
        response = await client.get("/health/live")
        assert response.status_code == 200

        data = response.json()
        assert data["status"] == "ok"

    async def test_health_ready(self, client):
        """Test readiness endpoint with all checks"""
        response = await client.get("/health/ready")
        assert response.status_code == 200

        data = response.json()
        assert data["status"] == "ok"
        assert "checks" in data

        # Check that all components are reporting
        checks = data["checks"]
        assert "db" in checks
        assert "cache" in checks
        assert "worker" in checks

        # DB and cache should be ok in tests
        assert checks["db"] == "ok"
        assert checks["cache"] == "ok"

    async def test_health_backward_compat(self, client):
        """Test that existing /health endpoint still works"""
        response = await client.get("/health")
        assert response.status_code == 200

        data = response.json()
        assert data["status"] == "healthy"
        assert data["database"] == "connected"
