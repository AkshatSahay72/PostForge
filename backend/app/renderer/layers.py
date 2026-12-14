import hashlib
import io
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from app.renderer.colors import (
    RGB,
    build_photo_driven_palette,
    compute_on_color,
    contrast_ratio,
    ensure_wcag_aa,
    hex_to_rgb,
    resolve_palette,
)
from app.renderer.effects import (
    build_background_layer,
    draw_diagonal_accent_band,
    draw_phone_icon,
    draw_recipe_decorations,
    draw_ribbon,
    draw_starburst,
    draw_subtle_dot_pattern,
    draw_text_line_with_effects,
    gradient_scrim,
    outer_glow,
    radial_spotlight,
    rounded_rect_mask,
    soft_drop_shadow,
    vertical_gradient,
)
from app.renderer.recipes import TYPE_PAIRING_FONTS, build_template_from_recipe
from app.renderer.layout import (
    SIZE_ORDER,
    Rect,
    compute_focus_rect,
    fit_text_in_box,
    load_font,
    zone_to_rect,
)
from app.renderer.schemas import (
    AspectRatio,
    BrandSpec,
    FocusPoint,
    LanguageCode,
    PhotoProfile,
    QualityMode,
    RenderConfig,
    RenderResult,
    RenderWarning,
    TemplateSpec,
    TextItemConfig,
    TextSize,
    ZoneSpec,
)

# Safe margin: 60px on 1080px canvas (~5.55%)
SAFE_MARGIN_NORM = 60.0 / 1080.0


def _target_dimensions(quality: QualityMode, aspect: AspectRatio) -> tuple[int, int]:
    if quality == "preview":
        return (540, 540) if aspect == "1:1" else (540, 675)
    return (1080, 1080) if aspect == "1:1" else (1080, 1350)


def _darken_hex(hex_color: str, factor: float = 0.65) -> str:
    r, g, b = hex_to_rgb(hex_color)
    return f"#{int(r * factor):02X}{int(g * factor):02X}{int(b * factor):02X}"


def _sample_region_rgb(canvas: Image.Image, rect: Rect) -> RGB:
    x1 = max(0, min(canvas.width - 1, rect.x1))
    y1 = max(0, min(canvas.height - 1, rect.y1))
    x2 = max(x1 + 1, min(canvas.width, rect.x2))
    y2 = max(y1 + 1, min(canvas.height, rect.y2))
    cropped = canvas.crop((x1, y1, x2, y2)).convert("RGB")
    small = cropped.resize((1, 1), Image.Resampling.BOX)
    px = small.getpixel((0, 0))
    return (int(px[0]), int(px[1]), int(px[2]))


def _extract_slot_texts(config: RenderConfig, brand: BrandSpec) -> list[TextItemConfig]:
    """Build unified TextItemConfig list from either v2 structured fields or v1 texts."""
    if config.texts:
        return list(config.texts)

    lang: LanguageCode = "en"
    raw_lang = getattr(config, "language", "en")
    if raw_lang in ("en", "hi", "pa", "hinglish"):
        lang = raw_lang  # type: ignore[assignment]

    items: list[TextItemConfig] = []
    badge = getattr(config, "badge_text", None)
    if badge:
        items.append(TextItemConfig(zone="badge", text=badge, size="small", language=lang))

    price = getattr(config, "price", None)
    if price:
        items.append(TextItemConfig(zone="price", text=price, size="xlarge", language=lang))

    headline = getattr(config, "headline", None)
    if headline:
        hl_zone = "headline_top" if getattr(config, "headline_position", "default") == "top" else "headline"
        hl_size = getattr(config, "text_scale", "xlarge")
        items.append(TextItemConfig(zone=hl_zone, text=headline, size=hl_size, language=lang))

    subline = getattr(config, "subline", None)
    if subline:
        items.append(TextItemConfig(zone="subtext", text=subline, size="medium", language=lang))

    cta = getattr(config, "cta", None)
    footer_parts = [p for p in (cta, brand.phone, brand.address) if p]
    if footer_parts:
        items.append(
            TextItemConfig(zone="footer", text="  •  ".join(footer_parts), size="small", language=lang)
        )
    return items


def _would_cover_clip_subject(
    src_w: int,
    src_h: int,
    target_w: int,
    target_h: int,
    focus: FocusPoint,
    bbox: tuple[float, float, float, float],
) -> bool:
    """Return True if cover-cropping would slice off any part of the subject bounding box."""
    if src_w <= 0 or src_h <= 0 or target_w <= 0 or target_h <= 0:
        return False
    bx, by, bw, bh = bbox
    target_ratio = target_w / target_h
    src_ratio = src_w / src_h
    eps = 0.015
    if src_ratio > target_ratio * 1.02:
        crop_w = max(1, int(round(src_h * target_ratio)))
        crop_x = int(round(focus.x * (src_w - crop_w)))
        vis_x1 = crop_x / src_w
        vis_x2 = (crop_x + crop_w) / src_w
        return (bx + eps < vis_x1) or (bx + bw - eps > vis_x2)
    if target_ratio > src_ratio * 1.02:
        crop_h = max(1, int(round(src_w / target_ratio)))
        crop_y = int(round(focus.y * (src_h - crop_h)))
        vis_y1 = crop_y / src_h
        vis_y2 = (crop_y + crop_h) / src_h
        return (by + eps < vis_y1) or (by + bh - eps > vis_y2)
    return False


def _quick_subject_bbox(img: Image.Image) -> tuple[float, float, float, float]:
    """Fast fallback bbox detection for plain/studio backgrounds when PhotoProfile is absent."""
    import numpy as np

    small = img.resize((160, 160), Image.Resampling.BILINEAR).convert("RGB")
    arr = np.asarray(small, dtype=np.float32)
    border = np.concatenate([arr[0, :, :], arr[-1, :, :], arr[:, 0, :], arr[:, -1, :]], axis=0)
    bg = np.median(border, axis=0)
    dist = np.linalg.norm(arr - bg, axis=2)
    fg = dist > 26.0
    ys, xs = np.where(fg)
    if len(xs) < 160 * 160 * 0.04:
        return (0.1, 0.1, 0.8, 0.8)
    x1, x2 = float(xs.min()) / 160.0, float(xs.max() + 1) / 160.0
    y1, y2 = float(ys.min()) / 160.0, float(ys.max() + 1) / 160.0
    return (x1, y1, max(0.05, x2 - x1), max(0.05, y2 - y1))


