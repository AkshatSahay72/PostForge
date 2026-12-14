import io
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from PIL import Image
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_shop_id, get_llm_provider, get_r2_storage, make_tenant_repo
from app.api.v1.brand import _get_or_create_brand
from app.api.v1.schemas import (
    MomentIdeaItem,
    MomentIdeasResponse,
    PostAdjustRequest,
    PostCreateRequest,
    PostResponse,
    PostReviseRequest,
    PostVariantPreview,
    PostVersionResponse,
    ShopActivityResponse,
    ShopFactResponse,
)
from app.api.v1.templates import _ensure_starter_templates
from app.core.database import get_db
from app.llm.base import LLMProvider, LLMRateLimitError
from app.models import Photo, Post, PostVersion, Shop, ShopRecipeHistory, Template
from app.renderer.engine import render
from app.renderer.recipes import build_3_distinct_recipes
from app.renderer.schemas import AspectRatio, PhotoProfile, RenderConfig
from app.renderer.templates import rank_template_slugs
from app.services.moments import (
    generate_moment_layout_and_captions,
    get_moment_ideas,
    get_shop_activity,
)
from app.services.shop_memory import (
    add_shop_fact,
    build_compact_history_summary,
    get_confirmed_facts,
    update_shop_memory_from_post,
)
from app.services.post_generation import (
    QuotaExceededError,
    brand_model_to_spec,
    generate_layout_and_captions,
    template_model_to_spec,
)
from app.services.post_revision import (
    MAX_REVISIONS_PER_POST,
    InvalidReviseInstructionError,
    apply_quick_adjust,
    revise_config_with_llm,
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


def _thumb_key_from_render_key(render_key: str) -> str:
    if render_key.endswith(".jpg"):
        return render_key[:-4] + "_thumb.webp"
    return render_key + "_thumb.webp"


def _to_post_response(
    post: Post,
    version: PostVersion,
    storage: R2Storage,
    *,
    used_fallback: bool = False,
    variants: list[PostVariantPreview] | None = None,
) -> PostResponse:
    preview_url = storage.generate_presigned_url(version.rendered_image_key) if version.rendered_image_key else ""
    thumb_url = (
        storage.generate_presigned_url(_thumb_key_from_render_key(version.rendered_image_key))
        if version.rendered_image_key
        else None
    )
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
        preview_url=preview_url,
        thumb_url=thumb_url,
        config_json=version.config_json,
        warnings=list(version.warnings),
        variants=variants or [],
        used_fallback=used_fallback,
        created_at=post.created_at,
        updated_at=post.updated_at,
    )


