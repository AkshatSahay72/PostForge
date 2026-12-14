from pathlib import Path

from app.renderer.colors import contrast_ratio, ensure_wcag_aa, hex_to_rgb, resolve_palette
from app.renderer.engine import render
from app.renderer.schemas import BrandSpec, RenderConfig
from app.renderer.templates import get_template

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_accent_highlight_contrast_enforced() -> None:
    # Dark primary background (#1E3A8A) with dark accent (#1E293B) must fallback to high-contrast color
    brand = BrandSpec(primary_color="#1E3A8A", secondary_color="#F59E0B", accent_color="#1E293B")
    palette = resolve_palette(brand)
    chosen, switched, ratio = ensure_wcag_aa(
        palette["accent"], hex_to_rgb(palette["primary"]), palette, large_text=True
    )
    assert switched is True
    assert ratio >= 3.0
    assert contrast_ratio(chosen, palette["primary"]) >= 3.0


def test_subline_and_headline_render_without_contrast_warnings_on_brand() -> None:
    photo = (FIXTURES_DIR / "cement_bag.jpg").read_bytes()
    brand = BrandSpec(
        shop_name="Gill Cement & Steel",
        primary_color="#1E3A8A",
        secondary_color="#F59E0B",
        accent_color="#10B981",
        phone="98765-43210",
    )
    cfg = RenderConfig(
        template_id="new_stock",
        headline="Naya Stock!",
        highlight_word="Naya",
        subline="Best quality cement, best rate",
        badge_text="NEW STOCK",
        language="hinglish",
    )
    res = render(cfg, get_template("new_stock"), brand, photo, quality="final", aspect="4:5")
    assert (res.width, res.height) == (1080, 1350)
    assert not any(w.code in ("text_overflow", "collision") for w in res.warnings)
