from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.rate_limit import SlidingWindowRateLimiter


def create_app() -> FastAPI:
    settings = get_settings()

    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        debug=settings.debug,
    )

    application.add_middleware(
        GZipMiddleware,
        minimum_size=500,
    )
    application.add_middleware(
        SlidingWindowRateLimiter,
        enabled=(settings.app_env != "test"),
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(api_router, prefix=settings.api_v1_prefix)

    @application.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        """Root health check for Render / container probes."""
        return {"status": "ok", "service": settings.app_name}

    return application


app = create_app()
