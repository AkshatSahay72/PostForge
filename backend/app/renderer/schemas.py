from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TextSize = Literal["small", "medium", "large", "xlarge"]
LanguageCode = Literal["en", "hi", "pa", "hinglish"]
OverlayStyle = Literal["none", "gradient_bottom", "band"]
ColorScheme = Literal["default", "inverted", "accent"]
ColorRole = Literal[
    "primary",
    "secondary",
    "accent",
    "on_primary",
    "on_secondary",
    "background",
]
AspectRatio = Literal["1:1", "4:5"]
QualityMode = Literal["preview", "final"]
PostIntent = Literal["promo", "moment"]
MomentType = Literal[
    "bought_today",
    "fresh_stock",
    "behind_the_scenes",
    "thank_you",
    "shop_update",
    "working_on",
    "custom",
]
StyleLevel = Literal["plain", "simple", "designed"]
TextAmount = Literal["minimal", "normal", "story"]
NarrativeAngle = Literal[
    "gratitude",
    "behind_the_scenes",
    "local_pride",
    "tip",
    "customer_first",
]

SCENARIO_SLOT_SETS: dict[str, tuple[str, ...]] = {
    "bought_today": ("hook", "story_line", "detail_chips", "closing"),
    "fresh_stock": ("hook", "story_line", "detail_chips", "closing"),
    "behind_the_scenes": ("hook", "story_line", "closing", "signoff"),
    "thank_you": ("hook", "story_line", "closing", "signoff"),
    "shop_update": ("hook", "story_line", "detail_chips", "closing"),
    "working_on": ("hook", "story_line", "closing", "signoff"),
    "festival": ("hook", "story_line", "closing", "signoff"),
    "offer": ("hook", "story_line", "detail_chips", "closing"),
    "announcement": ("hook", "story_line", "detail_chips", "closing"),
    "custom": ("hook", "story_line", "closing"),
}

LayoutFamily = Literal[
    "full_bleed_bottom",
    "split_left",
    "split_right",
    "centered_hero",
    "diagonal_split",
    "polaroid_card",
    "big_type_poster",
    "minimal_editorial",
    "badge_sticker",
]
PaletteStrategy = Literal[
    "analogous",
    "complementary",
    "triadic",
    "monochrome",
    "logo_mix",
    "photo_only",
    "logo_only",
]
BackgroundStyle = Literal[
    "solid",
    "gradient",
    "blurred_photo",
    "soft_pattern",
    "paper_grain",
    "geometric_shapes",
]
TypePairing = Literal[
    "bold_display",
    "elegant_editorial",
    "condensed_poster",
    "rounded_friendly",
    "handwritten_accent",
]
DecorationType = Literal[
    "ribbon",
    "starburst",
    "underline_swipe",
    "circles",
    "corner_frames",
    "tape",
    "sparkles",
    "sticker_badge",
]
Alignment = Literal["left", "center", "right"]


class RecipeSpec(BaseModel):
    """Composable design recipe (schema_version 3)."""

    model_config = ConfigDict(extra="ignore")

    layout_family: LayoutFamily = "centered_hero"
    palette_strategy: PaletteStrategy = "complementary"
    background_style: BackgroundStyle = "gradient"
    type_pairing: TypePairing = "bold_display"
    decoration_set: list[DecorationType] = Field(default_factory=list, max_length=2)
    alignment: Alignment = "center"
    seed: int = Field(default=42, ge=0, le=2_147_483_647)
    decorations_enabled: bool = True


class FocusPoint(BaseModel):
    """Normalized focus point inside the photo (0..1)."""

    model_config = ConfigDict(extra="ignore")

    x: float = Field(default=0.5, ge=0.0, le=1.0)
    y: float = Field(default=0.5, ge=0.0, le=1.0)


class PhotoConfig(BaseModel):
    """Photo placement directive (zone + fit + focus only; no raw coordinates)."""

    model_config = ConfigDict(extra="ignore")

    zone: str = "photo_main"
    fit: Literal["cover", "contain"] = "cover"
    focus: FocusPoint = Field(default_factory=FocusPoint)


