"""Background worker for cache maintenance"""
import asyncio
import logging
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)


class CacheMaintenanceWorker:
    """
    Background worker that periodically cleans up expired cache entries.

    This prevents memory bloat from expired-but-not-yet-accessed entries.
    For MVP, runs as a background asyncio task. For production, consider
    using a proper job scheduler or external worker service.
    """

    def __init__(self, cache_service):
        self.cache_service = cache_service
        self.interval = settings.WORKER_INTERVAL_SECONDS
        self.enabled = settings.WORKER_ENABLED
        self._task: Optional[asyncio.Task] = None
        self._running = False

    async def start(self):
        """Start the background worker"""
        if not self.enabled:
            logger.info("Cache maintenance worker disabled via config")
            return

        if self._running:
            logger.warning("Cache maintenance worker already running")
            return

        self._running = True
        self._task = asyncio.create_task(self._run())
        logger.info(
            f"Cache maintenance worker started (interval={self.interval}s)",
            extra={"worker": "cache_maintenance", "interval": self.interval}
        )

    async def stop(self):
        """Stop the background worker gracefully"""
        if not self._running:
            return

        self._running = False

        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

        logger.info("Cache maintenance worker stopped", extra={"worker": "cache_maintenance"})

    async def _run(self):
        """Main worker loop"""
        try:
            while self._running:
                try:
                    await asyncio.sleep(self.interval)

                    if not self._running:
                        break

                    # Perform cache maintenance
                    expired_count = await self.cache_service.cleanup_expired()

                    # Log stats periodically
                    stats = await self.cache_service.get_stats()
                    logger.info(
                        "Cache maintenance completed",
                        extra={
                            "worker": "cache_maintenance",
                            "expired_removed": expired_count,
                            "cache_size": stats["size"],
                            "hit_rate": stats["hit_rate_pct"]
                        }
                    )

                except asyncio.CancelledError:
                    break
                except Exception as e:
                    # Log error but keep worker running (graceful degradation)
                    logger.error(
                        f"Error in cache maintenance worker: {e}",
                        exc_info=True,
                        extra={"worker": "cache_maintenance"}
                    )
                    # Continue running despite errors

        except asyncio.CancelledError:
            pass
        finally:
            self._running = False

    def is_running(self) -> bool:
        """Check if worker is running"""
        return self._running
