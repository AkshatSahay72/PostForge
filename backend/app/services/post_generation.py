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
from app.llm.schemas import ArtDirectorLLMOutput, GenerateLLMOutput
from app.models import BrandProfile, LLMUsageLog, Shop, Template
from app.renderer.recipes import (
    ALL_BACKGROUND_STYLES,
    ALL_DECORATIONS,
    ALL_LAYOUT_FAMILIES,
    ALL_PALETTE_STRATEGIES,
    ALL_TYPE_PAIRINGS,
    is_layout_compatible_with_profile,
)
from app.renderer.schemas import (
    Alignment,
    BrandSpec,
    DecorationType,
    LanguageCode,
    LayoutFamily,
    PhotoConfig,
    PhotoProfile,
    RecipeSpec,
    RenderConfig,
    StyleConfig,
    TemplateSpec,
    TextItemConfig,
    TypePairing,
    ZoneSpec,
)
from app.services.grounding import (
    _DIGIT_TRANSLATION,
    extract_numeric_and_currency_tokens,
    strip_unallowed_numbers,
    validate_grounded_copy,
)
from app.renderer.templates import STARTER_TEMPLATES, TEMPLATE_ALIASES

GENERATE_SYSTEM_PROMPT = """You are an art director for small local shops of ANY kind. Return ONLY valid JSON:
{
  "intent": "new_arrival|offer|festival|announcement|spotlight|thanks",
  "mood": "fresh|bold|premium|warm|playful|traditional",
  "layout_family": "full_bleed_bottom|split_left|split_right|centered_hero|diagonal_split|polaroid_card|big_type_poster|minimal_editorial|badge_sticker",
  "background_style": "solid|gradient|blurred_photo|soft_pattern|paper_grain|geometric_shapes",
  "type_mood": "bold_display|elegant_editorial|condensed_poster|rounded_friendly|handwritten_accent",
  "decoration_tags": ["ribbon|starburst|underline_swipe|circles|corner_frames|tape|sparkles|sticker_badge"],
  "palette_strategy": "analogous|complementary|triadic|monochrome|logo_mix|photo_only|logo_only",
  "headline": "<max 6 natural marketing words>",
  "highlight_word": "<exact single word from headline>",
  "subline": "<max 8 words>",
  "badge_text": "<max 3 words>",
  "price": "<optional, ONLY if user typed a price/discount>",
  "cta": "<short CTA e.g. Visit Today or Call Now>",
  "language": "en|hi|pa|hinglish",
  "hook": "<max 6 words hook, same as or punchier than headline>",
  "story_line": "<optional 1 natural sentence max 14 words grounded ONLY in request/confirmed_facts/history>",
  "detail_chips": ["<max 3 short chips of 1-3 words>"],
  "closing": "<optional short closing max 10 words>",
  "narrative_angle": "gratitude|behind_the_scenes|local_pride|tip|customer_first",
  "suggested_facts": ["<optional enduring shop fact the owner explicitly stated in request, NEVER inferred>"],
  "captions": ["<short caption with hashtags>", "<story caption with hashtags>"]
}
Rules:
- NEVER output raw x, y, width, height, or hex colors.
- Avoid repeating layout_family or background_style listed in recent_recipes, and avoid hooks listed in history.avoid_hooks.
- NEVER copy the user's raw input verbatim as headline/hook.
- NEVER invent numbers, years, percentages, prices, currency symbols, names, places, customers, awards, or claims (like best, cheapest, #1, pure, certified, since). Use ONLY information from request, confirmed_facts, history, shop profile, city, and today's date.
- highlight_word MUST be a key non-numeric word inside headline.
- User request ALWAYS takes priority over shop.what_we_sell and photo_insight. If category_mismatch is true, use neutral copy and NEVER insert shop-category words.
- Match requested language (en, hi in Devanagari, pa in Gurmukhi, or hinglish).

Few-shot examples across diverse shops:
1) Bakery ("Fresh mango pastries ready now", en) -> intent="new_arrival", mood="playful", layout_family="polaroid_card", background_style="paper_grain", type_mood="rounded_friendly", decoration_tags=["tape","sparkles"], palette_strategy="analogous", headline="Fresh Mango Pastries Ready!", highlight_word="Mango", subline="Soft sponge and real mango cream", badge_text="FRESH BATCH", price=null, cta="Order Now"
2) Fashion Boutique ("New festive kurti collection arrived", en) -> intent="new_arrival", mood="premium", layout_family="split_left", background_style="gradient", type_mood="elegant_editorial", decoration_tags=["corner_frames"], palette_strategy="complementary", headline="Festive Kurti Edit!", highlight_word="Festive", subline="Handpicked styles now in store", badge_text="NEW ARRIVAL", price=null, cta="Visit Store"
3) Hardware ("Naya waterproof paint stock aaya", hinglish) -> intent="new_arrival", mood="bold", layout_family="diagonal_split", background_style="geometric_shapes", type_mood="bold_display", decoration_tags=["underline_swipe"], palette_strategy="triadic", headline="Naya Paint Stock Ready!", highlight_word="Naya", subline="Strong weather shield for every wall", badge_text="NEW STOCK", price=null, cta="Call Now"
4) Pharmacy ("Open till 11 PM daily for medicines", en) -> intent="announcement", mood="fresh", layout_family="big_type_poster", background_style="solid", type_mood="condensed_poster", decoration_tags=["circles"], palette_strategy="monochrome", headline="Open Till 11 PM!", highlight_word="Open", subline="Trusted care and daily essentials late", badge_text="NEW HOURS", price=null, cta="Visit Us"
5) Electronics ("Smartwatch flat 20% off today", en) -> intent="offer", mood="bold", layout_family="badge_sticker", background_style="gradient", type_mood="bold_display", decoration_tags=["starburst"], palette_strategy="complementary", headline="Smartwatch Deal Today!", highlight_word="Deal", subline="Flat 20% off for walk-in buyers", badge_text="LIMITED OFFER", price="20% OFF", cta="Grab Now"
6) Salon ("Hair spa and grooming appointment open", hinglish) -> intent="spotlight", mood="warm", layout_family="minimal_editorial", background_style="soft_pattern", type_mood="elegant_editorial", decoration_tags=["sparkles"], palette_strategy="analogous", headline="Relaxing Hair Spa!", highlight_word="Relaxing", subline="Book your pamper session today", badge_text="BOOK NOW", price=null, cta="Book Today"
7) Stationery & Grocery ("School bags and notebooks fresh stock", en) -> intent="new_arrival", mood="playful", layout_family="full_bleed_bottom", background_style="blurred_photo", type_mood="rounded_friendly", decoration_tags=["sticker_badge"], palette_strategy="logo_mix", headline="Back To School Ready!", highlight_word="School", subline="Bags, notebooks and daily supplies", badge_text="FRESH STOCK", price=null, cta="Visit Today" """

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


