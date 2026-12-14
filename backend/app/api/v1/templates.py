import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_shop_id
from app.api.v1.schemas import TemplateResponse
from app.core.database import get_db
from app.models import Template
from app.renderer.templates import STARTER_TEMPLATES, TEMPLATE_ALIASES

router = APIRouter(prefix="/templates", tags=["templates"])


def _ensure_starter_templates(db: Session) -> None:
    existing_slugs = set(
        db.execute(select(Template.slug).where(Template.shop_id.is_(None))).scalars().all()
    )
    created = False
    for slug, spec in STARTER_TEMPLATES.items():
        if slug not in existing_slugs:
            db.add(
                Template(
                    shop_id=None,
                    slug=spec.slug,
                    name=spec.name,
                    description=spec.description,
                    width=1080,
                    height=1080,
                    zones={k: v.model_dump() for k, v in spec.zones.items()},
                    is_active=True,
                )
            )
            created = True
    if created:
        db.commit()


@router.get("", response_model=list[TemplateResponse])
def list_templates(
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
) -> list[TemplateResponse]:
    _ensure_starter_templates(db)
    stmt = (
        select(Template)
        .where(Template.is_active.is_(True))
        .where(or_(Template.shop_id.is_(None), Template.shop_id == shop_id))
        .order_by(Template.created_at.asc())
    )
    rows = (
        db.execute(stmt)
        .scalars()
        .all()
    )
    # Filter out retired v1 rows if any exist in DB so UI shows the 3 current templates
    rows = [t for t in rows if t.slug not in TEMPLATE_ALIASES]
    return [
        TemplateResponse(
            id=t.id,
            shop_id=t.shop_id,
            slug=t.slug,
            name=t.name,
            description=t.description,
            width=t.width,
            height=t.height,
            zones=t.zones,
        )
        for t in rows
    ]


@router.get("/{template_id}", response_model=TemplateResponse)
def get_template_detail(
    template_id: str,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
) -> TemplateResponse:
    _ensure_starter_templates(db)
    stmt = (
        select(Template)
        .where(Template.is_active.is_(True))
        .where(or_(Template.shop_id.is_(None), Template.shop_id == shop_id))
    )
    try:
        parsed_uuid = uuid.UUID(template_id)
        stmt = stmt.where(Template.id == parsed_uuid)
    except ValueError:
        resolved_slug = TEMPLATE_ALIASES.get(template_id, template_id)
        stmt = stmt.where(Template.slug == resolved_slug)

    tpl = db.execute(stmt).scalar_one_or_none()
    if tpl is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")

    return TemplateResponse(
        id=tpl.id,
        shop_id=tpl.shop_id,
        slug=tpl.slug,
        name=tpl.name,
        description=tpl.description,
        width=tpl.width,
        height=tpl.height,
        zones=tpl.zones,
    )
