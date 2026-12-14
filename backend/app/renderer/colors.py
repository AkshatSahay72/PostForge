import colorsys
import io

from PIL import Image

from app.renderer.schemas import BrandSpec, ColorRole, ColorScheme, PaletteStrategy, PhotoProfile

RGB = tuple[int, int, int]

DARK_TEXT = "#111827"
LIGHT_TEXT = "#FFFFFF"


def hex_to_rgb(hex_color: str) -> RGB:
    """Convert #RRGGBB or #RGB to an (R, G, B) tuple."""
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(ch * 2 for ch in cleaned)
    if len(cleaned) != 6:
        return (17, 24, 39)
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def rgb_to_hex(rgb: RGB) -> str:
    r, g, b = (max(0, min(255, int(c))) for c in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def _linearize(channel: int) -> float:
    srgb = channel / 255.0
    if srgb <= 0.03928:
        return srgb / 12.92
    return ((srgb + 0.055) / 1.055) ** 2.4


def relative_luminance(rgb: RGB) -> float:
    r, g, b = rgb
    return 0.2126 * _linearize(r) + 0.7152 * _linearize(g) + 0.0722 * _linearize(b)


def contrast_ratio(color_a: str | RGB, color_b: str | RGB) -> float:
    """Compute WCAG 2.1 contrast ratio between two colors (1.0 .. 21.0)."""
    rgb_a = hex_to_rgb(color_a) if isinstance(color_a, str) else color_a
    rgb_b = hex_to_rgb(color_b) if isinstance(color_b, str) else color_b
    lum_a = relative_luminance(rgb_a)
    lum_b = relative_luminance(rgb_b)
    lighter = max(lum_a, lum_b)
    darker = min(lum_a, lum_b)
    return (lighter + 0.05) / (darker + 0.05)


def compute_on_color(bg_hex: str) -> str:
    """Pick #FFFFFF or #111827 for maximum WCAG contrast against bg_hex."""
    white_ratio = contrast_ratio(LIGHT_TEXT, bg_hex)
    dark_ratio = contrast_ratio(DARK_TEXT, bg_hex)
    return LIGHT_TEXT if white_ratio >= dark_ratio else DARK_TEXT


def resolve_palette(brand: BrandSpec, scheme: ColorScheme = "default") -> dict[ColorRole, str]:
    """Resolve template color roles to concrete hex colors from the brand."""
    primary = brand.primary_color
    secondary = brand.secondary_color
    accent = brand.accent_color

    if scheme == "inverted":
        primary, secondary = secondary, primary
    elif scheme == "accent":
        primary, accent = accent, primary

    on_primary = brand.on_primary or compute_on_color(primary)
    if contrast_ratio(on_primary, primary) < 4.5:
        on_primary = compute_on_color(primary)

    on_secondary = brand.on_secondary or compute_on_color(secondary)
    if contrast_ratio(on_secondary, secondary) < 4.5:
        on_secondary = compute_on_color(secondary)

    return {
        "primary": primary,
        "secondary": secondary,
        "accent": accent,
        "on_primary": on_primary,
        "on_secondary": on_secondary,
        "background": brand.background_color,
    }


def ensure_wcag_aa(
    fg_hex: str,
    bg_rgb: RGB,
    palette: dict[ColorRole, str],
    *,
    large_text: bool = False,
) -> tuple[str, bool, float]:
    """Ensure foreground text meets WCAG AA against bg_rgb.

    Returns (chosen_fg_hex, was_switched, achieved_ratio).
    """
    target = 3.0 if large_text else 4.5
    current_ratio = contrast_ratio(fg_hex, bg_rgb)
    if current_ratio >= target:
        return fg_hex, False, current_ratio

    candidates = [
        palette["on_primary"],
        palette["on_secondary"],
        LIGHT_TEXT,
        DARK_TEXT,
    ]
    best_fg = fg_hex
    best_ratio = current_ratio
    for candidate in candidates:
        ratio = contrast_ratio(candidate, bg_rgb)
        if ratio > best_ratio:
            best_fg = candidate
            best_ratio = ratio

    return best_fg, (best_fg != fg_hex), best_ratio


def _rgb_to_hsl(rgb: RGB) -> tuple[float, float, float]:
    """Return (h 0..1, s 0..1, l 0..1)."""
    h, l, s = colorsys.rgb_to_hls(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
    return (h, s, l)


def _hsl_to_hex(h: float, s: float, l: float) -> str:
    r, g, b = colorsys.hls_to_rgb(h % 1.0, max(0.0, min(1.0, l)), max(0.0, min(1.0, s)))
    return rgb_to_hex((int(round(r * 255)), int(round(g * 255)), int(round(b * 255))))


def _is_usable_chromatic(hex_c: str) -> bool:
    if not hex_c or not hex_c.startswith("#") or len(hex_c) != 7:
        return False
    _, s, l = _rgb_to_hsl(hex_to_rgb(hex_c))
    return (0.12 <= l <= 0.88) and (s >= 0.18)


def extract_dominant_hex_from_bytes(photo_bytes: bytes, max_colors: int = 5) -> list[str]:
    """Fast Pillow quantization fallback to extract dominant hex colors from photo bytes."""
    if not photo_bytes:
        return []
    try:
        with Image.open(io.BytesIO(photo_bytes)) as raw:
            small = raw.convert("RGB").resize((96, 96), Image.Resampling.BILINEAR)
            quant = small.quantize(colors=max(8, max_colors * 2), method=Image.Quantize.MEDIANCUT)
            palette_data = quant.getpalette() or []
            counts = sorted(quant.getcolors() or [], reverse=True)
            out: list[str] = []
            for _, idx in counts:
                base = idx * 3
                if base + 2 >= len(palette_data):
                    continue
                hx = rgb_to_hex((palette_data[base], palette_data[base + 1], palette_data[base + 2]))
                if hx not in out:
                    out.append(hx)
                if len(out) >= max_colors:
                    break
            return out
    except Exception:
        return []


def _tune_primary_for_contrast(hex_c: str) -> str:
    """Adjust primary lightness in HSL so on_primary meets strong WCAG AA (>= 4.5:1)."""
    h, s, l = _rgb_to_hsl(hex_to_rgb(hex_c))
    # Keep pastel/light colors usable with dark text, or rich deep colors with white text
    if l > 0.55:
        l = max(0.72, min(0.86, l))
    else:
        l = max(0.16, min(0.36, l))
    cand = _hsl_to_hex(h, max(0.28, s), l)
    on_c = compute_on_color(cand)
    if contrast_ratio(on_c, cand) >= 4.5:
        return cand
    # Push slightly darker until 4.5:1 passes
    for step in range(8):
        cand = _hsl_to_hex(h, max(0.28, s), max(0.10, l - 0.04 * step))
        if contrast_ratio(compute_on_color(cand), cand) >= 4.5:
            return cand
    return cand


def _tune_accent_for_primary(accent_hex: str, primary_hex: str) -> str:
    """Adjust accent lightness in HSL until it has >= 3.0:1 vs primary AND >= 4.5:1 for on_secondary."""
    if contrast_ratio(accent_hex, primary_hex) >= 3.0 and contrast_ratio(compute_on_color(accent_hex), accent_hex) >= 4.5:
        return accent_hex
    h, s, l = _rgb_to_hsl(hex_to_rgb(accent_hex))
    _, _, p_l = _rgb_to_hsl(hex_to_rgb(primary_hex))
    target_dir = 1.0 if p_l < 0.5 else -1.0
    for step in range(0, 16):
        nl = max(0.12, min(0.92, l + target_dir * 0.05 * step))
        cand = _hsl_to_hex(h, max(0.45, s), nl)
        if contrast_ratio(cand, primary_hex) >= 3.0 and contrast_ratio(compute_on_color(cand), cand) >= 4.5:
            return cand
    return "#F59E0B" if p_l < 0.5 else "#1E3A8A"


def build_photo_driven_palette(
    brand: BrandSpec,
    strategy: PaletteStrategy,
    photo_profile: PhotoProfile | None = None,
    photo_bytes: bytes | None = None,
    color_scheme: ColorScheme = "default",
    *,
    has_logo: bool = False,
) -> dict[ColorRole, str]:
    """Build an HSL photo-driven palette with WCAG AA lightness adjustment."""
    if strategy == "logo_only":
        return resolve_palette(brand, color_scheme)

    raw_colors: list[str] = []
    if photo_profile is not None:
        raw_colors.extend(photo_profile.dominant_colors_subject or [])
        raw_colors.extend(photo_profile.dominant_colors_background or [])
    if not raw_colors and photo_bytes:
        raw_colors = extract_dominant_hex_from_bytes(photo_bytes)

    usable = [c for c in raw_colors if _is_usable_chromatic(c)]
    seed_hex = usable[0] if usable else (raw_colors[0] if raw_colors else brand.primary_color)

    primary = _tune_primary_for_contrast(seed_hex)
    h, s, l = _rgb_to_hsl(hex_to_rgb(primary))

    if strategy == "analogous":
        raw_accent = _hsl_to_hex((h + 32.0 / 360.0) % 1.0, max(0.55, s), 0.60 if l < 0.5 else 0.30)
    elif strategy == "triadic":
        raw_accent = _hsl_to_hex((h + 120.0 / 360.0) % 1.0, max(0.55, s), 0.60 if l < 0.5 else 0.30)
    elif strategy == "monochrome":
        raw_accent = _hsl_to_hex(h, max(0.35, s * 0.85), 0.78 if l < 0.5 else 0.22)
    elif strategy == "logo_mix":
        raw_accent = brand.secondary_color if _is_usable_chromatic(brand.secondary_color) else brand.primary_color
        if has_logo and _is_usable_chromatic(brand.primary_color):
            # Logo wins for brand elements when present
            raw_accent = brand.primary_color
    else:  # "complementary" or "photo_only"
        raw_accent = _hsl_to_hex((h + 0.5) % 1.0, max(0.60, s), 0.60 if l < 0.5 else 0.30)

    secondary = _tune_accent_for_primary(raw_accent, primary)

    if color_scheme == "inverted":
        primary, secondary = secondary, primary
        primary = _tune_primary_for_contrast(primary)
        secondary = _tune_accent_for_primary(secondary, primary)

    on_primary = compute_on_color(primary)
    on_secondary = compute_on_color(secondary)
    return {
        "primary": primary,
        "secondary": secondary,
        "accent": secondary,
        "on_primary": on_primary,
        "on_secondary": on_secondary,
        "background": primary,
    }
