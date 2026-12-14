from pathlib import Path

from PIL import Image

from app.models import BrandProfile, Shop
from app.renderer.engine import render
from app.renderer.image_utils import validate_photo_quality
from app.renderer.schemas import BrandSpec, RenderConfig
from app.renderer.templates import STARTER_TEMPLATES, get_template
from app.services.post_generation import build_deterministic_fallback, validate_generated_copy

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_at_least_10_product_fixtures_pass_quality_gate() -> None:
    fixtures = sorted(FIXTURES_DIR.glob("*.jpg"))
    assert len(fixtures) >= 10
    for path in fixtures:
        with Image.open(path) as img:
            res = validate_photo_quality(img)
            assert res.status == "ok"


def test_all_templates_and_aspects_pass_layout_contrast_copy() -> None:
    photo = (FIXTURES_DIR / "cement_bag.jpg").read_bytes()
    brand = BrandSpec(
        shop_name="Gill Cement & Steel Store",
        primary_color="#1E3A8A",
        secondary_color="#F59E0B",
        accent_color="#10B981",
        phone="98765-43210",
        address="GT Road, Khanna, Punjab",
    )
    for slug in STARTER_TEMPLATES:
        cfg = RenderConfig(
            template_id=slug,
            headline="Naya Stock Aa Gaya!",
            highlight_word="Naya",
            subline="Best quality products, best rate",
            badge_text="NEW STOCK",
            price="SPECIAL" if slug == "offer" else None,
            cta="Call Now",
            language="hinglish",
        )
        for aspect in ("1:1", "4:5"):
            res = render(cfg, get_template(slug), brand, photo, quality="final", aspect=aspect)
            assert not any(w.code in ("collision", "text_overflow") for w in res.warnings)


def test_final_acceptance_cement_shop_me_new_product() -> None:
    shop = Shop(name="Gill Cement & Steel Store", phone="98765-43210", address="GT Road, Khanna")
    brand = BrandProfile(shop_id=shop.id, phone="98765-43210", address="GT Road, Khanna")
    out = build_deterministic_fallback(shop, brand, "new_stock", "Cement shop me new product", "hinglish")
    validate_generated_copy(
        out,
        "Cement shop me new product",
        allowed_source_text="Cement shop me new product 98765-43210 GT Road, Khanna Gill Cement & Steel Store",
    )
    assert out.config.price is None
    assert not any(ch.isdigit() for ch in (out.config.headline or ""))

    photo = (FIXTURES_DIR / "cement_bag.jpg").read_bytes()
    res = render(
        out.config,
        get_template(out.config.template_id),
        BrandSpec(
            shop_name=shop.name,
            phone=shop.phone,
            address=shop.address,
        ),
        photo,
        quality="final",
        aspect="1:1",
    )
    assert (res.width, res.height) == (1080, 1080)
    assert not any(w.code in ("collision", "text_overflow") for w in res.warnings)
