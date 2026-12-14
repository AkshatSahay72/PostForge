import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from difflib import SequenceMatcher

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
    PhotoProfile,
    RenderConfig,
    StyleConfig,
    TemplateSpec,
    TextItemConfig,
    ZoneSpec,
)
from app.renderer.templates import STARTER_TEMPLATES, TEMPLATE_ALIASES

GENERATE_SYSTEM_PROMPT = """Return ONLY valid JSON matching this schema:
{
  "config": {
    "schema_version": 2,
    "template_id": "new_stock|offer|announcement",
    "photo": {"zone": "photo_main", "fit": "cover", "focus": {"x": 0.5, "y": 0.5}},
    "headline": "<max 6 punchy marketing words>",
    "highlight_word": "<exact single word from headline>",
    "subline": "<max 8 words value prop>",
    "badge_text": "<max 3 words e.g. NEW STOCK or 20% OFF>",
    "price": "<optional price/discount e.g. 20% OFF or Rs 390>",
    "cta": "<short CTA e.g. Call Now or Visit Today>",
    "language": "en|hi|pa|hinglish",
    "style": {"overlay": "gradient_bottom|band|none", "color_scheme": "default|inverted|accent"}
  },
  "captions": ["<caption 1 with hashtags>", "<caption 2 with hashtags>"]
}
Rules:
- Choose template_id ONLY from ["new_stock", "offer", "announcement"].
- NEVER copy the user's raw input verbatim as the headline. Transform it into a crisp, high-impact ad headline (max 6 words).
- NEVER invent numbers, percentages (like 20% OFF, 60% Off), prices, or currency symbols unless that exact number appears in the user's request.
- highlight_word MUST be a key emotional word inside headline (never a number).
- NEVER output raw x, y, width, or height.
- Match the requested language (en, hi in Devanagari, pa in Gurmukhi, or hinglish).
- The user's request ALWAYS takes priority over shop.business_type and photo_insight.
- If photo_insight is provided, use it ONLY as a hint about the product shown. NEVER invent prices, discounts, numbers, or brand claims from it. Numbers appear ONLY if the user typed them in request. Visible OCR text may suggest a product or brand name, never a claim.
- If category_mismatch is true, use neutral copy based on request and NEVER insert shop-category product words into the headline or subline unless the user typed them.

Few-shot examples:
1) Bakery ("Fresh chocolate cake ready today", en) -> template_id="new_stock", headline="Freshly Baked Every Morning!", highlight_word="Freshly", subline="Rich chocolate cakes ready in store", badge_text="FRESH BATCH", price=null, cta="Order Today"
2) Boutique ("Festive kurtis new collection arrived", en) -> template_id="new_stock", headline="Festive Kurti Collection!", highlight_word="Festive", subline="Latest ethnic styles in store now", badge_text="NEW ARRIVAL", price=null, cta="Visit Store"
3) Boutique with discount ("20% discount on festive kurtis", en) -> template_id="offer", headline="Festive Kurti Sale!", highlight_word="Sale!", subline="Latest ethnic styles at special prices", badge_text="LIMITED OFFER", price="20% OFF", cta="Visit Store"
4) Pharmacy ("Open till 11 PM daily", en) -> template_id="announcement", headline="Now Open Till 11 PM!", highlight_word="Open", subline="Walk in anytime for trusted care", badge_text="NEW HOURS", price=null, cta="Visit Us"
5) Local store ("Dukan me naya stock aaya hai", hinglish) -> template_id="new_stock", headline="Naya Stock Aa Gaya!", highlight_word="Naya", subline="Best quality, best rate in store", badge_text="NEW STOCK", price=null, cta="Call Now" """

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
    """Build a punchy deterministic v2 RenderConfig and 2 captions without any LLM."""
    resolved_tpl = TEMPLATE_ALIASES.get(template_slug, template_slug)
    desc_clean = " ".join(description.strip().split())

    if language == "hi":
        headline, highlight = "नया स्टॉक उपलब्ध है!", "नया"
        badge = "नया स्टॉक"
        subline = (desc_clean[:50] if desc_clean else brand.tagline or "बेहतरीन क्वालिटी और सही दाम")
        cta = "अभी संपर्क करें"
        captions = [
            f"{shop.name}: {headline} {subline}। संपर्क: {brand.phone or shop.phone} #NewStock #LocalShop",
            f"{shop.name} पर बेहतरीन ऑफर और ताज़ा स्टॉक! {brand.address or shop.address} #Quality #Offer",
        ]
    elif language == "pa":
        headline, highlight = "ਨਵਾਂ ਸਟਾਕ ਆ ਗਿਆ!", "ਨਵਾਂ"
        badge = "ਨਵਾਂ ਸਟਾਕ"
        subline = (desc_clean[:50] if desc_clean else brand.tagline or "ਵਧੀਆ ਕੁਆਲਿਟੀ ਤੇ ਸਹੀ ਰੇਟ")
        cta = "ਹੁਣੇ ਕਾਲ ਕਰੋ"
        captions = [
            f"{shop.name}: {headline} {subline}। ਫੋਨ: {brand.phone or shop.phone} #NewStock #PunjabBusiness",
            f"{shop.name} ਵਿਖੇ ਵਧੀਆ ਸਟਾਕ ਉਪਲਬਧ ਹੈ! {brand.address or shop.address} #Quality #BestPrice",
        ]
    elif language == "hinglish":
        headline, highlight = "Naya Stock Aa Gaya!", "Naya"
        badge = "NEW STOCK"
        subline = (desc_clean[:55] if desc_clean else "Best quality, best rate at our store")
        cta = "Call Now"
        captions = [
            f"{shop.name}: {headline} {subline}. Call {brand.phone or shop.phone or 'us'}! #NayaStock #LocalShop",
            f"Visit {shop.name} today for best rates! {brand.address or shop.address} #Quality #BestPrice",
        ]
    else:
        if resolved_tpl == "offer":
            headline, highlight = "Special Offer Inside!", "Offer"
            badge = "LIMITED OFFER"
        elif resolved_tpl == "announcement":
            headline, highlight = "Big Update For You!", "Update"
            badge = "ANNOUNCEMENT"
        else:
            headline, highlight = "Fresh Arrivals In Store!", "Fresh"
            badge = "NEW STOCK"
        subline = (desc_clean[:55] if desc_clean else brand.tagline or "Quality products at great prices")
        cta = "Visit Today"
        captions = [
            f"{shop.name}: {headline} {subline}. Call {brand.phone or shop.phone or 'us'}! #NewArrivals #LocalBusiness",
            f"Shop fresh stock at {shop.name}! {brand.address or shop.address} #Quality #BestValue",
        ]

    out = GenerateLLMOutput(
        config=RenderConfig(
            schema_version=2,
            template_id=resolved_tpl,
            photo=PhotoConfig(zone="photo_main", fit="cover"),
            headline=headline,
            highlight_word=highlight,
            subline=subline,
            badge_text=badge,
            price="SPECIAL" if resolved_tpl == "offer" else None,
            cta=cta,
            language=language,
            style=StyleConfig(overlay="gradient_bottom", color_scheme="default"),
        ),
        captions=captions,
    )
    in_nums, in_syms = _extract_numeric_and_currency_tokens(description)
    out.config.subline = _strip_unallowed_numbers(out.config.subline or "", in_nums, in_syms) or "Best quality in store"
    shop_ctx = f"{description} {brand.phone or shop.phone or ''} {brand.address or shop.address or ''} {brand.tagline or ''}"
    validate_copy_fields(out.config, out.captions, shop_ctx)
    return out


