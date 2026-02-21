"""Application configuration"""
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables"""

    # Database (using raw aiosqlite, not SQLAlchemy URL)
    DB_PATH: str = "./data/events.db"

    # API Limits
    MAX_BATCH_SIZE: int = 1000
    INGEST_RATE_LIMIT_PER_MIN: int = 10000
    ANALYTICS_RATE_LIMIT_PER_MIN: int = 100

    # Cache
    CACHE_ENABLED: bool = True
    CACHE_TTL_SECONDS: int = 10  # 10 seconds (MVP demo, write-heavy workload, no write invalidation)
    CACHE_MAX_SIZE: int = 1000    # LRU entries

    # Background Worker
    WORKER_ENABLED: bool = True
    WORKER_INTERVAL_SECONDS: int = 10  # Cache maintenance interval (matches TTL for prompt cleanup)

    # Data Retention (for production cleanup jobs)
    PII_RETENTION_DAYS: int = 90
    EVENT_RETENTION_DAYS: int = 365

    # Time handling
    TIMEZONE: str = "UTC"  # All timestamps must be UTC
    MAX_EVENT_AGE_DAYS: int = 30  # Reject events older than this

    # Logging
    LOG_LEVEL: str = "INFO"

    # Authentication (API Key based for MVP)
    API_KEY_HEADER: str = "X-API-Key"
    # Comma-separated API keys with optional scopes
    # Format: "key1:ingest,analytics;key2:analytics"
    API_KEYS: str = "dev-key-12345:ingest,analytics"  # Default dev key

    # Per-key rate limiting
    RATE_LIMIT_ENABLED: bool = True

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