def _parse_photo_profile(photo_model: Photo) -> PhotoProfile | None:
    raw = getattr(photo_model, "photo_profile", None)
    if not raw or not isinstance(raw, dict):
        return None
    try:
        return PhotoProfile.model_validate(raw)
    except Exception:
        return None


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
    cutout_bytes = storage.download_bytes(photo_model.cutout_key) if photo_model.cutout_key else None
    logo_bytes = storage.download_bytes(brand.logo_key) if brand.logo_key else None
    photo_profile = _parse_photo_profile(photo_model)
    result = render(
        config=config,
        template=template_model_to_spec(template_model),
        brand=brand_model_to_spec(shop, brand),
        photo_bytes=photo_bytes,
        quality="preview",
        logo_bytes=logo_bytes,
        cutout_bytes=cutout_bytes,
        photo_profile=photo_profile,
    )
    render_key = build_shop_object_key(shop_id, "renders", "preview.jpg")
    storage.upload_bytes(render_key, result.image_bytes, content_type=result.mime_type)
    with Image.open(io.BytesIO(result.image_bytes)) as prev_im:
        thumb_im = prev_im.convert("RGB")
        thumb_im.thumbnail((320, 320), Image.Resampling.LANCZOS)
        tbuf = io.BytesIO()
        thumb_im.save(tbuf, format="WEBP", quality=78, method=4)
        storage.upload_bytes(_thumb_key_from_render_key(render_key), tbuf.getvalue(), content_type="image/webp")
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

    history_repo = make_tenant_repo(db, ShopRecipeHistory, shop_id)
    recent_rows = list(
        db.execute(
            history_repo._base_stmt()
            .order_by(ShopRecipeHistory.created_at.desc())
            .limit(5)
        )
        .scalars()
        .all()
    )
    recent_recipes = [
        {
            "layout_family": r.layout_family,
            "palette_strategy": r.palette_strategy,
            "background_style": r.background_style,
            "type_pairing": r.type_pairing,
        }
        for r in recent_rows
    ]

    effective_style = payload.style_level or (
        "plain" if payload.intent == "moment" else (getattr(shop, "last_style_level", None) or "designed")
    )
    if payload.style_level is not None:
        shop.last_style_level = payload.style_level
    effective_text_amount = payload.text_amount or (getattr(shop, "last_text_amount", None) or "normal")
    if payload.text_amount is not None:
        shop.last_text_amount = payload.text_amount

    confirmed_fact_rows = get_confirmed_facts(db, shop_id)
    confirmed_facts = [f.text for f in confirmed_fact_rows]
    history_summary = build_compact_history_summary(db, shop_id)

    try:
        if payload.intent == "moment":
            llm_out, used_fallback, _ = generate_moment_layout_and_captions(
                db=db,
                provider=llm,
                shop=shop,
                brand=brand,
                moment_type=payload.moment_type or "custom",
                description=payload.description,
                language=payload.language,
                style_level=effective_style,
                confirmed_facts=confirmed_facts,
                history_summary=history_summary,
                text_amount=effective_text_amount,
            )
            if payload.show_date_stamp:
                llm_out.config = llm_out.config.model_copy(update={"show_date_stamp": True})
        else:
            llm_out, used_fallback, _ = generate_layout_and_captions(
                db=db,
                provider=llm,
                shop=shop,
                brand=brand,
                templates=templates,
                preferred_template_slug=payload.template_id,
                description=payload.description,
                language=payload.language,
                photo_profile=photo.photo_profile,
                recent_recipes=recent_recipes,
                confirmed_facts=confirmed_facts,
                history_summary=history_summary,
                text_amount=effective_text_amount,
            )
            updates: dict = {"text_amount": effective_text_amount}
            if effective_style != "designed":
                updates["style_level"] = effective_style
            if payload.show_date_stamp:
                updates["show_date_stamp"] = True
            llm_out.config = llm_out.config.model_copy(update=updates)
    except InvalidReviseInstructionError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    except QuotaExceededError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except LLMRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc

    template_map = {t.slug: t for t in templates}
    photo_profile = _parse_photo_profile(photo)
    ranked_slugs = rank_template_slugs(photo_profile, [t.slug for t in templates])
    ranked_templates = [template_map[s] for s in ranked_slugs if s in template_map]

    chosen_tpl = template_map.get(llm_out.config.template_id) or (ranked_templates[0] if ranked_templates else templates[0])
    llm_out.config.template_id = chosen_tpl.slug

    if llm_out.config.recipe is not None:
        variant_recipes = build_3_distinct_recipes(llm_out.config.recipe, photo_profile, recent_recipes)
        llm_out.config = llm_out.config.model_copy(update={"recipe": variant_recipes[0], "schema_version": 3})

    render_key, warnings_json = _render_and_store_preview(
        storage=storage,
        shop_id=shop_id,
        shop=shop,
        brand=brand,
        template_model=chosen_tpl,
        photo_model=photo,
        config=llm_out.config,
    )

    # Render 3 distinct variants from the SAME copy (zero extra LLM calls)
    if llm_out.config.recipe is not None:
        variants: list[PostVariantPreview] = [
            PostVariantPreview(
                template_id=chosen_tpl.slug,
                template_name=variant_recipes[0].layout_family.replace("_", " ").title(),
                preview_url=storage.generate_presigned_url(render_key),
                thumb_url=storage.generate_presigned_url(_thumb_key_from_render_key(render_key)),
                recipe=variant_recipes[0].model_dump(),
            )
        ]
        for vr in variant_recipes[1:]:
            alt_cfg = llm_out.config.model_copy(update={"recipe": vr, "schema_version": 3})
            alt_key, _ = _render_and_store_preview(
                storage=storage,
                shop_id=shop_id,
                shop=shop,
                brand=brand,
                template_model=chosen_tpl,
                photo_model=photo,
                config=alt_cfg,
            )
            variants.append(
                PostVariantPreview(
                    template_id=chosen_tpl.slug,
                    template_name=vr.layout_family.replace("_", " ").title(),
                    preview_url=storage.generate_presigned_url(alt_key),
                    thumb_url=storage.generate_presigned_url(_thumb_key_from_render_key(alt_key)),
                    recipe=vr.model_dump(),
                )
            )
    else:
        variants = [
            PostVariantPreview(
                template_id=chosen_tpl.slug,
                template_name=chosen_tpl.name,
                preview_url=storage.generate_presigned_url(render_key),
            )
        ]
        for alt_tpl in ranked_templates:
            if alt_tpl.slug == chosen_tpl.slug or len(variants) >= 3:
                continue
            alt_cfg = llm_out.config.model_copy(update={"template_id": alt_tpl.slug})
            alt_key, _ = _render_and_store_preview(
                storage=storage,
                shop_id=shop_id,
                shop=shop,
                brand=brand,
                template_model=alt_tpl,
                photo_model=photo,
                config=alt_cfg,
            )
            variants.append(
                PostVariantPreview(
                    template_id=alt_tpl.slug,
                    template_name=alt_tpl.name,
                    preview_url=storage.generate_presigned_url(alt_key),
                )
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
    if llm_out.config.recipe is not None:
        db.add(
            ShopRecipeHistory(
                shop_id=shop_id,
                post_id=post.id,
                layout_family=llm_out.config.recipe.layout_family,
                palette_strategy=llm_out.config.recipe.palette_strategy,
                background_style=llm_out.config.recipe.background_style,
                type_pairing=llm_out.config.recipe.type_pairing,
                seed=llm_out.config.recipe.seed,
            )
        )

    # Update rolling shop story memory (no LLM call)
    update_shop_memory_from_post(
        db,
        shop_id,
        topic=payload.description[:60],
        hook=llm_out.config.hook or llm_out.config.headline,
        opening=(llm_out.captions[0][:70] if llm_out.captions else None),
        product_hint=(photo_profile.category_guess if photo_profile and photo_profile.category_guess else None),
        narrative_angle=llm_out.config.narrative_angle or history_summary.get("suggested_angle"),
    )

    # Store any newly suggested facts with status="suggested" (never used until confirmed)
    suggested_fact_responses: list[ShopFactResponse] = []
    for raw_fact in (llm_out.suggested_facts or [])[:3]:
        txt = " ".join(str(raw_fact).strip().split())
        if len(txt) >= 4:
            try:
                f_row = add_shop_fact(db, shop_id, txt, category="general", source="owner_edit", status="suggested")
                if f_row.status == "suggested":
                    suggested_fact_responses.append(
                        ShopFactResponse(
                            id=f_row.id,
                            shop_id=f_row.shop_id,
                            text=f_row.text,
                            category=f_row.category,
                            source=f_row.source,
                            status=f_row.status,
                            created_at=f_row.created_at,
                        )
                    )
            except Exception:
                pass

    db.commit()
    db.refresh(post)
    db.refresh(version)

    resp = _to_post_response(post, version, storage, used_fallback=used_fallback, variants=variants)
    resp.suggested_facts = suggested_fact_responses
    return resp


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
    post_ids = [p.id for p in posts]
    ver_map: dict[tuple[uuid.UUID, int], PostVersion] = {}
    if post_ids:
        all_vers = (
            db.execute(
                select(PostVersion)
                .where(PostVersion.shop_id == shop_id)
                .where(PostVersion.post_id.in_(post_ids))
            )
            .scalars()
            .all()
        )
        for v in all_vers:
            ver_map[(v.post_id, v.version_number)] = v

    responses: list[PostResponse] = []
    for post in posts:
        ver = ver_map.get((post.id, post.current_version))
        if ver is not None:
            responses.append(_to_post_response(post, ver, storage))
    return responses


@router.get("/activity", response_model=ShopActivityResponse)
def get_activity(
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
) -> ShopActivityResponse:
    data = get_shop_activity(db, shop_id)
    return ShopActivityResponse(**data)


@router.get("/moment-ideas", response_model=MomentIdeasResponse)
def list_moment_ideas(
    language: str = Query(default="en", pattern="^(en|hi|pa|hinglish)$"),
    use_llm: bool = Query(default=False),
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_provider),
) -> MomentIdeasResponse:
    shop = db.get(Shop, shop_id)
    if shop is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shop not found")
    brand = _get_or_create_brand(db, shop_id)
    ideas = get_moment_ideas(db, llm, shop, brand, language=language, use_llm=use_llm)
    return MomentIdeasResponse(
        ideas=[MomentIdeaItem(**item) for item in ideas],
        source="llm" if use_llm else "static",
    )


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
    cutout_bytes = storage.download_bytes(photo.cutout_key) if photo.cutout_key else None
    logo_bytes = storage.download_bytes(brand.logo_key) if brand.logo_key else None

    result = render(
        config=config,
        template=template_model_to_spec(tpl),
        brand=brand_model_to_spec(shop, brand),
        photo_bytes=photo_bytes,
        quality="final",
        logo_bytes=logo_bytes,
        aspect=aspect,
        cutout_bytes=cutout_bytes,
        photo_profile=_parse_photo_profile(photo),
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
        headers={
            "Content-Disposition": f'attachment; filename="postforge_{post.id}.{ext}"',
            "Cache-Control": "public, max-age=31536000, immutable",
        },
    )


