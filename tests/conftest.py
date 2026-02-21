"""Pytest fixtures and configuration"""
import asyncio
import pytest
import pytest_asyncio
import tempfile
import os
from pathlib import Path
from httpx import AsyncClient, ASGITransport
import sys

# Add app to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.main import create_app
from app.database import db
from app.config import settings


# Note: Removed custom event_loop fixture to let pytest-asyncio manage it properly
# Using app factory to create fresh app instance per test for proper isolation


@pytest_asyncio.fixture(scope="function")
async def app(test_db):
    """
    Create fresh FastAPI app for each test.
    Depends on test_db to ensure DB is configured before app routes are accessed.
    Skips lifespan to avoid DB connection conflicts with test_db fixture.
    """
    # Clear any cached analytics results from previous tests
    # The AnalyticsService is a module-level singleton, so cache persists across tests
    from app.routers.analytics import analytics_service
    await analytics_service.cache.clear()

    test_app = create_app(include_lifespan=False)
    yield test_app
    # Clear any dependency overrides
    test_app.dependency_overrides.clear()


@pytest_asyncio.fixture(scope="function")
async def test_db():
    """Create isolated test database for each test"""
    # Force disconnect any existing connection
    if db._connection:
        try:
            await db._connection.close()
        except:
            pass
        db._connection = None

    # Store original path
    original_db_path = db.db_path

    # Create unique temporary database file for this test
    # This ensures complete isolation between tests
    fd, temp_db_path = tempfile.mkstemp(suffix=".db", prefix="test_")
    os.close(fd)  # Close the file descriptor, we just need the path

    try:
        # Configure to use temp database
        settings.DB_PATH = temp_db_path
        db.db_path = temp_db_path

        # Connect to fresh database
        await db.connect()

        # Run migrations to create schema
        migration_file = Path(__file__).parent.parent / "migrations" / "001_init.sql"
        migration_sql = migration_file.read_text()

        # Use executescript for proper SQL parsing
        await db.connection.executescript(migration_sql)

        yield db

    finally:
        # Clean up: force close connection
        if db._connection:
            try:
                await db._connection.close()
            except:
                pass
            db._connection = None

        # Restore original configuration
        settings.DB_PATH = original_db_path
        db.db_path = original_db_path

        # Delete temporary database file
        try:
            if os.path.exists(temp_db_path):
                os.unlink(temp_db_path)
        except:
            pass


@pytest_asyncio.fixture(scope="function")
async def client(app):
    """Create test client with valid API key (app already depends on test_db)"""
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"X-API-Key": "dev-key-12345"}  # Valid key from config
    ) as ac:
        yield ac


@pytest_asyncio.fixture(scope="function")
async def client_no_auth(app):
    """Create test client without API key (app already depends on test_db)"""
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture(scope="function")
async def client_invalid_auth(app):
    """Create test client with invalid API key (app already depends on test_db)"""
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"X-API-Key": "invalid-key"}
    ) as ac:
        yield ac


@pytest.fixture
def sample_event():
    """Sample event payload"""
    from datetime import datetime
    return {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "user_id": "test-user-123",
        "feature": "test_feature",
        "metadata": {
            "plan": "pro",
            "device": "mobile"
        }
    }


@pytest.fixture
def sample_events():
    """Sample batch of events"""
    from datetime import datetime, timedelta
    base_time = datetime.utcnow()

    return [
        {
            "timestamp": (base_time - timedelta(hours=i)).isoformat() + "Z",
            "user_id": f"user-{i % 3}",  # 3 unique users
            "feature": "sidebar_search" if i % 2 == 0 else "export_pdf",
            "metadata": {
                "plan": "pro" if i % 2 == 0 else "free",
                "device": "mobile" if i % 3 == 0 else "desktop"
            }
        }
        for i in range(10)
    ]
