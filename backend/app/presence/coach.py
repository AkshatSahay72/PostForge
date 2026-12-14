import json
import uuid
from datetime import date, datetime, timedelta, timezone

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.llm.base import LLMProvider, LLMProviderError, LLMRateLimitError
from app.models import BrandProfile, LLMUsageLog, Shop
from app.models.presence import IGSnapshot, PlanTask, PresenceReport, WeeklyPlan
from app.presence.analysis import AnalysisResult, analyze_snapshot
from app.presence.provider import IGSyncPayload
from app.renderer.schemas import LanguageCode
from app.repositories.base import TenantRepository
from app.services.post_generation import check_daily_quota

COACH_SYSTEM_PROMPT = """You are a friendly social media coach for a local shop owner.
Return ONLY valid JSON matching this schema:
{
  "summary": "<1-2 encouraging sentences, max 220 chars>",
  "top_actions": [
    {"issue_code": "<code from findings>", "title": "<short action, max 60 chars>", "how_to": "<simple step, max 150 chars>"}
  ],
  "suggested_bio": "<ready-to-copy Instagram bio with shop specialty + phone + city, max 140 chars>",
  "caption_ideas": ["<idea 1>", "<idea 2>", "<idea 3>", "<idea 4>", "<idea 5>"]
}
Rules:
- Return at most 3 top_actions.
- Use VERY simple everyday words. NEVER use jargon like 'reach', 'CTR', 'impressions', 'algorithm', or 'funnel'. Say 'how many people saw your post' instead.
- NEVER invent numbers; only reference numbers present in the input metrics.
- Write in the requested language (en, hi in Devanagari, pa in Gurmukhi, or hinglish)."""


class CoachAction(BaseModel):
    model_config = ConfigDict(extra="ignore")

    issue_code: str = "GENERAL"
    title: str = Field(max_length=80)
    how_to: str = Field(max_length=200)


class CoachOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    summary: str = Field(max_length=260)
    top_actions: list[CoachAction] = Field(min_length=1, max_length=3)
    suggested_bio: str = Field(max_length=150)
    caption_ideas: list[str] = Field(default_factory=list, max_length=5)


_FALLBACK_ACTIONS_EN: dict[str, tuple[str, str]] = {
    "MISSING_BIO": ("Write a clear 2-line bio", "Tell buyers what you sell, your area, and your phone number."),
    "MISSING_CONTACT_IN_BIO": ("Add your phone in bio", "Put your WhatsApp/call number in your profile so buyers can reach you fast."),
    "MISSING_LINK": ("Add your WhatsApp link", "Add a wa.me/91<your-number> link or Google Maps link in your profile."),
    "MISSING_LOCATION": ("Add your shop address", "Write your market/road and city name so nearby buyers trust your shop."),
    "MISSING_PROFILE_PHOTO": ("Upload your shop logo", "Use your shop logo or storefront photo as your profile picture."),
    "LOW_POST_FREQUENCY": ("Post 3 times this week", "Share 3 real product photos on Tue, Thu, and Sat using PostForge."),
    "INCONSISTENT_GAPS": ("Keep a steady schedule", "Avoid 1-week gaps; post at least every 2-3 days."),
    "NO_REELS_OR_CAROUSELS": ("Share a short product clip", "Record a 10-second phone video showing fresh stock arriving."),
    "LOW_ENGAGEMENT": ("Ask a simple question", "End your caption with 'Comment RATE for today's price'."),
    "CAPTIONS_MISSING_CTA": ("Tell people how to buy", "Always add 'Call or WhatsApp <phone> to order' at the end."),
    "CAPTIONS_MISSING_HASHTAGS": ("Add 4 local hashtags", "Include your city and product tags like #Khanna #LocalShop."),
    "CAPTIONS_TOO_SHORT": ("Add product details", "Mention brand, size, or delivery info in 2 short lines."),
}

