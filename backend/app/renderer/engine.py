import io

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from app.renderer.colors import (
    RGB,
    contrast_ratio,
    ensure_wcag_aa,
    hex_to_rgb,
    resolve_palette,
)
from app.renderer.layout import (
    SIZE_ORDER,
    Rect,
    compute_focus_rect,
    fit_text_in_box,
    zone_to_rect,
)
from app.renderer.schemas import (
    AspectRatio,
    BrandSpec,
    FocusPoint,
    QualityMode,
    RenderConfig,
    RenderResult,
    RenderWarning,
    TemplateSpec,
    TextItemConfig,
    TextSize,
    ZoneSpec,
)


def _canvas_dimensions(quality: QualityMode, aspect: AspectRatio) -> tuple[int, int]:
    if quality == "preview":
        return (540, 540) if aspect == "1:1" else (540, 675)
    return (1080, 1080) if aspect == "1:1" else (1080, 1350)


def _make_gradient_canvas(width: int, height: int, base_hex: str) -> Image.Image:
    """Create a canvas with a subtle vertical tonal gradient for visual depth."""
    r, g, b = hex_to_rgb(base_hex)
    canvas = Image.new("RGB", (width, height), (r, g, b))
    draw = ImageDraw.Draw(canvas)
    for y in range(height):
        # Subtle shift: +10 at top to -14 at bottom
        t = y / max(1, height - 1)
        delta = int(round(10 - 24 * t))
        col = (
            max(0, min(255, r + delta)),
            max(0, min(255, g + delta)),
            max(0, min(255, b + delta)),
        )
        draw.line([(0, y), (width, y)], fill=col)
    return canvas


def _draw_soft_shadow(
    canvas: Image.Image,
    rect: Rect,
    radius: int,
    *,
    offset_y: int = 6,
    blur_radius: int = 12,
    opacity: int = 85,
) -> None:
    """Composite a soft drop shadow behind a rounded rectangle."""
    shadow_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    s_draw = ImageDraw.Draw(shadow_layer)
    s_draw.rounded_rectangle(
        [(rect.x1, rect.y1 + offset_y), (rect.x2, rect.y2 + offset_y)],
        radius=radius,
        fill=(10, 15, 28, opacity),
    )
    blurred = shadow_layer.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    composited = Image.alpha_composite(canvas.convert("RGBA"), blurred)
    canvas.paste(composited.convert("RGB"))


def _place_photo(
    canvas: Image.Image,
    photo_bytes: bytes,
    rect: Rect,
    fit: str,
    focus: FocusPoint,
    bg_hex: str,
    *,
    rounded: bool = False,
    border_hex: str | None = None,
) -> None:
    with Image.open(io.BytesIO(photo_bytes)) as raw_img:
        img = ImageOps.exif_transpose(raw_img).convert("RGB")
        target_w, target_h = rect.width, rect.height

        if fit == "contain":
            contained = ImageOps.contain(img, (target_w, target_h), Image.Resampling.LANCZOS)
            prepared = Image.new("RGB", (target_w, target_h), hex_to_rgb(bg_hex))
            ox = (target_w - contained.width) // 2
            oy = (target_h - contained.height) // 2
            prepared.paste(contained, (ox, oy))
        else:
            # Cover fit anchored around focus (x, y)
            src_w, src_h = img.size
            target_ratio = target_w / target_h
            src_ratio = src_w / src_h

            if src_ratio > target_ratio:
                crop_h = src_h
                crop_w = max(1, int(round(src_h * target_ratio)))
                max_x = src_w - crop_w
                crop_x = int(round(focus.x * max_x))
                crop_y = 0
            else:
                crop_w = src_w
                crop_h = max(1, int(round(src_w / target_ratio)))
                max_y = src_h - crop_h
                crop_x = 0
                crop_y = int(round(focus.y * max_y))

            cropped = img.crop((crop_x, crop_y, crop_x + crop_w, crop_y + crop_h))
            prepared = cropped.resize((target_w, target_h), Image.Resampling.LANCZOS)

        if not rounded:
            canvas.paste(prepared, (rect.x1, rect.y1))
            return

        radius = max(12, int(round(min(target_w, target_h) * 0.035)))
        _draw_soft_shadow(canvas, rect, radius, offset_y=8, blur_radius=14, opacity=95)

        mask = Image.new("L", (target_w, target_h), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            [(0, 0), (target_w - 1, target_h - 1)],
            radius=radius,
            fill=255,
        )
        base_rgba = canvas.convert("RGBA")
        prep_rgba = prepared.convert("RGBA")
        base_rgba.paste(prep_rgba, (rect.x1, rect.y1), mask)
        if border_hex:
            b_draw = ImageDraw.Draw(base_rgba)
            r, g, b = hex_to_rgb(border_hex)
            b_draw.rounded_rectangle(
                [(rect.x1, rect.y1), (rect.x2, rect.y2)],
                radius=radius,
                outline=(r, g, b, 190),
                width=max(2, int(round(canvas.width * 0.003))),
            )
        canvas.paste(base_rgba.convert("RGB"))


