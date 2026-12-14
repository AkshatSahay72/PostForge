from app.renderer.layers import render_layered
from app.renderer.schemas import (
    AspectRatio,
    BrandSpec,
    PhotoProfile,
    QualityMode,
    RenderConfig,
    RenderResult,
    TemplateSpec,
)


def render(
    config: RenderConfig,
    template: TemplateSpec,
    brand: BrandSpec,
    photo_bytes: bytes,
    quality: QualityMode = "final",
    *,
    logo_bytes: bytes | None = None,
    aspect: AspectRatio = "1:1",
    cutout_bytes: bytes | None = None,
    photo_profile: PhotoProfile | None = None,
) -> RenderResult:
    """Pure deterministic Pillow renderer. Makes zero LLM calls."""
    return render_layered(
        config=config,
        template=template,
        brand=brand,
        photo_bytes=photo_bytes,
        quality=quality,
        logo_bytes=logo_bytes,
        aspect=aspect,
        cutout_bytes=cutout_bytes,
        photo_profile=photo_profile,
    )
