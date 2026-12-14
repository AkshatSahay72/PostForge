import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_shop_id, get_r2_storage
from app.api.v1.schemas import BrandProfileResponse, BrandProfileUpdate, LogoUploadResponse
from app.core.config import get_settings
from app.core.database import get_db
from app.models import BrandProfile
from app.renderer.colors import compute_on_color
from app.services.color_extraction import extract_logo_colors
from app.storage.r2 import R2Storage, build_shop_object_key

router = APIRouter(prefix="/brand", tags=["brand"])

ALLOWED_LOGO_TYPES = {"image/png", "image/jpeg", "image/webp"}


def _get_or_create_brand(db: Session, shop_id: uuid.UUID) -> BrandProfile:
    brand = db.execute(
        select(BrandProfile).where(BrandProfile.shop_id == shop_id)
    ).scalar_one_or_none()
    if brand is None:
        brand = BrandProfile(shop_id=shop_id)
        db.add(brand)
        db.flush()
    return brand


def _to_brand_response(brand: BrandProfile, storage: R2Storage) -> BrandProfileResponse:
    logo_url = storage.generate_presigned_url(brand.logo_key) if brand.logo_key else None
    return BrandProfileResponse(
        shop_id=brand.shop_id,
        logo_key=brand.logo_key,
        logo_url=logo_url,
        primary_color=brand.primary_color,
        secondary_color=brand.secondary_color,
        accent_color=brand.accent_color,
        on_primary=brand.on_primary,
        on_secondary=brand.on_secondary,
        font_choice=brand.font_choice,
        languages=list(brand.languages),
        phone=brand.phone,
        address=brand.address,
        tagline=brand.tagline,
        business_type=brand.business_type,
        what_we_sell=brand.what_we_sell or ("" if brand.business_type == "retail" else brand.business_type),
        city=brand.city,
        tone=brand.tone,
    )


@router.get("", response_model=BrandProfileResponse)
def get_brand(
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
) -> BrandProfileResponse:
    brand = _get_or_create_brand(db, shop_id)
    db.commit()
    return _to_brand_response(brand, storage)


@router.patch("", response_model=BrandProfileResponse)
def update_brand(
    payload: BrandProfileUpdate,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
) -> BrandProfileResponse:
    brand = _get_or_create_brand(db, shop_id)
    updates = payload.model_dump(exclude_unset=True)
    if "what_we_sell" in updates and "business_type" not in updates and updates["what_we_sell"]:
        updates["business_type"] = updates["what_we_sell"][:120]
    elif "business_type" in updates and "what_we_sell" not in updates and updates["business_type"]:
        updates["what_we_sell"] = updates["business_type"]
    for field, value in updates.items():
        setattr(brand, field, value)

    if "primary_color" in updates:
        brand.on_primary = compute_on_color(brand.primary_color)
    if "secondary_color" in updates:
        brand.on_secondary = compute_on_color(brand.secondary_color)

    db.commit()
    db.refresh(brand)
    return _to_brand_response(brand, storage)


@router.post("/logo", response_model=LogoUploadResponse)
async def upload_logo(
    file: UploadFile = File(...),
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
) -> LogoUploadResponse:
    settings = get_settings()
    content_type = file.content_type or "application/octet-stream"
    if content_type not in ALLOWED_LOGO_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported logo file type. Use PNG, JPEG, or WebP.",
        )

    raw_bytes = await file.read()
    if len(raw_bytes) > settings.max_upload_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Logo file exceeds 10 MB limit",
        )

    try:
        extracted = extract_logo_colors(raw_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    key = build_shop_object_key(shop_id, "logos", file.filename or "logo.png")
    storage.upload_bytes(key, raw_bytes, content_type=content_type)

    brand = _get_or_create_brand(db, shop_id)
    brand.logo_key = key
    brand.primary_color = extracted.primary_color
    brand.secondary_color = extracted.secondary_color
    brand.accent_color = extracted.accent_color
    brand.on_primary = extracted.on_primary
    brand.on_secondary = extracted.on_secondary
    db.commit()

    return LogoUploadResponse(
        logo_key=key,
        logo_url=storage.generate_presigned_url(key),
        primary_color=extracted.primary_color,
        secondary_color=extracted.secondary_color,
        accent_color=extracted.accent_color,
        on_primary=extracted.on_primary,
        on_secondary=extracted.on_secondary,
    )