def _apply_overlay(
    canvas: Image.Image,
    photo_rect: Rect,
    overlay: str,
    primary_hex: str,
) -> None:
    if overlay == "none":
        return

    r, g, b = hex_to_rgb(primary_hex)
    overlay_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay_layer)

    if overlay == "gradient_bottom":
        start_y = photo_rect.y1 + int(round(photo_rect.height * 0.45))
        span = max(1, photo_rect.y2 - start_y)
        for y in range(start_y, photo_rect.y2):
            progress = (y - start_y) / span
            alpha = int(round(215 * (progress ** 1.35)))
            draw.line([(photo_rect.x1, y), (photo_rect.x2, y)], fill=(r, g, b, alpha))
    elif overlay == "band":
        band_top = photo_rect.y1 + int(round(photo_rect.height * 0.60))
        draw.rectangle(
            [(photo_rect.x1, band_top), (photo_rect.x2, photo_rect.y2)],
            fill=(r, g, b, 210),
        )

    composited = Image.alpha_composite(canvas.convert("RGBA"), overlay_layer)
    canvas.paste(composited.convert("RGB"))


def _place_logo(canvas: Image.Image, logo_bytes: bytes, rect: Rect, *, with_pill: bool = False) -> None:
    if with_pill:
        radius = max(10, int(round(min(rect.width, rect.height) * 0.2)))
        _draw_soft_shadow(canvas, rect, radius, offset_y=4, blur_radius=8, opacity=75)
        _draw_filled_rect(canvas, rect, "#FFFFFF", alpha=230, radius=radius)
        pad = max(4, int(round(min(rect.width, rect.height) * 0.1)))
        inner_rect = Rect(rect.x1 + pad, rect.y1 + pad, rect.x2 - pad, rect.y2 - pad)
    else:
        inner_rect = rect

    with Image.open(io.BytesIO(logo_bytes)) as raw_logo:
        logo = ImageOps.exif_transpose(raw_logo).convert("RGBA")
        contained = ImageOps.contain(
            logo, (max(1, inner_rect.width), max(1, inner_rect.height)), Image.Resampling.LANCZOS
        )
        ox = inner_rect.x1 + max(0, (inner_rect.width - contained.width) // 2)
        oy = inner_rect.y1 + max(0, (inner_rect.height - contained.height) // 2)
        base = canvas.convert("RGBA")
        base.paste(contained, (ox, oy), contained)
        canvas.paste(base.convert("RGB"))


def _sample_region_rgb(canvas: Image.Image, rect: Rect) -> RGB:
    cropped = canvas.crop((rect.x1, rect.y1, rect.x2, rect.y2))
    small = cropped.resize((1, 1), Image.Resampling.BOX)
    pixel = small.getpixel((0, 0))
    return (int(pixel[0]), int(pixel[1]), int(pixel[2]))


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
        enforce_safe_margin=True,
    )

    def _has_collision(r: Rect, z: ZoneSpec) -> str | None:
        for occ_name, occ_rect in occupied_rects:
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
        # Try stepping down size as a mitigation signal, and still report collision warning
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


def _draw_filled_rect(
    canvas: Image.Image,
    rect: Rect,
    hex_color: str,
    alpha: int = 255,
    *,
    radius: int = 0,
    border_hex: str | None = None,
) -> None:
    r, g, b = hex_to_rgb(hex_color)
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if radius > 0:
        d.rounded_rectangle([(rect.x1, rect.y1), (rect.x2, rect.y2)], radius=radius, fill=(r, g, b, alpha))
        if border_hex:
            br, bg_c, bb = hex_to_rgb(border_hex)
            d.rounded_rectangle(
                [(rect.x1, rect.y1), (rect.x2, rect.y2)],
                radius=radius,
                outline=(br, bg_c, bb, 210),
                width=max(2, int(round(canvas.width * 0.0025))),
            )
    else:
        d.rectangle([(rect.x1, rect.y1), (rect.x2, rect.y2)], fill=(r, g, b, alpha))
    composited = Image.alpha_composite(canvas.convert("RGBA"), layer)
    canvas.paste(composited.convert("RGB"))


def render(
    config: RenderConfig,
    template: TemplateSpec,
    brand: BrandSpec,
    photo_bytes: bytes,
    quality: QualityMode = "final",
    *,
    logo_bytes: bytes | None = None,
    aspect: AspectRatio = "1:1",
) -> RenderResult:
    """Pure deterministic Pillow renderer. Makes zero LLM calls."""
    canvas_w, canvas_h = _canvas_dimensions(quality, aspect)
    palette = resolve_palette(brand, config.style.color_scheme)
    warnings: list[RenderWarning] = []

    canvas = _make_gradient_canvas(canvas_w, canvas_h, palette[template.background_role])

    occupied_rects: list[tuple[str, Rect]] = []
    focus_rect: Rect | None = None

    # 1. Place real photo
    photo_zone = template.zones.get(config.photo.zone)
    if photo_zone is not None:
        photo_rect = zone_to_rect(
            photo_zone.x,
            photo_zone.y,
            photo_zone.width,
            photo_zone.height,
            canvas_w,
            canvas_h,
            enforce_safe_margin=False,
        )
        is_inset_photo = photo_zone.width < 0.99 or photo_zone.height < 0.99
        _place_photo(
            canvas,
            photo_bytes,
            photo_rect,
            config.photo.fit,
            config.photo.focus,
            palette[template.background_role],
            rounded=is_inset_photo,
            border_hex=palette["secondary"] if is_inset_photo else None,
        )
        focus_rect = compute_focus_rect(photo_rect, config.photo.focus.x, config.photo.focus.y)
        _apply_overlay(canvas, photo_rect, config.style.overlay, palette["primary"])
    else:
        warnings.append(
            RenderWarning(
                code="unknown_zone",
                zone=config.photo.zone,
                message=f"Photo zone '{config.photo.zone}' not found in template '{template.slug}'.",
            )
        )

    # 2. Place shop logo
    if logo_bytes and "logo" in template.zones:
        logo_z = template.zones["logo"]
        logo_rect = zone_to_rect(
            logo_z.x,
            logo_z.y,
            logo_z.width,
            logo_z.height,
            canvas_w,
            canvas_h,
            enforce_safe_margin=True,
        )
        _place_logo(canvas, logo_bytes, logo_rect, with_pill=logo_z.overlaps_photo)
        occupied_rects.append(("logo", logo_rect))

    # 3. Place texts and badges
    draw = ImageDraw.Draw(canvas)
    pad_x = max(6, int(round(0.012 * canvas_w)))
    pad_y = max(4, int(round(0.008 * canvas_h)))

    for item in config.texts:
        if not item.text:
            continue
        if item.zone not in template.zones:
            warnings.append(
                RenderWarning(
                    code="unknown_zone",
                    zone=item.zone,
                    message=f"Text zone '{item.zone}' not found in template '{template.slug}'.",
                )
            )
            continue

        base_zone = template.zones[item.zone]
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
        warnings.extend(col_warnings)

        inner_w = max(20, rect.width - 2 * pad_x)
        inner_h = max(16, rect.height - 2 * pad_y)
        is_display = zone.kind in ("badge",) or chosen_size in ("large", "xlarge")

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
        if not fitted.fitted:
            warnings.append(
                RenderWarning(
                    code="text_overflow",
                    zone=zone.name,
                    message=f"Text in '{zone.name}' could not fit cleanly at minimum readable font size.",
                )
            )
            continue

        # Background fill + WCAG AA contrast check
        if zone.background_role is not None:
            bg_hex = palette[zone.background_role]
            if zone.kind == "badge":
                radius = max(10, rect.height // 2)
                _draw_soft_shadow(canvas, rect, radius, offset_y=4, blur_radius=10, opacity=95)
                _draw_filled_rect(canvas, rect, bg_hex, alpha=255, radius=radius, border_hex=palette["on_secondary"])
            else:
                radius = max(10, int(round(canvas_w * 0.015)))
                _draw_filled_rect(canvas, rect, bg_hex, alpha=255, radius=radius)
                # Editorial accent bar on left-aligned headlines
                if zone.name in ("headline", "headline_top") and zone.align == "left":
                    bar_w = max(5, int(round(canvas_w * 0.008)))
                    bar_rect = Rect(rect.x1 + 4, rect.y1 + 8, rect.x1 + 4 + bar_w, rect.y2 - 8)
                    _draw_filled_rect(canvas, bar_rect, palette["secondary"], alpha=255, radius=bar_w // 2)
            bg_rgb = hex_to_rgb(bg_hex)
        else:
            bg_rgb = _sample_region_rgb(canvas, rect)

        fg_hex = palette[zone.color_role]
        is_large_text = chosen_size in ("large", "xlarge")
        target_ratio = 3.0 if is_large_text else 4.5
        chosen_fg, switched, achieved_ratio = ensure_wcag_aa(
            fg_hex, bg_rgb, palette, large_text=is_large_text
        )

        if achieved_ratio < target_ratio:
            # Add a protective high-contrast rounded band behind the text
            band_hex = palette["primary"]
            band_radius = max(10, int(round(canvas_w * 0.015)))
            _draw_filled_rect(canvas, rect, band_hex, alpha=225, radius=band_radius)
            chosen_fg, switched, _ = ensure_wcag_aa(
                palette["on_primary"],
                hex_to_rgb(band_hex),
                palette,
                large_text=is_large_text,
            )
            warnings.append(
                RenderWarning(
                    code="contrast_band_added",
                    zone=zone.name,
                    message=f"Added protective contrast band behind '{zone.name}' to meet WCAG AA.",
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

        # Re-acquire draw after potential alpha_composite
        draw = ImageDraw.Draw(canvas)

        if zone.valign == "top":
            cursor_y = rect.y1 + pad_y
        elif zone.valign == "bottom":
            cursor_y = max(rect.y1 + pad_y, rect.y2 - pad_y - fitted.text_height)
        else:
            cursor_y = rect.y1 + max(pad_y, (rect.height - fitted.text_height) // 2)

        text_left_offset = pad_x + (max(10, int(round(canvas_w * 0.014))) if (zone.background_role and zone.name in ("headline", "headline_top") and zone.align == "left") else 0)
        for line in fitted.lines:
            bbox = draw.textbbox((0, 0), line, font=fitted.font)
            line_w = int(bbox[2] - bbox[0])
            if zone.align == "center":
                line_x = rect.x1 + max(pad_x, (rect.width - line_w) // 2)
            elif zone.align == "right":
                line_x = max(rect.x1 + pad_x, rect.x2 - pad_x - line_w)
            else:
                line_x = rect.x1 + text_left_offset

            if zone.background_role is None and zone.overlaps_photo:
                draw.text((line_x + 2, cursor_y + 2), line, font=fitted.font, fill=(10, 15, 28))
            draw.text((line_x, cursor_y), line, font=fitted.font, fill=hex_to_rgb(chosen_fg))
            cursor_y += fitted.line_height

        occupied_rects.append((zone.name, rect))

    out = io.BytesIO()
    if quality == "preview":
        canvas.save(out, format="JPEG", quality=82, optimize=True)
        mime_type = "image/jpeg"
    else:
        canvas.save(out, format="PNG", optimize=True)
        mime_type = "image/png"

    return RenderResult(
        image_bytes=out.getvalue(),
        mime_type=mime_type,
        width=canvas_w,
        height=canvas_h,
        warnings=warnings,
    )
