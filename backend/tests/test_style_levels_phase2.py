import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.renderer.engine import render
from app.renderer.schemas import (
    BrandSpec,
    PhotoConfig,
    RecipeSpec,
    RenderConfig,
    StyleConfig,
)
from app.renderer.templates import get_template
from app.services.post_revision import apply_quick_adjust


def _brand() -> BrandSpec:
    return BrandSpec(
        shop_name="Apna Local Store",
        primary_color="#1E3A8A",
        secondary_color="#F59E0B",
        accent_color="#F59E0B",
        on_primary="#FFFFFF",
        on_secondary="#111827",
        background_color="#F8FAFC",
        font_choice="Poppins",
        phone="9876543210",
        address="Model Town, Ludhiana",
        tagline="Quality every day",
    )


def _sample_photo_bytes(name: str = "bakery_cake.jpg") -> bytes:
    p = Path(__file__).parent / "fixtures" / name
    if p.exists():
        return p.read_bytes()
    im = Image.new("RGB", (900, 900), (180, 120, 90))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


@pytest.mark.parametrize("style_level", ["plain", "simple", "designed"])
@pytest.mark.parametrize("aspect", ["1:1", "4:5"])
def test_style_levels_render_both_aspects(style_level: str, aspect: str):
    tpl = get_template("new_stock")
    cfg = RenderConfig(
        schema_version=3,
        template_id=tpl.slug,
        photo=PhotoConfig(zone="photo_main", fit="cover"),
        headline="Morning fresh batch ready",
        subline="Stop by our counter today",
        language="en",
        intent="moment",
        moment_type="fresh_stock",
        style_level=style_level,
        show_date_stamp=(style_level in ("plain", "simple")),
        style=StyleConfig(overlay="gradient_bottom", color_scheme="default"),
        recipe=RecipeSpec(layout_family="full_bleed_bottom", palette_strategy="photo_only"),
    )
    res = render(cfg, tpl, _brand(), _sample_photo_bytes(), quality="preview", aspect=aspect)
    assert len(res.image_bytes) > 1000
    expected_h = 540 if aspect == "1:1" else 675
    assert res.width == 540
    assert res.height == expected_h


def test_old_config_without_style_level_renders_as_designed():
    tpl = get_template("new_stock")
    raw = {
        "template_id": tpl.slug,
        "photo": {"zone": "photo_main", "fit": "cover"},
        "texts": [
            {"zone": "headline", "text": "Fresh Arrivals", "size": "large", "language": "en"},
            {"zone": "subtext", "text": "Visit us today", "size": "medium", "language": "en"},
        ],
        "style": {"overlay": "gradient_bottom", "color_scheme": "default"},
    }
    cfg = RenderConfig.model_validate(raw)
    assert cfg.style_level == "designed"
    res = render(cfg, tpl, _brand(), _sample_photo_bytes(), quality="preview")
    assert res.width == 540 and res.height == 540


def test_quick_adjust_set_style_level():
    tpl = get_template("new_stock")
    cfg = RenderConfig(
        schema_version=3,
        template_id=tpl.slug,
        photo=PhotoConfig(zone="photo_main", fit="cover"),
        headline="Fresh morning prep",
        style_level="plain",
    )
    updated = apply_quick_adjust(cfg, "set_style_level", style_level="simple", show_date_stamp=True)
    assert updated.style_level == "simple"
    assert updated.show_date_stamp is True


def test_generate_moments_style_contact_sheet():
    tpl = get_template("new_stock")
    brand = _brand()
    samples = [
        ("bakery_cake.jpg", "Morning Oven Batch", "Warm cakes ready now"),
        ("kurti_garment.jpg", "New Cotton Kurtis", "Fresh colors unpacked"),
        ("cement_bag.jpg", "Fresh Stock Unloaded", "Ready for site delivery"),
        ("packaged_electronics.jpg", "Just Unboxed Today", "Latest gadgets in store"),
        ("stationery_notebook.jpg", "Fresh Notebooks In", "Ready for school season"),
    ]
    levels = ["plain", "simple", "designed"]
    cell_w, cell_h, pad = 360, 360, 20
    header_h = 54
    sheet_w = pad + len(levels) * (cell_w + pad)
    sheet_h = header_h + pad + len(samples) * (cell_h + pad)
    sheet = Image.new("RGB", (sheet_w, sheet_h), (245, 245, 247))
    draw = ImageDraw.Draw(sheet)

    for c_idx, lvl in enumerate(levels):
        draw.text((pad + c_idx * (cell_w + pad) + 12, 16), f"STYLE: {lvl.upper()}", fill=(17, 24, 39))

    for r_idx, (fname, hl, sub) in enumerate(samples):
        photo = _sample_photo_bytes(fname)
        for c_idx, lvl in enumerate(levels):
            cfg = RenderConfig(
                schema_version=3,
                template_id=tpl.slug,
                photo=PhotoConfig(zone="photo_main", fit="cover"),
                headline=hl,
                subline=sub,
                language="en",
                intent="moment",
                moment_type="fresh_stock",
                style_level=lvl,
                show_date_stamp=(lvl == "simple"),
                style=StyleConfig(overlay="gradient_bottom", color_scheme="default"),
                recipe=RecipeSpec(
                    layout_family="split_left" if r_idx % 2 else "full_bleed_bottom",
                    palette_strategy="photo_only",
                    seed=r_idx + 1,
                ),
            )
            res = render(cfg, tpl, brand, photo, quality="preview", aspect="1:1")
            with Image.open(io.BytesIO(res.image_bytes)) as im:
                thumb = im.convert("RGB").resize((cell_w, cell_h), Image.Resampling.LANCZOS)
            x = pad + c_idx * (cell_w + pad)
            y = header_h + pad + r_idx * (cell_h + pad)
            sheet.paste(thumb, (x, y))

    out_path = Path(__file__).resolve().parents[2] / "docs" / "samples" / "moments_style_contact_sheet.png"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")
    assert out_path.exists() and out_path.stat().st_size > 10000
