"""Per-API-key rate limiting middleware (token bucket)"""
import time
import logging
from collections import defaultdict
from fastapi import Request, HTTPException, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings

logger = logging.getLogger(__name__)


class TokenBucket:
    """Token bucket for rate limiting"""

    def __init__(self, capacity: int, refill_rate: float):
        self.capacity = capacity
        self.refill_rate = refill_rate  # tokens per second
        self.tokens = capacity
        self.last_refill = time.time()

    def consume(self, tokens: int = 1) -> bool:
        """Try to consume tokens, return True if successful"""
        self._refill()

        if self.tokens >= tokens:
            self.tokens -= tokens
            return True
        return False

    def _refill(self):
        """Refill tokens based on elapsed time"""
        now = time.time()
        elapsed = now - self.last_refill
        new_tokens = elapsed * self.refill_rate

        self.tokens = min(self.capacity, self.tokens + new_tokens)
        self.last_refill = now

    def get_remaining(self) -> int:
        """Get remaining tokens"""
        self._refill()
        return int(self.tokens)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Per-API-key rate limiting middleware using token bucket.

    Rate limits are enforced per API key, not per IP.
    For production, use Redis-based distributed rate limiting.
    """

    def __init__(self, app):
        super().__init__(app)
        # Per-API-key token buckets
        self.buckets: defaultdict[str, TokenBucket] = defaultdict()

    def _get_rate_limit(self, path: str) -> tuple[int, float] | None:
        """Get rate limit capacity and refill rate for path"""
        if not settings.RATE_LIMIT_ENABLED:
            return None

        if path.startswith("/v1/analytics"):
            capacity = settings.ANALYTICS_RATE_LIMIT_PER_MIN
        elif path.startswith("/v1/events"):
            capacity = settings.INGEST_RATE_LIMIT_PER_MIN
        else:
            return None  # No rate limit

        refill_rate = capacity / 60.0  # Convert to per-second
        return capacity, refill_rate

    async def dispatch(self, request: Request, call_next):
        # Skip rate limiting for public endpoints
        if request.url.path in {"/health", "/", "/docs", "/openapi.json", "/redoc"}:
            return await call_next(request)

        # Get rate limit for path
        rate_limit = self._get_rate_limit(request.url.path)
        if rate_limit is None:
            return await call_next(request)

        capacity, refill_rate = rate_limit

        # Get API key from request state (set by AuthMiddleware)
        api_key = getattr(request.state, "api_key", None)
        if not api_key:
            # Fallback to IP-based if no API key (shouldn't happen with AuthMiddleware)
            api_key = request.client.host if request.client else "unknown"

        # Get or create token bucket for this API key
        bucket_key = f"{api_key}:{request.url.path}"

        if bucket_key not in self.buckets:
            self.buckets[bucket_key] = TokenBucket(capacity, refill_rate)

        bucket = self.buckets[bucket_key]

        # Try to consume token
        if not bucket.consume():
            remaining = bucket.get_remaining()
            logger.warning(
                f"Rate limit exceeded for API key on {request.url.path}",
                extra={
                    "api_key_prefix": api_key[:8] + "..." if len(api_key) > 8 else api_key,
                    "path": request.url.path,
                    "limit": capacity
                }
            )
            # Return JSONResponse directly instead of raising HTTPException
            # to avoid ExceptionGroup issues under high concurrency
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"detail": f"Rate limit exceeded. Limit: {capacity}/min. Please try again later."},
                headers={
                    "X-RateLimit-Limit": str(capacity),
                    "X-RateLimit-Remaining": str(remaining),
                    "Retry-After": "60"
                }
            )

        # Add rate limit headers to response
        response = await call_next(request)
        remaining = bucket.get_remaining()
        response.headers["X-RateLimit-Limit"] = str(capacity)
        response.headers["X-RateLimit-Remaining"] = str(remaining)

        return response
