import mimetypes

from fastapi import APIRouter, HTTPException, Response

from app.api.deps import get_r2_storage
from app.api.v1 import admin, auth, brand, photos, posts, presence, shop, templates
from app.storage.r2 import LocalStorage

api_router = APIRouter()


@api_router.get("/health", tags=["health"])
def api_health() -> dict[str, str]:
    """Versioned API liveness check."""
    return {"status": "ok", "api": "v1"}


@api_router.get("/storage/{key:path}", tags=["storage"])
def serve_local_storage(key: str) -> Response:
    """Serve locally stored assets in development when R2 is not configured."""
    storage = get_r2_storage()
    if not isinstance(storage, LocalStorage):
        raise HTTPException(status_code=404, detail="Local storage not enabled")
    try:
        data = storage.download_bytes(key)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="File not found") from exc
    media_type = mimetypes.guess_type(key)[0] or "application/octet-stream"
    return Response(content=data, media_type=media_type)


api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(shop.router)
api_router.include_router(brand.router)
api_router.include_router(templates.router)
api_router.include_router(photos.router)
api_router.include_router(posts.router)
api_router.include_router(presence.router)
