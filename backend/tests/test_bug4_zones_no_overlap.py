import io
from PIL import Image

from app.renderer.engine import render
from app.renderer.layout import Rect, zone_to_rect
from app.renderer.schemas import BrandSpec, FocusPoint, PhotoConfig, RenderConfig, StyleConfig
from app.renderer.templates import STARTER_TEMPLATES


def _sample_photo() -> bytes:
    img = Image.new("RGB", (1000, 1000), (60, 90, 140))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def test_zones_do_not_overlap_photo_band_or_other_zones():
    cw, ch = 1080, 1350
    for slug, tpl in STARTER_TEMPLATES.items():
        rects: dict[str, Rect] = {}
        for zname, z in tpl.zones.items():
            if zname.endswith("_top"):
                continue
            rects[zname] = zone_to_rect(z.x, z.y, z.width, z.height, cw, ch, enforce_safe_margin=False)

        # Diagonal band in new_stock: y_ratio=0.568, thickness=0.016, skew=0.006 -> y=0.562..0.590
        if slug == "new_stock":
            band = Rect(0, int(0.562 * ch), cw, int(0.590 * ch))
            pm = rects["photo_main"]
            hl = rects["headline"]
            assert (band.y1 - pm.y2) / ch >= 0.03
            assert (hl.y1 - band.y2) / ch >= 0.03
            for zname, r in rects.items():
                assert not r.intersects(band), f"{slug}/{zname} intersects diagonal band"

        # Top-bar logo strictly above photo_main
        if "logo" in rects and "photo_main" in rects:
            assert rects["logo"].y2 < rects["photo_main"].y1

        # No pairwise overlap among active non-fallback zones
        names = list(rects.keys())
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                a, b = names[i], names[j]
                assert not rects[a].intersects(rects[b]), f"{slug}: {a} intersects {b}"


def test_render_produces_zero_collision_warnings_across_templates():
    photo = _sample_photo()
    brand = BrandSpec(shop_name="Dharti Cement Store", phone="9876543210", address="GT Road, Ludhiana")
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
        res = render(cfg, tpl, brand, photo, quality="preview", aspect="4:5")
        col_warns = [w for w in res.warnings if w.code in ("collision", "fallback_zone_used")]
        assert not col_warns, f"{slug} had collision warnings: {col_warns}"
