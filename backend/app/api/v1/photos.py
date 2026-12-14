import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_shop_id, get_r2_storage, make_tenant_repo
from app.api.v1.schemas import PhotoResponse
from app.core.config import get_settings
from app.core.database import get_db
from app.models import Photo, Post
from app.renderer.image_utils import PhotoQualityError, preprocess_photo_pipeline
from app.renderer.schemas import CutoutQuality, PhotoProfile
from app.services.bg_removal import try_remove_background
from app.services.photo_insight import (
    analyze_photo_server,
    assess_cutout_quality,
    merge_client_insight,
)
from app.storage.r2 import R2Storage, build_shop_object_key

router = APIRouter(prefix="/photos", tags=["photos"])

ALLOWED_PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}


def _to_photo_response(photo: Photo, storage: R2Storage) -> PhotoResponse:
    return PhotoResponse(
        id=photo.id,
        shop_id=photo.shop_id,
        storage_key=photo.storage_key,
        url=storage.generate_presigned_url(photo.storage_key),
        original_filename=photo.original_filename,
        content_type=photo.content_type,
        size_bytes=photo.size_bytes,
        width=photo.width,
        height=photo.height,
        photo_profile=photo.photo_profile,
        created_at=photo.created_at,
    )


@router.post("", response_model=PhotoResponse, status_code=status.HTTP_201_CREATED)
async def upload_photo(
    file: UploadFile = File(...),
    cutout: UploadFile | None = File(default=None),
    client_profile: str | None = Form(default=None),
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
) -> PhotoResponse:
    settings = get_settings()
    content_type = file.content_type or "application/octet-stream"
    if content_type not in ALLOWED_PHOTO_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported photo file type. Use JPEG, PNG, or WebP.",
        )

    raw_bytes = await file.read()
    try:
        orig_bytes, enhanced_bytes, width, height, final_ctype = preprocess_photo_pipeline(
            raw_bytes,
            max_upload_bytes=settings.max_upload_size_bytes,
            enforce_quality_gate=True,
        )
    except PhotoQualityError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except ValueError as exc:
        code = (
            status.HTTP_413_CONTENT_TOO_LARGE
            if "exceeds max size" in str(exc)
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=code, detail=str(exc)) from exc

    base_name = file.filename or "photo.jpg"
    orig_key = build_shop_object_key(shop_id, "photos", f"orig_{base_name}")
    storage.upload_bytes(orig_key, orig_bytes, content_type=final_ctype)

    key = build_shop_object_key(shop_id, "photos", base_name)
    storage.upload_bytes(key, enhanced_bytes, content_type=final_ctype)

    # Server-side classical analysis (GrabCut/saliency, colors, busyness, empty regions)
    server_profile = analyze_photo_server(enhanced_bytes)
    cutout_quality: CutoutQuality | None = None
    cutout_key: str | None = None

    # Validate optional client-supplied cutout PNG first, otherwise optional server rembg
    if cutout is not None:
        raw_cutout = await cutout.read()
        if len(raw_cutout) <= settings.max_upload_size_bytes:
            cutout_quality = assess_cutout_quality(raw_cutout)
            if cutout_quality.accepted:
                cutout_key = build_shop_object_key(shop_id, "photos", f"cutout_{base_name}.png")
                storage.upload_bytes(cutout_key, raw_cutout, content_type="image/png")

    if cutout_key is None:
        server_cutout = try_remove_background(enhanced_bytes)
        if server_cutout:
            cutout_quality = assess_cutout_quality(server_cutout)
            if cutout_quality.accepted:
                cutout_key = build_shop_object_key(shop_id, "photos", f"cutout_{base_name}.png")
                storage.upload_bytes(cutout_key, server_cutout, content_type="image/png")

    merged_profile = merge_client_insight(server_profile, client_profile, cutout_quality)

    repo = make_tenant_repo(db, Photo, shop_id)
    photo = Photo(
        shop_id=shop_id,
        storage_key=key,
        original_key=orig_key,
        cutout_key=cutout_key,
        original_filename=base_name,
        content_type=final_ctype,
        size_bytes=len(enhanced_bytes),
        width=width,
        height=height,
        photo_profile=merged_profile.model_dump(),
    )
    repo.add(photo)
    db.commit()
    db.refresh(photo)
    return _to_photo_response(photo, storage)


class InsightOverrideRequest(BaseModel):
    category_guess: str


@router.patch("/{photo_id}/insight", response_model=PhotoResponse)
def override_photo_insight(
    photo_id: uuid.UUID,
    payload: InsightOverrideRequest,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
) -> PhotoResponse:
    repo = make_tenant_repo(db, Photo, shop_id)
    photo = repo.get(photo_id)
    if photo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found")

    prof = PhotoProfile.model_validate(photo.photo_profile or {})
    prof.category_guess = payload.category_guess.strip()[:80] or prof.category_guess
    prof.confidence = 1.0
    photo.photo_profile = prof.model_dump()
    db.commit()
    db.refresh(photo)
    return _to_photo_response(photo, storage)


@router.get("", response_model=list[PhotoResponse])
def list_photos(
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
) -> list[PhotoResponse]:
    repo = make_tenant_repo(db, Photo, shop_id)
    photos = repo.list(limit=100, offset=0)
    return [_to_photo_response(p, storage) for p in photos]


@router.delete("/{photo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_photo(
    photo_id: uuid.UUID,
    force: bool = Query(default=False),
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
) -> None:
    repo = make_tenant_repo(db, Photo, shop_id)
    photo = repo.get(photo_id)
    if photo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found")

    if force:
        db.execute(
            delete(Post).where(Post.shop_id == shop_id).where(Post.photo_id == photo_id)
        )

    keys = [k for k in (photo.storage_key, photo.original_key, photo.cutout_key) if k]
    repo.delete(photo_id)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This photo is used in an existing post, so it cannot be deleted.",
        ) from exc
    for k in keys:
        storage.delete_object(k)
