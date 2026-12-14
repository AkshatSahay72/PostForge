from datetime import datetime, timedelta, timezone
from typing import Literal, Protocol
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, Field

from app.core.config import Settings, get_settings


class InstagramRateLimitError(Exception):
    """Raised when the official Instagram API returns HTTP 429 or usage limit."""


class InstagramAuthError(Exception):
    """Raised when the OAuth code/token is invalid or expired."""


class IGTokenBundle(BaseModel):
    access_token: str
    ig_user_id: str
    username: str = ""
    expires_at: datetime


class IGProfile(BaseModel):
    ig_user_id: str
    username: str
    name: str = ""
    biography: str = ""
    website: str = ""
    followers_count: int = 0
    media_count: int = 0
    profile_picture_url: str = ""
    has_contact_option: bool = False
    has_location: bool = False


class IGMediaItem(BaseModel):
    id: str
    media_type: Literal["IMAGE", "VIDEO", "CAROUSEL_ALBUM", "REEL"] = "IMAGE"
    caption: str = ""
    timestamp: datetime
    like_count: int = 0
    comments_count: int = 0


class IGInsights(BaseModel):
    reach_28d: int | None = None
    profile_views_28d: int | None = None
    best_hours_utc: list[int] = Field(default_factory=list)


class IGSyncPayload(BaseModel):
    profile: IGProfile
    media: list[IGMediaItem] = Field(default_factory=list)
    insights: IGInsights = Field(default_factory=IGInsights)


class CompetitorPublicMetrics(BaseModel):
    username: str
    followers_count: int = 0
    media_count: int = 0
    posts_per_week: float = 0.0
    avg_engagement_rate: float = 0.0
    source_note: str = "Public Business Discovery data"


class InstagramProvider(Protocol):
    """Interface for official Instagram API (no scraping)."""

    def build_oauth_url(self, state: str) -> str: ...
    def exchange_code(self, code: str) -> IGTokenBundle: ...
    def refresh_token(self, access_token: str) -> IGTokenBundle: ...
    def fetch_snapshot(self, access_token: str, ig_user_id: str) -> IGSyncPayload: ...
    def fetch_business_discovery(
        self, access_token: str, ig_user_id: str, target_username: str
    ) -> CompetitorPublicMetrics: ...


class OfficialInstagramProvider:
    """Official Instagram API with Instagram Login (Business/Creator accounts)."""

    OAUTH_AUTHORIZE_URL = "https://www.instagram.com/oauth/authorize"
    OAUTH_TOKEN_URL = "https://api.instagram.com/oauth/access_token"
    GRAPH_BASE = "https://graph.instagram.com"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def build_oauth_url(self, state: str) -> str:
        params = {
            "client_id": self.settings.instagram_app_id,
            "redirect_uri": self.settings.instagram_redirect_uri,
            "scope": "instagram_business_basic,instagram_business_manage_insights",
            "response_type": "code",
            "state": state,
        }
        return f"{self.OAUTH_AUTHORIZE_URL}?{urlencode(params)}"

    def exchange_code(self, code: str) -> IGTokenBundle:
        if not (self.settings.instagram_app_id and self.settings.instagram_app_secret):
            raise InstagramAuthError("Instagram App credentials are not configured")

        with httpx.Client(timeout=20.0) as client:
            short_resp = client.post(
                self.OAUTH_TOKEN_URL,
                data={
                    "client_id": self.settings.instagram_app_id,
                    "client_secret": self.settings.instagram_app_secret,
                    "grant_type": "authorization_code",
                    "redirect_uri": self.settings.instagram_redirect_uri,
                    "code": code,
                },
            )
            if short_resp.status_code in (400, 401):
                raise InstagramAuthError("Invalid or expired Instagram authorization code")
            short_resp.raise_for_status()
            short_data = short_resp.json()
            short_token = short_data["access_token"]
            ig_user_id = str(short_data["user_id"])

            # Exchange for 60-day long-lived token
            long_resp = client.get(
                f"{self.GRAPH_BASE}/access_token",
                params={
                    "grant_type": "ig_exchange_token",
                    "client_secret": self.settings.instagram_app_secret,
                    "access_token": short_token,
                },
            )
            long_resp.raise_for_status()
            long_data = long_resp.json()
            expires_in = int(long_data.get("expires_in", 60 * 24 * 3600))
            return IGTokenBundle(
                access_token=long_data["access_token"],
                ig_user_id=ig_user_id,
                expires_at=datetime.now(timezone.utc) + timedelta(seconds=expires_in),
            )

    def refresh_token(self, access_token: str) -> IGTokenBundle:
        with httpx.Client(timeout=20.0) as client:
            resp = client.get(
                f"{self.GRAPH_BASE}/refresh_access_token",
                params={"grant_type": "ig_refresh_token", "access_token": access_token},
            )
            if resp.status_code in (400, 401):
                raise InstagramAuthError("Instagram token expired; please reconnect")
            if resp.status_code == 429:
                raise InstagramRateLimitError("Instagram API rate limit reached")
            resp.raise_for_status()
            data = resp.json()
            expires_in = int(data.get("expires_in", 60 * 24 * 3600))
            return IGTokenBundle(
                access_token=data["access_token"],
                ig_user_id="",
                expires_at=datetime.now(timezone.utc) + timedelta(seconds=expires_in),
            )

    def fetch_snapshot(self, access_token: str, ig_user_id: str) -> IGSyncPayload:
        with httpx.Client(timeout=20.0) as client:
            prof_resp = client.get(
                f"{self.GRAPH_BASE}/v21.0/me",
                params={
                    "fields": "user_id,username,name,biography,website,followers_count,media_count,profile_picture_url",
                    "access_token": access_token,
                },
            )
            if prof_resp.status_code == 429:
                raise InstagramRateLimitError("Instagram API rate limit reached")
            if prof_resp.status_code in (400, 401):
                raise InstagramAuthError("Instagram token is invalid or revoked")
            prof_resp.raise_for_status()
            p = prof_resp.json()

            media_resp = client.get(
                f"{self.GRAPH_BASE}/v21.0/me/media",
                params={
                    "fields": "id,media_type,caption,timestamp,like_count,comments_count",
                    "limit": 30,
                    "access_token": access_token,
                },
            )
            media_items: list[IGMediaItem] = []
            if media_resp.status_code == 200:
                for m in media_resp.json().get("data", []):
                    media_items.append(
                        IGMediaItem(
                            id=str(m["id"]),
                            media_type=m.get("media_type", "IMAGE"),
                            caption=m.get("caption") or "",
                            timestamp=datetime.fromisoformat(m["timestamp"].replace("Z", "+00:00")),
                            like_count=int(m.get("like_count", 0)),
                            comments_count=int(m.get("comments_count", 0)),
                        )
                    )

            bio = p.get("biography") or ""
            return IGSyncPayload(
                profile=IGProfile(
                    ig_user_id=str(p.get("user_id") or ig_user_id),
                    username=p.get("username") or "",
                    name=p.get("name") or "",
                    biography=bio,
                    website=p.get("website") or "",
                    followers_count=int(p.get("followers_count", 0)),
                    media_count=int(p.get("media_count", 0)),
                    profile_picture_url=p.get("profile_picture_url") or "",
                    has_contact_option=("@" in bio or any(ch.isdigit() for ch in bio)),
                    has_location=False,
                ),
                media=media_items,
                insights=IGInsights(),
            )

    def fetch_business_discovery(
        self, access_token: str, ig_user_id: str, target_username: str
    ) -> CompetitorPublicMetrics:
        clean_user = target_username.strip().lstrip("@")
        fields = (
            f"business_discovery.username({clean_user})"
            "{username,followers_count,media_count,media.limit(12){like_count,comments_count,timestamp}}"
        )
        with httpx.Client(timeout=20.0) as client:
            resp = client.get(
                f"{self.GRAPH_BASE}/v21.0/{ig_user_id}",
                params={"fields": fields, "access_token": access_token},
            )
            if resp.status_code == 429:
                raise InstagramRateLimitError("Instagram API rate limit reached")
            resp.raise_for_status()
            bd = resp.json().get("business_discovery") or {}
            followers = max(1, int(bd.get("followers_count", 0)))
            media_data = (bd.get("media") or {}).get("data") or []
            eng_rates = [
                (int(m.get("like_count", 0)) + int(m.get("comments_count", 0))) / followers
                for m in media_data
            ]
            return CompetitorPublicMetrics(
                username=bd.get("username") or clean_user,
                followers_count=int(bd.get("followers_count", 0)),
                media_count=int(bd.get("media_count", 0)),
                posts_per_week=round(len(media_data) / 4.0, 2),
                avg_engagement_rate=round(sum(eng_rates) / max(1, len(eng_rates)), 4),
            )


