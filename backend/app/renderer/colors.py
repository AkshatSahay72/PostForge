from app.renderer.schemas import BrandSpec, ColorRole, ColorScheme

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