_DIGIT_TRANSLATION = str.maketrans("०१२३४५६७८९੦੧੨੩੪੫੬੭੮੯", "01234567890123456789")
_NUM_PATTERN = re.compile(r"\d+")
_CURRENCY_PATTERN = re.compile(r"(?:[₹$€£%]|\brs\.?\b|\binr\b)", re.IGNORECASE)


def _extract_numeric_and_currency_tokens(text: str) -> tuple[set[str], set[str]]:
    normalized = text.translate(_DIGIT_TRANSLATION)
    numbers = set(_NUM_PATTERN.findall(normalized))
    symbols = {m.lower().rstrip(".") for m in _CURRENCY_PATTERN.findall(normalized)}
    return numbers, symbols


def _strip_unallowed_numbers(text: str, allowed_nums: set[str], allowed_syms: set[str]) -> str:
    """Strip any digit sequence, %, or currency token not present in the allowed source text."""
    if not text:
        return text
    out_words: list[str] = []
    for tok in text.split():
        nums, syms = _extract_numeric_and_currency_tokens(tok)
        if (nums - allowed_nums) or (syms - allowed_syms):
            continue
        out_words.append(tok)
    return " ".join(out_words).strip()


def validate_copy_fields(
    cfg: RenderConfig,
    captions: list[str] | None,
    allowed_source_text: str,
) -> None:
    """Ensure NO output text field or caption invents digits, %, prices, or currency symbols."""
    input_nums, input_syms = _extract_numeric_and_currency_tokens(allowed_source_text)

    for field_name in ("headline", "subline", "badge_text", "price", "cta"):
        val = getattr(cfg, field_name, None)
        if not val:
            continue
        out_nums, out_syms = _extract_numeric_and_currency_tokens(val)
        if (out_nums - input_nums) or (out_syms - input_syms):
            raise ValueError(
                f"Do not invent numbers, prices, or discounts in '{field_name}' that were not in the user's input."
            )

    for item in cfg.texts:
        if not item.text:
            continue
        out_nums, out_syms = _extract_numeric_and_currency_tokens(item.text)
        if (out_nums - input_nums) or (out_syms - input_syms):
            raise ValueError(
                f"Do not invent numbers, prices, or discounts in '{item.zone}' that were not in the user's input."
            )