class MockInstagramProvider:
    """Realistic mock Instagram Business provider for tests and local dev."""

    def build_oauth_url(self, state: str) -> str:
        return f"http://localhost:5173/growth?code=mock_code_{state}&state={state}"

    def exchange_code(self, code: str) -> IGTokenBundle:
        if code == "invalid":
            raise InstagramAuthError("Invalid mock code")
        return IGTokenBundle(
            access_token="mock_ig_long_lived_token_12345",
            ig_user_id="17841400000000001",
            username="gill_cement_khanna",
            expires_at=datetime.now(timezone.utc) + timedelta(days=60),
        )

    def refresh_token(self, access_token: str) -> IGTokenBundle:
        return IGTokenBundle(
            access_token="mock_ig_refreshed_token_67890",
            ig_user_id="17841400000000001",
            username="gill_cement_khanna",
            expires_at=datetime.now(timezone.utc) + timedelta(days=60),
        )

    def fetch_snapshot(self, access_token: str, ig_user_id: str) -> IGSyncPayload:
        now = datetime.now(timezone.utc)
        # Simulate a typical local shop: decent products, inconsistent posting, missing CTA/link
        media = [
            IGMediaItem(
                id=f"m_{i}",
                media_type="IMAGE" if i % 4 != 0 else "CAROUSEL_ALBUM",
                caption=(
                    "New UltraTech cement stock arrived! Call 9876543210 #Khanna #Punjab"
                    if i % 2 == 0
                    else "Fresh cement bags in store"
                ),
                timestamp=now - timedelta(days=i * 4 + (3 if i > 3 else 0)),
                like_count=12 + (i % 5) * 4,
                comments_count=1 + (i % 3),
            )
            for i in range(10)
        ]
        return IGSyncPayload(
            profile=IGProfile(
                ig_user_id=ig_user_id,
                username="gill_cement_khanna",
                name="Gill Cement & Steel",
                biography="Cement and TMT steel dealer in Khanna",
                website="",
                followers_count=420,
                media_count=34,
                profile_picture_url="https://example.com/dp.jpg",
                has_contact_option=False,
                has_location=True,
            ),
            media=media,
            insights=IGInsights(reach_28d=1850, profile_views_28d=95, best_hours_utc=[12, 13, 14]),
        )

    def fetch_business_discovery(
        self, access_token: str, ig_user_id: str, target_username: str
    ) -> CompetitorPublicMetrics:
        return CompetitorPublicMetrics(
            username=target_username.strip().lstrip("@") or "punjab_builders_mart",
            followers_count=1280,
            media_count=96,
            posts_per_week=3.5,
            avg_engagement_rate=0.042,
        )
