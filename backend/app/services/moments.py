import json
import re
import uuid
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.llm.base import LLMProvider, LLMProviderError, LLMRateLimitError
from app.llm.schemas import GenerateLLMOutput
from app.models import BrandProfile, LLMUsageLog, Post, Shop
from app.renderer.schemas import (
    LanguageCode,
    MomentType,
    PhotoConfig,
    RecipeSpec,
    RenderConfig,
    StyleConfig,
    StyleLevel,
)
from app.repositories.base import TenantRepository
from app.services.post_generation import (
    QuotaExceededError,
    _extract_numeric_and_currency_tokens,
    _strip_unallowed_numbers,
    check_daily_quota,
    validate_copy_fields,
)

MOMENT_SYSTEM_PROMPT = """You write warm, natural first-person "Daily Moment" captions for local shop owners. Return ONLY valid JSON:
{
  "headline": "<short 2-5 word photo caption>",
  "subline": "<1 short warm first-person sentence, max 10 words>",
  "captions": ["<1-2 warm first-person sentences + 3-5 local hashtags including shop city>"]
}
Rules:
- First-person voice ("We", "Our", "Humne", "Aaj"). Warm, genuine, everyday tone.
- NO sales language, NO discounts, NO offers, NO "buy now", NO "hurry".
- NEVER invent numbers, prices, percentages, or claims. Use numbers ONLY if typed in request.
- NEVER copy request verbatim as headline.
- Match requested language: en, hi (Devanagari), pa (Gurmukhi), or hinglish.

Few-shot examples:
1) Bakery (bought_today, en, Pune): "Got fresh Alphonso mangoes from the market" -> headline="Fresh Mangoes Arrived", subline="Picked up sweet mangoes this morning for today's bakes", captions=["Picked up fresh Alphonso mangoes from the market this morning. Can't wait to bake with them! #PuneBakery #FreshIngredients #LocalShop #Pune"]
2) Boutique (behind_the_scenes, hinglish, Jaipur): "Tailoring new festive kurtis" -> headline="Behind The Scenes", subline="Stitching fresh festive pieces with care today", captions=["Aaj studio me naye festive kurtis ki stitching chal rahi hai. Har piece pyaar se ban raha hai! #JaipurBoutique #HandmadeWithLove #Jaipur #LocalBusiness"]
3) Hardware (fresh_stock, hi, Indore): "सुबह नया सामान उतरा है" -> headline="सुबह की ताज़ा शुरुआत", subline="आज दुकान पर नया सामान सजाया जा रहा है", captions=["आज सुबह दुकान पर नया सामान उतारा और सब अच्छे से सजाया। आपका दिन शुभ हो! #IndoreShop #LocalMarket #Indore #DailyUpdate"]
4) Pharmacy (thank_you, pa, Ludhiana): "Regular customers visited today" -> headline="ਦਿਲੋਂ ਧੰਨਵਾਦ", subline="ਤੁਹਾਡੇ ਭਰੋਸੇ ਲਈ ਸਾਡੀ ਪੂਰੀ ਟੀਮ ਵੱਲੋਂ ਸ਼ੁਕਰੀਆ", captions=["ਅੱਜ ਫਿਰ ਸਾਡੇ ਪੁਰਾਣੇ ਗਾਹਕਾਂ ਨਾਲ ਮਿਲ ਕੇ ਬਹੁਤ ਵਧੀਆ ਲੱਗਿਆ। ਤੁਹਾਡੇ ਭਰੋਸੇ ਲਈ ਧੰਨਵਾਦ! #Ludhiana #LocalCare #Punjab #ThankYou"]
5) Stationery (working_on, en, Kochi): "Organizing notebooks for school season" -> headline="Getting Shelves Ready", subline="Sorting colorful notebooks at our counter this afternoon", captions=["Spending a quiet afternoon organizing fresh notebooks and pens on our shelves. #KochiStationery #ShopLife #Kochi #LocalStore"]"""