_FALLBACK_ACTIONS_HINGLISH: dict[str, tuple[str, str]] = {
    "MISSING_BIO": ("Apna 2-line bio likhein", "Bio me batayein aap kya bechte hain, kahan dukaan hai, aur phone number."),
    "MISSING_CONTACT_IN_BIO": ("Bio me phone number daalein", "Apna WhatsApp/call number profile me daalein taaki customer turant call karein."),
    "MISSING_LINK": ("WhatsApp link lagayein", "Profile me wa.me/91<number> ya Google Maps link add karein."),
    "MISSING_LOCATION": ("Dukaan ka address likhein", "Apni market aur shehar ka naam likhein taaki aas-paas ke log bharosa karein."),
    "MISSING_PROFILE_PHOTO": ("Shop logo lagayein", "Apni profile photo par dukaan ka logo ya board lagayein."),
    "LOW_POST_FREQUENCY": ("Is hafte 3 post daalein", "Mangal, Guruvar aur Shanivar ko PostForge se 3 real photo post karein."),
    "INCONSISTENT_GAPS": ("Regular post karte rahein", "Lamba gap na rakhein; har 2-3 din me ek post zaroor daalein."),
    "NO_REELS_OR_CAROUSELS": ("Chhota product video daalein", "Naye stock ka 10-second phone video banakar daalein."),
    "LOW_ENGAGEMENT": ("Caption me sawaal poochein", "Aakhir me likhein: 'Aaj ka rate jaanne ke liye CALL ya DM karein'."),
    "CAPTIONS_MISSING_CTA": ("Order karne ka tareeka batayein", "Har caption ke end me apna phone number aur 'Visit Today' likhein."),
    "CAPTIONS_MISSING_HASHTAGS": ("4 local hashtags lagayein", "Apne shehar aur product ke tags daalein jaise #Khanna #LocalShop."),
    "CAPTIONS_TOO_SHORT": ("Thodi detail aur likhein", "Brand name aur delivery ke baare me 2 chhoti lines likhein."),
}


def _fallback_coach_output(
    shop: Shop,
    brand: BrandProfile,
    analysis: AnalysisResult,
    language: LanguageCode,
) -> CoachOutput:
    phone = brand.phone or shop.phone or "9876543210"
    address = brand.address or shop.address or "Main Market"
    table = _FALLBACK_ACTIONS_HINGLISH if language == "hinglish" else _FALLBACK_ACTIONS_EN

    actions: list[CoachAction] = []
    for f in analysis.findings[:3]:
        title, how_to = table.get(f.issue_code, ("Post a fresh product photo", f.plain_summary[:150]))
        actions.append(CoachAction(issue_code=f.issue_code, title=title[:80], how_to=how_to[:200]))

    if not actions:
        actions.append(
            CoachAction(
                issue_code="KEEP_GOING",
                title="Keep posting 3x a week",
                how_to="Your profile looks good! Share 3 fresh product photos this week.",
            )
        )

    if language == "hinglish":
        summary = f"Badhiya shuruat! Aapka score {analysis.overall_score}/100 hai. Is hafte bas yeh 3 aasan kaam karein."
        bio = f"{shop.name} | {shop.business_type} | {address} | Call: {phone}"[:140]
        ideas = [
            f"Naya stock aa gaya hai! Aaj hi {shop.name} par aayein.",
            f"Best quality aur sahi rate — call karein {phone}.",
            "Customer ki pasand: hamara sabse zyada bikne wala item!",
            "Weekend special offer — sirf is hafte ke liye!",
            f"Home delivery available! WhatsApp karein {phone}.",
        ]
    elif language == "hi":
        summary = f"अच्छी शुरुआत! आपका स्कोर {analysis.overall_score}/100 है। इस हफ्ते ये 3 आसान काम करें।"
        bio = f"{shop.name} | {address} | संपर्क: {phone}"[:140]
        ideas = [
            f"नया स्टॉक आ गया है! आज ही {shop.name} आएं।",
            f"बेहतरीन क्वालिटी और सही दाम — कॉल करें {phone}।",
            "ग्राहकों की पहली पसंद — आज ही देखें!",
            "सीमित समय का खास ऑफर — संपर्क करें।",
            f"तेज़ डिलीवरी उपलब्ध — व्हाट्सएप करें {phone}।",
        ]
    elif language == "pa":
        summary = f"ਵਧੀਆ ਸ਼ੁਰੂਆਤ! ਤੁਹਾਡਾ ਸਕੋਰ {analysis.overall_score}/100 ਹੈ। ਇਸ ਹਫ਼ਤੇ ਇਹ 3 ਆਸਾਨ ਕੰਮ ਕਰੋ।"
        bio = f"{shop.name} | {address} | ਫੋਨ: {phone}"[:140]
        ideas = [
            f"ਨਵਾਂ ਸਟਾਕ ਆ ਗਿਆ ਹੈ! ਅੱਜ ਹੀ {shop.name} ਆਓ।",
            f"ਵਧੀਆ ਕੁਆਲਿਟੀ ਅਤੇ ਸਹੀ ਰੇਟ — ਕਾਲ ਕਰੋ {phone}।",
            "ਗਾਹਕਾਂ ਦੀ ਪਹਿਲੀ ਪਸੰਦ — ਅੱਜ ਹੀ ਵੇਖੋ!",
            "ਖ਼ਾਸ ਆਫਰ — ਸਿਰਫ਼ ਇਸ ਹਫ਼ਤੇ ਲਈ!",
            f"ਤੇਜ਼ ਡਿਲੀਵਰੀ ਉਪਲਬਧ — ਫੋਨ ਕਰੋ {phone}।",
        ]
    else:
        summary = f"Great start! Your score is {analysis.overall_score}/100. Focus on these 3 simple steps this week."
        bio = f"{shop.name} | {shop.business_type} | {address} | Call {phone}"[:140]
        ideas = [
            f"Fresh stock just arrived at {shop.name}!",
            f"Best quality at fair prices — call {phone} today.",
            "Customer favorite of the week — check it out in store!",
            "Weekend special offer — limited stock available!",
            f"Fast local delivery — message us on {phone}.",
        ]

    return CoachOutput(
        summary=summary[:260],
        top_actions=actions,
        suggested_bio=bio[:150],
        caption_ideas=ideas[:5],
    )


