import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_shop_id
from app.api.v1.schemas import ShopProfileResponse, ShopProfileUpdate
from app.core.database import get_db
from app.models import Shop

router = APIRouter(prefix="/shop", tags=["shop"])


@router.get("", response_model=ShopProfileResponse)
def get_shop_profile(
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
) -> ShopProfileResponse:
    shop = db.get(Shop, shop_id)
    if shop is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shop not found")
    return ShopProfileResponse(
        id=shop.id,
        name=shop.name,
        business_type=shop.business_type,
        phone=shop.phone,
        address=shop.address,
        tagline=shop.tagline,
        tone=shop.tone,
        languages=list(shop.languages),
        daily_llm_quota=shop.daily_llm_quota,
    )


@router.patch("", response_model=ShopProfileResponse)
def update_shop_profile(
    payload: ShopProfileUpdate,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
) -> ShopProfileResponse:
    shop = db.get(Shop, shop_id)
    if shop is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shop not found")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(shop, field, value)

    db.commit()
    db.refresh(shop)
    return ShopProfileResponse(
        id=shop.id,
        name=shop.name,
        business_type=shop.business_type,
        phone=shop.phone,
        address=shop.address,
        tagline=shop.tagline,
        tone=shop.tone,
        languages=list(shop.languages),
        daily_llm_quota=shop.daily_llm_quota,
    )
