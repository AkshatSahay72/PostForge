import math
from typing import Sequence

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from app.renderer.colors import RGB, hex_to_rgb


def vertical_gradient(
    width: int,
    height: int,
    top_hex: str,
    bottom_hex: str,
) -> Image.Image:
    """Fast C-accelerated vertical gradient between two hex colors."""
    grad_l = Image.linear_gradient("L").resize((width, height), Image.Resampling.BILINEAR)
    return ImageOps.colorize(grad_l, black=hex_to_rgb(top_hex), white=hex_to_rgb(bottom_hex)).convert("RGBA")


def diagonal_gradient(
    width: int,
    height: int,
    start_hex: str,
    end_hex: str,
) -> Image.Image:
    """Diagonal gradient from top-left to bottom-right."""
    side = max(width, height)
    grad_l = Image.linear_gradient("L").resize((side, side), Image.Resampling.BILINEAR)
    rotated = grad_l.rotate(-45, resample=Image.Resampling.BILINEAR, expand=True)
    cx, cy = rotated.width // 2, rotated.height // 2
    cropped = rotated.crop((cx - width // 2, cy - height // 2, cx - width // 2 + width, cy - height // 2 + height))
    return ImageOps.colorize(cropped, black=hex_to_rgb(start_hex), white=hex_to_rgb(end_hex)).convert("RGBA")


def radial_spotlight(
    width: int,
    height: int,
    center: tuple[int, int],
    radius: int,
    glow_hex: str,
    *,
    opacity: int = 120,
) -> Image.Image:
    """Create a soft radial spotlight glow layer centered at (cx, cy)."""
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    if radius <= 0:
        return layer
    r, g, b = hex_to_rgb(glow_hex)
    radial = Image.radial_gradient("L").resize((radius * 2, radius * 2), Image.Resampling.BILINEAR)
    # Invert so center is bright (255) and edges fade to 0
    alpha_mask = ImageOps.invert(radial)
    if opacity < 255:
        alpha_mask = alpha_mask.point(lambda p: int(p * (opacity / 255.0)))
    glow_tile = Image.new("RGBA", (radius * 2, radius * 2), (r, g, b, 255))
    glow_tile.putalpha(alpha_mask)
    layer.paste(glow_tile, (center[0] - radius, center[1] - radius), glow_tile)
    return layer


def rounded_rect_mask(width: int, height: int, radius: int) -> Image.Image:
    """Return an 'L' alpha mask with smooth rounded corners."""
    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [(0, 0), (width - 1, height - 1)],
        radius=max(0, radius),
        fill=255,
    )
    return mask


def polygon_mask(width: int, height: int, points: Sequence[tuple[int, int]]) -> Image.Image:
    """Return an 'L' alpha mask clipped to a polygon."""
    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).polygon(list(points), fill=255)
    return mask


def soft_drop_shadow(
    canvas_size: tuple[int, int],
    box: tuple[int, int, int, int],
    radius: int = 0,
    *,
    offset: tuple[int, int] = (0, 10),
    blur_radius: int = 20,
    opacity: int = 110,
    mask: Image.Image | None = None,
) -> Image.Image:
    """Return an RGBA drop-shadow layer for either a rounded box or an alpha cutout mask."""
    layer = Image.new("RGBA", canvas_size, (0, 0, 0, 0))
    x1, y1, x2, y2 = box
    ox, oy = offset
    if mask is not None:
        shadow_solid = Image.new("RGBA", mask.size, (8, 12, 24, opacity))
        shadow_alpha = mask.point(lambda p: int(p * (opacity / 255.0)))
        shadow_solid.putalpha(shadow_alpha)
        layer.paste(shadow_solid, (x1 + ox, y1 + oy), shadow_solid)
    else:
        d = ImageDraw.Draw(layer)
        d.rounded_rectangle(
            [(x1 + ox, y1 + oy), (x2 + ox, y2 + oy)],
            radius=max(0, radius),
            fill=(8, 12, 24, opacity),
        )
    return layer.filter(ImageFilter.GaussianBlur(radius=max(1, blur_radius)))