class _MomentLLMOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    headline: str
    subline: str = ""
    hook: str | None = None
    story_line: str | None = None
    detail_chips: list[str] = Field(default_factory=list, max_length=3)
    closing: str | None = None
    signoff: str | None = None
    story_caption: str | None = None
    narrative_angle: str | None = None
    suggested_facts: list[str] = Field(default_factory=list, max_length=3)
    captions: list[str] = Field(default_factory=list, max_length=2)


_FALLBACK_MOMENTS: dict[LanguageCode, dict[MomentType, tuple[str, str, str]]] = {
    "en": {
        "bought_today": ("Picked Up Fresh Today", "Brought in fresh supplies for our shop today", "Started the morning picking up fresh items for our shelves."),
        "fresh_stock": ("Freshly Unpacked Today", "Just unpacked new arrivals at the counter", "Unpacked fresh items at our shop today and arranged the shelves."),
        "behind_the_scenes": ("Behind The Scenes", "A peek into our daily work at the shop", "Sharing a quiet moment from behind our counter today."),
        "thank_you": ("Thank You Neighbors", "Grateful for everyone who visited us today", "Thank you to everyone who stopped by our shop today."),
        "shop_update": ("Today At Our Shop", "Sharing a quick update from our store", "Wishing everyone a wonderful day from our shop."),
        "working_on": ("In Progress Today", "Putting things together with care today", "Working on something thoughtful at the shop today."),
        "custom": ("A Moment From Us", "Sharing a small glimpse of our day", "Sharing a quick moment from our shop today."),
    },
    "hinglish": {
        "bought_today": ("Aaj Naya Samaan Liya", "Subah shop ke liye fresh samaan le aaye", "Aaj subah market se shop ke liye fresh samaan laaye hain."),
        "fresh_stock": ("Aaj Ki Fresh Shuruaat", "Dukan par naya samaan sajaya ja raha hai", "Aaj shop par naya samaan khol kar shelves par lagaya."),
        "behind_the_scenes": ("Dukan Ke Peeche Ki Jhalak", "Aaj kaam ke beech ka ek pyara pal", "Aaj humari team shop par dil se kaam kar rahi hai."),
        "thank_you": ("Dil Se Shukriya", "Aaj aane wale sabhi doston ka dhanyavaad", "Aaj shop par aane aur bharosa rakhne ke liye dil se shukriya."),
        "shop_update": ("Aaj Ka Shop Update", "Dukan se ek chhota sa update aapke liye", "Humari shop ki taraf se aap sabko ek pyara namaste."),
        "working_on": ("Aaj Kuch Khaas Tayyari", "Dukan par nayi cheezein ready ho rahi hain", "Aaj shop par kuch naya aur achha tayyar kar rahe hain."),
        "custom": ("Shop Se Ek Pal", "Aaj ke din ki ek chhoti si jhalak", "Aaj ki ek chhoti si jhalak humari dukan se."),
    },
    "hi": {
        "bought_today": ("आज की ताज़ा खरीदारी", "आज सुबह दुकान के लिए नया सामान लाए", "आज सुबह बाज़ार से दुकान के लिए ताज़ा सामान लाए हैं।"),
        "fresh_stock": ("ताज़ा शुरुआत आज", "दुकान की अलमारियां आज नए रूप में सजीं", "आज दुकान पर नया सामान अच्छे से सजाया है।"),
        "behind_the_scenes": ("काम के पीछे की झलक", "आज हमारी दुकान के काम का एक पल", "आज दुकान पर पूरे मन से काम करते हुए एक छोटा सा पल।"),
        "thank_you": ("दिल से धन्यवाद", "आज पधारने वाले सभी ग्राहकों का आभार", "आज हमारी दुकान पर आने के लिए आप सभी का दिल से धन्यवाद।"),
        "shop_update": ("आज का दुकान अपडेट", "हमारी दुकान की ओर से एक छोटा संदेश", "हमारी दुकान की तरफ से आप सभी को शुभ दिन।"),
        "working_on": ("आज की तैयारी", "आज दुकान पर कुछ नया संवार रहे हैं", "आज दुकान पर कुछ खास तैयार करने में जुटे हैं।"),
        "custom": ("दुकान से एक पल", "आज के दिन की एक प्यारी झलक", "आज हमारे काम के दिन की एक छोटी सी झलक।"),
    },
    "pa": {
        "bought_today": ("ਅੱਜ ਦੀ ਤਾਜ਼ਾ ਖਰੀਦ", "ਅੱਜ ਸਵੇਰੇ ਦੁਕਾਨ ਲਈ ਤਾਜ਼ਾ ਸਮਾਨ ਲਿਆਂਦਾ", "ਅੱਜ ਸਵੇਰੇ ਮਾਰਕੀਟ ਤੋਂ ਦੁਕਾਨ ਲਈ ਤਾਜ਼ਾ ਸਮਾਨ ਲਿਆਂਦਾ ਹੈ।"),
        "fresh_stock": ("ਅੱਜ ਦੀ ਨਵੀਂ ਸ਼ੁਰੂਆਤ", "ਦੁਕਾਨ ਦੀਆਂ ਸ਼ੈਲਫਾਂ ਅੱਜ ਸਜਾਈਆਂ ਗਈਆਂ", "ਅੱਜ ਦੁਕਾਨ ਤੇ ਨਵਾਂ ਸਮਾਨ ਖੋਲ੍ਹ ਕੇ ਸਜਾਇਆ ਹੈ।"),
        "behind_the_scenes": ("ਕੰਮ ਦੇ ਪਿੱਛੇ ਦੀ ਝਲਕ", "ਅੱਜ ਸਾਡੀ ਦੁਕਾਨ ਦੇ ਕੰਮ ਦਾ ਇੱਕ ਪਲ", "ਅੱਜ ਦੁਕਾਨ ਤੇ ਪੂਰੀ ਲਗਨ ਨਾਲ ਕੰਮ ਕਰਦੇ ਹੋਏ ਇੱਕ ਪਲ।"),
        "thank_you": ("ਦਿਲੋਂ ਧੰਨਵਾਦ", "ਅੱਜ ਆਉਣ ਵਾਲੇ ਸਾਰੇ ਗਾਹਕਾਂ ਦਾ ਸ਼ੁਕਰੀਆ", "ਅੱਜ ਸਾਡੀ ਦੁਕਾਨ ਤੇ ਆਉਣ ਲਈ ਤੁਹਾਡਾ ਸਾਰਿਆਂ ਦਾ ਦਿਲੋਂ ਧੰਨਵਾਦ।"),
        "shop_update": ("ਅੱਜ ਦਾ ਅੱਪਡੇਟ", "ਸਾਡੀ ਦੁਕਾਨ ਵੱਲੋਂ ਇੱਕ ਛੋਟਾ ਸੁਨੇਹਾ", "ਸਾਡੀ ਦੁਕਾਨ ਵੱਲੋਂ ਤੁਹਾਨੂੰ ਸਾਰਿਆਂ ਨੂੰ ਸ਼ੁਭ ਦਿਨ।"),
        "working_on": ("ਅੱਜ ਦੀ ਤਿਆਰੀ", "ਅੱਜ ਦੁਕਾਨ ਤੇ ਕੁਝ ਨਵਾਂ ਤਿਆਰ ਹੋ ਰਿਹਾ ਹੈ", "ਅੱਜ ਦੁਕਾਨ ਤੇ ਬੜੇ ਪਿਆਰ ਨਾਲ ਕੁਝ ਨਵਾਂ ਤਿਆਰ ਕਰ ਰਹੇ ਹਾਂ।"),
        "custom": ("ਦੁਕਾਨ ਤੋਂ ਇੱਕ ਪਲ", "ਅੱਜ ਦੇ ਦਿਨ ਦੀ ਇੱਕ ਪਿਆਰੀ ਝਲਕ", "ਅੱਜ ਸਾਡੀ ਦੁਕਾਨ ਦੇ ਦਿਨ ਦੀ ਇੱਕ ਛੋਟੀ ਝਲਕ।"),
    },
}

