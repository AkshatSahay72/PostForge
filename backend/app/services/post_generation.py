import hashlib
import json
import uuid
from datetime import datetime, timezone

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.llm.base import LLMProvider, LLMProviderError, LLMRateLimitError
from app.llm.schemas import GenerateLLMOutput
from app.models import BrandProfile, LLMUsageLog, Shop, Template
from app.renderer.schemas import (
    BrandSpec,
    LanguageCode,
    PhotoConfig,
    RenderConfig,
    StyleConfig,
    TemplateSpec,
    TextItemConfig,
    ZoneSpec,
)
from app.renderer.templates import STARTER_TEMPLATES, TEMPLATE_ALIASES

# Compact static-schema-first system prompt to minimize tokens & leverage prefix caching
GENERATE_SYSTEM_PROMPT = """Return ONLY valid JSON matching this schema:
{
  "config": {
    "template_id": "<slug>",
    "photo": {"zone": "photo_main", "fit": "cover|contain", "focus": {"x": 0.5, "y": 0.5}},
    "texts": [
      {"zone": "<zone_name>", "text": "<copy>", "size": "small|medium|large|xlarge", "language": "en|hi|pa"}
    ],
    "style": {"overlay": "none|gradient_bottom|band", "color_scheme": "default|inverted|accent"}
  },
  "captions": ["<caption 1 with hashtags>", "<caption 2 with hashtags>"]
}
Rules:
- Choose ONLY from the provided template slugs and zone names.
- NEVER output raw x, y, width, or height on texts or style.
- Respect each zone's max_chars.
- Write texts and 2 captions in the requested language (en, hi in Devanagari, or pa in Gurmukhi)."""

# In-memory cache for identical generate requests: cache_key -> GenerateLLMOutput dict
_GENERATE_CACHE: dict[str, dict] = {}
_MAX_CACHE_ENTRIES = 256


class QuotaExceededError(Exception):
    """Raised when a shop exceeds its daily LLM call quota."""


def clear_generate_cache() -> None:
    _GENERATE_CACHE.clear()


def _today_start_utc() -> datetime:
    now = datetime.now(timezone.utc)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def check_daily_quota(db: Session, shop: Shop) -> int:
    """Return remaining daily LLM calls or raise QuotaExceededError."""
    used = db.execute(
        select(func.count(LLMUsageLog.id))
        .where(LLMUsageLog.shop_id == shop.id)
        .where(LLMUsageLog.cached.is_(False))
        .where(LLMUsageLog.created_at >= _today_start_utc())
    ).scalar_one()
    remaining = shop.daily_llm_quota - int(used)
    if remaining <= 0:
        raise QuotaExceededError(
            f"Daily AI quota ({shop.daily_llm_quota}) reached for today. You can still use quick-adjust buttons."
        )
    return remaining


def template_model_to_spec(tpl: Template) -> TemplateSpec:
    zones = {name: ZoneSpec.model_validate(z) for name, z in tpl.zones.items()}
    return TemplateSpec(
        slug=tpl.slug,
        name=tpl.name,
        description=tpl.description,
        zones=zones,
    )


def brand_model_to_spec(shop: Shop, brand: BrandProfile) -> BrandSpec:
    return BrandSpec(
        shop_name=shop.name,
        primary_color=brand.primary_color,
        secondary_color=brand.secondary_color,
        accent_color=brand.accent_color,
        on_primary=brand.on_primary,
        on_secondary=brand.on_secondary,
        font_choice=brand.font_choice,
        phone=brand.phone or shop.phone,
        address=brand.address or shop.address,
        tagline=brand.tagline or shop.tagline,
    )


def build_deterministic_fallback(
    shop: Shop,
    brand: BrandProfile,
    template_slug: str,
    description: str,
    language: LanguageCode,
) -> GenerateLLMOutput:
    """Build a safe deterministic RenderConfig and 2 captions without any LLM."""
    headline_raw = description.strip() or shop.tagline or shop.name
    headline = headline_raw[:45].strip()
    subtext = (description.strip() if len(description.strip()) > 45 else brand.tagline or shop.business_type)[:75]
    phone = brand.phone or shop.phone
    address = brand.address or shop.address
    footer_parts = [p for p in (phone, address) if p]
    footer = " | ".join(footer_parts)[:70] if footer_parts else shop.name

    badge_map = {"en": "NEW STOCK", "hi": "नया स्टॉक", "pa": "ਨਵਾਂ ਸਟਾਕ"}
    texts = [
        TextItemConfig(zone="badge", text=badge_map[language], size="small", language=language),
        TextItemConfig(zone="headline", text=headline, size="large", language=language),
    ]
    if subtext:
        texts.append(TextItemConfig(zone="subtext", text=subtext, size="medium", language=language))
    if footer:
        texts.append(TextItemConfig(zone="footer", text=footer, size="small", language=language))

    if language == "hi":
        captions = [
            f"{shop.name}: {headline}। संपर्क करें: {phone} #NewStock #LocalShop",
            f"{shop.name} पर ताज़ा स्टॉक उपलब्ध है! {address} #Quality #Offer",
        ]
    elif language == "pa":
        captions = [
            f"{shop.name}: {headline}। ਫੋਨ: {phone} #NewStock #PunjabBusiness",
            f"{shop.name} ਵਿਖੇ ਵਧੀਆ ਸਟਾਕ ਉਪਲਬਧ ਹੈ! {address} #Quality #BestPrice",
        ]
    else:
        captions = [
            f"{shop.name}: {headline}. Call {phone or 'us'} today! #NewStock #LocalBusiness",
            f"Fresh arrivals at {shop.name}! Visit us at {address or 'our store'}. #Quality #BestValue",
        ]

    return GenerateLLMOutput(
        config=RenderConfig(
            template_id=template_slug,
            photo=PhotoConfig(zone="photo_main", fit="cover"),
            texts=texts,
            style=StyleConfig(overlay="gradient_bottom", color_scheme="default"),
        ),
        captions=captions,
    )


