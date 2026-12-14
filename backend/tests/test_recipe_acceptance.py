import io
from pathlib import Path

from PIL import Image

from app.renderer.colors import build_photo_driven_palette
from app.renderer.engine import render
from app.renderer.recipes import build_3_distinct_recipes
from app.renderer.schemas import BrandSpec, FocusPoint, PhotoConfig, RecipeSpec, RenderConfig
from app.renderer.templates import STARTER_TEMPLATES
from app.services.photo_insight import analyze_photo_server
from app.renderer.image_utils import validate_photo_quality

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_at_least_15_diverse_fixtures_pass_quality_gate_and_render_3_variants():
    fixtures = sorted(FIXTURES_DIR.glob("*.jpg"))
    assert len(fixtures) >= 15, f"Expected >= 15 fixtures, got {len(fixtures)}"

    brand = BrandSpec(shop_name="Local Store", phone="9876543210", address="Main Market")
    tpl = STARTER_TEMPLATES["new_stock"]

    for p in fixtures:
        raw = p.read_bytes()
        with Image.open(io.BytesIO(raw)) as im_check:
            validate_photo_quality(im_check)

        prof = analyze_photo_server(raw)
        variants = build_3_distinct_recipes(RecipeSpec(seed=42), profile=prof)
        assert len({v.layout_family for v in variants}) == 3
        assert len({v.palette_strategy for v in variants}) == 3

        for idx, vr in enumerate(variants):
            cfg = RenderConfig(
                schema_version=3,
                template_id="new_stock",
                photo=PhotoConfig(zone="photo_main", fit="cover", focus=FocusPoint(x=0.5, y=0.5)),
                headline="Fresh Arrivals Today!",
                highlight_word="Fresh",
                subline="Quality products at fair prices",
                badge_text="NEW IN",
                price="NEW" if vr.layout_family == "badge_sticker" else None,
                recipe=vr,
            )
            res = render(cfg, tpl, brand, raw, quality="preview", aspect="1:1", photo_profile=prof)
            bad = [w for w in res.warnings if w.code in ("collision", "text_overflow")]
            assert not bad, f"{p.name} variant {idx} ({vr.layout_family}) warnings: {bad}"

            im = Image.open(io.BytesIO(res.image_bytes)).convert("RGB")
            bg_ref = im.getpixel((4, im.height - 2))
            for x in range(10, im.width - 10, 24):
                px = im.getpixel((x, im.height - 2))
                assert abs(px[0] - bg_ref[0]) + abs(px[1] - bg_ref[1]) + abs(px[2] - bg_ref[2]) < 20


def test_different_photos_produce_visibly_different_color_schemes():
    brand = BrandSpec(shop_name="Local Store", phone="9876543210")
    p_warm = (FIXTURES_DIR / "cosmetics_tube_studio.jpg").read_bytes()
    p_cool = (FIXTURES_DIR / "pharmacy_bottle.jpg").read_bytes()

    prof_w = analyze_photo_server(p_warm)
    prof_c = analyze_photo_server(p_cool)

    pal_w = build_photo_driven_palette(brand, "complementary", photo_profile=prof_w, photo_bytes=p_warm)
    pal_c = build_photo_driven_palette(brand, "complementary", photo_profile=prof_c, photo_bytes=p_cool)
    assert pal_w["primary"] != pal_c["primary"]
