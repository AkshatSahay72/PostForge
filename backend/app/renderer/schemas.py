from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TextSize = Literal["small", "medium", "large", "xlarge"]
LanguageCode = Literal["en", "hi", "pa"]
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

    template_id: str
    photo: PhotoConfig = Field(default_factory=PhotoConfig)
    texts: list[TextItemConfig] = Field(default_factory=list)
    style: StyleConfig = Field(default_factory=StyleConfig)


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
