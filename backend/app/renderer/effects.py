import io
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


def build_background_layer(
    width: int,
    height: int,
    style: str,
    primary_hex: str,
    secondary_hex: str,
    *,
    photo_bytes: bytes | None = None,
    fade_boxes: Sequence[tuple[int, int, int, int]] = (),
    seed: int = 42,
) -> Image.Image:
    """Render one of the 6 recipe background styles deterministically."""
    import random
    import numpy as np

    rng = random.Random(seed)
    pr, pg, pb = hex_to_rgb(primary_hex)
    sr, sg, sb = hex_to_rgb(secondary_hex)

    def _darken(hex_c: str, f: float) -> str:
        r, g, b = hex_to_rgb(hex_c)
        return f"#{int(r * f):02X}{int(g * f):02X}{int(b * f):02X}"

    if style == "solid":
        return Image.new("RGBA", (width, height), (pr, pg, pb, 255))

    if style == "blurred_photo" and photo_bytes:
        try:
            with Image.open(io.BytesIO(photo_bytes)) as raw:
                ambient = ImageOps.fit(ImageOps.exif_transpose(raw).convert("RGB"), (width, height), Image.Resampling.BILINEAR)
                ambient = ambient.filter(ImageFilter.GaussianBlur(radius=max(24, width // 45)))
                tint = Image.new("RGBA", (width, height), (pr, pg, pb, 165))
                return Image.alpha_composite(ambient.convert("RGBA"), tint)
        except Exception:
            pass

    if style == "paper_grain":
        base = vertical_gradient(width, height, primary_hex, _darken(primary_hex, 0.72))
        # Low-cost deterministic grain texture (upsampled 4x for speed & organic feel)
        gw, gh = max(64, width // 6), max(64, height // 6)
        np_rng = np.random.default_rng(seed)
        noise = np_rng.integers(-14, 15, size=(gh, gw, 1), dtype=np.int16)
        alpha = np.full((gh, gw, 1), 22, dtype=np.uint8)
        rgb_grain = np.clip(128 + noise, 0, 255).astype(np.uint8)
        rgb_3 = np.repeat(rgb_grain, 3, axis=2)
        rgba_arr = np.concatenate([rgb_3, alpha], axis=2)
        grain_img = Image.fromarray(rgba_arr).resize((width, height), Image.Resampling.BILINEAR)
        return Image.alpha_composite(base, grain_img)

    if style == "geometric_shapes":
        base = vertical_gradient(width, height, primary_hex, _darken(primary_hex, 0.56))
        geo = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        gd = ImageDraw.Draw(geo)
        # Subtle translucent circle + angled polygon away from center
        c1 = (int(width * rng.uniform(0.72, 0.92)), int(height * rng.uniform(0.08, 0.25)))
        r1 = int(min(width, height) * rng.uniform(0.18, 0.28))
        gd.ellipse([(c1[0] - r1, c1[1] - r1), (c1[0] + r1, c1[1] + r1)], fill=(sr, sg, sb, 28))
        c2 = (int(width * rng.uniform(0.05, 0.22)), int(height * rng.uniform(0.62, 0.82)))
        r2 = int(min(width, height) * rng.uniform(0.14, 0.22))
        gd.ellipse([(c2[0] - r2, c2[1] - r2), (c2[0] + r2, c2[1] + r2)], fill=(255, 255, 255, 16))
        return Image.alpha_composite(base, geo)

    # "gradient" or "soft_pattern"
    base = vertical_gradient(width, height, primary_hex, _darken(primary_hex, 0.52))
    if style == "soft_pattern":
        lum = 0.299 * pr + 0.587 * pg + 0.114 * pb
        dot_hex = "#FFFFFF" if lum < 140 else "#0F172A"
        draw_subtle_dot_pattern(
            base,
            dot_hex,
            spacing=max(48, width // 22),
            opacity=13,
            fade_boxes=fade_boxes,
        )
    return base


def draw_recipe_decorations(
    canvas: Image.Image,
    decorations: Sequence[str],
    accent_hex: str,
    on_accent_hex: str,
    *,
    photo_box: tuple[int, int, int, int] | None = None,
    headline_box: tuple[int, int, int, int] | None = None,
    seed: int = 42,
) -> None:
    """Draw up to 2 deterministic seeded decorations without overlapping text."""
    import random

    if not decorations:
        return
    rng = random.Random(seed)
    w, h = canvas.size
    ar, ag, ab = hex_to_rgb(accent_hex)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    for deco in list(decorations)[:2]:
        if deco == "circles":
            cx = int(w * rng.uniform(0.80, 0.94))
            cy = int(h * rng.uniform(0.12, 0.22))
            rad = max(24, int(min(w, h) * 0.06))
            d.ellipse([(cx - rad, cy - rad), (cx + rad, cy + rad)], outline=(ar, ag, ab, 140), width=max(3, w // 220))
        elif deco == "corner_frames" and photo_box:
            px1, py1, px2, py2 = photo_box
            arm = max(20, min(px2 - px1, py2 - py1) // 8)
            pad = max(8, w // 120)
            lw = max(4, w // 220)
            # Top-left & bottom-right L-brackets
            d.line([(px1 - pad, py1 - pad + arm), (px1 - pad, py1 - pad), (px1 - pad + arm, py1 - pad)], fill=(ar, ag, ab, 220), width=lw)
            d.line([(px2 + pad - arm, py2 + pad), (px2 + pad, py2 + pad), (px2 + pad, py2 + pad - arm)], fill=(ar, ag, ab, 220), width=lw)
        elif deco == "tape" and photo_box:
            px1, py1, px2, py2 = photo_box
            tw = max(48, (px2 - px1) // 5)
            th = max(18, tw // 3)
            tx = (px1 + px2) // 2 - tw // 2 + rng.randint(-12, 12)
            ty = max(4, py1 - th // 2)
            d.rounded_rectangle([(tx, ty), (tx + tw, ty + th)], radius=4, fill=(248, 250, 252, 185))
        elif deco == "underline_swipe" and headline_box:
            hx1, hy1, hx2, hy2 = headline_box
            uw = int((hx2 - hx1) * 0.35)
            ux1 = hx1 + (hx2 - hx1 - uw) // 2
            uy = min(h - 10, hy2 + max(4, h // 180))
            d.rounded_rectangle([(ux1, uy), (ux1 + uw, uy + max(6, h // 160))], radius=4, fill=(ar, ag, ab, 230))
        elif deco == "sparkles":
            for _ in range(3):
                sx = int(w * rng.uniform(0.08, 0.92))
                sy = int(h * rng.uniform(0.11, 0.24))
                sr_sz = max(10, w // 70)
                d.line([(sx - sr_sz, sy), (sx + sr_sz, sy)], fill=(ar, ag, ab, 210), width=max(2, w // 320))
                d.line([(sx, sy - sr_sz), (sx, sy + sr_sz)], fill=(ar, ag, ab, 210), width=max(2, w // 320))
        elif deco == "sticker_badge" and photo_box:
            px1, py1, px2, py2 = photo_box
            r_dot = max(16, w // 48)
            cx = min(w - r_dot - 8, px2 - r_dot)
            cy = max(r_dot + 8, py1 + r_dot)
            d.ellipse([(cx - r_dot, cy - r_dot), (cx + r_dot, cy + r_dot)], fill=(ar, ag, ab, 235))

    canvas.alpha_composite(layer)