class TextItemConfig(BaseModel):
    """Text content assigned to a named template zone."""

    model_config = ConfigDict(extra="ignore")

    zone: str
    text: str
    size: TextSize = "medium"
    language: LanguageCode = "en"

    @field_validator("text")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class StyleConfig(BaseModel):
    """Visual overlay and color-role scheme."""

    model_config = ConfigDict(extra="ignore")

    overlay: OverlayStyle = "gradient_bottom"
    color_scheme: ColorScheme = "default"


class RenderConfig(BaseModel):
    """Validated JSON layout config produced by the LLM or deterministic fallback."""

    model_config = ConfigDict(extra="ignore")

    schema_version: int = 2
    template_id: str
    photo: PhotoConfig = Field(default_factory=PhotoConfig)
    # v2 structured marketing copy slots
    headline: str | None = None
    highlight_word: str | None = None
    subline: str | None = None
    badge_text: str | None = None
    price: str | None = None
    cta: str | None = None
    language: LanguageCode = "en"
    headline_position: Literal["default", "top"] = "default"
    text_scale: TextSize = "large"
    # v1 legacy texts list (kept for backward compatibility with saved v1 configs)
    texts: list[TextItemConfig] = Field(default_factory=list)
    style: StyleConfig = Field(default_factory=StyleConfig)
    recipe: RecipeSpec | None = None
    intent: PostIntent = "promo"
    moment_type: MomentType | None = None
    style_level: StyleLevel = "designed"
    show_date_stamp: bool = False
    # v4 context-aware multi-slot text fields (additive)
    hook: str | None = None
    story_line: str | None = None
    detail_chips: list[str] = Field(default_factory=list)
    closing: str | None = None
    signoff: str | None = None
    text_amount: TextAmount = "normal"
    story_caption: str | None = None
    narrative_angle: str | None = None

    @field_validator("hook")
    @classmethod
    def check_hook_words(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            return None
        if len(cleaned.split()) > 6:
            raise ValueError("hook must be at most 6 words")
        return cleaned

    @field_validator("story_line")
    @classmethod
    def check_story_line_words(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            return None
        if len(cleaned.split()) > 14:
            raise ValueError("story_line must be at most 14 words")
        return cleaned

    @field_validator("closing")
    @classmethod
    def check_closing_words(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            return None
        if len(cleaned.split()) > 10:
            raise ValueError("closing must be at most 10 words")
        return cleaned

    @field_validator("signoff")
    @classmethod
    def check_signoff_words(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            return None
        if len(cleaned.split()) > 6:
            raise ValueError("signoff must be at most 6 words")
        return cleaned

    @field_validator("detail_chips")
    @classmethod
    def check_detail_chips(cls, value: list[str]) -> list[str]:
        cleaned_list: list[str] = []
        for item in value[:3]:
            c = " ".join(str(item).strip().split())
            if not c:
                continue
            words = c.split()
            if len(words) > 3:
                c = " ".join(words[:3])
            cleaned_list.append(c)
        return cleaned_list

    @field_validator("headline")
    @classmethod
    def check_headline_words(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if len(cleaned.split()) > 6:
            raise ValueError("headline must be at most 6 words")
        return cleaned

    @field_validator("badge_text")
    @classmethod
    def check_badge_words(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if len(cleaned.split()) > 3:
            raise ValueError("badge_text must be at most 3 words")
        return cleaned

    @field_validator("subline")
    @classmethod
    def check_subline_words(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if len(cleaned.split()) > 10:
            raise ValueError("subline must be at most 10 words")
        return cleaned


class ZoneSpec(BaseModel):
    """Named layout zone inside a template using normalized 0..1 coordinates."""

    name: str
    kind: Literal["photo", "text", "logo", "badge"]
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    width: float = Field(gt=0.0, le=1.0)
    height: float = Field(gt=0.0, le=1.0)
    max_chars: int = Field(default=80, ge=1)
    allowed_sizes: list[TextSize] = Field(
        default_factory=lambda: ["small", "medium", "large", "xlarge"]
    )
    align: Literal["left", "center", "right"] = "left"
    valign: Literal["top", "center", "bottom"] = "center"
    color_role: ColorRole = "on_primary"
    background_role: ColorRole | None = None
    fallback_zone: str | None = None
    overlaps_photo: bool = False


class TemplateSpec(BaseModel):
    """Template definition with named zones and no hard-coded hex colors."""

    slug: str
    name: str
    description: str = ""
    background_role: ColorRole = "background"
    zones: dict[str, ZoneSpec]


class BrandSpec(BaseModel):
    """Brand colors, typography, and contact info passed to the pure renderer."""

    shop_name: str = "PostForge Shop"
    primary_color: str = "#1E3A8A"
    secondary_color: str = "#F59E0B"
    accent_color: str = "#10B981"
    on_primary: str | None = None
    on_secondary: str | None = None
    background_color: str = "#F8FAFC"
    font_choice: str = "Poppins"
    phone: str = ""
    address: str = ""
    tagline: str = ""


class RenderWarning(BaseModel):
    """Non-fatal rendering warning surfaced to the user."""

    code: str
    zone: str | None = None
    message: str


class RenderResult(BaseModel):
    """Output of the pure render() function."""

    image_bytes: bytes
    mime_type: str
    width: int
    height: int
    warnings: list[RenderWarning] = Field(default_factory=list)


class BBox(BaseModel):
    """Normalized bounding box (0..1)."""

    x: float = Field(default=0.1, ge=0.0, le=1.0)
    y: float = Field(default=0.1, ge=0.0, le=1.0)
    w: float = Field(default=0.8, ge=0.0, le=1.0)
    h: float = Field(default=0.8, ge=0.0, le=1.0)


class EmptyRegions(BaseModel):
    """Normalized emptiness scores (0..1, higher = emptier/calmer) for each edge."""

    left: float = Field(default=0.5, ge=0.0, le=1.0)
    right: float = Field(default=0.5, ge=0.0, le=1.0)
    top: float = Field(default=0.5, ge=0.0, le=1.0)
    bottom: float = Field(default=0.5, ge=0.0, le=1.0)


class CutoutQuality(BaseModel):
    """Validation metrics for an optional foreground cutout."""

    foreground_pct: float = Field(default=0.0, ge=0.0, le=1.0)
    edges_touched: int = Field(default=0, ge=0, le=4)
    smoothness: float = Field(default=1.0, ge=0.0, le=1.0)
    accepted: bool = False


class PhotoProfile(BaseModel):
    """Structured photo insight extracted without sending images to the LLM."""

    model_config = ConfigDict(extra="ignore")

    schema_version: int = 1
    subject_bbox: BBox = Field(default_factory=BBox)
    focus_point: FocusPoint = Field(default_factory=FocusPoint)
    subject_size_pct: float = Field(default=0.5, ge=0.0, le=1.0)
    orientation: Literal["portrait", "landscape", "square"] = "square"
    brightness: float = Field(default=0.5, ge=0.0, le=1.0)
    contrast: float = Field(default=0.5, ge=0.0, le=1.0)
    sharpness: float = Field(default=0.5, ge=0.0, le=1.0)
    blur_score: float = Field(default=0.0, ge=0.0, le=1.0)
    dominant_colors_subject: list[str] = Field(default_factory=list)
    dominant_colors_background: list[str] = Field(default_factory=list)
    background_busyness: float = Field(default=0.3, ge=0.0, le=1.0)
    empty_regions: EmptyRegions = Field(default_factory=EmptyRegions)
    category_guess: str = "product"
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    visible_text: list[str] = Field(default_factory=list)
    cutout_available: bool = False
    cutout_quality: CutoutQuality = Field(default_factory=CutoutQuality)
