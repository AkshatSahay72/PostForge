import io
from PIL import Image, ImageDraw

from app.renderer.engine import render
from app.renderer.layout import Rect, zone_to_rect
from app.renderer.recipes import (
    ALL_BACKGROUND_STYLES,
    ALL_DECORATIONS,
    ALL_LAYOUT_FAMILIES,
    ALL_TYPE_PAIRINGS,
    build_template_from_recipe,
)
from app.renderer.schemas import BrandSpec, FocusPoint, PhotoConfig, RecipeSpec, RenderConfig, StyleConfig
from app.renderer.templates import STARTER_TEMPLATES


def _sample_photo() -> bytes:
    img = Image.new("RGB", (1000, 1000), (45, 70, 115))
    draw = ImageDraw.Draw(img)
    draw.rectangle([250, 200, 750, 800], fill=(210, 120, 40))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def test_all_9_layout_families_no_overlap_and_render_cleanly():
    photo = _sample_photo()
    brand = BrandSpec(shop_name="Sunrise Store", phone="9876543210", address="Main Market, Chandigarh")
    base_tpl = STARTER_TEMPLATES["new_stock"]

    for family in ALL_LAYOUT_FAMILIES:
        for aspect in ("1:1", "4:5"):
            recipe = RecipeSpec(layout_family=family, seed=101, alignment="center")
            tpl = build_template_from_recipe(recipe, aspect=aspect)
            # Verify non-overlapping zones never intersect
            cw, ch = (1080, 1080) if aspect == "1:1" else (1080, 1350)
            rects: dict[str, Rect] = {}
            for zn, z in tpl.zones.items():
                if z.overlaps_photo:
                    continue
                rects[zn] = zone_to_rect(z.x, z.y, z.width, z.height, cw, ch, enforce_safe_margin=False)
            names = list(rects.keys())
            for i in range(len(names)):
                for j in range(i + 1, len(names)):
                    assert not rects[names[i]].intersects(rects[names[j]]), f"{family} {aspect}: {names[i]} overlaps {names[j]}"

            cfg = RenderConfig(
                schema_version=3,
                template_id="new_stock",
                photo=PhotoConfig(zone="photo_main", fit="cover", focus=FocusPoint(x=0.5, y=0.5)),
                headline="Fresh Arrivals Today!",
                highlight_word="Fresh",
                subline="Quality products at fair prices",
                badge_text="NEW IN",
                price="NEW" if family == "badge_sticker" else None,
                recipe=recipe,
                style=StyleConfig(overlay="gradient_bottom", color_scheme="default"),
            )
            res = render(cfg, base_tpl, brand, photo, quality="preview", aspect=aspect)
            bad = [w for w in res.warnings if w.code in ("collision", "text_overflow")]
            assert not bad, f"{family} {aspect} warnings: {bad}"


def test_backgrounds_type_pairings_decorations_and_determinism():
    photo = _sample_photo()
    brand = BrandSpec(shop_name="Sunrise Store", phone="9876543210")
    base_tpl = STARTER_TEMPLATES["new_stock"]

    for bg in ALL_BACKGROUND_STYLES:
        recipe = RecipeSpec(layout_family="centered_hero", background_style=bg, seed=7)
        cfg = RenderConfig(
            schema_version=3,
            template_id="new_stock",
            headline="Fresh Arrivals!",
            highlight_word="Fresh",
            subline="Visit store today",
            recipe=recipe,
        )
        r1 = render(cfg, base_tpl, brand, photo, quality="preview", aspect="1:1")
        r2 = render(cfg, base_tpl, brand, photo, quality="preview", aspect="1:1")
        assert r1.image_bytes == r2.image_bytes  # deterministic

    for tp in ALL_TYPE_PAIRINGS:
        recipe = RecipeSpec(layout_family="minimal_editorial", type_pairing=tp, seed=11)
        cfg = RenderConfig(schema_version=3, template_id="new_stock", headline="Fresh Arrivals!", recipe=recipe)
        res = render(cfg, base_tpl, brand, photo, quality="preview", aspect="1:1")
        assert len(res.image_bytes) > 1000

    for i in range(0, len(ALL_DECORATIONS), 2):
        pair = list(ALL_DECORATIONS[i : i + 2])
        recipe = RecipeSpec(layout_family="polaroid_card", decoration_set=pair, seed=19)
        cfg = RenderConfig(schema_version=3, template_id="new_stock", headline="Fresh Arrivals!", recipe=recipe)
        res = render(cfg, base_tpl, brand, photo, quality="preview", aspect="1:1")
        assert len(res.image_bytes) > 1000