def _try_studio_white_bg_cutout(img: Image.Image) -> bytes | None:
    """For plain white/near-white studio backgrounds, flood-fill background to transparent with smooth edges."""
    import cv2
    import numpy as np

    rgb = np.asarray(img.convert("RGB"))
    h, w = rgb.shape[:2]
    if h < 32 or w < 32:
        return None
    strip = max(4, min(h, w) // 40)
    borders = np.concatenate(
        [
            rgb[:strip, :, :].reshape(-1, 3),
            rgb[-strip:, :, :].reshape(-1, 3),
            rgb[:, :strip, :].reshape(-1, 3),
            rgb[:, -strip:, :].reshape(-1, 3),
        ],
        axis=0,
    ).astype(np.float32)
    bg_mean = borders.mean(axis=0)
    bg_std = float(borders.std())
    if float(bg_mean.min()) < 225.0 or bg_std > 22.0:
        return None

    # Flood-fill connected near-white background from corners so white labels inside product stay opaque
    bg_mask = np.zeros((h + 2, w + 2), dtype=np.uint8)
    tol = (24, 24, 24)
    flags = 4 | (255 << 8) | cv2.FLOODFILL_MASK_ONLY
    work = rgb.copy()
    for sx, sy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if np.linalg.norm(work[sy, sx].astype(np.float32) - bg_mean) <= 36.0 and bg_mask[sy + 1, sx + 1] == 0:
            cv2.floodFill(work, bg_mask, (sx, sy), (0, 0, 0), tol, tol, flags)

    outer_bg = bg_mask[1:-1, 1:-1] > 0
    fg_pct = 1.0 - (float(outer_bg.sum()) / float(h * w))
    if fg_pct < 0.08 or fg_pct > 0.94:
        return None

    alpha = np.where(outer_bg, 0, 255).astype(np.uint8)
    alpha_img = Image.fromarray(alpha).filter(ImageFilter.GaussianBlur(radius=1.2))
    rgba = img.convert("RGBA")
    rgba.putalpha(alpha_img)
    buf = io.BytesIO()
    rgba.save(buf, format="PNG")
    return buf.getvalue()


@lru_cache(maxsize=8)
def _decode_photo_rgb_cached(photo_sha: str, photo_bytes: bytes) -> Image.Image:
    with Image.open(io.BytesIO(photo_bytes)) as raw_img:
        im = ImageOps.exif_transpose(raw_img).convert("RGB")
        if max(im.size) > 1080:
            im.thumbnail((1080, 1080), Image.Resampling.LANCZOS)
        return im


def _place_photo_layer(
    canvas: Image.Image,
    photo_bytes: bytes,
    rect: Rect,
    fit: str,
    focus: FocusPoint,
    palette: dict[str, str],
    *,
    is_full_bleed: bool,
    cutout_bytes: bytes | None = None,
    photo_profile: PhotoProfile | None = None,
) -> None:
    """Layer 2: Place either a product cutout with spotlight/shadow/glow or a real photo."""
    if cutout_bytes is None and not is_full_bleed:
        with Image.open(io.BytesIO(photo_bytes)) as raw_check:
            studio_cutout = _try_studio_white_bg_cutout(ImageOps.exif_transpose(raw_check))
            if studio_cutout is not None:
                cutout_bytes = studio_cutout

    if cutout_bytes:
        with Image.open(io.BytesIO(cutout_bytes)) as raw_cutout:
            cutout = ImageOps.exif_transpose(raw_cutout).convert("RGBA")
            contained = ImageOps.contain(cutout, (rect.width, rect.height), Image.Resampling.LANCZOS)
            ox = rect.x1 + (rect.width - contained.width) // 2
            oy = rect.y1 + (rect.height - contained.height) // 2
            box = (ox, oy, ox + contained.width, oy + contained.height)
            mask = contained.split()[3]

            # Radial spotlight behind product
            spot = radial_spotlight(
                canvas.width,
                canvas.height,
                (ox + contained.width // 2, oy + contained.height // 2),
                int(max(rect.width, rect.height) * 0.65),
                palette["secondary"],
                opacity=95,
            )
            canvas.alpha_composite(spot)
            glow = outer_glow(canvas.size, box, palette["secondary"], mask=mask, blur_radius=36, opacity=115)
            canvas.alpha_composite(glow)
            shadow = soft_drop_shadow(
                canvas.size, box, mask=mask, offset=(0, max(12, canvas.height // 90)), blur_radius=28, opacity=125
            )
            canvas.alpha_composite(shadow)
            canvas.paste(contained, (ox, oy), contained)
            return

    img = _decode_photo_rgb_cached(hashlib.sha256(photo_bytes).hexdigest(), photo_bytes)
    if True:
        target_w, target_h = rect.width, rect.height

        effective_fit = fit
        if effective_fit == "cover" and not is_full_bleed:
            if photo_profile is not None:
                sb = photo_profile.subject_bbox
                bbox = (sb.x, sb.y, sb.w, sb.h)
            else:
                bbox = _quick_subject_bbox(img)
            if _would_cover_clip_subject(img.width, img.height, target_w, target_h, focus, bbox):
                effective_fit = "contain"

        if effective_fit == "contain" and not is_full_bleed:
            # Blurred, darkened copy as ambient fill so there are never flat empty bars
            ambient = ImageOps.fit(img, (target_w, target_h), Image.Resampling.LANCZOS)
            ambient = ambient.filter(ImageFilter.GaussianBlur(radius=28))
            dark_tint = Image.new("RGBA", (target_w, target_h), (*hex_to_rgb(palette["primary"]), 110))
            prepared = Image.alpha_composite(ambient.convert("RGBA"), dark_tint)
            contained = ImageOps.contain(img, (target_w, target_h), Image.Resampling.LANCZOS).convert("RGBA")
            ox = (target_w - contained.width) // 2
            oy = (target_h - contained.height) // 2
            prepared.paste(contained, (ox, oy), contained)
        else:
            src_w, src_h = img.size
            target_ratio = target_w / target_h
            src_ratio = src_w / src_h
            if src_ratio > target_ratio:
                crop_h = src_h
                crop_w = max(1, int(round(src_h * target_ratio)))
                crop_x = int(round(focus.x * (src_w - crop_w)))
                crop_y = 0
            else:
                crop_w = src_w
                crop_h = max(1, int(round(src_w / target_ratio)))
                crop_x = 0
                crop_y = int(round(focus.y * (src_h - crop_h)))
            cropped = img.crop((crop_x, crop_y, crop_x + crop_w, crop_y + crop_h))
            prepared = cropped.resize((target_w, target_h), Image.Resampling.LANCZOS).convert("RGBA")

        if is_full_bleed:
            canvas.paste(prepared, (rect.x1, rect.y1), prepared)
            return

        radius = max(24, int(round(min(target_w, target_h) * 0.04)))
        spot = radial_spotlight(
            canvas.width,
            canvas.height,
            (rect.x1 + rect.width // 2, rect.y1 + rect.height // 2),
            int(max(rect.width, rect.height) * 0.72),
            palette["secondary"],
            opacity=75,
        )
        canvas.alpha_composite(spot)
        shadow = soft_drop_shadow(
            canvas.size,
            (rect.x1, rect.y1, rect.x2, rect.y2),
            radius=radius,
            offset=(0, max(10, canvas.height // 100)),
            blur_radius=28,
            opacity=125,
        )
        canvas.alpha_composite(shadow)

        mask = rounded_rect_mask(target_w, target_h, radius)
        canvas.paste(prepared, (rect.x1, rect.y1), mask)
        border_draw = ImageDraw.Draw(canvas)
        border_draw.rounded_rectangle(
            [(rect.x1, rect.y1), (rect.x2, rect.y2)],
            radius=radius,
            outline=(255, 255, 255, 195),
            width=max(2, canvas.width // 450),
        )


def _pick_non_colliding_zone_and_size(
    item: TextItemConfig,
    zone: ZoneSpec,
    template: TemplateSpec,
    occupied_rects: list[tuple[str, Rect]],
    focus_rect: Rect | None,
    canvas_w: int,
    canvas_h: int,
) -> tuple[ZoneSpec, Rect, TextSize, list[RenderWarning]]:
    warnings: list[RenderWarning] = []
    candidate_zone = zone
    rect = zone_to_rect(
        candidate_zone.x,
        candidate_zone.y,
        candidate_zone.width,
        candidate_zone.height,
        canvas_w,
        canvas_h,
        enforce_safe_margin=(candidate_zone.name != "footer"),
    )

    def _has_collision(r: Rect, z: ZoneSpec) -> str | None:
        for occ_name, occ_rect in occupied_rects:
            if z.overlaps_photo and occ_name == "photo_main":
                continue
            if r.intersects(occ_rect):
                return f"overlaps '{occ_name}'"
        if z.overlaps_photo and focus_rect is not None and r.intersects(focus_rect):
            return "overlaps photo focus region"
        return None

    reason = _has_collision(rect, candidate_zone)
    if reason and candidate_zone.fallback_zone and candidate_zone.fallback_zone in template.zones:
        fb_zone = template.zones[candidate_zone.fallback_zone]
        fb_rect = zone_to_rect(
            fb_zone.x,
            fb_zone.y,
            fb_zone.width,
            fb_zone.height,
            canvas_w,
            canvas_h,
            enforce_safe_margin=True,
        )
        if _has_collision(fb_rect, fb_zone) is None:
            warnings.append(
                RenderWarning(
                    code="fallback_zone_used",
                    zone=zone.name,
                    message=f"Moved '{zone.name}' to '{fb_zone.name}' because it {reason}.",
                )
            )
            return fb_zone, fb_rect, item.size, warnings

    chosen_size = item.size
    if chosen_size not in candidate_zone.allowed_sizes and candidate_zone.allowed_sizes:
        chosen_size = candidate_zone.allowed_sizes[-1]

    if reason:
        idx = SIZE_ORDER.index(chosen_size)
        if idx > 0 and SIZE_ORDER[idx - 1] in candidate_zone.allowed_sizes:
            chosen_size = SIZE_ORDER[idx - 1]
        warnings.append(
            RenderWarning(
                code="collision",
                zone=candidate_zone.name,
                message=f"Zone '{candidate_zone.name}' {reason}.",
            )
        )

    return candidate_zone, rect, chosen_size, warnings


def _blend_palette_with_profile(
    palette: dict[str, str],
    profile: PhotoProfile | None,
    color_scheme: str,
) -> dict[str, str]:
    """Derive accent tint from subject dominant colors combined with logo colors, preserving WCAG AA."""
    if profile is None or color_scheme != "default" or not profile.dominant_colors_subject:
        return palette
    updated = dict(palette)
    primary = updated["primary"]
    for cand in profile.dominant_colors_subject:
        if not cand.startswith("#") or len(cand) != 7:
            continue
        r, g, b = hex_to_rgb(cand)
        # Skip near-black / near-white / near-grey neutrals for accent
        if max(r, g, b) - min(r, g, b) < 28:
            continue
        if contrast_ratio(cand, primary) >= 3.0:
            updated["accent"] = cand
            break
    return updated


def _effective_focus(config_focus: FocusPoint, profile: PhotoProfile | None) -> FocusPoint:
    """Use PhotoProfile focus_point when config focus is still at default (0.5, 0.5)."""
    if profile is None:
        return config_focus
    if abs(config_focus.x - 0.5) < 1e-3 and abs(config_focus.y - 0.5) < 1e-3:
        return FocusPoint(
            x=max(0.0, min(1.0, float(profile.focus_point.x))),
            y=max(0.0, min(1.0, float(profile.focus_point.y))),
        )
    return config_focus


def _scrim_alpha_for_profile(overlay: str, profile: PhotoProfile | None) -> int:
    """Adjust scrim opacity based on PhotoProfile.background_busyness."""
    base = 232 if overlay == "gradient_bottom" else 242
    if profile is None:
        return base
    busy = float(profile.background_busyness)
    if busy > 0.5:
        return min(250, int(base + (busy - 0.5) * 32))
    if busy < 0.2:
        return max(185, int(base - (0.2 - busy) * 120))
    return base


def _apply_text_amount_to_config(config: RenderConfig) -> RenderConfig:
    """Resolve multi-slot text fields (hook, story_line, detail_chips, closing, signoff)
    onto headline/subline/cta/texts according to config.text_amount."""
    hook = (getattr(config, "hook", None) or config.headline or "").strip()
    story_line = (getattr(config, "story_line", None) or config.subline or "").strip()
    closing = (getattr(config, "closing", None) or config.cta or "").strip()
    chips = list(getattr(config, "detail_chips", None) or [])
    amount = getattr(config, "text_amount", "normal") or "normal"

    # Keep backward compatibility for old v1/v2/v3 configs with no multi-slot fields
    has_slots = any([
        getattr(config, "hook", None),
        getattr(config, "story_line", None),
        getattr(config, "closing", None),
        chips,
    ])
    if not has_slots and amount == "normal":
        return config

    if amount == "minimal":
        return config.model_copy(
            update={
                "headline": hook or config.headline,
                "subline": None,
                "cta": None,
                "texts": [t for t in config.texts if t.zone in ("headline", "headline_top", "footer")],
            }
        )

    if amount == "normal":
        # Keep on-image copy <= ~25 words total
        sub_words = story_line.split()[:10]
        sub_txt = " ".join(sub_words) if sub_words else None
        return config.model_copy(
            update={
                "headline": hook or config.headline,
                "subline": sub_txt,
                "cta": closing or config.cta,
            }
        )

    # amount == "story": include story_line (truncated to subline validator max 10w if needed, or full in simple/note card)
    sub_parts = [story_line] if story_line else []
    if chips and not story_line:
        sub_parts.append(" • ".join(chips[:3]))
    combined_sub = " ".join(" ".join(sub_parts).split()[:10]) or None
    return config.model_copy(
        update={
            "headline": hook or config.headline,
            "subline": combined_sub,
            "cta": closing or config.cta,
        }
    )


def _finalize_canvas_result(
    canvas: Image.Image,
    out_w: int,
    out_h: int,
    quality: QualityMode,
    warnings: list[RenderWarning],
) -> RenderResult:
    final_rgb = canvas.convert("RGB").resize((out_w, out_h), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    if quality == "preview":
        final_rgb.save(out, format="JPEG", quality=84, optimize=True)
        mime_type = "image/jpeg"
    else:
        final_rgb.save(out, format="PNG", optimize=True)
        mime_type = "image/png"
    return RenderResult(
        image_bytes=out.getvalue(),
        mime_type=mime_type,
        width=out_w,
        height=out_h,
        warnings=warnings,
    )


def _draw_date_stamp_badge(canvas: Image.Image, canvas_w: int, canvas_h: int, bg_hex: str, fg_hex: str) -> None:
    from datetime import datetime

    stamp = datetime.now().strftime("%d %b").upper()
    pad_x = max(18, canvas_w // 60)
    pad_y = max(10, canvas_h // 110)
    layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    font_sz = max(24, canvas_w // 38)
    font = load_font("en", "NotoSans", font_sz, is_display=False)
    bbox = d.textbbox((0, 0), stamp, font=font)
    tw, th = int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])
    bw, bh = tw + pad_x * 2, th + pad_y * 2
    x2 = canvas_w - max(48, canvas_w // 20)
    x1 = x2 - bw
    y1 = max(48, canvas_h // 22)
    y2 = y1 + bh
    d.rounded_rectangle([x1, y1, x2, y2], radius=bh // 2, fill=(*hex_to_rgb(bg_hex), 220))
    d.text((x1 + pad_x, y1 + pad_y - int(bbox[1])), stamp, font=font, fill=(*hex_to_rgb(fg_hex), 255))
    canvas.alpha_composite(layer)


def _render_plain_level(
    config: RenderConfig,
    brand: BrandSpec,
    photo_bytes: bytes,
    quality: QualityMode,
    *,
    logo_bytes: bytes | None,
    aspect: AspectRatio,
    photo_profile: PhotoProfile | None,
    out_w: int,
    out_h: int,
    canvas_w: int,
    canvas_h: int,
) -> RenderResult:
    """Plain style: photo-only layout with optional small watermark and optional 1-line caption on soft fade."""
    warnings: list[RenderWarning] = []
    full_rect = Rect(0, 0, canvas_w, canvas_h)
    palette = resolve_palette(brand, config.style.color_scheme)
    canvas = Image.new("RGBA", (canvas_w, canvas_h), (24, 24, 27, 255))
    effective_focus = _effective_focus(config.photo.focus, photo_profile)

    if photo_bytes:
        _place_photo_layer(
            canvas,
            photo_bytes,
            full_rect,
            "cover",
            effective_focus,
            palette,
            is_full_bleed=True,
            cutout_bytes=None,
            photo_profile=photo_profile,
        )

    # Optional 1-line caption at bottom on a soft fade
    caption_text = (config.headline or "").strip()
    if not caption_text:
        for t in config.texts:
            if t.zone in ("headline", "headline_top") and t.text.strip():
                caption_text = t.text.strip()
                break

    if caption_text:
        scrim = gradient_scrim(canvas_w, canvas_h, "#0B1120", start_ratio=0.70, end_ratio=1.0, max_alpha=185)
        canvas.alpha_composite(scrim)
        margin_x = max(56, int(round(canvas_w * 0.055)))
        cap_rect = Rect(margin_x, canvas_h - int(round(canvas_h * 0.14)), canvas_w - margin_x, canvas_h - int(round(canvas_h * 0.045)))
        t_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        d = ImageDraw.Draw(t_layer)
        fitted = fit_text_in_box(
            d,
            caption_text,
            config.language,
            brand.font_choice,
            "medium",
            canvas_w,
            cap_rect.width,
            cap_rect.height,
            is_display=False,
        )
        bg_sample = _sample_region_rgb(canvas, cap_rect)
        fg_hex, _, _ = ensure_wcag_aa("#FFFFFF", bg_sample, palette, large_text=True)
        cy = cap_rect.y1 + max(0, (cap_rect.height - fitted.text_height) // 2)
        for line in fitted.lines[:2]:
            draw_text_line_with_effects(
                t_layer,
                (cap_rect.x1, cy),
                line,
                fitted.font,
                fg_hex,
                shadow_offset=(0, 3),
                shadow_blur=8,
                shadow_rgb=(0, 0, 0),
            )
            cy += fitted.line_height
        canvas.alpha_composite(t_layer)

    # Optional subtle watermark (logo or shop name) top-left
    margin_tl = max(48, int(round(canvas_w * 0.045)))
    if logo_bytes:
        logo_h = max(72, int(round(canvas_h * 0.065)))
        logo_rect = Rect(margin_tl, margin_tl, margin_tl + int(logo_h * 2.2), margin_tl + logo_h)
        _place_logo(canvas, logo_bytes, logo_rect)
    elif brand.shop_name:
        wm_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        wd = ImageDraw.Draw(wm_layer)
        wm_font = load_font("en", "NotoSans", max(26, canvas_w // 34), is_display=False)
        wm_rect = Rect(margin_tl, margin_tl, margin_tl + canvas_w // 2, margin_tl + max(48, canvas_h // 22))
        wm_bg = _sample_region_rgb(canvas, wm_rect)
        wm_fg, _, _ = ensure_wcag_aa("#FFFFFF", wm_bg, palette, large_text=False)
        draw_text_line_with_effects(
            wm_layer,
            (margin_tl, margin_tl),
            brand.shop_name,
            wm_font,
            wm_fg,
            shadow_offset=(0, 2),
            shadow_blur=6,
            shadow_rgb=(0, 0, 0),
        )
        canvas.alpha_composite(wm_layer)

    if getattr(config, "show_date_stamp", False):
        _draw_date_stamp_badge(canvas, canvas_w, canvas_h, "#111827", "#FFFFFF")

    return _finalize_canvas_result(canvas, out_w, out_h, quality, warnings)


def _render_simple_level(
    config: RenderConfig,
    brand: BrandSpec,
    photo_bytes: bytes,
    quality: QualityMode,
    *,
    logo_bytes: bytes | None,
    aspect: AspectRatio,
    photo_profile: PhotoProfile | None,
    out_w: int,
    out_h: int,
    canvas_w: int,
    canvas_h: int,
) -> RenderResult:
    """Simple style: clean polaroid/framed card with optional date stamp and caption strip."""
    warnings: list[RenderWarning] = []
    palette = resolve_palette(brand, config.style.color_scheme)
    canvas = vertical_gradient(canvas_w, canvas_h, "#F4F1EC", "#E8E3DA")

    # Polaroid outer card
    pad_x = int(round(canvas_w * 0.065))
    pad_top = int(round(canvas_h * 0.055))
    pad_bot = int(round(canvas_h * 0.055))
    card_rect = Rect(pad_x, pad_top, canvas_w - pad_x, canvas_h - pad_bot)

    card_shadow = soft_drop_shadow(
        (canvas_w, canvas_h),
        (card_rect.x1, card_rect.y1, card_rect.x2, card_rect.y2),
        radius=max(18, canvas_w // 45),
        offset=(0, max(12, canvas_h // 80)),
        blur_radius=max(24, canvas_w // 32),
        opacity=75,
    )
    canvas.alpha_composite(card_shadow)

    card_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(card_layer)
    cd.rounded_rectangle(
        [card_rect.x1, card_rect.y1, card_rect.x2, card_rect.y2],
        radius=max(18, canvas_w // 45),
        fill=(255, 255, 255, 255),
        outline=(226, 222, 214, 255),
        width=max(2, canvas_w // 400),
    )
    canvas.alpha_composite(card_layer)

    inner_pad = max(28, int(round(canvas_w * 0.03)))
    strip_h = int(round(card_rect.height * 0.22))
    photo_rect = Rect(
        card_rect.x1 + inner_pad,
        card_rect.y1 + inner_pad,
        card_rect.x2 - inner_pad,
        card_rect.y2 - strip_h - inner_pad // 2,
    )
    effective_focus = _effective_focus(config.photo.focus, photo_profile)
    if photo_bytes:
        _place_photo_layer(
            canvas,
            photo_bytes,
            photo_rect,
            "cover",
            effective_focus,
            palette,
            is_full_bleed=False,
            cutout_bytes=None,
            photo_profile=photo_profile,
        )

    # Caption + shop name + optional date stamp in bottom strip
    caption_text = (config.headline or "").strip()
    if not caption_text:
        for t in config.texts:
            if t.zone in ("headline", "headline_top") and t.text.strip():
                caption_text = t.text.strip()
                break
    sub_text = (config.subline or "").strip()

    strip_rect = Rect(
        card_rect.x1 + inner_pad,
        photo_rect.y2 + inner_pad // 2,
        card_rect.x2 - inner_pad,
        card_rect.y2 - inner_pad // 2,
    )
    t_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    td = ImageDraw.Draw(t_layer)
    fg_hex, _, _ = ensure_wcag_aa("#111827", "#FFFFFF", palette, large_text=False)

    cur_y = strip_rect.y1 + max(8, strip_h // 10)
    if caption_text:
        cap_fit = fit_text_in_box(
            td,
            caption_text,
            config.language,
            brand.font_choice,
            "medium",
            canvas_w,
            strip_rect.width,
            int(strip_rect.height * 0.52),
            is_display=False,
        )
        for line in cap_fit.lines[:2]:
            td.text((strip_rect.x1, cur_y), line, font=cap_fit.font, fill=(*hex_to_rgb(fg_hex), 255))
            cur_y += cap_fit.line_height

    meta_parts: list[str] = []
    if brand.shop_name:
        meta_parts.append(brand.shop_name)
    amount = getattr(config, "text_amount", "normal") or "normal"
    story_full = (getattr(config, "story_line", None) or sub_text or "").strip()
    chips = list(getattr(config, "detail_chips", None) or [])
    closing_txt = (getattr(config, "closing", None) or getattr(config, "signoff", None) or "").strip()
    if amount != "minimal" and story_full:
        meta_parts.append(story_full[:64] if amount == "story" else story_full[:44])
    if amount == "story" and chips:
        meta_parts.append(" · ".join(chips[:3]))
    elif amount == "story" and closing_txt:
        meta_parts.append(closing_txt[:40])
    if getattr(config, "show_date_stamp", False):
        from datetime import datetime

        meta_parts.append(datetime.now().strftime("%d %b %Y"))
    meta_line = "  |  ".join(meta_parts)
    if meta_line:
        rem_h = max(36, strip_rect.y2 - (cur_y + 4))
        meta_fit = fit_text_in_box(
            td,
            meta_line,
            config.language,
            "NotoSans",
            "small",
            canvas_w,
            strip_rect.width,
            rem_h,
            is_display=False,
        )
        meta_fg, _, _ = ensure_wcag_aa("#4B5563", "#FFFFFF", palette, large_text=False)
        my = cur_y + 4
        for mline in meta_fit.lines[:2]:
            td.text((strip_rect.x1, my), mline, font=meta_fit.font, fill=(*hex_to_rgb(meta_fg), 255))
            my += meta_fit.line_height

    canvas.alpha_composite(t_layer)
    return _finalize_canvas_result(canvas, out_w, out_h, quality, warnings)


def render_layered(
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
    """Pure layered Pillow renderer with 2x internal supersampling + LANCZOS downsample."""
    config = _apply_text_amount_to_config(config)
    out_w, out_h = _target_dimensions(quality, aspect)
    scale = 2
    canvas_w, canvas_h = out_w * scale, out_h * scale

    style_level = getattr(config, "style_level", "designed")
    if style_level == "plain":
        return _render_plain_level(
            config,
            brand,
            photo_bytes,
            quality,
            logo_bytes=logo_bytes,
            aspect=aspect,
            photo_profile=photo_profile,
            out_w=out_w,
            out_h=out_h,
            canvas_w=canvas_w,
            canvas_h=canvas_h,
        )
    if style_level == "simple":
        return _render_simple_level(
            config,
            brand,
            photo_bytes,
            quality,
            logo_bytes=logo_bytes,
            aspect=aspect,
            photo_profile=photo_profile,
            out_w=out_w,
            out_h=out_h,
            canvas_w=canvas_w,
            canvas_h=canvas_h,
        )

    recipe = getattr(config, "recipe", None)
    if recipe is not None:
        template = build_template_from_recipe(recipe, aspect=aspect)
        hl_font, _ = TYPE_PAIRING_FONTS.get(recipe.type_pairing, (brand.font_choice, "NotoSans"))
        brand = brand.model_copy(update={"font_choice": hl_font})

    if recipe is not None:
        palette = build_photo_driven_palette(
            brand=brand,
            strategy=recipe.palette_strategy,
            photo_profile=photo_profile,
            photo_bytes=photo_bytes,
            color_scheme=config.style.color_scheme,
            has_logo=bool(logo_bytes),
        )
    else:
        palette = _blend_palette_with_profile(
            resolve_palette(brand, config.style.color_scheme),
            photo_profile,
            config.style.color_scheme,
        )
    warnings: list[RenderWarning] = []

    # Layer 1: Background
    if config.style.color_scheme == "default":
        palette["accent"] = palette["secondary"]
    top_bg = palette[template.background_role]

    fade_boxes: list[tuple[int, int, int, int]] = []
    for zname, z in template.zones.items():
        if zname.endswith("_top"):
            continue
        zr = zone_to_rect(z.x, z.y, z.width, z.height, canvas_w, canvas_h, enforce_safe_margin=False)
        fade_boxes.append((zr.x1, zr.y1, zr.x2, zr.y2))

    if recipe is not None:
        canvas = build_background_layer(
            canvas_w,
            canvas_h,
            recipe.background_style,
            top_bg,
            palette["secondary"],
            photo_bytes=photo_bytes,
            fade_boxes=fade_boxes,
            seed=recipe.seed,
        )
    else:
        bottom_bg = _darken_hex(top_bg, 0.48)
        canvas = vertical_gradient(canvas_w, canvas_h, top_bg, bottom_bg)
        draw_subtle_dot_pattern(
            canvas,
            compute_on_color(top_bg),
            spacing=max(48, canvas_w // 22),
            opacity=13,
            fade_boxes=fade_boxes,
        )

    occupied_rects: list[tuple[str, Rect]] = []
    focus_rect: Rect | None = None
    photo_zone = template.zones.get(config.photo.zone)

    # Layer 2: Photo / Product Cutout
    if photo_zone is not None and photo_bytes:
        photo_rect = zone_to_rect(
            photo_zone.x,
            photo_zone.y,
            photo_zone.width,
            photo_zone.height,
            canvas_w,
            canvas_h,
            enforce_safe_margin=False,
        )
        is_full_bleed = photo_zone.width >= 0.99 and photo_zone.height >= 0.85
        effective_focus = _effective_focus(config.photo.focus, photo_profile)
        _place_photo_layer(
            canvas,
            photo_bytes,
            photo_rect,
            config.photo.fit,
            effective_focus,
            palette,
            is_full_bleed=is_full_bleed,
            cutout_bytes=cutout_bytes,
            photo_profile=photo_profile,
        )
        focus_rect = compute_focus_rect(photo_rect, effective_focus.x, effective_focus.y)
        if not is_full_bleed:
            occupied_rects.append(("photo_main", photo_rect))
            if recipe is not None and recipe.layout_family == "polaroid_card":
                pad_p = max(16, canvas_w // 60)
                pad_b = max(36, canvas_h // 32)
                frame_box = (photo_rect.x1 - pad_p, photo_rect.y1 - pad_p, photo_rect.x2 + pad_p, photo_rect.y2 + pad_b)
                canvas.alpha_composite(
                    soft_drop_shadow(canvas.size, frame_box, radius=14, blur_radius=24, opacity=130)
                )
                pol = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
                ImageDraw.Draw(pol).rounded_rectangle(frame_box, radius=14, fill=(252, 250, 246, 255))
                canvas.alpha_composite(pol)

        # Layer 3: Gradient Scrim (ensures text sits directly on photo/background without flat boxes)
        if config.style.overlay != "none":
            scrim_start = 0.36 if config.style.overlay == "gradient_bottom" else 0.52
            scrim_alpha = _scrim_alpha_for_profile(config.style.overlay, photo_profile)
            scrim = gradient_scrim(
                canvas_w,
                canvas_h,
                _darken_hex(palette["primary"], 0.75),
                start_ratio=scrim_start,
                end_ratio=0.92,
                max_alpha=scrim_alpha,
            )
            canvas.alpha_composite(scrim)
    elif config.photo.zone in template.zones and photo_zone is not None:
        pass
    elif config.photo.zone != "none":
        warnings.append(
            RenderWarning(
                code="unknown_zone",
                zone=config.photo.zone,
                message=f"Photo zone '{config.photo.zone}' not found in template '{template.slug}'.",
            )
        )

    # Layer 4: Decorative Shapes (diagonal accent band in reserved 0.56..0.595 gap + footer strip)
    deco_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    band_rect: Rect | None = None
    if template.slug in ("new_stock", "new_stock_v1", "diagonal_split"):
        bx1, by1, bx2, by2 = draw_diagonal_accent_band(
            deco_layer, palette["secondary"], y_ratio=0.568, thickness_ratio=0.016, skew_ratio=0.006, opacity=215
        )
        band_rect = Rect(bx1, by1, bx2, by2)
        occupied_rects.append(("band", band_rect))
    if "footer" in template.zones:
        fz = template.zones["footer"]
        f_rect = zone_to_rect(fz.x, fz.y, fz.width, fz.height, canvas_w, canvas_h, enforce_safe_margin=False)
        ImageDraw.Draw(deco_layer).rectangle(
            [(0, f_rect.y1), (canvas_w, canvas_h)],
            fill=(*hex_to_rgb(palette["primary"]), 242),
        )
        # Crisp top accent rule on footer strip
        ImageDraw.Draw(deco_layer).rectangle(
            [(0, f_rect.y1), (canvas_w, f_rect.y1 + max(4, canvas_h // 260))],
            fill=(*hex_to_rgb(palette["secondary"]), 255),
        )
    canvas.alpha_composite(deco_layer)

    # Layers 5-8: Badge/Ribbon/Starburst -> Headline -> Subline -> Footer/CTA
    slot_items = _extract_slot_texts(config, brand)
    # Sort so headline renders before subline (enforces 2.5x size hierarchy)
    order_rank = {"badge": 0, "price": 1, "headline": 2, "headline_top": 2, "subtext": 3, "subtext_top": 3, "footer": 4}
    slot_items.sort(key=lambda it: order_rank.get(it.zone, 5))

    draw = ImageDraw.Draw(canvas)
    pad_x = max(16, int(round(0.015 * canvas_w)))
    pad_y = max(8, int(round(0.008 * canvas_h)))
    headline_px_used: int | None = None
    headline_bottom_y: int | None = None
    highlight_word = getattr(config, "highlight_word", None)

    for item in slot_items:
        if not item.text:
            continue
        if item.zone not in template.zones:
            if item.zone == "price":
                continue
            warnings.append(
                RenderWarning(
                    code="unknown_zone",
                    zone=item.zone,
                    message=f"Text zone '{item.zone}' not found in template '{template.slug}'.",
                )
            )
            continue

        base_zone = template.zones[item.zone]
        if (
            photo_profile is not None
            and item.zone == "headline"
            and base_zone.overlaps_photo
            and "headline_top" in template.zones
            and photo_profile.empty_regions.top > photo_profile.empty_regions.bottom + 0.15
        ):
            base_zone = template.zones["headline_top"]
        if len(item.text) > base_zone.max_chars:
            warnings.append(
                RenderWarning(
                    code="max_chars_exceeded",
                    zone=base_zone.name,
                    message=f"Text in '{base_zone.name}' ({len(item.text)} chars) exceeds recommended {base_zone.max_chars} chars.",
                )
            )

        zone, rect, chosen_size, col_warnings = _pick_non_colliding_zone_and_size(
            item, base_zone, template, occupied_rects, focus_rect, canvas_w, canvas_h
        )
        # Flexible vertical spacing: position subtext cleanly below headline's actual bottom + 3% gap
        if zone.name == "subtext" and headline_bottom_y is not None and "footer" in template.zones:
            fz = template.zones["footer"]
            footer_top = int(round(fz.y * canvas_h))
            gap_px = int(round(0.03 * canvas_h))
            new_y1 = max(rect.y1, headline_bottom_y + gap_px)
            if new_y1 + int(round(0.04 * canvas_h)) <= footer_top - gap_px:
                rect = Rect(rect.x1, new_y1, rect.x2, footer_top - gap_px)
        warnings.extend(col_warnings)

        # Draw decorative badge / ribbon / starburst shape in Layer 5
        shape_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        if zone.kind == "badge":
            if template.slug in ("offer", "offer_banner_v1") and zone.name == "price":
                cx = (rect.x1 + rect.x2) // 2
                cy = (rect.y1 + rect.y2) // 2
                outer_r = min(rect.width, rect.height) // 2
                inner_r = int(outer_r * 0.80)
                shadow = soft_drop_shadow(
                    canvas.size, (rect.x1, rect.y1, rect.x2, rect.y2), radius=outer_r, blur_radius=22, opacity=120
                )
                canvas.alpha_composite(shadow)
                draw_starburst(
                    shape_layer,
                    (cx, cy),
                    outer_r,
                    inner_r,
                    palette["secondary"],
                    border_hex=palette["on_secondary"],
                )
            else:
                tail = max(16, rect.height // 5)
                shadow = soft_drop_shadow(
                    canvas.size, (rect.x1, rect.y1, rect.x2, rect.y2), radius=12, blur_radius=16, opacity=105
                )
                canvas.alpha_composite(shadow)
                draw_ribbon(
                    shape_layer,
                    (rect.x1, rect.y1, rect.x2, rect.y2),
                    palette["secondary"],
                    border_hex=palette["on_secondary"],
                    tail_px=tail,
                )
            canvas.alpha_composite(shape_layer)

        if zone.name == "footer" and not config.texts:
            # Structured flexible footer: Line 1 = phone + icon, Line 2 = address (no duplicate shop name if in top bar)
            from app.renderer.layout import load_font

            def _ellipsis(d_obj: ImageDraw.ImageDraw, txt: str, fnt, max_width: int) -> str:
                if not txt:
                    return txt
                bb = d_obj.textbbox((0, 0), txt, font=fnt)
                if (bb[2] - bb[0]) <= max_width:
                    return txt
                trimmed = txt.rstrip()
                while len(trimmed) > 3:
                    trimmed = trimmed[:-1].rstrip()
                    cand = trimmed + "..."
                    cb = d_obj.textbbox((0, 0), cand, font=fnt)
                    if (cb[2] - cb[0]) <= max_width:
                        return cand
                return trimmed

            f_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
            f_draw = ImageDraw.Draw(f_layer)
            f_bg = _sample_region_rgb(canvas, rect)
            f_fg, _, _ = ensure_wcag_aa(palette["on_primary"], f_bg, palette, large_text=False)

            shop_shown_in_topbar = ("logo" in template.zones) and (logo_bytes is None) and bool((brand.shop_name or "").strip())
            phone_str = (brand.phone or "").strip()
            addr_str = (brand.address or "").strip()

            line1_text = phone_str if phone_str else ("" if shop_shown_in_topbar else (brand.shop_name or "").strip())
            if shop_shown_in_topbar:
                line2_text = addr_str
            else:
                parts2 = [p for p in ((brand.shop_name or "").strip() if phone_str else "", addr_str) if p]
                line2_text = "  •  ".join(parts2)

            if not line1_text and line2_text:
                line1_text, line2_text = line2_text, ""

            min_phone_px = int(round(canvas_w * (34.0 / 1080.0)))
            safe_side = int(round(0.055 * canvas_w))
            max_line1_w = max(80, rect.width - 2 * safe_side - (min_phone_px + 18 if phone_str else 0))
            max_line2_w = max(80, rect.width - 2 * safe_side)

            line1_fit = fit_text_in_box(
                f_draw,
                line1_text or " ",
                item.language,
                brand.font_choice,
                "medium",
                canvas_w,
                max_line1_w,
                max(24, int(rect.height * (0.48 if line2_text else 0.65))),
                is_display=True,
            )
            if phone_str and line1_fit.font_size < min_phone_px:
                test_font = load_font(item.language, brand.font_choice, min_phone_px, is_display=True)
                tb = f_draw.textbbox((0, 0), line1_text, font=test_font)
                if (tb[2] - tb[0]) <= max_line1_w:
                    line1_fit.font = test_font
                    line1_fit.font_size = min_phone_px

            l1_str = _ellipsis(f_draw, line1_fit.lines[0] if line1_fit.lines else line1_text, line1_fit.font, max_line1_w)
            tb1 = f_draw.textbbox((0, 0), l1_str, font=line1_fit.font)
            l1_w = int(tb1[2] - tb1[0])
            l1_h = max(line1_fit.font_size, int(tb1[3] - tb1[1]))
            icon_sz = max(24, int(round(line1_fit.font_size * 0.92))) if phone_str else 0
            icon_gap = 14 if phone_str else 0
            total_l1_w = icon_sz + icon_gap + l1_w

            addr_fit = None
            a_str = ""
            l2_h = 0
            aw = 0
            line_gap = max(6, rect.height // 18)
            if line2_text:
                avail_l2_h = max(20, rect.height - l1_h - line_gap - max(18, rect.height // 6))
                addr_fit = fit_text_in_box(
                    f_draw,
                    line2_text,
                    item.language,
                    brand.font_choice,
                    "small",
                    canvas_w,
                    max_line2_w,
                    avail_l2_h,
                    is_display=False,
                )
                a_str = _ellipsis(f_draw, addr_fit.lines[0] if addr_fit.lines else line2_text, addr_fit.font, max_line2_w)
                ab = f_draw.textbbox((0, 0), a_str, font=addr_fit.font)
                aw = int(ab[2] - ab[0])
                l2_h = max(addr_fit.font_size, int(ab[3] - ab[1]))

            total_block_h = l1_h + (line_gap + l2_h if line2_text else 0)
            l1_y = rect.y1 + max(8, (rect.height - total_block_h) // 2)

            if zone.align == "left":
                start_x = rect.x1 + safe_side
            elif zone.align == "right":
                start_x = rect.x2 - safe_side - total_l1_w
            else:
                start_x = rect.x1 + max(pad_x, (rect.width - total_l1_w) // 2)

            if phone_str:
                draw_phone_icon(f_layer, (start_x, l1_y + max(0, (l1_h - icon_sz) // 2)), icon_sz, palette["secondary"])
            if l1_str:
                f_draw.text(
                    (start_x + icon_sz + icon_gap, l1_y),
                    l1_str,
                    font=line1_fit.font,
                    fill=(*hex_to_rgb(f_fg), 255),
                )

            if line2_text and addr_fit is not None and a_str:
                ax = (
                    rect.x1 + safe_side
                    if zone.align == "left"
                    else rect.x1 + max(pad_x, (rect.width - aw) // 2)
                )
                ay = min(rect.y2 - l2_h - 8, l1_y + l1_h + line_gap)
                f_draw.text((ax, ay), a_str, font=addr_fit.font, fill=(*hex_to_rgb(f_fg), 230))

            canvas.alpha_composite(f_layer)
            occupied_rects.append((zone.name, rect))
            continue

        inner_w = max(40, rect.width - 2 * pad_x)
        inner_h = max(24, rect.height - 2 * pad_y)
        is_display = zone.kind in ("badge",) or zone.name in ("headline", "headline_top", "price")

        fitted = fit_text_in_box(
            draw,
            item.text,
            item.language,
            brand.font_choice,
            chosen_size,
            canvas_w,
            inner_w,
            inner_h,
            is_display=is_display,
        )

        # Enforce headline >= 2.5x subline size hierarchy and subline >= 34px on 1080p
        if zone.name in ("headline", "headline_top"):
            headline_px_used = fitted.font_size
            if zone.valign == "top":
                headline_bottom_y = rect.y1 + pad_y + fitted.text_height
            elif zone.valign == "bottom":
                headline_bottom_y = rect.y2 - pad_y
            else:
                headline_bottom_y = rect.y1 + max(pad_y, (rect.height - fitted.text_height) // 2) + fitted.text_height
        elif zone.name in ("subtext", "subtext_top"):
            min_sub_px = int(round(canvas_w * (34.0 / 1080.0)))
            target_sub_px = max(min_sub_px, fitted.font_size)
            if headline_px_used is not None:
                cap_sub_px = int(headline_px_used / 2.5)
                if cap_sub_px >= min_sub_px:
                    target_sub_px = min(target_sub_px, cap_sub_px)
                else:
                    target_sub_px = min_sub_px
            if target_sub_px != fitted.font_size:
                from app.renderer.layout import _wrap_text, load_font

                sub_font = load_font(item.language, brand.font_choice, target_sub_px, is_display=False)
                lines, _ = _wrap_text(draw, item.text, sub_font, inner_w)
                lh = int(round(target_sub_px * 1.25))
                fitted.font = sub_font
                fitted.font_size = target_sub_px
                fitted.lines = lines
                fitted.line_height = lh
                fitted.text_height = lh * len(lines)

        if not fitted.fitted:
            warnings.append(
                RenderWarning(
                    code="text_overflow",
                    zone=zone.name,
                    message=f"Text in '{zone.name}' could not fit cleanly at minimum readable font size.",
                )
            )
            continue

        # Contrast check against underlying pixel region (no opaque stacked boxes!)
        bg_rgb = hex_to_rgb(palette[zone.background_role]) if zone.background_role else _sample_region_rgb(canvas, rect)
        fg_hex = palette[zone.color_role]
        is_large_text = chosen_size in ("large", "xlarge") or zone.name in ("headline", "headline_top", "price")
        target_ratio = 3.0 if is_large_text else 4.5
        chosen_fg, switched, achieved_ratio = ensure_wcag_aa(
            fg_hex, bg_rgb, palette, large_text=is_large_text
        )

        if achieved_ratio < target_ratio:
            # Darken local scrim instead of drawing a flat box
            local_scrim = gradient_scrim(
                canvas_w,
                canvas_h,
                _darken_hex(palette["primary"], 0.45),
                start_ratio=max(0.0, (rect.y1 - 40) / canvas_h),
                end_ratio=min(1.0, rect.y2 / canvas_h),
                max_alpha=235,
            )
            canvas.alpha_composite(local_scrim)
            sampled_after = _sample_region_rgb(canvas, rect)
            chosen_fg, switched, achieved_ratio = ensure_wcag_aa(
                palette["on_primary"],
                sampled_after,
                palette,
                large_text=is_large_text,
            )
            if achieved_ratio < target_ratio:
                chosen_fg = compute_on_color(
                    f"#{sampled_after[0]:02X}{sampled_after[1]:02X}{sampled_after[2]:02X}"
                )
            warnings.append(
                RenderWarning(
                    code="contrast_band_added",
                    zone=zone.name,
                    message=f"Strengthened scrim behind '{zone.name}' to meet WCAG AA.",
                )
            )
        elif switched:
            warnings.append(
                RenderWarning(
                    code="contrast_color_switched",
                    zone=zone.name,
                    message=f"Auto-switched text color in '{zone.name}' for WCAG AA contrast ({achieved_ratio:.1f}:1).",
                )
            )

        text_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        if zone.valign == "top":
            cursor_y = rect.y1 + pad_y
        elif zone.valign == "bottom":
            cursor_y = max(rect.y1 + pad_y, rect.y2 - pad_y - fitted.text_height)
        else:
            cursor_y = rect.y1 + max(pad_y, (rect.height - fitted.text_height) // 2)

        for line in fitted.lines:
            bbox = draw.textbbox((0, 0), line, font=fitted.font)
            line_w = int(bbox[2] - bbox[0])
            if zone.align == "center":
                line_x = rect.x1 + max(pad_x, (rect.width - line_w) // 2)
            elif zone.align == "right":
                line_x = max(rect.x1 + pad_x, rect.x2 - pad_x - line_w)
            else:
                line_x = rect.x1 + pad_x

            is_headline = zone.name in ("headline", "headline_top")
            hl_color = None
            if is_headline and highlight_word:
                accent_hex = palette["secondary"]
                if contrast_ratio(accent_hex, bg_rgb) >= 3.0:
                    hl_color = accent_hex
                elif contrast_ratio(palette["accent"], bg_rgb) >= 3.0:
                    hl_color = palette["accent"]
                # Otherwise keep headline one clean color (hl_color = None)

            fg_r, fg_g, fg_b = hex_to_rgb(chosen_fg)
            fg_lum = (0.299 * fg_r + 0.587 * fg_g + 0.114 * fg_b)
            shadow_rgb_auto = (8, 12, 24) if fg_lum > 140 else (248, 250, 252)
            draw_text_line_with_effects(
                text_layer,
                (line_x, cursor_y),
                line,
                fitted.font,
                chosen_fg,
                highlight_word=highlight_word if is_headline else None,
                highlight_hex=hl_color,
                shadow_offset=(0, 4) if zone.kind != "badge" else (0, 0),
                shadow_blur=10,
                shadow_rgb=shadow_rgb_auto,
                stroke_width=max(2, fitted.font_size // 28) if (is_headline and zone.overlaps_photo) else 0,
            )
            cursor_y += fitted.line_height

        canvas.alpha_composite(text_layer)
        occupied_rects.append((zone.name, rect))

    if recipe is not None and recipe.decorations_enabled and recipe.decoration_set:
        p_box = None
        h_box = None
        for nm, r_occ in occupied_rects:
            if nm == "photo_main":
                p_box = (r_occ.x1, r_occ.y1, r_occ.x2, r_occ.y2)
            elif nm in ("headline", "headline_top"):
                h_box = (r_occ.x1, r_occ.y1, r_occ.x2, r_occ.y2)
        draw_recipe_decorations(
            canvas,
            recipe.decoration_set,
            palette["secondary"],
            palette["on_secondary"],
            photo_box=p_box,
            headline_box=h_box,
            seed=recipe.seed,
        )

    # Layer 9: Shop Logo (top-left) or styled Shop Name text mark if no logo
    if "logo" in template.zones:
        logo_z = template.zones["logo"]
        logo_rect = zone_to_rect(
            logo_z.x,
            logo_z.y,
            logo_z.width,
            logo_z.height,
            canvas_w,
            canvas_h,
            enforce_safe_margin=False,
        )
        if logo_bytes:
            if logo_z.overlaps_photo:
                pill_r = max(18, min(logo_rect.width, logo_rect.height) // 5)
                canvas.alpha_composite(
                    soft_drop_shadow(
                        canvas.size, (logo_rect.x1, logo_rect.y1, logo_rect.x2, logo_rect.y2), radius=pill_r, blur_radius=14, opacity=95
                    )
                )
                pill = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
                ImageDraw.Draw(pill).rounded_rectangle(
                    [(logo_rect.x1, logo_rect.y1), (logo_rect.x2, logo_rect.y2)],
                    radius=pill_r,
                    fill=(255, 255, 255, 235),
                )
                canvas.alpha_composite(pill)
            pad_l = max(8, min(logo_rect.width, logo_rect.height) // 10)
            with Image.open(io.BytesIO(logo_bytes)) as raw_logo:
                logo = ImageOps.exif_transpose(raw_logo).convert("RGBA")
                contained = ImageOps.contain(
                    logo,
                    (max(1, logo_rect.width - 2 * pad_l), max(1, logo_rect.height - 2 * pad_l)),
                    Image.Resampling.LANCZOS,
                )
                ox = logo_rect.x1 + (logo_rect.width - contained.width) // 2
                oy = logo_rect.y1 + (logo_rect.height - contained.height) // 2
                canvas.paste(contained, (ox, oy), contained)
        elif brand.shop_name:
            # Clean typographic shop mark in top-bar zone (no vertical orange bar)
            mark_w = max(logo_rect.width, int(round(canvas_w * 0.44)))
            mark_rect = Rect(logo_rect.x1, logo_rect.y1, min(int(round(canvas_w * 0.56)), logo_rect.x1 + mark_w), logo_rect.y2)
            mark_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
            m_draw = ImageDraw.Draw(mark_layer)
            mark_fit = fit_text_in_box(
                m_draw,
                brand.shop_name.upper(),
                "en",
                brand.font_choice,
                "medium",
                canvas_w,
                max(40, mark_rect.width - 8),
                max(20, mark_rect.height - 8),
                is_display=True,
            )
            m_bg = _sample_region_rgb(canvas, mark_rect)
            m_fg, _, _ = ensure_wcag_aa(palette["on_primary"], m_bg, palette, large_text=False)
            my = mark_rect.y1 + max(2, (mark_rect.height - mark_fit.text_height) // 2)
            for mline in mark_fit.lines[:1]:
                m_draw.text(
                    (mark_rect.x1, my),
                    mline,
                    font=mark_fit.font,
                    fill=(*hex_to_rgb(m_fg), 255),
                )
            canvas.alpha_composite(mark_layer)

    # Downsample 2x -> 1x with LANCZOS for crisp edges
    final_rgb = canvas.convert("RGB").resize((out_w, out_h), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    if quality == "preview":
        final_rgb.save(out, format="JPEG", quality=84, optimize=True)
        mime_type = "image/jpeg"
    else:
        final_rgb.save(out, format="PNG", optimize=True)
        mime_type = "image/png"

    return RenderResult(
        image_bytes=out.getvalue(),
        mime_type=mime_type,
        width=out_w,
        height=out_h,
        warnings=warnings,
    )
