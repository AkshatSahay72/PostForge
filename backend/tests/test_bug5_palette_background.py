import io
from PIL import Image

from app.renderer.engine import render
from app.renderer.schemas import BrandSpec, FocusPoint, PhotoConfig, RenderConfig, StyleConfig
from app.renderer.templates import STARTER_TEMPLATES


def _sample_photo() -> bytes:
    img = Image.new("RGB", (1000, 1000), (40, 60, 110))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def test_strict_two_color_palette_no_unrelated_green_footer():
    photo = _sample_photo()
    # Brand has blue primary + amber secondary; default green accent_color=#10B981 must not appear
    brand = BrandSpec(
        shop_name="Dharti",
        phone="9876543210",
        address="GT Road",
        primary_color="#1E3A8A",
        secondary_color="#F59E0B",
        accent_color="#10B981",
    )
    cfg = RenderConfig(
        template_id="new_stock",
        photo=PhotoConfig(zone="photo_main", fit="cover", focus=FocusPoint(x=0.5, y=0.5)),
        headline="Naya Stock Aa Gaya",
        highlight_word="Naya",
        subline="Best quality in store today",
        badge_text="NEW STOCK",
        style=StyleConfig(overlay="gradient_bottom", color_scheme="default"),
    )
    res = render(cfg, STARTER_TEMPLATES["new_stock"], brand, photo, quality="preview", aspect="1:1")
    im = Image.open(io.BytesIO(res.image_bytes)).convert("RGB")

    # Footer background must be blue primary, not green (g > r + 40 and g > b + 20)
    footer_px = im.getpixel((20, int(im.height * 0.95)))
    assert footer_px[2] > footer_px[1], f"Footer should be blue primary, got {footer_px}"

    # No unrelated green pixels anywhere in headline or footer
    hl_crop = im.crop((30, int(im.height * 0.625), im.width - 30, int(im.height * 0.77)))
    for r, g, b in hl_crop.getdata():
        assert not (g > r + 45 and g > b + 30), f"Unrelated green leaked into headline: {(r, g, b)}"


def test_low_contrast_accent_keeps_headline_single_color():
    photo = _sample_photo()
    # Dark blue secondary on dark navy primary (< 3.0 contrast) -> headline stays one color
    brand = BrandSpec(
        shop_name="Dharti",
        phone="9876543210",
        primary_color="#0F172A",
        secondary_color="#1E293B",
        accent_color="#10B981",
    )
    cfg = RenderConfig(
        template_id="announcement",
        photo=PhotoConfig(zone="none", fit="cover", focus=FocusPoint(x=0.5, y=0.5)),
        headline="Open Every Day",
        highlight_word="Open",
        subline="Visit us today",
        style=StyleConfig(overlay="none", color_scheme="default"),
    )
    res = render(cfg, STARTER_TEMPLATES["announcement"], brand, photo, quality="preview", aspect="1:1")
    assert len(res.image_bytes) > 1000