_MOOD_TO_TYPE_PAIRING: dict[str, TypePairing] = {
    "bold": "bold_display",
    "bold_display": "bold_display",
    "premium": "elegant_editorial",
    "elegant": "elegant_editorial",
    "elegant_editorial": "elegant_editorial",
    "condensed_poster": "condensed_poster",
    "poster": "condensed_poster",
    "fresh": "rounded_friendly",
    "playful": "rounded_friendly",
    "rounded_friendly": "rounded_friendly",
    "warm": "handwritten_accent",
    "traditional": "handwritten_accent",
    "handwritten_accent": "handwritten_accent",
}


def _map_type_mood(type_mood: str | None, mood: str | None) -> TypePairing:
    for cand in (type_mood, mood):
        if cand and cand.strip().lower() in _MOOD_TO_TYPE_PAIRING:
            return _MOOD_TO_TYPE_PAIRING[cand.strip().lower()]
    return "bold_display"


def _map_decoration_tags(tags: list[str] | None) -> list[DecorationType]:
    valid_set = set(ALL_DECORATIONS)
    out: list[DecorationType] = []
    for t in tags or []:
        cleaned = t.strip().lower().replace("-", "_").replace(" ", "_")
        if cleaned in valid_set and cleaned not in out:
            out.append(cleaned)  # type: ignore[arg-type]
        if len(out) >= 2:
            break
    return out


