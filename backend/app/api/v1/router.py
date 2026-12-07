from fastapi import APIRouter

from app.api.v1 import admin, auth, brand, photos, posts, shop, templates

api_router = APIRouter()


@api_router.get("/health", tags=["health"])
def api_health() -> dict[str, str]:
    """Versioned API liveness check."""
    return {"status": "ok", "api": "v1"}


api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(shop.router)
api_router.include_router(brand.router)
api_router.include_router(templates.router)
api_router.include_router(photos.router)
api_router.include_router(posts.router)
