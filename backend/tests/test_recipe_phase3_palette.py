import io
from PIL import Image

from app.renderer.colors import build_photo_driven_palette, contrast_ratio
from app.renderer.engine import render
from app.renderer.recipes import ALL_PALETTE_STRATEGIES
from app.renderer.schemas import BrandSpec, PhotoProfile, RecipeSpec, RenderConfig
from app.renderer.templates import STARTER_TEMPLATES


def _solid_photo(rgb: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (400, 400), rgb)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def test_photo_driven_palettes_across_warm_cool_dark_pastel_pass_aa():
    brand = BrandSpec(shop_name="Any Shop", primary_color="#1E3A8A", secondary_color="#F59E0B")
    samples = {
        "warm": ("#D97706", _solid_photo((217, 119, 6))),
        "cool": ("#0284C7", _solid_photo((2, 132, 199))),
        "dark": ("#1E1B4B", _solid_photo((30, 27, 75))),
        "pastel": ("#F9A8D4", _solid_photo((249, 168, 212))),
    }

    primaries: dict[str, str] = {}
    for label, (hex_c, photo_bytes) in samples.items():
        prof = PhotoProfile(dominant_colors_subject=[hex_c])
        for strat in ALL_PALETTE_STRATEGIES:
            pal = build_photo_driven_palette(brand, strat, photo_profile=prof, photo_bytes=photo_bytes)
            assert contrast_ratio(pal["on_primary"], pal["primary"]) >= 4.5, f"{label}/{strat} on_primary failed AA"
            assert contrast_ratio(pal["on_secondary"], pal["secondary"]) >= 4.5, f"{label}/{strat} on_secondary failed AA"
            assert contrast_ratio(pal["secondary"], pal["primary"]) >= 3.0, f"{label}/{strat} accent failed AA"
        primaries[label] = build_photo_driven_palette(brand, "complementary", photo_profile=prof)["primary"]

    # Warm, cool, and pastel photos must produce visibly different primaries
    assert len({primaries["warm"], primaries["cool"], primaries["pastel"]}) == 3


def test_missing_profile_extracts_from_bytes_and_renders():
    warm_bytes = _solid_photo((200, 65, 45))
    cool_bytes = _solid_photo((20, 125, 130))
    brand = BrandSpec(shop_name="Any Shop", phone="9876543210")

    pal_warm = build_photo_driven_palette(brand, "photo_only", photo_profile=None, photo_bytes=warm_bytes)
    pal_cool = build_photo_driven_palette(brand, "photo_only", photo_profile=None, photo_bytes=cool_bytes)
    assert pal_warm["primary"] != pal_cool["primary"]

    tpl = STARTER_TEMPLATES["new_stock"]
    cfg_warm = RenderConfig(
        schema_version=3,
        template_id="new_stock",
        headline="Fresh Arrivals!",
        highlight_word="Fresh",
        subline="Available in store today",
        recipe=RecipeSpec(layout_family="centered_hero", palette_strategy="complementary", seed=5),
    )
    res_w = render(cfg_warm, tpl, brand, warm_bytes, quality="preview")
    res_c = render(cfg_warm, tpl, brand, cool_bytes, quality="preview")
    assert res_w.image_bytes != res_c.image_bytes
