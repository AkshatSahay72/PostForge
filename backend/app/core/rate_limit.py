import time
from collections import defaultdict, deque

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware


class SlidingWindowRateLimiter(BaseHTTPMiddleware):
    """Lightweight in-memory sliding-window rate limiter per client IP."""

    def __init__(
        self,
        app,
        *,
        default_limit: int = 120,
        auth_limit: int = 20,
        window_seconds: int = 60,
        enabled: bool = True,
    ) -> None:
        super().__init__(app)
        self.default_limit = default_limit
        self.auth_limit = auth_limit
        self.window_seconds = window_seconds
        self.enabled = enabled
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next) -> Response:
        if not self.enabled or request.url.path in ("/health", "/api/v1/health"):
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"
        is_auth = request.url.path.startswith("/api/v1/auth/")
        bucket_key = f"{client_ip}:{'auth' if is_auth else 'api'}"
        limit = self.auth_limit if is_auth else self.default_limit

        now = time.monotonic()
        cutoff = now - self.window_seconds
        q = self._hits[bucket_key]
        while q and q[0] < cutoff:
            q.popleft()

        if len(q) >= limit:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please slow down and try again shortly."},
            )

        q.append(now)
        return await call_next(request)
