"""Simple in-memory cache with TTL"""
import asyncio
import logging
import time
from typing import Any
from collections import OrderedDict

from app.config import settings

logger = logging.getLogger(__name__)


class CacheService:
    """
    Simple in-memory LRU cache with TTL.

    For production, replace with Redis or similar distributed cache.

    Features:
    - TTL-based expiration
    - LRU eviction when at capacity
    - Thread-safe async access
    - Hit/miss/eviction metrics
    """

    def __init__(self):
        self._cache: OrderedDict[str, tuple[Any, float]] = OrderedDict()
        self._max_size = settings.CACHE_MAX_SIZE
        self._ttl = settings.CACHE_TTL_SECONDS
        self._lock = asyncio.Lock()

        # Observability metrics
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._expirations = 0

    async def get(self, key: str) -> Any | None:
        """Get value from cache if not expired"""
        async with self._lock:
            if key not in self._cache:
                self._misses += 1
                logger.debug(f"Cache miss: {key}")
                return None

            value, expiry = self._cache[key]

            # Check expiration
            if time.time() > expiry:
                del self._cache[key]
                self._expirations += 1
                self._misses += 1
                logger.debug(f"Cache expired: {key}")
                return None

            # Move to end (LRU)
            self._cache.move_to_end(key)
            self._hits += 1
            logger.debug(f"Cache hit: {key}")
            return value

    async def set(self, key: str, value: Any) -> None:
        """Set value in cache with TTL"""
        async with self._lock:
            # Evict oldest if at capacity
            if len(self._cache) >= self._max_size and key not in self._cache:
                oldest_key = next(iter(self._cache))
                del self._cache[oldest_key]
                self._evictions += 1
                logger.debug(f"Cache evicted (LRU): {oldest_key}")

            # Set with expiry
            expiry = time.time() + self._ttl
            self._cache[key] = (value, expiry)
            self._cache.move_to_end(key)
            logger.debug(f"Cache set: {key}")

    async def clear(self) -> None:
        """Clear all cache entries"""
        async with self._lock:
            self._cache.clear()
            logger.info("Cache cleared")

    async def invalidate_pattern(self, pattern: str) -> None:
        """Invalidate all keys matching pattern (simple prefix match)"""
        async with self._lock:
            keys_to_delete = [k for k in self._cache.keys() if k.startswith(pattern)]
            for key in keys_to_delete:
                del self._cache[key]
            logger.info(f"Invalidated {len(keys_to_delete)} cache entries matching: {pattern}")

    async def get_stats(self) -> dict[str, Any]:
        """Get cache statistics"""
        async with self._lock:
            total_requests = self._hits + self._misses
            hit_rate = (self._hits / total_requests * 100) if total_requests > 0 else 0

            return {
                "size": len(self._cache),
                "max_size": self._max_size,
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate_pct": round(hit_rate, 2),
                "evictions": self._evictions,
                "expirations": self._expirations,
                "ttl_seconds": self._ttl
            }

    async def cleanup_expired(self) -> int:
        """Remove expired entries from cache. Returns count of removed entries."""
        async with self._lock:
            now = time.time()
            expired_keys = [k for k, (_, expiry) in self._cache.items() if now > expiry]

            for key in expired_keys:
                del self._cache[key]
                self._expirations += 1

            if expired_keys:
                logger.info(f"Cache maintenance: removed {len(expired_keys)} expired entries")

            return len(expired_keys)
