import io
from PIL import Image

from app.renderer.engine import render
from app.renderer.schemas import BrandSpec, FocusPoint, PhotoConfig, RenderConfig, StyleConfig
from app.renderer.templates import STARTER_TEMPLATES


def _sample_photo() -> bytes:
    img = Image.new("RGB", (1000, 1000), (60, 90, 140))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def test_footer_never_clips_at_bottom_edge():
    photo = _sample_photo()
    brand = BrandSpec(
        shop_name="Dharti Cement & Steel Super Store",
        phone="9876543210",
        address="Plot 42, Near Main Grain Market, GT Road, Ludhiana, Punjab",
        primary_color="#1E3A8A",
        secondary_color="#F59E0B",
    )
    for slug, tpl in STARTER_TEMPLATES.items():
        for aspect in ("1:1", "4:5"):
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
            res = render(cfg, tpl, brand, photo, quality="preview", aspect=aspect)
            assert not any(w.zone == "footer" and w.code == "text_overflow" for w in res.warnings)
            im = Image.open(io.BytesIO(res.image_bytes)).convert("RGB")
            # Bottom 2 rows of the footer strip must remain uniform primary background (no clipped glyphs)
            bg_ref = im.getpixel((4, im.height - 2))
            for x in range(10, im.width - 10, 12):
                px = im.getpixel((x, im.height - 2))
                diff = abs(px[0] - bg_ref[0]) + abs(px[1] - bg_ref[1]) + abs(px[2] - bg_ref[2])
                assert diff < 18, f"Footer text clipped at bottom edge in {slug} {aspect} at x={x}: {px} vs {bg_ref}"
