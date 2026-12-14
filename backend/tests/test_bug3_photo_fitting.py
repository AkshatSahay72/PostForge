import io
from PIL import Image, ImageDraw

from app.renderer.engine import render
from app.renderer.layers import _try_studio_white_bg_cutout, _would_cover_clip_subject
from app.renderer.schemas import BBox, BrandSpec, FocusPoint, PhotoConfig, PhotoProfile, RenderConfig, StyleConfig
from app.renderer.templates import STARTER_TEMPLATES


def _make_wide_subject_photo() -> bytes:
    # 1600x900 dark photo with bright orange bar spanning x=0.05..0.95
    img = Image.new("RGB", (1600, 900), (25, 35, 55))
    draw = ImageDraw.Draw(img)
    draw.rectangle([80, 180, 1520, 720], fill=(235, 110, 20))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _make_studio_tube_photo() -> bytes:
    # 1000x1000 white studio background with orange tube + white label inside
    img = Image.new("RGB", (1000, 1000), (252, 252, 252))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([350, 120, 650, 880], radius=45, fill=(220, 110, 55))
    draw.rectangle([380, 280, 620, 480], fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def test_cover_clip_detection_switches_to_contain_across_templates_and_aspects():
    assert _would_cover_clip_subject(1600, 900, 500, 500, FocusPoint(x=0.5, y=0.5), (0.05, 0.2, 0.90, 0.6)) is True
    assert _would_cover_clip_subject(900, 1600, 840, 395, FocusPoint(x=0.5, y=0.5), (0.2, 0.05, 0.6, 0.90)) is True
    assert _would_cover_clip_subject(1000, 1000, 500, 500, FocusPoint(x=0.5, y=0.5), (0.2, 0.2, 0.6, 0.6)) is False

    photo = _make_wide_subject_photo()
    prof = PhotoProfile(
        subject_bbox=BBox(x=0.05, y=0.20, w=0.90, h=0.60),
        focus_point=FocusPoint(x=0.5, y=0.5),
        orientation="landscape",
    )
    brand = BrandSpec(shop_name="Dharti", phone="9876543210", primary_color="#1E3A8A", secondary_color="#F59E0B")
    for slug in ("new_stock", "offer"):
        tpl = STARTER_TEMPLATES[slug]
        for aspect in ("1:1", "4:5"):
            cfg = RenderConfig(
                template_id=slug,
                photo=PhotoConfig(zone="photo_main", fit="cover", focus=FocusPoint(x=0.5, y=0.5)),
                headline="Naya Stock Aa Gaya",
                highlight_word="Naya",
                subline="Best quality product in store",
                badge_text="NEW STOCK",
                price="SPECIAL" if slug == "offer" else None,
                style=StyleConfig(overlay="gradient_bottom", color_scheme="default"),
            )
            res = render(cfg, tpl, brand, photo, quality="preview", aspect=aspect, photo_profile=prof)
            im = Image.open(io.BytesIO(res.image_bytes)).convert("RGB")
            pz = tpl.zones["photo_main"]
            # Sample inside the subject region of photo_main (accounting for contain centering)
            cx = int((pz.x + pz.width * 0.5) * im.width)
            px1 = int((pz.x + pz.width * 0.14) * im.width)
            px2 = int((pz.x + pz.width * 0.86) * im.width)
            py = int((pz.y + pz.height * 0.5) * im.height)
            left_rgb = im.getpixel((px1, py))
            right_rgb = im.getpixel((px2, py))
            center_rgb = im.getpixel((cx, py))
            assert center_rgb[0] > 150
            assert left_rgb[0] > 150 and right_rgb[0] > 150, f"Subject clipped in {slug} {aspect}: {left_rgb}, {right_rgb}"


def test_studio_white_bg_cutout_removes_outer_bg_and_preserves_inner_label():
    raw = _make_studio_tube_photo()
    with Image.open(io.BytesIO(raw)) as im:
        cutout_bytes = _try_studio_white_bg_cutout(im)
    assert cutout_bytes is not None
    with Image.open(io.BytesIO(cutout_bytes)) as cut:
        rgba = cut.convert("RGBA")
        # Corner must be transparent
        assert rgba.getpixel((10, 10))[3] < 20
        # Inner white label (500, 380) must stay opaque
        assert rgba.getpixel((500, 380))[3] > 235
