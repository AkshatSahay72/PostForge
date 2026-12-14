import io
from PIL import Image

from app.renderer.engine import render
from app.renderer.layers import (
    _blend_palette_with_profile,
    _effective_focus,
    _scrim_alpha_for_profile,
)
from app.renderer.schemas import (
    BrandSpec,
    EmptyRegions,
    FocusPoint,
    PhotoConfig,
    PhotoProfile,
    RenderConfig,
    StyleConfig,
)
from app.renderer.templates import get_template, rank_template_slugs


def _make_sample_photo_bytes(w: int = 1000, h: int = 1000) -> bytes:
    img = Image.new("RGB", (w, h), (40, 80, 140))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _make_profile(**overrides) -> PhotoProfile:
    base = dict(
        subject_size_pct=0.35,
        orientation="square",
        blur_score=0.15,
        sharpness=0.80,
        background_busyness=0.45,
        empty_regions=EmptyRegions(left=0.25, right=0.25, top=0.25, bottom=0.25),
        focus_point=FocusPoint(x=0.35, y=0.40),
        dominant_colors_subject=["#E11D48", "#F8FAFC"],
        cutout_available=False,
    )
    base.update(overrides)
    return PhotoProfile(**base)


def test_rank_templates_for_profile():
    slugs = ["new_stock", "offer", "announcement"]

    # Portrait + cutout + empty left -> offer should rank #1
    portrait_cutout = _make_profile(
        orientation="portrait",
        cutout_available=True,
        empty_regions=EmptyRegions(left=0.55, right=0.1, top=0.2, bottom=0.2),
    )
    ranked = rank_template_slugs(portrait_cutout, slugs)
    assert ranked[0] == "offer"

    # Landscape hero without cutout -> new_stock should rank #1
    landscape_hero = _make_profile(
        orientation="landscape",
        cutout_available=False,
        subject_size_pct=0.42,
        empty_regions=EmptyRegions(left=0.1, right=0.1, top=0.35, bottom=0.35),
    )
    ranked_land = rank_template_slugs(landscape_hero, slugs)
    assert ranked_land[0] == "new_stock"

    # Blurry/tiny subject -> announcement should rank #1
    weak = _make_profile(blur_score=0.90, subject_size_pct=0.05)
    ranked_weak = rank_template_slugs(weak, slugs)
    assert ranked_weak[0] == "announcement"

    # Null profile -> deterministic default order
    assert rank_template_slugs(None, slugs) == ["new_stock", "offer", "announcement"]


def test_palette_focus_and_scrim_adapt_to_profile():
    base_palette = {"primary": "#0F172A", "secondary": "#F59E0B", "accent": "#38BDF8"}
    profile = _make_profile(
        dominant_colors_subject=["#222222", "#E11D48"],
        background_busyness=0.85,
        focus_point=FocusPoint(x=0.28, y=0.62),
    )
    blended = _blend_palette_with_profile(base_palette, profile, "default")
    # Skips #222222 (neutral / low contrast on #0F172A) and picks #E11D48
    assert blended["accent"] == "#E11D48"

    # Swapped scheme preserves user choice
    assert _blend_palette_with_profile(base_palette, profile, "swapped") == base_palette

    # Focus overrides default (0.5, 0.5) but respects explicit user focus
    eff_default = _effective_focus(FocusPoint(x=0.5, y=0.5), profile)
    assert abs(eff_default.x - 0.28) < 1e-4 and abs(eff_default.y - 0.62) < 1e-4
    eff_custom = _effective_focus(FocusPoint(x=0.8, y=0.2), profile)
    assert eff_custom.x == 0.8 and eff_custom.y == 0.2

    # Busy background increases scrim alpha vs clean background
    busy_alpha = _scrim_alpha_for_profile("gradient_bottom", profile)
    clean_alpha = _scrim_alpha_for_profile("gradient_bottom", _make_profile(background_busyness=0.05))
    assert busy_alpha > clean_alpha


def test_render_with_and_without_profile():
    photo = _make_sample_photo_bytes()
    brand = BrandSpec(
        shop_name="Punjab Hardware",
        phone="9876543210",
        primary_color="#1E3A8A",
        secondary_color="#F59E0B",
        accent_color="#10B981",
    )
    cfg = RenderConfig(
        template_id="new_stock",
        photo=PhotoConfig(zone="photo_main", fit="cover", focus=FocusPoint(x=0.5, y=0.5)),
        headline="Naya Stock Aa Gaya",
        highlight_word="Naya",
        subline="Best quality cement & TMT bars",
        badge_text="NEW STOCK",
        style=StyleConfig(overlay="gradient_bottom", color_scheme="default"),
    )
    tpl = get_template("new_stock")
    res_null = render(cfg, tpl, brand, photo, quality="preview", photo_profile=None)
    res_prof = render(cfg, tpl, brand, photo, quality="preview", photo_profile=_make_profile())
    assert len(res_null.image_bytes) > 1000
    assert len(res_prof.image_bytes) > 1000
