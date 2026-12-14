from pathlib import Path

from app.renderer.engine import render
from app.renderer.schemas import BrandSpec, RenderConfig
from app.renderer.templates import get_template

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
ICON_PATH = Path(__file__).resolve().parents[1] / "assets" / "icons" / "phone.svg"


def test_phone_svg_icon_is_bundled() -> None:
    assert ICON_PATH.exists()
    assert "<svg" in ICON_PATH.read_text(encoding="utf-8")


def test_logo_text_mark_and_long_footer_autofit() -> None:
    photo = (FIXTURES_DIR / "cement_bag.jpg").read_bytes()
    cfg = RenderConfig(
        template_id="new_stock",
        headline="Naya Stock Aa Gaya!",
        highlight_word="Naya",
        subline="Best quality cement, best rate",
        badge_text="NEW STOCK",
        language="hinglish",
    )
    brand_no_logo = BrandSpec(
        shop_name="Shri Guru Nanak Dev Cement Steel & Building Materials Store",
        phone="98765-43210",
        address="Shop No. 42, Near Bus Stand, GT Road, Khanna, District Ludhiana, Punjab",
    )
    brand_empty_name = BrandSpec(shop_name="", phone="98765-43210", address="Khanna")

    res_mark = render(cfg, get_template("new_stock"), brand_no_logo, photo, quality="final", logo_bytes=None)
    res_empty = render(cfg, get_template("new_stock"), brand_empty_name, photo, quality="final", logo_bytes=None)
    assert res_mark.image_bytes != res_empty.image_bytes
    assert not any(w.code in ("text_overflow", "collision") for w in res_mark.warnings)
