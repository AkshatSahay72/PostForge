import io
import math
from dataclasses import dataclass

from PIL import Image

from app.renderer.colors import RGB, compute_on_color, rgb_to_hex

DEFAULT_PRIMARY = "#1E3A8A"
DEFAULT_SECONDARY = "#F59E0B"
DEFAULT_ACCENT = "#10B981"


@dataclass(frozen=True)
class ExtractedColors:
    primary_color: str
    secondary_color: str
    accent_color: str
    on_primary: str
    on_secondary: str


def _is_near_white(rgb: RGB) -> bool:
    return rgb[0] > 235 and rgb[1] > 235 and rgb[2] > 235


def _is_near_black(rgb: RGB) -> bool:
    return rgb[0] < 25 and rgb[1] < 25 and rgb[2] < 25


def _color_distance(a: RGB, b: RGB) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def extract_logo_colors(logo_bytes: bytes) -> ExtractedColors:
    """Extract primary, secondary, and accent colors from a logo using Pillow quantization.

    Ignores transparent, near-white, and near-black pixels, and computes
    WCAG-contrasting on_primary and on_secondary colors.
    """
    try:
        with Image.open(io.BytesIO(logo_bytes)) as img:
            rgba = img.convert("RGBA")
            rgba.thumbnail((200, 200), Image.Resampling.LANCZOS)
            pixels = [
                (r, g, b)
                for (r, g, b, a) in rgba.getdata()
                if a >= 128 and not _is_near_white((r, g, b)) and not _is_near_black((r, g, b))
            ]
    except Exception as exc:
        raise ValueError("Invalid or unsupported logo image") from exc

    if not pixels:
        return ExtractedColors(
            primary_color=DEFAULT_PRIMARY,
            secondary_color=DEFAULT_SECONDARY,
            accent_color=DEFAULT_ACCENT,
            on_primary=compute_on_color(DEFAULT_PRIMARY),
            on_secondary=compute_on_color(DEFAULT_SECONDARY),
        )

    # Build an image from filtered pixels and quantize to up to 12 colors
    sample_img = Image.new("RGB", (len(pixels), 1))
    sample_img.putdata(pixels)
    quantized = sample_img.quantize(colors=min(12, len(pixels)), method=Image.Quantize.MEDIANCUT)
    palette_data = quantized.getpalette() or []
    counts = quantized.getcolors(maxcolors=256) or []

    # Sort clusters by frequency descending
    counts.sort(key=lambda item: item[0], reverse=True)
    ranked_rgbs: list[RGB] = []
    for _, idx in counts:
        base = idx * 3
        if base + 2 < len(palette_data):
            rgb = (palette_data[base], palette_data[base + 1], palette_data[base + 2])
            if not _is_near_white(rgb) and not _is_near_black(rgb):
                ranked_rgbs.append(rgb)

    if not ranked_rgbs:
        ranked_rgbs = [pixels[0]]

    chosen: list[RGB] = [ranked_rgbs[0]]
    for candidate in ranked_rgbs[1:]:
        if all(_color_distance(candidate, c) >= 45.0 for c in chosen):
            chosen.append(candidate)
            if len(chosen) == 3:
                break

    # Relax distance threshold if we still need more colors
    if len(chosen) < 3:
        for candidate in ranked_rgbs[1:]:
            if candidate not in chosen:
                chosen.append(candidate)
                if len(chosen) == 3:
                    break

    primary = rgb_to_hex(chosen[0])
    secondary = rgb_to_hex(chosen[1]) if len(chosen) > 1 else DEFAULT_SECONDARY
    accent = rgb_to_hex(chosen[2]) if len(chosen) > 2 else DEFAULT_ACCENT

    return ExtractedColors(
        primary_color=primary,
        secondary_color=secondary,
        accent_color=accent,
        on_primary=compute_on_color(primary),
        on_secondary=compute_on_color(secondary),
    )