def outer_glow(
    canvas_size: tuple[int, int],
    box: tuple[int, int, int, int],
    glow_hex: str,
    *,
    mask: Image.Image | None = None,
    radius: int = 24,
    blur_radius: int = 28,
    opacity: int = 140,
) -> Image.Image:
    """Return an RGBA outer-glow layer behind a product cutout or shape."""
    r, g, b = hex_to_rgb(glow_hex)
    layer = Image.new("RGBA", canvas_size, (0, 0, 0, 0))
    x1, y1, x2, y2 = box
    if mask is not None:
        glow_solid = Image.new("RGBA", mask.size, (r, g, b, opacity))
        glow_alpha = mask.point(lambda p: int(p * (opacity / 255.0)))
        glow_solid.putalpha(glow_alpha)
        layer.paste(glow_solid, (x1, y1), glow_solid)
    else:
        ImageDraw.Draw(layer).rounded_rectangle(
            [(x1, y1), (x2, y2)],
            radius=max(0, radius),
            fill=(r, g, b, opacity),
        )
    return layer.filter(ImageFilter.GaussianBlur(radius=max(1, blur_radius)))


def gradient_scrim(
    width: int,
    height: int,
    color_hex: str,
    *,
    start_ratio: float = 0.40,
    end_ratio: float = 1.0,
    max_alpha: int = 230,
) -> Image.Image:
    """Create a smooth bottom-up or partial RGBA gradient scrim for readable text on photos."""
    r, g, b = hex_to_rgb(color_hex)
    layer = Image.new("RGBA", (width, height), (r, g, b, 0))
    y_start = max(0, min(height, int(round(height * start_ratio))))
    y_end = max(y_start + 1, min(height, int(round(height * end_ratio))))
    span = y_end - y_start

    alpha_strip = Image.new("L", (1, height), 0)
    px = alpha_strip.load()
    for y in range(y_start, height):
        if y >= y_end:
            a = max_alpha
        else:
            t = (y - y_start) / span
            a = int(round(max_alpha * (t ** 1.25)))
        px[0, y] = max(0, min(255, a))

    alpha_full = alpha_strip.resize((width, height), Image.Resampling.NEAREST)
    layer.putalpha(alpha_full)
    return layer


def draw_diagonal_accent_band(
    layer: Image.Image,
    band_hex: str,
    *,
    y_ratio: float = 0.568,
    thickness_ratio: float = 0.018,
    skew_ratio: float = 0.008,
    opacity: int = 215,
) -> tuple[int, int, int, int]:
    """Draw a sleek diagonal accent stripe strictly inside its reserved band; returns its bounding box."""
    w, h = layer.size
    r, g, b = hex_to_rgb(band_hex)
    y0 = int(round(h * y_ratio))
    thick = max(6, int(round(h * thickness_ratio)))
    skew = int(round(h * skew_ratio))
    pts = [
        (0, y0 + skew),
        (w, y0 - skew),
        (w, y0 - skew + thick),
        (0, y0 + skew + thick),
    ]
    ImageDraw.Draw(layer).polygon(pts, fill=(r, g, b, opacity))
    return (0, y0 - skew, w, y0 + skew + thick)