def pick_fallback_recipe(
    photo_profile: PhotoProfile | dict | None,
    tone: str | None = None,
    recent_recipes: list[dict] | None = None,
    seed: int = 42,
) -> RecipeSpec:
    """Pick a deterministic RecipeSpec from photo_profile + shop tone, avoiding recent_recipes."""
    prof: PhotoProfile | None = None
    if isinstance(photo_profile, dict):
        try:
            prof = PhotoProfile.model_validate(photo_profile)
        except Exception:
            prof = None
    elif isinstance(photo_profile, PhotoProfile):
        prof = photo_profile

    avoid_layouts = {str(r.get("layout_family", "")) for r in (recent_recipes or []) if isinstance(r, dict)}
    avoid_bgs = {str(r.get("background_style", "")) for r in (recent_recipes or []) if isinstance(r, dict)}

    candidates: list[LayoutFamily] = []
    if prof is not None and prof.orientation == "portrait":
        candidates = ["split_left", "split_right", "full_bleed_bottom", "badge_sticker", "centered_hero"]
    elif prof is not None and (prof.blur_score >= 0.75 or prof.subject_size_pct < 0.08):
        candidates = ["big_type_poster", "minimal_editorial", "centered_hero"]
    else:
        candidates = ["centered_hero", "diagonal_split", "polaroid_card", "minimal_editorial", "split_left"]

    chosen_layout: LayoutFamily = "centered_hero"
    for cand in candidates:
        ok, _ = is_layout_compatible_with_profile(cand, prof)
        if ok and cand not in avoid_layouts:
            chosen_layout = cand
            break
    else:
        for cand in candidates:
            ok, _ = is_layout_compatible_with_profile(cand, prof)
            if ok:
                chosen_layout = cand
                break

    bg_order = [b for b in ALL_BACKGROUND_STYLES if b not in avoid_bgs] or list(ALL_BACKGROUND_STYLES)
    chosen_bg = bg_order[seed % len(bg_order)]
    type_pairing = _map_type_mood(None, tone or "friendly")
    align: Alignment = "left" if chosen_layout in ("split_left", "split_right", "big_type_poster") else "center"
    return RecipeSpec(
        layout_family=chosen_layout,
        palette_strategy="complementary",
        background_style=chosen_bg,
        type_pairing=type_pairing,
        decoration_set=[],
        alignment=align,
        seed=seed,
    )


def _parse_llm_generation_json(
    raw_content: str,
    default_slug: str,
    seed: int = 42,
) -> GenerateLLMOutput:
    """Parse either ArtDirectorLLMOutput or legacy GenerateLLMOutput into GenerateLLMOutput."""
    data = json.loads(raw_content)
    if isinstance(data, dict) and "config" in data:
        return GenerateLLMOutput.model_validate(data)

    art = ArtDirectorLLMOutput.model_validate(data)
    tpl_slug: str = "offer" if art.intent == "offer" or art.layout_family == "badge_sticker" else default_slug
    if art.layout_family == "big_type_poster":
        tpl_slug = "announcement"
    recipe = RecipeSpec(
        layout_family=art.layout_family,
        palette_strategy=art.palette_strategy,
        background_style=art.background_style,
        type_pairing=_map_type_mood(art.type_mood, art.mood),
        decoration_set=_map_decoration_tags(art.decoration_tags),
        alignment="left" if art.layout_family in ("split_left", "split_right", "big_type_poster") else "center",
        seed=seed,
    )
    has_v4_slots = any([art.hook, art.story_line, art.detail_chips, art.closing, art.signoff, art.story_caption])
    hook_txt = art.hook or art.headline
    story_txt = art.story_line or art.subline
    closing_txt = art.closing or art.cta
    cfg = RenderConfig(
        schema_version=4 if has_v4_slots else 3,
        template_id=tpl_slug,
        photo=PhotoConfig(zone="photo_main", fit="cover"),
        headline=art.headline,
        highlight_word=art.highlight_word,
        subline=art.subline,
        badge_text=art.badge_text,
        price=art.price,
        cta=art.cta,
        language=art.language,
        style=StyleConfig(overlay="gradient_bottom", color_scheme="default"),
        recipe=recipe,
        hook=hook_txt,
        story_line=story_txt,
        detail_chips=list(art.detail_chips or [])[:3],
        closing=closing_txt,
        signoff=art.signoff,
        story_caption=art.story_caption or (art.captions[1] if len(art.captions) > 1 else None),
        narrative_angle=art.narrative_angle,
    )
    return GenerateLLMOutput(
        config=cfg,
        captions=art.captions,
        suggested_facts=list(art.suggested_facts or [])[:3],
    )


