import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.api.v1.schemas import (
    AdminCreateShopRequest,
    AdminCreateShopResponse,
    ShopUsageSummary,
)
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import hash_password
from app.models import BrandProfile, InviteCode, LLMUsageLog, Shop, User

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.post("/shops", response_model=AdminCreateShopResponse, status_code=status.HTTP_201_CREATED)
def create_shop_and_invite(
    payload: AdminCreateShopRequest,
    db: Session = Depends(get_db),
) -> AdminCreateShopResponse:
    quota = payload.daily_llm_quota if payload.daily_llm_quota is not None else get_settings().default_daily_llm_quota
    shop = Shop(
        name=payload.name,
        business_type=payload.business_type,
        phone=payload.phone,
        address=payload.address,
        tagline=payload.tagline,
        tone=payload.tone,
        languages=list(payload.languages),
        daily_llm_quota=quota,
    )
    db.add(shop)
    db.flush()

    brand = BrandProfile(
        shop_id=shop.id,
        phone=payload.phone,
        address=payload.address,
        tagline=payload.tagline,
        business_type=payload.business_type,
        tone=payload.tone,
        languages=list(payload.languages),
    )
    db.add(brand)

    owner_user_id = None
    if payload.owner_email and payload.owner_password:
        email = payload.owner_email.strip().lower()
        existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
        if existing is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Owner email already exists")
        owner = User(
            shop_id=shop.id,
            email=email,
            password_hash=hash_password(payload.owner_password),
            role="owner",
            is_active=True,
        )
        db.add(owner)
        db.flush()
        owner_user_id = owner.id

    code = f"PF-{secrets.token_urlsafe(8).upper()}"
    invite = InviteCode(
        shop_id=shop.id,
        code=code,
        email=payload.owner_email.strip().lower() if payload.owner_email and not owner_user_id else None,
        used_by_user_id=owner_user_id,
        used_at=datetime.now(timezone.utc) if owner_user_id else None,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=payload.invite_expires_hours),
    )
    db.add(invite)
    db.commit()

    return AdminCreateShopResponse(
        shop_id=shop.id,
        name=shop.name,
        invite_code=code,
        owner_user_id=owner_user_id,
    )


@router.get("/usage", response_model=list[ShopUsageSummary])
def usage_stats(db: Session = Depends(get_db)) -> list[ShopUsageSummary]:
    shops = db.execute(select(Shop)).scalars().all()
    usage_rows = db.execute(
        select(
            LLMUsageLog.shop_id,
            func.count(LLMUsageLog.id),
            func.coalesce(func.sum(LLMUsageLog.total_tokens), 0),
        ).group_by(LLMUsageLog.shop_id)
    ).all()
    usage_map = {row[0]: (int(row[1]), int(row[2])) for row in usage_rows}

    return [
        ShopUsageSummary(
            shop_id=s.id,
            shop_name=s.name,
            daily_llm_quota=s.daily_llm_quota,
            total_calls=usage_map.get(s.id, (0, 0))[0],
            total_tokens=usage_map.get(s.id, (0, 0))[1],
        )
        for s in shops
    ]
