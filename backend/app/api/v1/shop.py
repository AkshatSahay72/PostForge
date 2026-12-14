import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_shop_id
from app.api.v1.schemas import (
    ShopFactCreateRequest,
    ShopFactResponse,
    ShopFactUpdateRequest,
    ShopMemoryResponse,
    ShopProfileResponse,
    ShopProfileUpdate,
)
from app.core.database import get_db
from app.models import Shop
from app.services.shop_memory import (
    add_shop_fact,
    build_compact_history_summary,
    delete_shop_fact,
    list_shop_facts,
    update_shop_fact,
)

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
        last_style_level=getattr(shop, "last_style_level", "designed") or "designed",
        last_text_amount=getattr(shop, "last_text_amount", "normal") or "normal",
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
        last_style_level=getattr(shop, "last_style_level", "designed") or "designed",
        last_text_amount=getattr(shop, "last_text_amount", "normal") or "normal",
    )


@router.get("/facts", response_model=list[ShopFactResponse])
def get_facts(
    status_filter: str | None = Query(default=None, alias="status"),
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
) -> list[ShopFactResponse]:
    rows = list_shop_facts(db, shop_id, status=status_filter)
    return [
        ShopFactResponse(
            id=r.id,
            shop_id=r.shop_id,
            text=r.text,
            category=r.category,
            source=r.source,
            status=r.status,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/facts", response_model=ShopFactResponse, status_code=status.HTTP_201_CREATED)
def create_fact(
    payload: ShopFactCreateRequest,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
) -> ShopFactResponse:
    try:
        r = add_shop_fact(
            db,
            shop_id,
            payload.text,
            category=payload.category,
            source=payload.source,
            status=payload.status,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    return ShopFactResponse(
        id=r.id,
        shop_id=r.shop_id,
        text=r.text,
        category=r.category,
        source=r.source,
        status=r.status,
        created_at=r.created_at,
    )


@router.patch("/facts/{fact_id}", response_model=ShopFactResponse)
def patch_fact(
    fact_id: uuid.UUID,
    payload: ShopFactUpdateRequest,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
) -> ShopFactResponse:
    try:
        r = update_shop_fact(
            db,
            shop_id,
            fact_id,
            text=payload.text,
            status=payload.status,
            category=payload.category,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    if r is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fact not found")
    return ShopFactResponse(
        id=r.id,
        shop_id=r.shop_id,
        text=r.text,
        category=r.category,
        source=r.source,
        status=r.status,
        created_at=r.created_at,
    )


@router.delete("/facts/{fact_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_fact(
    fact_id: uuid.UUID,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
) -> None:
    if not delete_shop_fact(db, shop_id, fact_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fact not found")


@router.get("/memory", response_model=ShopMemoryResponse)
def get_memory(
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
) -> ShopMemoryResponse:
    data = build_compact_history_summary(db, shop_id)
    return ShopMemoryResponse(**data)
