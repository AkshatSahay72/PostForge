from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.rate_limit import SlidingWindowRateLimiter


def test_rate_limiter_blocks_excess_requests() -> None:
    mini_app = FastAPI()
    mini_app.add_middleware(SlidingWindowRateLimiter, default_limit=3, auth_limit=2, window_seconds=60, enabled=True)

    @mini_app.get("/health")
    def health():
        return {"status": "ok"}

    @mini_app.get("/api/v1/ping")
    def ping():
        return {"ok": True}

    @mini_app.post("/api/v1/auth/login")
    def login():
        return {"ok": True}

    with TestClient(mini_app) as client:
        for _ in range(3):
            assert client.get("/api/v1/ping").status_code == 200
        assert client.get("/api/v1/ping").status_code == 429

        # Health endpoint is exempt
        assert client.get("/health").status_code == 200

        # Auth endpoints have tighter limit
        assert client.post("/api/v1/auth/login").status_code == 200
        assert client.post("/api/v1/auth/login").status_code == 200
        assert client.post("/api/v1/auth/login").status_code == 429