def _save_new_version(
    db: Session,
    storage: R2Storage,
    shop_id: uuid.UUID,
    post: Post,
    new_config: RenderConfig,
    instruction: str,
    *,
    increment_revision: bool = False,
) -> PostVersion:
    shop = db.get(Shop, shop_id)
    brand = _get_or_create_brand(db, shop_id)
    photo = make_tenant_repo(db, Photo, shop_id).get(post.photo_id)
    tpl = db.execute(
        select(Template)
        .where(Template.slug == new_config.template_id)
        .where(or_(Template.shop_id.is_(None), Template.shop_id == shop_id))
    ).scalar_one_or_none()
    if tpl is None:
        tpl = db.get(Template, post.template_id)
    if shop is None or photo is None or tpl is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post assets not found")

    render_key, warnings_json = _render_and_store_preview(
        storage=storage,
        shop_id=shop_id,
        shop=shop,
        brand=brand,
        template_model=tpl,
        photo_model=photo,
        config=new_config,
    )

    max_ver = db.execute(
        select(PostVersion.version_number)
        .where(PostVersion.shop_id == shop_id)
        .where(PostVersion.post_id == post.id)
        .order_by(PostVersion.version_number.desc())
        .limit(1)
    ).scalar_one_or_none()
    next_ver = (max_ver or post.current_version) + 1

    post.template_id = tpl.id
    post.current_version = next_ver
    if increment_revision:
        post.revision_count += 1

    ver = PostVersion(
        shop_id=shop_id,
        post_id=post.id,
        version_number=next_ver,
        config_json=new_config.model_dump(),
        rendered_image_key=render_key,
        instruction=instruction,
        warnings=warnings_json,
    )
    db.add(ver)
    db.commit()
    db.refresh(post)
    db.refresh(ver)
    return ver


