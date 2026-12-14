from collections import Counter
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.presence.provider import IGMediaItem, IGSyncPayload

_CTA_KEYWORDS = ("call", "dm", "whatsapp", "order", "visit", "message", "contact", "कॉल", "संपर्क", "ਫੋਨ", "ਕਾਲ")
_WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


class Finding(BaseModel):
    issue_code: str
    severity: Literal["high", "medium", "low"]
    metric_value: str = ""
    plain_summary: str


class AnalysisResult(BaseModel):
    overall_score: int = Field(ge=0, le=100)
    subscores: dict[str, int]
    metrics: dict[str, Any]
    findings: list[Finding]
    confidence: Literal["high", "low"] = "high"
    score_delta: int | None = None


def _compute_posting_cadence(media: list[IGMediaItem]) -> tuple[float, float, float]:
    """Return (posts_per_week, avg_gap_days, max_gap_days)."""
    if not media:
        return 0.0, 30.0, 30.0
    if len(media) == 1:
        return 0.5, 14.0, 14.0

    timestamps = sorted((m.timestamp for m in media), reverse=True)
    span_days = max(7.0, (timestamps[0] - timestamps[-1]).total_seconds() / 86400.0)
    posts_per_week = round((len(timestamps) / span_days) * 7.0, 2)

    gaps = [
        (timestamps[i] - timestamps[i + 1]).total_seconds() / 86400.0
        for i in range(len(timestamps) - 1)
    ]
    avg_gap = round(sum(gaps) / max(1, len(gaps)), 1)
    max_gap = round(max(gaps, default=0.0), 1)
    return posts_per_week, avg_gap, max_gap


def _best_days_and_hours(media: list[IGMediaItem], insight_hours_utc: list[int]) -> tuple[list[str], list[int]]:
    if not media:
        return ["Tue", "Fri"], insight_hours_utc[:2] or [12, 18]
    day_scores: Counter[str] = Counter()
    hour_scores: Counter[int] = Counter()
    for m in media:
        engagement = m.like_count + m.comments_count * 2 + 1
        day_scores[_WEEKDAY_NAMES[m.timestamp.weekday()]] += engagement
        # Approximate IST (+5:30 -> +5h) for local shop relevance
        local_hour = (m.timestamp.hour + 5) % 24
        hour_scores[local_hour] += engagement

    best_days = [d for d, _ in day_scores.most_common(2)]
    best_hours = [h for h, _ in hour_scores.most_common(2)]
    return best_days, best_hours


