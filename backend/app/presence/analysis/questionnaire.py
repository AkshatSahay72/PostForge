from typing import Literal

from pydantic import BaseModel, Field

from app.presence.analysis.analyzer import AnalysisResult, Finding


class QuestionnaireAnswers(BaseModel):
    """9-question tap-based fallback when shop skips Instagram OAuth."""

    has_bio: bool = False
    has_phone_in_bio: bool = False
    has_location_in_bio: bool = False
    has_link_in_bio: bool = False
    has_logo_dp: bool = True
    posts_per_week: Literal["0", "1", "2", "3+"] = "1"
    uses_reels_or_multi_photo: bool = False
    includes_phone_or_cta_in_captions: bool = False
    uses_local_hashtags: bool = False
    follower_band: Literal["under_100", "100_500", "500_2000", "2000_plus"] = "100_500"


def analyze_questionnaire(answers: QuestionnaireAnswers) -> AnalysisResult:
    """Map tap-based questionnaire answers to the same AnalysisResult structure (low confidence)."""
    findings: list[Finding] = []

    profile_score = sum(
        20
        for flag in (
            answers.has_bio,
            answers.has_phone_in_bio,
            answers.has_location_in_bio,
            answers.has_link_in_bio,
            answers.has_logo_dp,
        )
        if flag
    )
    if not answers.has_bio:
        findings.append(Finding(issue_code="MISSING_BIO", severity="high", plain_summary="Add a short bio saying what your shop sells."))
    if not answers.has_phone_in_bio:
        findings.append(Finding(issue_code="MISSING_CONTACT_IN_BIO", severity="high", plain_summary="Add your phone or WhatsApp number to your profile."))
    if not answers.has_link_in_bio:
        findings.append(Finding(issue_code="MISSING_LINK", severity="medium", plain_summary="Add a WhatsApp or Google Maps link in your bio."))
    if not answers.has_location_in_bio:
        findings.append(Finding(issue_code="MISSING_LOCATION", severity="medium", plain_summary="Mention your shop area/city in your bio."))
    if not answers.has_logo_dp:
        findings.append(Finding(issue_code="MISSING_PROFILE_PHOTO", severity="high", plain_summary="Set your shop logo or storefront as profile photo."))

    freq_map = {"0": 0.0, "1": 1.0, "2": 2.0, "3+": 3.5}
    ppw = freq_map[answers.posts_per_week]
    freq_score = min(100, int(round((ppw / 3.0) * 100)))
    consistency_score = 80 if ppw >= 2.0 else 40
    if ppw < 2.0:
        findings.append(
            Finding(
                issue_code="LOW_POST_FREQUENCY",
                severity="high",
                metric_value=f"{ppw}/week",
                plain_summary="Post at least 3 times a week so customers remember your shop.",
            )
        )

    mix_score = 85 if answers.uses_reels_or_multi_photo else 40
    if not answers.uses_reels_or_multi_photo:
        findings.append(
            Finding(
                issue_code="NO_REELS_OR_CAROUSELS",
                severity="medium",
                plain_summary="Try posting short product videos or multi-photo posts once a week.",
            )
        )

    caption_score = (55 if answers.includes_phone_or_cta_in_captions else 15) + (
        45 if answers.uses_local_hashtags else 10
    )
    if not answers.includes_phone_or_cta_in_captions:
        findings.append(
            Finding(
                issue_code="CAPTIONS_MISSING_CTA",
                severity="high",
                plain_summary="End captions with your phone number or 'Visit our shop today'.",
            )
        )
    if not answers.uses_local_hashtags:
        findings.append(
            Finding(
                issue_code="CAPTIONS_MISSING_HASHTAGS",
                severity="low",
                plain_summary="Add 3-5 city/area hashtags to reach nearby buyers.",
            )
        )

    follower_est = {"under_100": 60, "100_500": 250, "500_2000": 1000, "2000_plus": 2500}[
        answers.follower_band
    ]
    engagement_score = 50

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
    sev_rank = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: sev_rank[f.severity])

    return AnalysisResult(
        overall_score=max(0, min(100, overall)),
        subscores={
            "profile": profile_score,
            "frequency": freq_score,
            "consistency": consistency_score,
            "content_mix": mix_score,
            "engagement": engagement_score,
            "captions": caption_score,
        },
        metrics={
            "followers_count": follower_est,
            "posts_per_week": ppw,
            "best_days": ["Tue", "Fri"],
            "best_hours_local": [11, 18],
            "source": "questionnaire",
        },
        findings=findings,
        confidence="low",
        score_delta=None,
    )