def _cache_key(
    shop_id: uuid.UUID,
    template_slug: str,
    description: str,
    language: LanguageCode,
    brand: BrandProfile,
) -> str:
    raw = json.dumps(
        {
            "shop_id": str(shop_id),
            "template": template_slug,
            "description": description.strip(),
            "language": language,
            "phone": brand.phone,
            "tagline": brand.tagline,
        },
        sort_keys=True,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_layout_and_captions(
    db: Session,
    provider: LLMProvider,
    shop: Shop,
    brand: BrandProfile,
    templates: list[Template],
    preferred_template_slug: str | None,
    description: str,
    language: LanguageCode,
) -> tuple[GenerateLLMOutput, bool, str | None]:
    """Generate RenderConfig + 2 captions with caching, 1 validation retry, and fallback.

    Returns (output, used_fallback, fallback_reason).
    """
    settings = get_settings()
    default_slug = preferred_template_slug or (templates[0].slug if templates else "new_stock_v1")
    valid_slugs = {t.slug for t in templates} or set(STARTER_TEMPLATES.keys())
    if default_slug not in valid_slugs:
        default_slug = next(iter(valid_slugs))

    ck = _cache_key(shop.id, default_slug, description, language, brand)
    if ck in _GENERATE_CACHE:
        cached_out = GenerateLLMOutput.model_validate(_GENERATE_CACHE[ck])
        db.add(
            LLMUsageLog(
                shop_id=shop.id,
                action="generate",
                model=settings.groq_model,
                prompt_tokens=0,
                completion_tokens=0,
                total_tokens=0,
                cached=True,
            )
        )
        return cached_out, False, None

    check_daily_quota(db, shop)

    tpl_summaries = [
        {
            "slug": t.slug,
            "zones": {
                k: {"max_chars": v.get("max_chars", 60), "sizes": v.get("allowed_sizes", ["medium"])}
                for k, v in t.zones.items()
                if v.get("kind") in ("text", "badge")
            },
        }
        for t in templates
    ]
    user_prompt = json.dumps(
        {
            "shop": {
                "name": shop.name,
                "business_type": brand.business_type or shop.business_type,
                "tone": brand.tone or shop.tone,
                "phone": brand.phone or shop.phone,
                "address": brand.address or shop.address,
            },
            "preferred_template": default_slug,
            "templates": tpl_summaries,
            "language": language,
            "request": description.strip(),
        },
        ensure_ascii=False,
    )

    last_error: str | None = None
    prompt_to_send = user_prompt

    for attempt in range(2):
        try:
            res = provider.complete_json(
                GENERATE_SYSTEM_PROMPT,
                prompt_to_send,
                max_tokens=settings.groq_max_tokens,
            )
            db.add(
                LLMUsageLog(
                    shop_id=shop.id,
                    action="generate",
                    model=res.model,
                    prompt_tokens=res.prompt_tokens,
                    completion_tokens=res.completion_tokens,
                    total_tokens=res.total_tokens,
                    cached=False,
                )
            )
            parsed = GenerateLLMOutput.model_validate_json(res.content)
            resolved_tpl = TEMPLATE_ALIASES.get(parsed.config.template_id, parsed.config.template_id)
            parsed.config.template_id = resolved_tpl if resolved_tpl in valid_slugs else default_slug
            if len(parsed.captions) < 2:
                fallback = build_deterministic_fallback(shop, brand, parsed.config.template_id, description, language)
                parsed.captions = (parsed.captions + fallback.captions)[:2]

            if len(_GENERATE_CACHE) >= _MAX_CACHE_ENTRIES:
                _GENERATE_CACHE.pop(next(iter(_GENERATE_CACHE)))
            _GENERATE_CACHE[ck] = parsed.model_dump()
            return parsed, False, None
        except LLMRateLimitError:
            raise
        except (ValidationError, json.JSONDecodeError, ValueError) as exc:
            last_error = str(exc)
            if attempt == 0:
                prompt_to_send = (
                    f"{user_prompt}\n\nPrevious JSON failed validation with: {last_error[:300]}. "
                    "Fix and return valid JSON."
                )
        except LLMProviderError as exc:
            last_error = str(exc)
            break

    fallback = build_deterministic_fallback(shop, brand, default_slug, description, language)
    return fallback, True, last_error