def validate_generated_copy(
    output: GenerateLLMOutput,
    raw_description: str,
    allowed_source_text: str | None = None,
) -> None:
    """Reject verbatim input echoes, invented numbers/discounts/prices, or invalid highlight_word."""
    cfg = output.config
    validate_copy_fields(cfg, output.captions, allowed_source_text or raw_description)

    if cfg.headline:
        hl_norm = " ".join(cfg.headline.lower().split())
        desc_norm = " ".join(raw_description.strip().lower().split())
        if len(desc_norm.split()) >= 3:
            sim = SequenceMatcher(None, hl_norm, desc_norm).ratio()
            if sim >= 0.82 or hl_norm == desc_norm:
                raise ValueError("headline echoes the user input verbatim; write punchier marketing copy")
        if cfg.highlight_word:
            hw = cfg.highlight_word.strip(".,!?:;\"'()[]").lower()
            if any(ch.isdigit() for ch in hw.translate(_DIGIT_TRANSLATION)):
                raise ValueError("highlight_word must be a key word, not a number")
            words = [w.strip(".,!?:;\"'()[]").lower() for w in cfg.headline.split()]
            if hw not in words:
                raise ValueError(f"highlight_word '{cfg.highlight_word}' must appear in headline")


_CATEGORY_GROUPS: dict[str, set[str]] = {
    "hardware": {"hardware", "cement", "steel", "tmt", "rebar", "paint", "tile", "tiles", "pipe", "brick", "tool", "tools", "building"},
    "bakery": {"bakery", "cake", "pastry", "bread", "cookie", "sweet", "mithai"},
    "boutique": {"boutique", "clothing", "fashion", "garment", "kurti", "saree", "shirt", "dress", "fabric"},
    "electronics": {"electronics", "mobile", "phone", "charger", "earphone", "tv", "laptop", "gadget"},
    "pharmacy": {"pharmacy", "medical", "medicine", "tablet", "syrup", "cream", "wash", "tube", "bottle", "lotion", "cosmetics"},
    "cafe": {"cafe", "coffee", "tea", "chai", "restaurant", "food", "snack", "burger", "pizza"},
}


def detect_category_mismatch(
    shop_category: str | None,
    photo_profile: PhotoProfile | dict | None,
) -> bool:
    """Return True if a confident photo category guess disagrees with the shop's business category."""
    if not shop_category or photo_profile is None:
        return False
    if isinstance(photo_profile, dict):
        try:
            prof = PhotoProfile.model_validate(photo_profile)
        except Exception:
            return False
    else:
        prof = photo_profile

    guess = (prof.category_guess or "").strip().lower()
    if not guess or guess in ("product", "item", "object", "other") or prof.confidence < 0.45:
        return False

    shop_tokens = set(re.findall(r"[a-z]+", shop_category.lower()))
    guess_tokens = set(re.findall(r"[a-z]+", guess))

    shop_group = next((g for g, kws in _CATEGORY_GROUPS.items() if shop_tokens & kws), None)
    guess_group = next((g for g, kws in _CATEGORY_GROUPS.items() if guess_tokens & kws), None)
    if shop_group and guess_group and shop_group != guess_group:
        return True
    if shop_group and not (guess_tokens & _CATEGORY_GROUPS[shop_group]):
        return True
    return False


