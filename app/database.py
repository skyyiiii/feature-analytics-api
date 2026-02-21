"""Database connection and lifecycle management"""
import aiosqlite
from pathlib import Path
from app.config import settings


class Database:
    """Async SQLite database connection manager"""

    def __init__(self):
        self.db_path = settings.DB_PATH
        self._connection: aiosqlite.Connection | None = None

    async def connect(self):
        """Establish database connection"""
        # Ensure directory exists
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        self._connection = await aiosqlite.connect(
            self.db_path,
            isolation_level=None  # Autocommit mode
        )
        self._connection.row_factory = aiosqlite.Row

        # Enable WAL mode and optimize for concurrent access
        await self._connection.execute("PRAGMA journal_mode=WAL")
        await self._connection.execute("PRAGMA synchronous=NORMAL")
        await self._connection.execute("PRAGMA cache_size=-64000")
        await self._connection.execute("PRAGMA temp_store=MEMORY")

    async def disconnect(self):
        """Close database connection"""
        if self._connection:
            await self._connection.close()
            self._connection = None

    @property
    def connection(self) -> aiosqlite.Connection:
        """Get current database connection"""
        if not self._connection:
            raise RuntimeError("Database not connected")
        return self._connection

    async def execute(self, query: str, params: tuple = ()):
        """Execute a single query"""
        async with self.connection.execute(query, params) as cursor:
            await self.connection.commit()
            return cursor

    async def executemany(self, query: str, params_list: list[tuple]):
        """Execute batch query"""
        await self.connection.executemany(query, params_list)
        await self.connection.commit()

    async def fetch_one(self, query: str, params: tuple = ()):
        """Fetch single row"""
        async with self.connection.execute(query, params) as cursor:
            return await cursor.fetchone()

    async def fetch_all(self, query: str, params: tuple = ()):
        """Fetch all rows"""
        async with self.connection.execute(query, params) as cursor:
            return await cursor.fetchall()


# Global database instance
db = Database()
