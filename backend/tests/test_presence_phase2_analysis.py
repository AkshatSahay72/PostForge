from datetime import datetime, timedelta, timezone

from app.presence.analysis import QuestionnaireAnswers, analyze_questionnaire, analyze_snapshot
from app.presence.provider import IGInsights, IGMediaItem, IGProfile, IGSyncPayload, MockInstagramProvider


def test_deterministic_analysis_all_metrics_and_issue_codes() -> None:
    payload = MockInstagramProvider().fetch_snapshot("tok", "123")
    res = analyze_snapshot(payload)

    assert 0 <= res.overall_score <= 100
    assert res.confidence == "high"
    assert set(res.subscores.keys()) == {
        "profile",
        "frequency",
        "consistency",
        "content_mix",
        "engagement",
        "captions",
    }
    issue_codes = [f.issue_code for f in res.findings]
    assert "MISSING_CONTACT_IN_BIO" in issue_codes
    assert "MISSING_LINK" in issue_codes
    assert "LOW_POST_FREQUENCY" in issue_codes
    assert res.metrics["followers_count"] == 420
    assert res.metrics["media_analyzed"] == 10
    assert len(res.metrics["best_days"]) >= 1
    assert len(res.metrics["best_hours_local"]) >= 1


def test_strong_profile_scores_higher_and_computes_trend_delta() -> None:
    now = datetime.now(timezone.utc)
    weak = MockInstagramProvider().fetch_snapshot("tok", "123")
    weak_res = analyze_snapshot(weak)

    strong = IGSyncPayload(
        profile=IGProfile(
            ig_user_id="123",
            username="gill_cement_khanna",
            biography="UltraTech Cement & TMT Steel | Call 9876543210 | GT Road Khanna",
            website="https://wa.me/919876543210",
            followers_count=1000,
            media_count=50,
            profile_picture_url="https://example.com/dp.jpg",
            has_contact_option=True,
            has_location=True,
        ),
        media=[
            IGMediaItem(
                id=f"s_{i}",
                media_type="REEL" if i % 2 == 0 else "CAROUSEL_ALBUM",
                caption="Fresh cement stock! Call 9876543210 or visit GT Road Khanna #Khanna #Punjab #Cement",
                timestamp=now - timedelta(days=i * 2),
                like_count=45,
                comments_count=8,
            )
            for i in range(10)
        ],
        insights=IGInsights(reach_28d=4500),
    )
    strong_res = analyze_snapshot(strong, previous_result=weak_res)
    assert strong_res.overall_score > weak_res.overall_score
    assert strong_res.score_delta == strong_res.overall_score - weak_res.overall_score
    assert strong_res.score_delta > 0


def test_questionnaire_fallback_flags_low_confidence() -> None:
    ans = QuestionnaireAnswers(
        has_bio=True,
        has_phone_in_bio=False,
        has_location_in_bio=False,
        has_link_in_bio=False,
        has_logo_dp=True,
        posts_per_week="1",
        uses_reels_or_multi_photo=False,
        includes_phone_or_cta_in_captions=False,
        uses_local_hashtags=False,
        follower_band="100_500",
    )
    res = analyze_questionnaire(ans)
    assert res.confidence == "low"
    assert 0 <= res.overall_score <= 100
    codes = {f.issue_code for f in res.findings}
    assert "MISSING_CONTACT_IN_BIO" in codes
    assert "LOW_POST_FREQUENCY" in codes