def analyze_snapshot(
    payload: IGSyncPayload,
    *,
    previous_result: AnalysisResult | None = None,
) -> AnalysisResult:
    """Deterministic analysis of an Instagram snapshot (zero LLM calls)."""
    prof = payload.profile
    media = payload.media
    findings: list[Finding] = []

    # 1. Profile completeness (0..100, 20 pts each)
    has_bio = bool(prof.biography.strip())
    has_contact = prof.has_contact_option or any(ch.isdigit() for ch in prof.biography)
    has_location = prof.has_location or any(w in prof.biography.lower() for w in ("road", "market", "nagar", "city", "punjab", "delhi", "india"))
    has_link = bool(prof.website.strip())
    has_dp = bool(prof.profile_picture_url.strip())

    profile_score = sum(
        20 for flag in (has_bio, has_contact, has_location, has_link, has_dp) if flag
    )
    if not has_bio:
        findings.append(Finding(issue_code="MISSING_BIO", severity="high", plain_summary="No bio telling customers what you sell."))
    if not has_contact:
        findings.append(Finding(issue_code="MISSING_CONTACT_IN_BIO", severity="high", plain_summary="Phone or WhatsApp number missing in profile."))
    if not has_link:
        findings.append(Finding(issue_code="MISSING_LINK", severity="medium", plain_summary="No WhatsApp or Google Maps link in bio."))
    if not has_location:
        findings.append(Finding(issue_code="MISSING_LOCATION", severity="medium", plain_summary="Shop area or city is not mentioned in profile."))
    if not has_dp:
        findings.append(Finding(issue_code="MISSING_PROFILE_PHOTO", severity="high", plain_summary="Profile photo or shop logo is missing."))

    # 2. Posting frequency & consistency
    posts_per_week, avg_gap, max_gap = _compute_posting_cadence(media)
    freq_score = min(100, int(round((posts_per_week / 3.0) * 100)))
    if posts_per_week < 2.0:
        findings.append(
            Finding(
                issue_code="LOW_POST_FREQUENCY",
                severity="high",
                metric_value=f"{posts_per_week}/week",
                plain_summary=f"You posted {posts_per_week} times/week (aim for 3+ posts/week).",
            )
        )

    consistency_score = 100 if max_gap <= 4.0 else max(20, int(round(100 - (max_gap - 4.0) * 8)))
    if max_gap >= 7.0:
        findings.append(
            Finding(
                issue_code="INCONSISTENT_GAPS",
                severity="medium",
                metric_value=f"{max_gap} days gap",
                plain_summary=f"Long gap of {max_gap} days between posts.",
            )
        )

    # 3. Content mix
    types = Counter(m.media_type for m in media)
    total_m = max(1, len(media))
    non_static_ratio = (types.get("REEL", 0) + types.get("VIDEO", 0) + types.get("CAROUSEL_ALBUM", 0)) / total_m
    mix_score = min(100, int(round(40 + non_static_ratio * 120))) if media else 0
    if media and non_static_ratio < 0.25:
        findings.append(
            Finding(
                issue_code="NO_REELS_OR_CAROUSELS",
                severity="medium",
                metric_value=f"{int(non_static_ratio * 100)}% dynamic",
                plain_summary="Mostly single photos; adding short videos or multi-photo posts boosts views.",
            )
        )

    # 4. Engagement rate
    followers = max(1, prof.followers_count)
    if media:
        eng_rates = [(m.like_count + m.comments_count) / followers for m in media]
        avg_eng = round(sum(eng_rates) / len(eng_rates), 4)
    else:
        avg_eng = 0.0
    eng_pct = round(avg_eng * 100, 2)
    engagement_score = min(100, int(round((eng_pct / 4.0) * 100))) if media else 0
    if media and eng_pct < 2.0:
        findings.append(
            Finding(
                issue_code="LOW_ENGAGEMENT",
                severity="medium",
                metric_value=f"{eng_pct}%",
                plain_summary=f"Average likes+comments per post is {eng_pct}% of followers.",
            )
        )

    # 5. Caption quality heuristics
    if media:
        with_cta = sum(1 for m in media if any(kw in m.caption.lower() for kw in _CTA_KEYWORDS))
        with_tags = sum(1 for m in media if "#" in m.caption)
        avg_cap_len = round(sum(len(m.caption) for m in media) / len(media), 1)
        cta_ratio = with_cta / len(media)
        tag_ratio = with_tags / len(media)
        caption_score = int(round(min(100, (cta_ratio * 45) + (tag_ratio * 35) + (20 if avg_cap_len >= 40 else 8))))
        if cta_ratio < 0.5:
            findings.append(
                Finding(
                    issue_code="CAPTIONS_MISSING_CTA",
                    severity="high",
                    metric_value=f"{int(cta_ratio * 100)}% have CTA",
                    plain_summary="Many posts do not tell customers to call, message, or visit.",
                )
            )
        if tag_ratio < 0.5:
            findings.append(
                Finding(
                    issue_code="CAPTIONS_MISSING_HASHTAGS",
                    severity="low",
                    metric_value=f"{int(tag_ratio * 100)}% have hashtags",
                    plain_summary="Add 3-5 local area hashtags so nearby people find your shop.",
                )
            )
        if avg_cap_len < 30:
            findings.append(
                Finding(
                    issue_code="CAPTIONS_TOO_SHORT",
                    severity="low",
                    metric_value=f"{avg_cap_len} chars",
                    plain_summary="Captions are very short; add product details and price/area.",
                )
            )
    else:
        cta_ratio = 0.0
        tag_ratio = 0.0
        avg_cap_len = 0.0
        caption_score = 0

    best_days, best_hours = _best_days_and_hours(media, payload.insights.best_hours_utc)

    # Weighted overall 0..100 score
    overall = int(
        round(
            profile_score * 0.25
            + freq_score * 0.20
            + consistency_score * 0.15
            + mix_score * 0.10
            + engagement_score * 0.15
            + caption_score * 0.15
        )
    )
    overall = max(0, min(100, overall))

    # Rank findings: high -> medium -> low
    sev_rank = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: sev_rank[f.severity])

    score_delta = (overall - previous_result.overall_score) if previous_result is not None else None

    return AnalysisResult(
        overall_score=overall,
        subscores={
            "profile": profile_score,
            "frequency": freq_score,
            "consistency": consistency_score,
            "content_mix": mix_score,
            "engagement": engagement_score,
            "captions": caption_score,
        },
        metrics={
            "followers_count": prof.followers_count,
            "media_analyzed": len(media),
            "posts_per_week": posts_per_week,
            "avg_gap_days": avg_gap,
            "max_gap_days": max_gap,
            "engagement_rate_pct": eng_pct,
            "reach_28d": payload.insights.reach_28d,
            "best_days": best_days,
            "best_hours_local": best_hours,
            "cta_pct": int(round(cta_ratio * 100)),
            "hashtag_pct": int(round(tag_ratio * 100)),
            "avg_caption_chars": avg_cap_len,
            "content_mix": dict(types),
        },
        findings=findings,
        confidence="high",
        score_delta=score_delta,
    )
