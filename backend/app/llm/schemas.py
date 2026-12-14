from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.renderer.schemas import (
    BackgroundStyle,
    ColorScheme,
    DecorationType,
    FocusPoint,
    LanguageCode,
    LayoutFamily,
    OverlayStyle,
    PaletteStrategy,
    RenderConfig,
    TextItemConfig,
    TypePairing,
)


class ArtDirectorLLMOutput(BaseModel):
    """Compact art-director JSON output from the single LLM call (no pixel coords or hex colors)."""

    model_config = ConfigDict(extra="ignore")

    intent: Literal["new_arrival", "offer", "festival", "announcement", "spotlight", "thanks"] = "new_arrival"
    mood: Literal["fresh", "bold", "premium", "warm", "playful", "traditional"] = "fresh"
    layout_family: LayoutFamily = "centered_hero"
    background_style: BackgroundStyle = "gradient"
    type_mood: str = "bold_display"
    decoration_tags: list[str] = Field(default_factory=list, max_length=3)
    palette_strategy: PaletteStrategy = "complementary"
    headline: str
    highlight_word: str | None = None
    subline: str | None = None
    badge_text: str | None = None
    price: str | None = None
    cta: str | None = None
    language: LanguageCode = "en"
    captions: list[str] = Field(default_factory=list, max_length=2)
    hook: str | None = None
    story_line: str | None = None
    detail_chips: list[str] = Field(default_factory=list, max_length=3)
    closing: str | None = None
    signoff: str | None = None
    story_caption: str | None = None
    narrative_angle: str | None = None
    suggested_facts: list[str] = Field(default_factory=list, max_length=3)


class GenerateLLMOutput(BaseModel):
    """Expected JSON output from the LLM for post generation."""

    model_config = ConfigDict(extra="ignore")

    config: RenderConfig
    captions: list[str] = Field(default_factory=list, max_length=2)
    suggested_facts: list[str] = Field(default_factory=list)


class PhotoPatch(BaseModel):
    model_config = ConfigDict(extra="ignore")

    fit: Literal["cover", "contain"] | None = None
    focus: FocusPoint | None = None


class StylePatch(BaseModel):
    model_config = ConfigDict(extra="ignore")

    overlay: OverlayStyle | None = None
    color_scheme: ColorScheme | None = None


class RenderPatch(BaseModel):
    """Patch of ONLY changed fields returned by the LLM during revise."""

    model_config = ConfigDict(extra="ignore")

    template_id: str | None = None
    photo: PhotoPatch | None = None
    headline: str | None = None
    highlight_word: str | None = None
    subline: str | None = None
    badge_text: str | None = None
    price: str | None = None
    cta: str | None = None
    language: LanguageCode | None = None
    texts_upsert: list[TextItemConfig] | None = None
    texts_remove: list[str] | None = None
    style: StylePatch | None = None
    captions: list[str] | None = Field(default=None, max_length=2)


AdjustAction = Literal[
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
