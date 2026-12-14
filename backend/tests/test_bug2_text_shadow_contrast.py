import io
from PIL import Image, ImageFont

from app.renderer.colors import contrast_ratio, hex_to_rgb
from app.renderer.effects import draw_text_line_with_effects
from app.renderer.engine import render
from app.renderer.schemas import BrandSpec, FocusPoint, PhotoConfig, RenderConfig, StyleConfig
from app.renderer.templates import STARTER_TEMPLATES


def _sample_photo(color=(240, 240, 240)) -> bytes:
    img = Image.new("RGB", (1000, 1000), color)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def test_blurred_shadow_has_no_hard_doubled_copy():
    layer = Image.new("RGBA", (400, 140), (255, 255, 255, 0))
    font = ImageFont.load_default(size=42)
    draw_text_line_with_effects(
        layer,
        (20, 20),
        "HELLO",
        font,
        "#FFFFFF",
        shadow_offset=(0, 6),
        shadow_blur=8,
        shadow_rgb=(8, 12, 24),
    )
    # Shadow pixels below the text should have soft alpha gradient (values between 5 and 120),
    # not a hard opaque 150-alpha duplicate.
    alphas = [layer.getpixel((x, y))[3] for y in range(20, 110) for x in range(20, 220)]
    soft_pixels = [a for a in alphas if 5 <= a <= 115]
    assert len(soft_pixels) > 30


def test_pixel_level_wcag_aa_contrast_across_templates():
    photo = _sample_photo((245, 245, 245))
    brands = [
        BrandSpec(shop_name="Dharti", phone="9876543210", primary_color="#1E3A8A", secondary_color="#F59E0B", accent_color="#F59E0B"),
        BrandSpec(shop_name="Bright Shop", phone="9876543210", primary_color="#FACC15", secondary_color="#1E293B", accent_color="#DC2626"),
    ]
    for brand in brands:
        for slug, tpl in STARTER_TEMPLATES.items():
            cfg = RenderConfig(
                template_id=slug,
                photo=PhotoConfig(zone="photo_main" if "photo_main" in tpl.zones else "none", fit="cover", focus=FocusPoint(x=0.5, y=0.5)),
                headline="Naya Stock Aa Gaya",
                highlight_word="Naya",
                subline="Best quality in store today",
                badge_text="NEW STOCK",
                price="SPECIAL" if slug == "offer" else None,
                style=StyleConfig(overlay="gradient_bottom", color_scheme="default"),
            )
            res = render(cfg, tpl, brand, photo, quality="preview", aspect="1:1")
            rendered = Image.open(io.BytesIO(res.image_bytes)).convert("RGB")

            # Verify no text region triggers an unresolved contrast failure and pixels have high dynamic range
            # between background and foreground inside headline & subtext zones.
            for zname in ("headline", "subtext"):
                z = tpl.zones[zname]
                x1 = int(z.x * rendered.width) + 12
                y1 = int(z.y * rendered.height) + 8
                x2 = int((z.x + z.width) * rendered.width) - 12
                y2 = int((z.y + z.height) * rendered.height) - 8
                crop = rendered.crop((x1, y1, x2, y2))
                pixels = list(crop.getdata())
                # Top-left corner of zone = background, brightest/darkest extremes = text foreground
                lums = sorted(0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b in pixels)
                darkest = pixels[0]
                # Find extreme pixels by luminance
                min_px = min(pixels, key=lambda p: 0.2126 * p[0] + 0.7152 * p[1] + 0.0722 * p[2])
                max_px = max(pixels, key=lambda p: 0.2126 * p[0] + 0.7152 * p[1] + 0.0722 * p[2])
                ratio = contrast_ratio(
                    f"#{max_px[0]:02X}{max_px[1]:02X}{max_px[2]:02X}",
                    min_px,
                )
                min_req = 3.0 if zname == "headline" else 4.5
                assert ratio >= min_req, f"{slug}/{zname} contrast {ratio:.2f} < {min_req}"
                assert lums[-1] > lums[0]
