"""API Key authentication middleware"""
import logging
from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings

logger = logging.getLogger(__name__)


class APIKeyAuth:
    """
    Simple API key authentication for MVP.

    API keys are configured via API_KEYS env variable:
    Format: "key1:scope1,scope2;key2:scope3"
    Example: "dev-key:ingest,analytics;readonly-key:analytics"
    """

    def __init__(self):
        self.api_keys = self._parse_api_keys(settings.API_KEYS)

    def _parse_api_keys(self, api_keys_str: str) -> dict[str, set[str]]:
        """Parse API keys string into dict of {key: {scopes}}"""
        keys = {}
        if not api_keys_str:
            return keys

        for entry in api_keys_str.split(";"):
            entry = entry.strip()
            if not entry:
                continue

            if ":" in entry:
                key, scopes_str = entry.split(":", 1)
                scopes = set(s.strip() for s in scopes_str.split(","))
            else:
                key = entry
                scopes = set()

            keys[key] = scopes

        return keys

    def verify_key(self, api_key: str, required_scope: str | None = None) -> bool:
        """
        Verify API key and optional scope.

        Args:
            api_key: The API key to verify
            required_scope: Required scope (e.g., "ingest", "analytics")

        Returns:
            True if valid, False otherwise
        """
        if api_key not in self.api_keys:
            return False

        if required_scope is None:
            return True

        scopes = self.api_keys[api_key]
        return required_scope in scopes

    def get_api_key_scopes(self, api_key: str) -> set[str]:
        """Get scopes for an API key"""
        return self.api_keys.get(api_key, set())


# Global auth instance
auth = APIKeyAuth()


class AuthMiddleware(BaseHTTPMiddleware):
    """
    Middleware for API key authentication.

    Protected endpoints require X-API-Key header.
    """

    # Endpoints that don't require authentication
    PUBLIC_PATHS = {"/health", "/health/live", "/health/ready", "/", "/docs", "/openapi.json", "/redoc"}

    async def dispatch(self, request: Request, call_next):
        # Skip auth for public endpoints
        if request.url.path in self.PUBLIC_PATHS:
            return await call_next(request)

        # Skip auth for OPTIONS requests (CORS preflight)
        if request.method == "OPTIONS":
            return await call_next(request)

        # Get API key from header
        api_key = request.headers.get(settings.API_KEY_HEADER)

        if not api_key:
            logger.warning(f"Missing API key for {request.url.path}")
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"detail": f"Missing {settings.API_KEY_HEADER} header"}
            )

        # Verify API key
        if not auth.verify_key(api_key):
            logger.warning(f"Invalid API key for {request.url.path}")
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"detail": "Invalid API key"}
            )

        # Check scope for specific endpoints
        required_scope = None
        if request.url.path.startswith("/v1/events"):
            required_scope = "ingest"
        elif request.url.path.startswith("/v1/analytics"):
            required_scope = "analytics"

        if required_scope and not auth.verify_key(api_key, required_scope):
            logger.warning(
                f"API key lacks required scope '{required_scope}' for {request.url.path}"
            )
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": f"API key does not have '{required_scope}' permission"}
            )

        # Store API key in request state for rate limiting
        request.state.api_key = api_key

        return await call_next(request)