def draw_ribbon(
    layer: Image.Image,
    box: tuple[int, int, int, int],
    fill_hex: str,
    *,
    border_hex: str | None = None,
    tail_px: int = 16,
) -> None:
    """Draw a banner ribbon with angled notch ends."""
    x1, y1, x2, y2 = box
    ym = (y1 + y2) // 2
    r, g, b = hex_to_rgb(fill_hex)
    pts = [
        (x1, y1),
        (x2, y1),
        (x2 - tail_px, ym),
        (x2, y2),
        (x1, y2),
        (x1 + tail_px, ym),
    ]
    d = ImageDraw.Draw(layer)
    d.polygon(pts, fill=(r, g, b, 248))
    if border_hex:
        br, bg, bb = hex_to_rgb(border_hex)
        d.line(pts + [pts[0]], fill=(br, bg, bb, 220), width=max(2, tail_px // 6))


def draw_starburst(
    layer: Image.Image,
    center: tuple[int, int],
    outer_radius: int,
    inner_radius: int,
    fill_hex: str,
    *,
    points_count: int = 18,
    border_hex: str | None = None,
) -> None:
    """Draw a multi-point promotional starburst badge."""
    cx, cy = center
    pts: list[tuple[int, int]] = []
    total = points_count * 2
    for i in range(total):
        angle = (math.pi * 2 * i) / total - math.pi / 2
        rad = outer_radius if i % 2 == 0 else inner_radius
        pts.append((int(round(cx + rad * math.cos(angle))), int(round(cy + rad * math.sin(angle)))))

    r, g, b = hex_to_rgb(fill_hex)
    d = ImageDraw.Draw(layer)
    d.polygon(pts, fill=(r, g, b, 255))
    if border_hex:
        br, bg, bb = hex_to_rgb(border_hex)
        d.line(pts + [pts[0]], fill=(br, bg, bb, 230), width=max(3, outer_radius // 28))


def draw_subtle_dot_pattern(
    layer: Image.Image,
    dot_hex: str,
    *,
    spacing: int = 48,
    opacity: int = 13,
    fade_box: tuple[int, int, int, int] | None = None,
    fade_boxes: Sequence[tuple[int, int, int, int]] | None = None,
) -> None:
    """Add a subtle ~5% opacity dot grid, hidden behind photo and text zones."""
    w, h = layer.size
    r, g, b = hex_to_rgb(dot_hex)
    d = ImageDraw.Draw(layer)
    rad = max(2, spacing // 12)
    boxes = list(fade_boxes or [])
    if fade_box is not None:
        boxes.append(fade_box)
    margin = max(24, spacing)

    for y in range(spacing // 2, h, spacing):
        for x in range(spacing // 2, w, spacing):
            a = opacity
            if boxes:
                hidden = False
                min_dist = float(margin)
                for fx1, fy1, fx2, fy2 in boxes:
                    if fx1 <= x <= fx2 and fy1 <= y <= fy2:
                        hidden = True
                        break
                    dx = max(fx1 - x, 0, x - fx2)
                    dy = max(fy1 - y, 0, y - fy2)
                    dist = math.hypot(dx, dy)
                    if dist < min_dist:
                        min_dist = dist
                if hidden:
                    continue
                if min_dist < margin:
                    a = int(round(opacity * (min_dist / margin)))
                    if a <= 1:
                        continue
            d.ellipse([(x - rad, y - rad), (x + rad, y + rad)], fill=(r, g, b, a))


def _draw_blurred_text_shadow(
    layer: Image.Image,
    pos: tuple[int, int],
    text: str,
    font: ImageFont.ImageFont,
    offset: tuple[int, int],
    *,
    shadow_rgb: RGB = (8, 12, 24),
    opacity: int = 125,
    blur_radius: int = 8,
) -> None:
    """Draw a soft Gaussian-blurred shadow on a tight temporary layer (no hard doubled text)."""
    if offset == (0, 0) or not text:
        return
    d_tmp = ImageDraw.Draw(layer)
    tb = d_tmp.textbbox((0, 0), text, font=font)
    tw = max(1, int(tb[2] - tb[0]))
    th = max(1, int(tb[3] - tb[1]))
    pad = max(16, blur_radius * 2 + max(abs(offset[0]), abs(offset[1])) + 4)
    tile = Image.new("RGBA", (tw + 2 * pad, th + 2 * pad), (0, 0, 0, 0))
    td = ImageDraw.Draw(tile)
    td.text(
        (pad - tb[0] + offset[0], pad - tb[1] + offset[1]),
        text,
        font=font,
        fill=(*shadow_rgb, opacity),
    )
    tile = tile.filter(ImageFilter.GaussianBlur(radius=max(2, blur_radius)))
    dest_x = pos[0] + tb[0] - pad
    dest_y = pos[1] + tb[1] - pad
    layer.alpha_composite(tile, dest=(dest_x, dest_y))


def draw_text_line_with_effects(
    layer: Image.Image,
    pos: tuple[int, int],
    line: str,
    font: ImageFont.ImageFont,
    fill_hex: str,
    *,
    highlight_word: str | None = None,
    highlight_hex: str | None = None,
    highlight_chip_bg: str | None = None,
    shadow_offset: tuple[int, int] = (0, 4),
    shadow_blur: int = 8,
    shadow_rgb: RGB = (8, 12, 24),
    stroke_width: int = 0,
    stroke_hex: str = "#0B1120",
) -> None:
    """Render a line of text with optional blurred shadow, stroke, and highlighted-word accent/chip."""
    d = ImageDraw.Draw(layer)
    x, y = pos
    fill_rgb = hex_to_rgb(fill_hex)
    stroke_rgb = hex_to_rgb(stroke_hex)

    # Check if highlight_word appears as a case-insensitive word in this line
    target = (highlight_word or "").strip()
    if not target or not highlight_hex:
        if shadow_offset != (0, 0):
            _draw_blurred_text_shadow(
                layer,
                (x, y),
                line,
                font,
                shadow_offset,
                shadow_rgb=shadow_rgb,
                blur_radius=shadow_blur,
            )
        d.text(
            (x, y),
            line,
            font=font,
            fill=(*fill_rgb, 255),
            stroke_width=stroke_width,
            stroke_fill=(*stroke_rgb, 235) if stroke_width > 0 else None,
        )
        return

    # Split preserving spaces to color/chip the matching word without breaking shaping on non-matching segments
    words = line.split(" ")
    cursor_x = x
    space_bbox = d.textbbox((0, 0), " ", font=font)
    space_w = int(space_bbox[2] - space_bbox[0])

    for idx, word in enumerate(words):
        cleaned = word.strip(".,!?:;\"'()[]")
        is_match = cleaned.lower() == target.lower()
        wb = d.textbbox((0, 0), word, font=font)
        word_w = int(wb[2] - wb[0])
        word_h = int(wb[3] - wb[1])

        if is_match and highlight_chip_bg:
            pad_x = max(8, word_h // 4)
            pad_y = max(4, word_h // 8)
            cr, cg, cb = hex_to_rgb(highlight_chip_bg)
            d.rounded_rectangle(
                [(cursor_x - pad_x // 2, y + wb[1] - pad_y), (cursor_x + word_w + pad_x // 2, y + wb[3] + pad_y)],
                radius=max(8, word_h // 4),
                fill=(cr, cg, cb, 240),
            )

        word_rgb = hex_to_rgb(highlight_hex) if is_match else fill_rgb
        if shadow_offset != (0, 0) and not (is_match and highlight_chip_bg):
            _draw_blurred_text_shadow(
                layer,
                (cursor_x, y),
                word,
                font,
                shadow_offset,
                shadow_rgb=shadow_rgb,
                blur_radius=shadow_blur,
            )
        d.text(
            (cursor_x, y),
            word,
            font=font,
            fill=(*word_rgb, 255),
            stroke_width=stroke_width,
            stroke_fill=(*stroke_rgb, 235) if stroke_width > 0 else None,
        )
        cursor_x += word_w + (space_w if idx < len(words) - 1 else 0)


def draw_phone_icon(
    layer: Image.Image,
    top_left: tuple[int, int],
    size: int,
    color_hex: str,
) -> None:
    """Draw a crisp vector phone handset icon matching assets/icons/phone.svg."""
    x0, y0 = top_left
    s = max(12, size)
    r, g, b = hex_to_rgb(color_hex)
    d = ImageDraw.Draw(layer)
    # Circular accent badge + white/contrast handset silhouette
    d.ellipse([(x0, y0), (x0 + s, y0 + s)], fill=(r, g, b, 255))
    # Inner handset curve
    pad = max(3, int(round(s * 0.24)))
    ix1, iy1, ix2, iy2 = x0 + pad, y0 + pad, x0 + s - pad, y0 + s - pad
    # Contrast color inside circle
    ir, ig, ib = (15, 23, 42) if (r * 0.299 + g * 0.587 + b * 0.114) > 150 else (255, 255, 255)
    pts = [
        (ix1, iy1 + (iy2 - iy1) // 5),
        (ix1 + (ix2 - ix1) // 3, iy1),
        (ix1 + (ix2 - ix1) // 2, iy1 + (iy2 - iy1) // 3),
        (ix1 + (ix2 - ix1) // 3, iy1 + (iy2 - iy1) // 2),
        (ix1 + (ix2 - ix1) // 2, iy2 - (iy2 - iy1) // 3),
        (ix2 - (ix2 - ix1) // 3, iy2 - (iy2 - iy1) // 2),
        (ix2, iy2 - (iy2 - iy1) // 3),
        (ix2 - (ix2 - ix1) // 5, iy2),
        (ix1, iy1 + (iy2 - iy1) // 2),
    ]
    d.polygon(pts, fill=(ir, ig, ib, 255))
