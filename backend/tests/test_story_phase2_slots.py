import io
from pathlib import Path

import pytest
from PIL import Image

from app.renderer.engine import render
from app.renderer.schemas import (
    SCENARIO_SLOT_SETS,
    BrandSpec,
    PhotoConfig,
    RecipeSpec,
    RenderConfig,
)
from app.renderer.templates import get_template


def _brand() -> BrandSpec:
    return BrandSpec(
        shop_name="Gupta Stationery",
        primary_color="#0F766E",
        secondary_color="#F59E0B",
        accent_color="#F59E0B",
        on_primary="#FFFFFF",
        on_secondary="#111827",
        background_color="#F8FAFC",
        font_choice="Poppins",
        phone="9876543210",
        address="Civil Lines, Ludhiana",
        tagline="Everything for school and office",
    )


def _photo() -> bytes:
    p = Path(__file__).parent / "fixtures" / "stationery_notebook.jpg"
    if p.exists():
        return p.read_bytes()
    im = Image.new("RGB", (900, 900), (140, 160, 180))
    b = io.BytesIO()
    im.save(b, format="JPEG", quality=90)
    return b.getvalue()


def test_multi_slot_word_caps_enforced():
    with pytest.raises(ValueError, match="hook"):
        RenderConfig(template_id="new_stock", hook="one two three four five six seven")
    with pytest.raises(ValueError, match="story_line"):
        RenderConfig(
            template_id="new_stock",
            story_line=" ".join(["word"] * 15),
        )
    with pytest.raises(ValueError, match="closing"):
        RenderConfig(
            template_id="new_stock",
            closing=" ".join(["word"] * 11),
        )
    cfg = RenderConfig(
        template_id="new_stock",
        hook="Fresh Notebooks Arrived",
        story_line="Unpacked crisp ruled notebooks for school and office today",
        detail_chips=["Spiral Bound", "Smooth Paper Now", "School Ready Today Extra"],
        closing="Stop by our counter today",
        signoff="Gupta Stationery",
    )
    assert len(cfg.detail_chips) == 3
    assert all(len(c.split()) <= 3 for c in cfg.detail_chips)


@pytest.mark.parametrize("scenario", list(SCENARIO_SLOT_SETS.keys()))
@pytest.mark.parametrize("amount", ["minimal", "normal", "story"])
@pytest.mark.parametrize("aspect", ["1:1", "4:5"])
def test_all_scenarios_and_text_amounts_render_both_aspects(scenario: str, amount: str, aspect: str):
    tpl = get_template("new_stock")
    cfg = RenderConfig(
        schema_version=4,
        template_id=tpl.slug,
        photo=PhotoConfig(zone="photo_main", fit="cover"),
        hook="Fresh Morning Counter",
        story_line="Just unpacked new everyday items for local customers today",
        detail_chips=["Fresh Stock", "Local Counter", "Walk In"],
        closing="Visit us today",
        signoff="Gupta Stationery",
        text_amount=amount,
        style_level="simple" if scenario == "behind_the_scenes" else "designed",
        intent="moment" if scenario in ("bought_today", "fresh_stock", "behind_the_scenes", "thank_you", "shop_update", "working_on") else "promo",
        recipe=RecipeSpec(layout_family="full_bleed_bottom", palette_strategy="photo_only"),
    )
    res = render(cfg, tpl, _brand(), _photo(), quality="preview", aspect=aspect)
    assert res.width == 540
    assert res.height == (540 if aspect == "1:1" else 675)
    assert len(res.image_bytes) > 1000
