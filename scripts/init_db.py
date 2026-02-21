#!/usr/bin/env python3
"""Initialize database schema"""
import asyncio
import logging
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.database import db

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def init_database():
    """Run database migrations"""
    try:
        await db.connect()
        logger.info("Database connected")

        # Read migration SQL
        migration_file = Path(__file__).parent.parent / "migrations" / "001_init.sql"

        if not migration_file.exists():
            logger.error(f"Migration file not found: {migration_file}")
            return False

        logger.info(f"Running migration: {migration_file}")
        migration_sql = migration_file.read_text()

        # Execute migration using executescript for proper SQL parsing
        await db.connection.executescript(migration_sql)
        logger.info("Database migration completed successfully")

        # Verify tables exist
        tables = await db.fetch_all(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
        logger.info(f"Tables created: {[t['name'] for t in tables]}")

        await db.disconnect()
        return True

    except Exception as e:
        logger.error(f"Database migration failed: {e}")
        await db.disconnect()
        return False


if __name__ == "__main__":
    success = asyncio.run(init_database())
    sys.exit(0 if success else 1)
