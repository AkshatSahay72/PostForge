import io
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from PIL import Image
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_shop_id, get_llm_provider, get_r2_storage, make_tenant_repo
from app.api.v1.brand import _get_or_create_brand
from app.api.v1.schemas import PostCreateRequest, PostResponse
from app.api.v1.templates import _ensure_starter_templates
from app.core.database import get_db
from app.llm.base import LLMProvider, LLMRateLimitError
from app.models import Photo, Post, PostVersion, Shop, Template
from app.renderer.engine import render
from app.renderer.schemas import AspectRatio, RenderConfig
from app.services.post_generation import (
    QuotaExceededError,
    brand_model_to_spec,
    generate_layout_and_captions,
    template_model_to_spec,
)
from app.storage.r2 import R2Storage, build_shop_object_key

router = APIRouter(prefix="/posts", tags=["posts"])


def _get_version(db: Session, shop_id: uuid.UUID, post_id: uuid.UUID, version_num: int) -> PostVersion | None:
    return db.execute(
        select(PostVersion)
        .where(PostVersion.shop_id == shop_id)
        .where(PostVersion.post_id == post_id)
        .where(PostVersion.version_number == version_num)
    ).scalar_one_or_none()


def _to_post_response(
    post: Post,
    version: PostVersion,
    storage: R2Storage,
    *,
    used_fallback: bool = False,
) -> PostResponse:
    return PostResponse(
        id=post.id,
        shop_id=post.shop_id,
        photo_id=post.photo_id,
        template_id=post.template_id,
        status=post.status,
        description=post.description,
        captions=list(post.captions),
        current_version=post.current_version,
        revision_count=post.revision_count,
        preview_url=storage.generate_presigned_url(version.rendered_image_key)
        if version.rendered_image_key
        else "",
        config_json=version.config_json,
        warnings=list(version.warnings),
        used_fallback=used_fallback,
        created_at=post.created_at,
        updated_at=post.updated_at,
    )


def _render_and_store_preview(
    storage: R2Storage,
    shop_id: uuid.UUID,
    shop: Shop,
    brand,
    template_model: Template,
    photo_model: Photo,
    config: RenderConfig,
) -> tuple[str, list[dict]]:
    photo_bytes = storage.download_bytes(photo_model.storage_key)
    logo_bytes = storage.download_bytes(brand.logo_key) if brand.logo_key else None
    result = render(
        config=config,
        template=template_model_to_spec(template_model),
        brand=brand_model_to_spec(shop, brand),
        photo_bytes=photo_bytes,
        quality="preview",
        logo_bytes=logo_bytes,
    )
    render_key = build_shop_object_key(shop_id, "renders", "preview.jpg")
    storage.upload_bytes(render_key, result.image_bytes, content_type=result.mime_type)
    warnings_json = [w.model_dump() for w in result.warnings]
    return render_key, warnings_json


@router.post("", response_model=PostResponse, status_code=status.HTTP_201_CREATED)
def create_post(
    payload: PostCreateRequest,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
    llm: LLMProvider = Depends(get_llm_provider),
) -> PostResponse:
    shop = db.get(Shop, shop_id)
    if shop is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shop not found")

    photo_repo = make_tenant_repo(db, Photo, shop_id)
    photo = photo_repo.get(payload.photo_id)
    if photo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found")

    _ensure_starter_templates(db)
    templates = list(
        db.execute(
            select(Template)
            .where(Template.is_active.is_(True))
            .where(or_(Template.shop_id.is_(None), Template.shop_id == shop_id))
        )
        .scalars()
        .all()
    )
    brand = _get_or_create_brand(db, shop_id)

    try:
        llm_out, used_fallback, _ = generate_layout_and_captions(
            db=db,
            provider=llm,
            shop=shop,
            brand=brand,
            templates=templates,
            preferred_template_slug=payload.template_id,
            description=payload.description,
            language=payload.language,
        )
    except QuotaExceededError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except LLMRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc

    template_map = {t.slug: t for t in templates}
    chosen_tpl = template_map.get(llm_out.config.template_id) or templates[0]
    llm_out.config.template_id = chosen_tpl.slug

    render_key, warnings_json = _render_and_store_preview(
        storage=storage,
        shop_id=shop_id,
        shop=shop,
        brand=brand,
        template_model=chosen_tpl,
        photo_model=photo,
        config=llm_out.config,
    )

    post = Post(
        shop_id=shop_id,
        photo_id=photo.id,
        template_id=chosen_tpl.id,
        status="draft",
        description=payload.description,
        captions=llm_out.captions,
        current_version=1,
        revision_count=0,
    )
    db.add(post)
    db.flush()

    version = PostVersion(
        shop_id=shop_id,
        post_id=post.id,
        version_number=1,
        config_json=llm_out.config.model_dump(),
        rendered_image_key=render_key,
        instruction="initial_generate",
        warnings=warnings_json,
    )
    db.add(version)
    db.commit()
    db.refresh(post)
    db.refresh(version)

    return _to_post_response(post, version, storage, used_fallback=used_fallback)


@router.get("", response_model=list[PostResponse])
def list_posts(
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
) -> list[PostResponse]:
    posts = (
        db.execute(
            select(Post)
            .where(Post.shop_id == shop_id)
            .order_by(Post.created_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    responses: list[PostResponse] = []
    for post in posts:
        ver = _get_version(db, shop_id, post.id, post.current_version)
        if ver is not None:
            responses.append(_to_post_response(post, ver, storage))
    return responses


@router.get("/{post_id}", response_model=PostResponse)
def get_post(
    post_id: uuid.UUID,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
) -> PostResponse:
    post = make_tenant_repo(db, Post, shop_id).get(post_id)
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")
    ver = _get_version(db, shop_id, post.id, post.current_version)
    if ver is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post version not found")
    return _to_post_response(post, ver, storage)


@router.get("/{post_id}/download")
def download_post(
    post_id: uuid.UUID,
    aspect: AspectRatio = Query(default="1:1"),
    format: str = Query(default="png", pattern="^(png|jpg|jpeg)$"),
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
) -> Response:
    post = make_tenant_repo(db, Post, shop_id).get(post_id)
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")
    ver = _get_version(db, shop_id, post.id, post.current_version)
    if ver is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post version not found")

    shop = db.get(Shop, shop_id)
    brand = _get_or_create_brand(db, shop_id)
    photo = make_tenant_repo(db, Photo, shop_id).get(post.photo_id)
    tpl = db.get(Template, post.template_id)
    if shop is None or photo is None or tpl is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post assets not found")

    config = RenderConfig.model_validate(ver.config_json)
    photo_bytes = storage.download_bytes(photo.storage_key)
    logo_bytes = storage.download_bytes(brand.logo_key) if brand.logo_key else None

    result = render(
        config=config,
        template=template_model_to_spec(tpl),
        brand=brand_model_to_spec(shop, brand),
        photo_bytes=photo_bytes,
        quality="final",
        logo_bytes=logo_bytes,
        aspect=aspect,
    )

    out_bytes = result.image_bytes
    media_type = "image/png"
    ext = "png"
    if format in ("jpg", "jpeg"):
        with Image.open(io.BytesIO(out_bytes)) as img:
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="JPEG", quality=95, optimize=True)
            out_bytes = buf.getvalue()
        media_type = "image/jpeg"
        ext = "jpg"

    return Response(
        content=out_bytes,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="postforge_{post.id}.{ext}"'},
    )