def build_weekly_plan_items(
    shop: Shop,
    language: LanguageCode,
    today: date | None = None,
    memory_summary: dict | None = None,
) -> list[dict]:
    """Generate 3 suggested posts for the week linked to PostForge templates + prefill."""
    ref = today or date.today()
    recent_prod = ((memory_summary or {}).get("recent_products") or [None])[-1]
    cat = recent_prod or shop.business_type or "shop"
    # Lightweight seasonal/festival hook by month
    month_hook = {
        1: "Lohri / New Year",
        3: "Holi",
        4: "Baisakhi",
        8: "Independence Day / Rakhi",
        10: "Diwali / Navratri",
        11: "Diwali / Wedding Season",
        12: "Winter / Year-End",
    }.get(ref.month, "Weekend Special")

    if language == "hinglish":
        return [
            {
                "day": "Tuesday",
                "title": "Aaj Ka Moment: Naya Stock",
                "template_id": "new_stock",
                "language": "hinglish",
                "prefill": {
                    "intent": "moment",
                    "moment_type": "fresh_stock",
                    "style_level": "plain",
                    "description": f"Hamari {cat} dukaan me aaj fresh maal aaya hai",
                },
            },
            {
                "day": "Thursday",
                "title": f"{month_hook} Offer Post",
                "template_id": "offer",
                "language": "hinglish",
                "prefill": {
                    "intent": "promo",
                    "style_level": "designed",
                    "description": f"{month_hook} special discount hamari {cat} items par — limited time",
                },
            },
            {
                "day": "Saturday",
                "title": "Dukaan Behind the Scenes",
                "template_id": "announcement",
                "language": "hinglish",
                "prefill": {
                    "intent": "moment",
                    "moment_type": "behind_the_scenes",
                    "style_level": "simple",
                    "description": f"{shop.name} par aaj ke orders aur kaam ki jhalak",
                },
            },
        ]

    return [
        {
            "day": "Tuesday",
            "title": "Daily Moment: Fresh Arrivals",
            "template_id": "new_stock",
            "language": language,
            "prefill": {
                "intent": "moment",
                "moment_type": "fresh_stock",
                "style_level": "plain",
                "description": f"Just unpacked fresh {cat} stock today at {shop.name}",
            },
        },
        {
            "day": "Thursday",
            "title": f"{month_hook} Offer",
            "template_id": "offer",
            "language": language,
            "prefill": {
                "intent": "promo",
                "style_level": "designed",
                "description": f"{month_hook} special offer on popular {cat} items this week",
            },
        },
        {
            "day": "Saturday",
            "title": "Daily Moment: Shop Update",
            "template_id": "announcement",
            "language": language,
            "prefill": {
                "intent": "moment",
                "moment_type": "shop_update",
                "style_level": "simple",
                "description": f"Ready at {shop.name} to serve our regular customers today",
            },
        },
    ]


def current_week_start(today: date | None = None) -> date:
    d = today or date.today()
    return d - timedelta(days=d.weekday())