@router.post("/{post_id}/revise", response_model=PostResponse)
def revise_post(
    post_id: uuid.UUID,
    payload: PostReviseRequest,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
    llm: LLMProvider = Depends(get_llm_provider),
) -> PostResponse:
    post = make_tenant_repo(db, Post, shop_id).get(post_id)
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")
    if post.revision_count >= MAX_REVISIONS_PER_POST:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum {MAX_REVISIONS_PER_POST} AI revisions reached for this post. Use quick-adjust buttons or create a new post.",
        )

    ver = _get_version(db, shop_id, post.id, post.current_version)
    if ver is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Current version not found")

    shop = db.get(Shop, shop_id)
    if shop is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shop not found")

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

    current_config = RenderConfig.model_validate(ver.config_json)
    try:
        new_config, new_captions = revise_config_with_llm(
            db=db,
            provider=llm,
            shop=shop,
            templates=templates,
            current_config=current_config,
            instruction=payload.instruction,
        )
    except InvalidReviseInstructionError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    except QuotaExceededError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except LLMRateLimitError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if new_captions:
        post.captions = new_captions

    new_ver = _save_new_version(
        db,
        storage,
        shop_id,
        post,
        new_config,
        instruction=payload.instruction,
        increment_revision=True,
    )
    return _to_post_response(post, new_ver, storage)


