from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import ImageDraw, ImageFont

from app.renderer.schemas import LanguageCode, TextSize

FONTS_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"

SAFE_MARGIN_RATIO = 0.05

SIZE_WIDTH_RATIOS: dict[TextSize, float] = {
    "small": 0.030,
    "medium": 0.042,
    "large": 0.058,
    "xlarge": 0.078,
}

SIZE_ORDER: list[TextSize] = ["small", "medium", "large", "xlarge"]

MIN_FONT_WIDTH_RATIO = 0.015  # ~16px at 1080px

DISPLAY_FONT_FILES: dict[str, str] = {
    "Poppins": "Poppins-Bold.ttf",
    "Montserrat": "Montserrat-Bold.ttf",
    "Oswald": "Oswald-Bold.ttf",
    "BebasNeue": "BebasNeue-Regular.ttf",
    "Anton": "Anton-Regular.ttf",
    "NotoSans": "NotoSans-Bold.ttf",
}


@dataclass(frozen=True)
class Rect:
    x1: int
    y1: int
    x2: int
    y2: int

    @property
    def width(self) -> int:
        return max(0, self.x2 - self.x1)

    @property
    def height(self) -> int:
        return max(0, self.y2 - self.y1)

    def intersects(self, other: "Rect") -> bool:
        return not (
            self.x2 <= other.x1
            or self.x1 >= other.x2
            or self.y2 <= other.y1
            or self.y1 >= other.y2
        )


@dataclass
class FittedText:
    lines: list[str]
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont
    font_size: int
    text_width: int
    text_height: int
    line_height: int
    fitted: bool


def zone_to_rect(
    x: float,
    y: float,
    width: float,
    height: float,
    canvas_w: int,
    canvas_h: int,
    *,
    enforce_safe_margin: bool = True,
) -> Rect:
    """Convert normalized (0..1) zone coordinates to pixel Rect."""
    x1 = int(round(x * canvas_w))
    y1 = int(round(y * canvas_h))
    x2 = int(round((x + width) * canvas_w))
    y2 = int(round((y + height) * canvas_h))

    if enforce_safe_margin:
        margin_x = int(round(SAFE_MARGIN_RATIO * canvas_w))
        margin_y = int(round(SAFE_MARGIN_RATIO * canvas_h))
        x1 = max(margin_x, x1)
        y1 = max(margin_y, y1)
        x2 = min(canvas_w - margin_x, x2)
        y2 = min(canvas_h - margin_y, y2)

    return Rect(x1=x1, y1=y1, x2=max(x1 + 1, x2), y2=max(y1 + 1, y2))


def resolve_font_path(
    language: LanguageCode,
    font_choice: str,
    *,
    is_display: bool = False,
) -> Path | None:
    """Select the best bundled font file for the given language and style."""
    candidates: list[str] = []
    if language == "hi":
        candidates = [
            "NotoSansDevanagari-Bold.ttf" if is_display else "NotoSansDevanagari-Regular.ttf",
            "NotoSansDevanagari-Regular.ttf",
        ]
    elif language == "pa":
        candidates = [
            "NotoSansGurmukhi-Bold.ttf" if is_display else "NotoSansGurmukhi-Regular.ttf",
            "NotoSansGurmukhi-Regular.ttf",
        ]
    else:
        if is_display and font_choice in DISPLAY_FONT_FILES:
            candidates.append(DISPLAY_FONT_FILES[font_choice])
        candidates.extend(["NotoSans-Bold.ttf" if is_display else "NotoSans-Regular.ttf", "NotoSans-Regular.ttf"])

    for filename in candidates:
        path = FONTS_DIR / filename
        if path.exists() and path.stat().st_size > 0:
            return path
    return None


@lru_cache(maxsize=96)
def _load_truetype_cached(path_str: str, size_px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path_str, size=size_px)


def load_font(
    language: LanguageCode,
    font_choice: str,
    size_px: int,
    *,
    is_display: bool = False,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a FreeType font at size_px (process-cached), falling back to Pillow default if missing."""
    path = resolve_font_path(language, font_choice, is_display=is_display)
    if path is not None:
        return _load_truetype_cached(str(path), max(1, size_px))
    return ImageFont.load_default()


def _measure_line(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    max_width: int,
) -> tuple[list[str], bool]:
    """Word-wrap text to fit within max_width. Returns (lines, all_words_fit)."""
    if not text:
        return [""], True

    words = text.split()
    lines: list[str] = []
    current = ""
    all_fit = True

    for word in words:
        candidate = word if not current else f"{current} {word}"
        w, _ = _measure_line(draw, candidate, font)
        if w <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
                current = word
                word_w, _ = _measure_line(draw, word, font)
                if word_w > max_width:
                    all_fit = False
            else:
                lines.append(word)
                all_fit = False
                current = ""

    if current:
        lines.append(current)

    return lines, all_fit


def fit_text_in_box(
    draw: ImageDraw.ImageDraw,
    text: str,
    language: LanguageCode,
    font_choice: str,
    target_size: TextSize,
    canvas_w: int,
    box_w: int,
    box_h: int,
    *,
    is_display: bool = False,
) -> FittedText:
    """Auto-fit text inside (box_w, box_h) by wrapping and shrinking font size."""
    target_px = max(12, int(round(SIZE_WIDTH_RATIOS[target_size] * canvas_w)))
    min_px = max(10, int(round(MIN_FONT_WIDTH_RATIO * canvas_w)))
    if target_px < min_px:
        target_px = min_px

    for size_px in range(target_px, min_px - 1, -2):
        font = load_font(language, font_choice, size_px, is_display=is_display)
        lines, all_words_fit = _wrap_text(draw, text, font, box_w)
        if not all_words_fit:
            continue

        line_widths: list[int] = []
        line_heights: list[int] = []
        for line in lines:
            lw, lh = _measure_line(draw, line, font)
            line_widths.append(lw)
            line_heights.append(lh)

        line_height = max(int(round(size_px * 1.25)), max(line_heights, default=size_px))
        total_h = line_height * len(lines)
        max_w = max(line_widths, default=0)

        if max_w <= box_w and total_h <= box_h:
            return FittedText(
                lines=lines,
                font=font,
                font_size=size_px,
                text_width=max_w,
                text_height=total_h,
                line_height=line_height,
                fitted=True,
            )

    # Could not fit cleanly even at min_px
    font = load_font(language, font_choice, min_px, is_display=is_display)
    lines, _ = _wrap_text(draw, text, font, box_w)
    line_height = int(round(min_px * 1.25))
    return FittedText(
        lines=lines,
        font=font,
        font_size=min_px,
        text_width=box_w,
        text_height=line_height * len(lines),
        line_height=line_height,
        fitted=False,
    )


def compute_focus_rect(photo_rect: Rect, focus_x: float, focus_y: float) -> Rect:
    """Compute a protected subject region around the user's photo focus point."""
    cx = photo_rect.x1 + int(round(focus_x * photo_rect.width))
    cy = photo_rect.y1 + int(round(focus_y * photo_rect.height))
    half_w = int(round(0.16 * photo_rect.width))
    half_h = int(round(0.16 * photo_rect.height))
    return Rect(
        x1=max(photo_rect.x1, cx - half_w),
        y1=max(photo_rect.y1, cy - half_h),
        x2=min(photo_rect.x2, cx + half_w),
        y2=min(photo_rect.y2, cy + half_h),
    )