def generate_presence_report(
    db: Session,
    provider: LLMProvider,
    shop: Shop,
    brand: BrandProfile,
    language: LanguageCode = "en",
    *,
    force_refresh: bool = False,
) -> tuple[PresenceReport, WeeklyPlan, list[PlanTask], bool]:
    """Generate or return cached weekly PresenceReport + WeeklyPlan + PlanTasks.

    Uses at most ONE LLM call, counts toward shop daily quota, never sends images/tokens.
    Returns (report, weekly_plan, tasks, cached).
    """
    week_start = current_week_start()
    week_dt = datetime.combine(week_start, datetime.min.time(), tzinfo=timezone.utc)

    if not force_refresh:
        existing_report = db.execute(
            select(PresenceReport)
            .where(PresenceReport.shop_id == shop.id)
            .where(PresenceReport.language == language)
            .where(PresenceReport.created_at >= week_dt)
            .order_by(PresenceReport.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        existing_plan = db.execute(
            select(WeeklyPlan)
            .where(WeeklyPlan.shop_id == shop.id)
            .where(WeeklyPlan.week_start == week_start)
            .order_by(WeeklyPlan.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if existing_report is not None and existing_plan is not None:
            tasks = list(
                db.execute(
                    select(PlanTask)
                    .where(PlanTask.shop_id == shop.id)
                    .where(PlanTask.report_id == existing_report.id)
                    .order_by(PlanTask.created_at.asc())
                )
                .scalars()
                .all()
            )
            return existing_report, existing_plan, tasks, True

    # Load latest 2 snapshots for deterministic analysis + trend
    snaps = list(
        db.execute(
            select(IGSnapshot)
            .where(IGSnapshot.shop_id == shop.id)
            .order_by(IGSnapshot.fetched_at.desc())
            .limit(2)
        )
        .scalars()
        .all()
    )
    if not snaps:
        raise ValueError("No Instagram snapshot or questionnaire data found. Connect Instagram or complete the quick check first.")

    latest_snap = snaps[0]
    if latest_snap.source == "questionnaire":
        analysis = AnalysisResult.model_validate(latest_snap.metrics["analysis"])
    else:
        prev_analysis = None
        if len(snaps) > 1 and snaps[1].source == "instagram_api":
            prev_analysis = analyze_snapshot(IGSyncPayload.model_validate(snaps[1].metrics))
        analysis = analyze_snapshot(
            IGSyncPayload.model_validate(latest_snap.metrics),
            previous_result=prev_analysis,
        )

    check_daily_quota(db, shop)
    settings = get_settings()

    user_prompt = json.dumps(
        {
            "shop": {
                "name": shop.name,
                "business_type": brand.business_type or shop.business_type,
                "phone": brand.phone or shop.phone,
                "address": brand.address or shop.address,
            },
            "language": language,
            "score": analysis.overall_score,
            "subscores": analysis.subscores,
            "metrics": analysis.metrics,
            "top_findings": [f.model_dump() for f in analysis.findings[:5]],
        },
        ensure_ascii=False,
    )

    coach_out: CoachOutput | None = None
    try:
        llm_res = provider.complete_json(
            COACH_SYSTEM_PROMPT,
            user_prompt,
            max_tokens=settings.groq_max_tokens,
        )
        db.add(
            LLMUsageLog(
                shop_id=shop.id,
                action="presence_report",
                model=llm_res.model,
                prompt_tokens=llm_res.prompt_tokens,
                completion_tokens=llm_res.completion_tokens,
                total_tokens=llm_res.total_tokens,
                cached=False,
            )
        )
        coach_out = CoachOutput.model_validate_json(llm_res.content)
    except (LLMRateLimitError, ValidationError, json.JSONDecodeError, LLMProviderError, ValueError):
        coach_out = _fallback_coach_output(shop, brand, analysis, language)

    report = PresenceReport(
        shop_id=shop.id,
        snapshot_id=latest_snap.id,
        score=analysis.overall_score,
        subscores={**analysis.subscores, "score_delta": analysis.score_delta, "metrics": analysis.metrics},
        findings=[f.model_dump() for f in analysis.findings],
        advice=coach_out.model_dump(),
        language=language,
        confidence=analysis.confidence,
    )
    TenantRepository(db, PresenceReport, shop.id).add(report)
    db.flush()

    from app.services.shop_memory import build_compact_history_summary

    mem_summary = build_compact_history_summary(db, shop.id)
    plan_items = build_weekly_plan_items(shop, language, today=week_start, memory_summary=mem_summary)
    plan = WeeklyPlan(
        shop_id=shop.id,
        week_start=week_start,
        items=plan_items,
    )
    TenantRepository(db, WeeklyPlan, shop.id).add(plan)
    db.flush()

    tasks: list[PlanTask] = []
    task_repo = TenantRepository(db, PlanTask, shop.id)
    for act in coach_out.top_actions:
        t = PlanTask(
            shop_id=shop.id,
            plan_id=plan.id,
            report_id=report.id,
            type="action",
            title=act.title,
            description=act.how_to,
            status="pending",
            prefill={"issue_code": act.issue_code},
        )
        task_repo.add(t)
        tasks.append(t)

    db.commit()
    db.refresh(report)
    db.refresh(plan)
    for t in tasks:
        db.refresh(t)

    return report, plan, tasks, False