@router.post("/{post_id}/adjust", response_model=PostResponse)
def adjust_post(
    post_id: uuid.UUID,
    payload: PostAdjustRequest,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
) -> PostResponse:
    post = make_tenant_repo(db, Post, shop_id).get(post_id)
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")

    ver = _get_version(db, shop_id, post.id, post.current_version)
    if ver is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Current version not found")

    _ensure_starter_templates(db)
    valid_slugs = set(
        db.execute(
            select(Template.slug)
            .where(Template.is_active.is_(True))
            .where(or_(Template.shop_id.is_(None), Template.shop_id == shop_id))
        )
        .scalars()
        .all()
    )

    shop = db.get(Shop, shop_id)
    brand = _get_or_create_brand(db, shop_id)
    facts_txt = " ".join(f.text for f in get_confirmed_facts(db, shop_id))
    allowed_src = (
        f"{post.description} {facts_txt} "
        f"{shop.name if shop else ''} {brand.city or (shop.city if shop else '')} "
        f"{brand.phone or (shop.phone if shop else '')} {brand.address or (shop.address if shop else '')}"
    )

    current_config = RenderConfig.model_validate(ver.config_json)
    try:
        new_config = apply_quick_adjust(
            current_config,
            payload.action,
            template_id=payload.template_id,
            language=payload.language,
            valid_template_slugs=valid_slugs,
            recipe_patch=payload.recipe,
            style_level=payload.style_level,
            show_date_stamp=payload.show_date_stamp,
            text_amount=payload.text_amount,
            slots_patch=payload.slots,
            allowed_source_text=allowed_src,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    if payload.action == "set_style_level" and payload.style_level is not None and shop is not None:
        shop.last_style_level = payload.style_level
    if payload.action == "set_text_amount" and payload.text_amount is not None and shop is not None:
        shop.last_text_amount = payload.text_amount
    new_ver = _save_new_version(
        db,
        storage,
        shop_id,
        post,
        new_config,
        instruction=f"adjust:{payload.action}",
        increment_revision=False,
    )
    return _to_post_response(post, new_ver, storage)


@router.get("/{post_id}/versions", response_model=list[PostVersionResponse])
def list_post_versions(
    post_id: uuid.UUID,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
) -> list[PostVersionResponse]:
    post = make_tenant_repo(db, Post, shop_id).get(post_id)
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")

    versions = (
        db.execute(
            select(PostVersion)
            .where(PostVersion.shop_id == shop_id)
            .where(PostVersion.post_id == post.id)
            .order_by(PostVersion.version_number.desc())
        )
        .scalars()
        .all()
    )
    return [
        PostVersionResponse(
            id=v.id,
            version_number=v.version_number,
            config_json=v.config_json,
            preview_url=storage.generate_presigned_url(v.rendered_image_key)
            if v.rendered_image_key
            else "",
            instruction=v.instruction,
            warnings=list(v.warnings),
            created_at=v.created_at,
        )
        for v in versions
    ]


@router.post("/{post_id}/restore/{version}", response_model=PostResponse)
def restore_post_version(
    post_id: uuid.UUID,
    version: int,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
) -> PostResponse:
    post = make_tenant_repo(db, Post, shop_id).get(post_id)
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")

    target_ver = _get_version(db, shop_id, post.id, version)
    if target_ver is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target version not found")

    restored_config = RenderConfig.model_validate(target_ver.config_json)
    new_ver = _save_new_version(
        db,
        storage,
        shop_id,
        post,
        restored_config,
        instruction=f"restore:v{version}",
        increment_revision=False,
    )
    return _to_post_response(post, new_ver, storage)


@router.post("/{post_id}/approve", response_model=PostResponse)
def approve_post(
    post_id: uuid.UUID,
    shop_id: uuid.UUID = Depends(get_current_shop_id),
    db: Session = Depends(get_db),
    storage: R2Storage = Depends(get_r2_storage),
) -> PostResponse:
    post = make_tenant_repo(db, Post, shop_id).get(post_id)
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")

    post.status = "approved"
    db.commit()
    db.refresh(post)

    ver = _get_version(db, shop_id, post.id, post.current_version)
    if ver is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Current version not found")
    return _to_post_response(post, ver, storage)
