import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class LoginRequest(BaseModel):
    email: str
    password: str


class AcceptInviteRequest(BaseModel):
    invite_code: str
    email: str
    password: str = Field(min_length=8)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    shop_id: uuid.UUID
    role: str


class UserMeResponse(BaseModel):
    id: uuid.UUID
    shop_id: uuid.UUID
    email: str
    role: str
    shop_name: str


class AdminCreateShopRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    business_type: str = "retail"
    phone: str = ""
    address: str = ""
    tagline: str = ""
    tone: str = "trustworthy"
    languages: list[Literal["en", "hi", "pa"]] = Field(default_factory=lambda: ["en"])
    daily_llm_quota: int | None = Field(default=None, ge=1, le=500)
    owner_email: str | None = None
    owner_password: str | None = Field(default=None, min_length=8)
    invite_expires_hours: int = Field(default=168, ge=1, le=720)


class AdminCreateShopResponse(BaseModel):
    shop_id: uuid.UUID
    name: str
    invite_code: str
    owner_user_id: uuid.UUID | None = None


class ShopUsageSummary(BaseModel):
    shop_id: uuid.UUID
    shop_name: str
    daily_llm_quota: int
    total_calls: int
    total_tokens: int


class ShopProfileResponse(BaseModel):
    id: uuid.UUID
    name: str
    business_type: str
    what_we_sell: str = ""
    city: str = ""
    phone: str
    address: str
    tagline: str
    tone: str
    languages: list[str]
    daily_llm_quota: int
    last_style_level: str = "designed"
    last_text_amount: str = "normal"


class ShopFactResponse(BaseModel):
    id: uuid.UUID
    shop_id: uuid.UUID
    text: str
    category: str
    source: str
    status: str
    created_at: datetime


class ShopFactCreateRequest(BaseModel):
    text: str = Field(min_length=2, max_length=240)
    category: str = Field(default="general", max_length=48)
    source: Literal["onboarding", "owner_edit", "suggested_confirmed"] = "owner_edit"
    status: Literal["confirmed", "suggested", "rejected"] = "confirmed"


class ShopFactUpdateRequest(BaseModel):
    text: str | None = Field(default=None, min_length=2, max_length=240)
    category: str | None = Field(default=None, max_length=48)
    status: Literal["confirmed", "suggested", "rejected"] | None = None


class ShopMemoryResponse(BaseModel):
    recent_topics: list[str]
    recent_products: list[str]
    avoid_hooks: list[str]
    days_since_last_post: int | None
    suggested_angle: str
    facts_version: int
    summary_hash: str


class ShopProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    business_type: str | None = None
    what_we_sell: str | None = Field(default=None, max_length=250)
    city: str | None = Field(default=None, max_length=120)
    phone: str | None = None
    address: str | None = None
    tagline: str | None = None
    tone: str | None = None
    languages: list[Literal["en", "hi", "pa"]] | None = None


class BrandProfileResponse(BaseModel):
    shop_id: uuid.UUID
    logo_key: str | None = None
    logo_url: str | None = None
    primary_color: str
    secondary_color: str
    accent_color: str
    on_primary: str
    on_secondary: str
    font_choice: str
    languages: list[str]
    phone: str
    address: str
    tagline: str
    business_type: str
    what_we_sell: str = ""
    city: str = ""
    tone: str


class BrandProfileUpdate(BaseModel):
    primary_color: str | None = None
    secondary_color: str | None = None
    accent_color: str | None = None
    font_choice: str | None = None
    languages: list[Literal["en", "hi", "pa"]] | None = None
    phone: str | None = None
    address: str | None = None
    tagline: str | None = None
    business_type: str | None = None
    what_we_sell: str | None = Field(default=None, max_length=250)
    city: str | None = Field(default=None, max_length=120)
    tone: str | None = None

    @field_validator("primary_color", "secondary_color", "accent_color")
    @classmethod
    def validate_hex(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned.startswith("#") or len(cleaned) != 7:
            raise ValueError("Color must be in #RRGGBB format")
        int(cleaned[1:], 16)
        return cleaned.upper()


class LogoUploadResponse(BaseModel):
    logo_key: str
    logo_url: str
    primary_color: str
    secondary_color: str
    accent_color: str
    on_primary: str
    on_secondary: str


class TemplateResponse(BaseModel):
    id: uuid.UUID | None = None
    shop_id: uuid.UUID | None = None
    slug: str
    name: str
    description: str
    width: int
    height: int
    zones: dict


class PhotoResponse(BaseModel):
    id: uuid.UUID
    shop_id: uuid.UUID
    storage_key: str
    url: str
    original_filename: str
    content_type: str
    size_bytes: int
    width: int
    height: int
    photo_profile: dict | None = None
    linked_post_count: int = 0
    created_at: datetime


class PhotoCleanupResponse(BaseModel):
    deleted_count: int
    freed_bytes: int


class PostCreateRequest(BaseModel):
    photo_id: uuid.UUID
    description: str = Field(min_length=1, max_length=600)
    template_id: str | None = None
    language: Literal["en", "hi", "pa", "hinglish"] = "en"
    intent: Literal["promo", "moment"] = "promo"
    moment_type: Literal[
        "bought_today",
        "fresh_stock",
        "behind_the_scenes",
        "thank_you",
        "shop_update",
        "working_on",
        "custom",
    ] | None = None
    style_level: Literal["plain", "simple", "designed"] | None = None
    show_date_stamp: bool = False
    text_amount: Literal["minimal", "normal", "story"] | None = None


class PostReviseRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=400)


class PostAdjustRequest(BaseModel):
    action: Literal[
        "bigger_text",
        "smaller_text",
        "move_headline_top",
        "move_headline_bottom",
        "change_template",
        "toggle_overlay",
        "change_language",
        "cycle_color_scheme",
        "different_look",
        "set_recipe",
        "set_style_level",
        "set_text_amount",
        "set_slots",
    ]
    template_id: str | None = None
    language: Literal["en", "hi", "pa", "hinglish"] | None = None
    recipe: dict | None = None
    style_level: Literal["plain", "simple", "designed"] | None = None
    show_date_stamp: bool | None = None
    text_amount: Literal["minimal", "normal", "story"] | None = None
    slots: dict | None = None


class PostVersionResponse(BaseModel):
    id: uuid.UUID
    version_number: int
    config_json: dict
    preview_url: str
    instruction: str
    warnings: list[dict]
    created_at: datetime


class PostVariantPreview(BaseModel):
    template_id: str
    template_name: str
    preview_url: str
    thumb_url: str | None = None
    recipe: dict | None = None


class PostResponse(BaseModel):
    id: uuid.UUID
    shop_id: uuid.UUID
    photo_id: uuid.UUID
    template_id: uuid.UUID
    status: str
    description: str
    captions: list[str]
    current_version: int
    revision_count: int
    preview_url: str
    thumb_url: str | None = None
    config_json: dict
    warnings: list[dict]
    variants: list[PostVariantPreview] = Field(default_factory=list)
    used_fallback: bool = False
    suggested_facts: list[ShopFactResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ShopActivityResponse(BaseModel):
    posts_today: int
    posts_this_week: int
    posted_today: bool


class MomentIdeaItem(BaseModel):
    moment_type: str
    title: str | None = None
    prompt: str


class MomentIdeasResponse(BaseModel):
    ideas: list[MomentIdeaItem]
    source: str = "static"