STATIC_IDEA_BANK: dict[str, list[dict[str, str]]] = {
    "bakery": [
        {"moment_type": "behind_the_scenes", "prompt": "Morning batter mixing before opening"},
        {"moment_type": "bought_today", "prompt": "Picked up fresh seasonal fruits for today's bakes"},
        {"moment_type": "thank_you", "prompt": "Grateful for everyone who stopped by for tea-time treats"},
    ],
    "boutique": [
        {"moment_type": "working_on", "prompt": "Steaming and folding new fabrics at the studio"},
        {"moment_type": "behind_the_scenes", "prompt": "Matching thread and buttons for custom stitching"},
        {"moment_type": "shop_update", "prompt": "Freshly arranged display rack ready for visitors"},
    ],
    "default": [
        {"moment_type": "fresh_stock", "prompt": "Just unpacked fresh boxes and organized our shelves"},
        {"moment_type": "behind_the_scenes", "prompt": "Morning tea and opening routine at the counter"},
        {"moment_type": "thank_you", "prompt": "Thankful to our regulars who visited us today"},
        {"moment_type": "working_on", "prompt": "Preparing orders carefully for neighborhood families"},
    ],
}

_WEEKLY_IDEA_CACHE: dict[str, list[dict[str, str]]] = {}


def _city_hashtags(city: str | None) -> str:
    clean_city = re.sub(r"[^A-Za-z0-9]", "", (city or "").strip())
    tags = ["#LocalShop", "#DailyMoment", "#SupportLocal"]
    if clean_city:
        tags.insert(0, f"#{clean_city}")
    return " ".join(tags[:4])