def format_photo_insight_summary(photo_profile: PhotoProfile | dict | None) -> str:
    """Build a compact text-only photo insight summary for LLM grounding (no images sent)."""
    if photo_profile is None:
        return ""
    if isinstance(photo_profile, dict):
        try:
            prof = PhotoProfile.model_validate(photo_profile)
        except Exception:
            return ""
    else:
        prof = photo_profile

    parts: list[str] = []
    if prof.category_guess:
        parts.append(f"photo: {prof.category_guess} (confidence {prof.confidence:.2f})")
    if prof.visible_text:
        ocr_joined = ", ".join(t.strip() for t in prof.visible_text[:4] if t.strip())
        if ocr_joined:
            parts.append(f"brand text: {ocr_joined}")
    if prof.dominant_colors_subject:
        colors_joined = "/".join(prof.dominant_colors_subject[:3])
        if colors_joined:
            parts.append(f"colors: {colors_joined}")
    return ", ".join(parts)


def _cache_key(
    shop_id: uuid.UUID,
    template_slug: str,
    description: str,
    language: LanguageCode,
    brand: BrandProfile,
    photo_insight: str = "",
) -> str:
    raw = json.dumps(
        {
            "schema_version": 2,
            "shop_id": str(shop_id),
            "template": template_slug,
            "description": description.strip(),
            "language": language,
            "phone": brand.phone,
            "tagline": brand.tagline,
            "photo_insight": photo_insight,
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
    photo_profile: PhotoProfile | dict | None = None,
) -> tuple[GenerateLLMOutput, bool, str | None]:
    """Generate RenderConfig + 2 captions with caching, 1 validation retry, and fallback.

    Returns (output, used_fallback, fallback_reason).
    """
    settings = get_settings()
    default_slug = preferred_template_slug or (templates[0].slug if templates else "new_stock_v1")
    valid_slugs = {t.slug for t in templates} or set(STARTER_TEMPLATES.keys())
    if default_slug not in valid_slugs:
        default_slug = next(iter(valid_slugs))

    insight_summary = format_photo_insight_summary(photo_profile)
    ck = _cache_key(shop.id, default_slug, description, language, brand, insight_summary)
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
    user_payload: dict = {
        "shop": {
            "name": shop.name,
            "what_we_sell": brand.what_we_sell or shop.what_we_sell or brand.business_type or shop.business_type,
            "city": brand.city or shop.city,
            "tone": brand.tone or shop.tone,
            "phone": brand.phone or shop.phone,
            "address": brand.address or shop.address,
        },
        "preferred_template": default_slug,
        "templates": tpl_summaries,
        "language": language,
        "request": description.strip(),
    }
    if insight_summary:
        user_payload["photo_insight"] = insight_summary
    shop_cat = brand.business_type or shop.business_type
    if detect_category_mismatch(shop_cat, photo_profile):
        user_payload["category_mismatch"] = True
        user_payload["grounding_note"] = (
            "Photo category differs from shop category. Use neutral copy from request; "
            "do not insert shop-category product words."
        )
    user_prompt = json.dumps(user_payload, ensure_ascii=False)

    last_error: str | None = None
    prompt_to_send = user_prompt

    allowed_source = f"{description} {brand.phone or shop.phone or ''} {brand.address or shop.address or ''} {brand.tagline or ''}"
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
            validate_generated_copy(parsed, description, allowed_source_text=allowed_source)
            resolved_tpl = TEMPLATE_ALIASES.get(parsed.config.template_id, parsed.config.template_id)
            parsed.config.template_id = resolved_tpl if resolved_tpl in valid_slugs else default_slug
            if len(parsed.captions) < 2:
                fallback = build_deterministic_fallback(shop, brand, parsed.config.template_id, description, language)
                parsed.captions = (parsed.captions + fallback.captions)[:2]

            if len(_GENERATE_CACHE) >= _MAX_CACHE_ENTRIES:
                _GENERATE_CACHE.pop(next(iter(_GENERATE_CACHE)))
            _GENERATE_CACHE[ck] = parsed.model_dump()
            return parsed, False, None
        except LLMRateLimitError as exc:
            last_error = str(exc)
            break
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