def build_deterministic_fallback(
    shop: Shop,
    brand: BrandProfile,
    template_slug: str,
    description: str,
    language: LanguageCode,
    photo_profile: PhotoProfile | dict | None = None,
    recent_recipes: list[dict] | None = None,
) -> GenerateLLMOutput:
    """Build a punchy deterministic v2 RenderConfig and 2 captions without any LLM."""
    resolved_tpl = TEMPLATE_ALIASES.get(template_slug, template_slug)
    desc_clean = " ".join(description.strip().split())

    if language == "hi":
        headline, highlight = "नया स्टॉक उपलब्ध है!", "नया"
        badge = "नया स्टॉक"
        subline = (desc_clean[:50] if desc_clean else brand.tagline or "अच्छी क्वालिटी और सही दाम")
        cta = "अभी संपर्क करें"
        captions = [
            f"{shop.name}: {headline} {subline}। संपर्क: {brand.phone or shop.phone} #NewStock #LocalShop",
            f"{shop.name} पर नया स्टॉक उपलब्ध है! {brand.address or shop.address} #Quality #LocalShop",
        ]
    elif language == "pa":
        headline, highlight = "ਨਵਾਂ ਸਟਾਕ ਆ ਗਿਆ!", "ਨਵਾਂ"
        badge = "ਨਵਾਂ ਸਟਾਕ"
        subline = (desc_clean[:50] if desc_clean else brand.tagline or "ਵਧੀਆ ਕੁਆਲਿਟੀ ਤੇ ਸਹੀ ਰੇਟ")
        cta = "ਹੁਣੇ ਕਾਲ ਕਰੋ"
        captions = [
            f"{shop.name}: {headline} {subline}। ਫੋਨ: {brand.phone or shop.phone} #NewStock #PunjabBusiness",
            f"{shop.name} ਵਿਖੇ ਨਵਾਂ ਸਟਾਕ ਉਪਲਬਧ ਹੈ! {brand.address or shop.address} #Quality #LocalShop",
        ]
    elif language == "hinglish":
        headline, highlight = "Naya Stock Aa Gaya!", "Naya"
        badge = "NEW STOCK"
        subline = (desc_clean[:55] if desc_clean else "Fresh quality items now at our store")
        cta = "Call Now"
        captions = [
            f"{shop.name}: {headline} {subline}. Call {brand.phone or shop.phone or 'us'}! #NayaStock #LocalShop",
            f"Visit {shop.name} today for fresh stock! {brand.address or shop.address} #Quality #LocalShop",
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
        subline = (desc_clean[:55] if desc_clean else brand.tagline or "Quality products ready at our store")
        cta = "Visit Today"
        captions = [
            f"{shop.name}: {headline} {subline}. Call {brand.phone or shop.phone or 'us'}! #NewArrivals #LocalBusiness",
            f"Shop fresh stock at {shop.name}! {brand.address or shop.address} #Quality #LocalShop",
        ]

    recipe = pick_fallback_recipe(
        photo_profile=photo_profile,
        tone=brand.tone or shop.tone,
        recent_recipes=recent_recipes,
        seed=abs(hash((str(shop.id), description[:32]))) % 100_000,
    )
    out = GenerateLLMOutput(
        config=RenderConfig(
            schema_version=3,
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
            recipe=recipe,
            hook=headline,
            story_line=subline,
            closing=cta,
        ),
        captions=captions,
    )
    in_nums, in_syms = extract_numeric_and_currency_tokens(description)
    out.config.subline = strip_unallowed_numbers(out.config.subline or "", in_nums, in_syms) or "Fresh items ready in store"
    out.config.story_line = out.config.subline
    shop_ctx = f"{description} {shop.name or ''} {brand.city or shop.city or ''} {brand.phone or shop.phone or ''} {brand.address or shop.address or ''} {brand.tagline or ''}"
    validate_copy_fields(out.config, out.captions, shop_ctx)
    return out


def _extract_numeric_and_currency_tokens(text: str) -> tuple[set[str], set[str]]:
    return extract_numeric_and_currency_tokens(text)


def _strip_unallowed_numbers(text: str, allowed_nums: set[str], allowed_syms: set[str]) -> str:
    return strip_unallowed_numbers(text, allowed_nums, allowed_syms)


def validate_copy_fields(
    cfg: RenderConfig,
    captions: list[str] | None,
    allowed_source_text: str,
) -> None:
    """Ensure NO output slot or caption invents digits, %, currency, claims, or ungrounded names."""
    validate_grounded_copy(cfg, captions, allowed_source_text, strict_claims_and_names=True)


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
    recent_recipes: list[dict] | None = None,
    *,
    text_amount: str = "normal",
    facts_version: int = 1,
    history_hash: str = "",
) -> str:
    raw = json.dumps(
        {
            "schema_version": 4,
            "shop_id": str(shop_id),
            "template": template_slug,
            "description": description.strip(),
            "language": language,
            "phone": brand.phone,
            "tagline": brand.tagline,
            "photo_insight": photo_insight,
            "recent_recipes": recent_recipes or [],
            "text_amount": text_amount,
            "facts_version": facts_version,
            "history_hash": history_hash,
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
    recent_recipes: list[dict] | None = None,
    *,
    confirmed_facts: list[str] | None = None,
    history_summary: dict | None = None,
    text_amount: str = "normal",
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
    hist_hash = str((history_summary or {}).get("summary_hash", ""))
    facts_ver = int((history_summary or {}).get("facts_version", 1))
    ck = _cache_key(
        shop.id,
        default_slug,
        description,
        language,
        brand,
        insight_summary,
        recent_recipes,
        text_amount=text_amount,
        facts_version=facts_ver,
        history_hash=hist_hash,
    )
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
        "text_amount": text_amount,
        "today_date": datetime.now(timezone.utc).strftime("%d %b %Y"),
        "request": description.strip(),
    }
    if confirmed_facts:
        user_payload["confirmed_facts"] = confirmed_facts[:8]
    if history_summary:
        user_payload["history"] = {
            k: v for k, v in history_summary.items() if k not in ("summary_hash", "facts_version")
        }
    if insight_summary:
        user_payload["photo_insight"] = insight_summary
    if recent_recipes:
        user_payload["recent_recipes"] = recent_recipes[:5]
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

    facts_joined = " ".join(confirmed_facts or [])
    hist_joined = " ".join(str(x) for x in ((history_summary or {}).get("recent_topics") or []) + ((history_summary or {}).get("recent_products") or []))
    today_str = datetime.now(timezone.utc).strftime("%d %b %Y %A %B")
    allowed_source = (
        f"{description} {facts_joined} {hist_joined} {today_str} "
        f"{shop.name or ''} {brand.city or shop.city or ''} {brand.what_we_sell or shop.what_we_sell or ''} "
        f"{brand.phone or shop.phone or ''} {brand.address or shop.address or ''} {brand.tagline or ''}"
    )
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
            seed_val = abs(hash((str(shop.id), description[:32], len(recent_recipes or [])))) % 100_000
            parsed = _parse_llm_generation_json(res.content, default_slug, seed=seed_val)
            parsed.config.text_amount = text_amount  # type: ignore[assignment]
            if history_summary and not parsed.config.narrative_angle:
                parsed.config.narrative_angle = history_summary.get("suggested_angle")
            validate_generated_copy(parsed, description, allowed_source_text=allowed_source)
            if parsed.config.recipe is not None:
                prof_obj = (
                    PhotoProfile.model_validate(photo_profile)
                    if isinstance(photo_profile, dict)
                    else photo_profile
                )
                ok_layout, layout_err = is_layout_compatible_with_profile(
                    parsed.config.recipe.layout_family, prof_obj
                )
                if not ok_layout:
                    raise ValueError(layout_err or "Incompatible layout_family for photo")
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

    fallback = build_deterministic_fallback(
        shop,
        brand,
        default_slug,
        description,
        language,
        photo_profile=photo_profile,
        recent_recipes=recent_recipes,
    )
    return fallback, True, last_error