def build_moment_fallback(
    shop: Shop,
    brand: BrandProfile,
    moment_type: MomentType,
    description: str,
    language: LanguageCode,
    style_level: StyleLevel = "plain",
) -> GenerateLLMOutput:
    """Deterministic, zero-digit localized moment caption + config."""
    lang_map = _FALLBACK_MOMENTS.get(language, _FALLBACK_MOMENTS["en"])
    hl, sub, cap_body = lang_map.get(moment_type, lang_map["custom"])
    city = brand.city or shop.city or ""
    tags = _city_hashtags(city)

    desc_clean = " ".join((description or "").strip().split())
    in_nums, in_syms = _extract_numeric_and_currency_tokens(desc_clean)
    if desc_clean and len(desc_clean.split()) <= 10:
        sub_cand = _strip_unallowed_numbers(desc_clean, in_nums, in_syms)
        if sub_cand:
            sub = sub_cand

    caption = f"{cap_body} {tags}".strip()
    cfg = RenderConfig(
        schema_version=3,
        template_id="new_stock",
        photo=PhotoConfig(zone="photo_main", fit="cover"),
        headline=hl,
        subline=sub,
        language=language,
        intent="moment",
        moment_type=moment_type,
        style_level=style_level,
        show_date_stamp=(style_level == "simple"),
        style=StyleConfig(overlay="gradient_bottom", color_scheme="default"),
        recipe=RecipeSpec(layout_family="full_bleed_bottom", palette_strategy="photo_only", background_style="gradient"),
    )
    validate_copy_fields(cfg, [caption], f"{desc_clean} {brand.phone or shop.phone} {brand.address or shop.address}")
    return GenerateLLMOutput(config=cfg, captions=[caption])


