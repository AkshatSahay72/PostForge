from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.renderer.schemas import ColorScheme, FocusPoint, LanguageCode, OverlayStyle, RenderConfig, TextItemConfig


class GenerateLLMOutput(BaseModel):
    """Expected JSON output from the LLM for post generation."""

    model_config = ConfigDict(extra="ignore")

    config: RenderConfig
    captions: list[str] = Field(default_factory=list, max_length=2)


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
]
