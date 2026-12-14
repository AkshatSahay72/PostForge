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
        what_we_sell=shop.what_we_sell or ("" if shop.business_type == "retail" else shop.business_type),
        city=shop.city,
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

    updates = payload.model_dump(exclude_unset=True)
    if "what_we_sell" in updates and "business_type" not in updates and updates["what_we_sell"]:
        updates["business_type"] = updates["what_we_sell"][:120]
    elif "business_type" in updates and "what_we_sell" not in updates and updates["business_type"]:
        updates["what_we_sell"] = updates["business_type"]
    for field, value in updates.items():
        setattr(shop, field, value)

    db.commit()
    db.refresh(shop)
    return ShopProfileResponse(
        id=shop.id,
        name=shop.name,
        business_type=shop.business_type,
        what_we_sell=shop.what_we_sell or ("" if shop.business_type == "retail" else shop.business_type),
        city=shop.city,
        phone=shop.phone,
        address=shop.address,
        tagline=shop.tagline,
        tone=shop.tone,
        languages=list(shop.languages),
        daily_llm_quota=shop.daily_llm_quota,
    )