def generate_moment_layout_and_captions(
    db: Session,
    provider: LLMProvider,
    shop: Shop,
    brand: BrandProfile,
    moment_type: MomentType,
    description: str,
    language: LanguageCode,
    style_level: StyleLevel = "plain",
    *,
    confirmed_facts: list[str] | None = None,
    history_summary: dict | None = None,
    text_amount: str = "normal",
) -> tuple[GenerateLLMOutput, bool, str | None]:
    """Single-call LLM generator for Daily Moments; falls back cleanly on quota/LLM errors."""
    settings = get_settings()
    try:
        check_daily_quota(db, shop)
    except QuotaExceededError as exc:
        out = build_moment_fallback(shop, brand, moment_type, description, language, style_level)
        out.config.text_amount = text_amount  # type: ignore[assignment]
        return out, True, str(exc)

    payload_dict: dict = {
        "shop": {
            "name": shop.name,
            "what_we_sell": brand.what_we_sell or shop.what_we_sell or shop.business_type,
            "city": brand.city or shop.city,
            "tone": brand.tone or shop.tone,
        },
        "moment_type": moment_type,
        "language": language,
        "text_amount": text_amount,
        "today_date": datetime.now(timezone.utc).strftime("%d %b %Y"),
        "request": (description or moment_type.replace("_", " ")).strip(),
    }
    if confirmed_facts:
        payload_dict["confirmed_facts"] = confirmed_facts[:8]
    if history_summary:
        payload_dict["history"] = {
            k: v for k, v in history_summary.items() if k not in ("summary_hash", "facts_version")
        }
    user_prompt = json.dumps(payload_dict, ensure_ascii=False)

    last_err: str | None = None
    facts_joined = " ".join(confirmed_facts or [])
    hist_joined = " ".join(str(x) for x in ((history_summary or {}).get("recent_topics") or []) + ((history_summary or {}).get("recent_products") or []))
    today_str = datetime.now(timezone.utc).strftime("%d %b %Y %A %B")
    allowed_source = (
        f"{description} {facts_joined} {hist_joined} {today_str} "
        f"{shop.name or ''} {brand.city or shop.city or ''} {brand.what_we_sell or shop.what_we_sell or ''} "
        f"{brand.phone or shop.phone or ''} {brand.address or shop.address or ''}"
    )
    for attempt in range(2):
        try:
            prompt_msg = user_prompt if attempt == 0 else f"{user_prompt}\n\nFix validation error: {last_err}"
            res = provider.complete_json(MOMENT_SYSTEM_PROMPT, prompt_msg, max_tokens=min(480, settings.groq_max_tokens))
            db.add(
                LLMUsageLog(
                    shop_id=shop.id,
                    action="moment",
                    model=res.model,
                    prompt_tokens=res.prompt_tokens,
                    completion_tokens=res.completion_tokens,
                    total_tokens=res.total_tokens,
                    cached=False,
                )
            )
            parsed = _MomentLLMOutput.model_validate_json(res.content)
            hook_txt = parsed.hook or parsed.headline
            story_txt = parsed.story_line or parsed.subline
            cfg = RenderConfig(
                schema_version=4,
                template_id="new_stock",
                photo=PhotoConfig(zone="photo_main", fit="cover"),
                headline=parsed.headline,
                subline=parsed.subline,
                language=language,
                intent="moment",
                moment_type=moment_type,
                style_level=style_level,
                show_date_stamp=(style_level == "simple"),
                style=StyleConfig(overlay="gradient_bottom", color_scheme="default"),
                recipe=RecipeSpec(layout_family="full_bleed_bottom", palette_strategy="photo_only", background_style="gradient"),
                hook=hook_txt,
                story_line=story_txt,
                detail_chips=list(parsed.detail_chips or [])[:3],
                closing=parsed.closing,
                signoff=parsed.signoff,
                text_amount=text_amount,  # type: ignore[arg-type]
                story_caption=parsed.story_caption or (parsed.captions[1] if len(parsed.captions) > 1 else None),
                narrative_angle=parsed.narrative_angle or ((history_summary or {}).get("suggested_angle")),
            )
            validate_copy_fields(cfg, parsed.captions, allowed_source)
            captions = parsed.captions or build_moment_fallback(shop, brand, moment_type, description, language, style_level).captions
            return GenerateLLMOutput(
                config=cfg,
                captions=captions[:2],
                suggested_facts=list(parsed.suggested_facts or [])[:3],
            ), False, None
        except (LLMRateLimitError, LLMProviderError) as exc:
            last_err = str(exc)
            break
        except (ValidationError, json.JSONDecodeError, ValueError) as exc:
            last_err = str(exc)

    return build_moment_fallback(shop, brand, moment_type, description, language, style_level), True, last_err


def get_moment_ideas(
    db: Session,
    provider: LLMProvider | None,
    shop: Shop,
    brand: BrandProfile,
    language: LanguageCode = "en",
    *,
    use_llm: bool = False,
) -> list[dict[str, str]]:
    """Return localized moment ideas from static bank + optional weekly cached LLM call."""
    what = (brand.what_we_sell or shop.what_we_sell or shop.business_type or "").lower()
    base_key = "default"
    for k in STATIC_IDEA_BANK:
        if k != "default" and k in what:
            base_key = k
            break
    ideas = list(STATIC_IDEA_BANK[base_key])
    try:
        from app.services.shop_memory import build_compact_history_summary

        mem = build_compact_history_summary(db, shop.id)
        if mem.get("recent_products"):
            recent_item = mem["recent_products"][-1]
            ideas.insert(
                0,
                {
                    "moment_type": "behind_the_scenes",
                    "prompt": f"Follow up on your recent {recent_item} post with a counter photo",
                },
            )
    except Exception:
        mem = {}

    week_key = f"{shop.id}:{datetime.now(timezone.utc).strftime('%Y-W%W')}:{language}"
    if week_key in _WEEKLY_IDEA_CACHE:
        return _WEEKLY_IDEA_CACHE[week_key]

    if use_llm and provider is not None:
        try:
            check_daily_quota(db, shop)
            res = provider.complete_json(
                'Return ONLY JSON {"ideas":[{"moment_type":"behind_the_scenes|bought_today|fresh_stock|thank_you|shop_update|working_on","prompt":"<short 6-10 word idea, no numbers>"}]} with 4 everyday non-sales photo ideas.',
                json.dumps(
                    {
                        "what_we_sell": what,
                        "city": brand.city or shop.city,
                        "language": language,
                        "recent_topics": mem.get("recent_topics", [])[:3] if isinstance(mem, dict) else [],
                    }
                ),
                max_tokens=300,
            )
            db.add(
                LLMUsageLog(
                    shop_id=shop.id,
                    action="moment_ideas",
                    model=res.model,
                    prompt_tokens=res.prompt_tokens,
                    completion_tokens=res.completion_tokens,
                    total_tokens=res.total_tokens,
                    cached=False,
                )
            )
            data = json.loads(res.content)
            raw_ideas = data.get("ideas") or []
            cleaned = [
                {"moment_type": str(it.get("moment_type", "custom")), "prompt": str(it.get("prompt", ""))}
                for it in raw_ideas
                if isinstance(it, dict) and it.get("prompt")
            ]
            if cleaned:
                _WEEKLY_IDEA_CACHE[week_key] = cleaned[:5]
                return _WEEKLY_IDEA_CACHE[week_key]
        except Exception:
            pass
    return ideas


def clear_moment_caches() -> None:
    _WEEKLY_IDEA_CACHE.clear()


def get_shop_activity(db: Session, shop_id: uuid.UUID) -> dict:
    """Compute today's and this week's posting activity via TenantRepository."""
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=today_start.weekday())

    repo = TenantRepository(db, Post, shop_id)
    posts_today = db.execute(
        select(func.count()).select_from(repo._base_stmt().where(Post.created_at >= today_start).subquery())
    ).scalar_one()
    posts_this_week = db.execute(
        select(func.count()).select_from(repo._base_stmt().where(Post.created_at >= week_start).subquery())
    ).scalar_one()

    return {
        "posts_today": int(posts_today),
        "posts_this_week": int(posts_this_week),
        "posted_today": int(posts_today) > 0,
    }
