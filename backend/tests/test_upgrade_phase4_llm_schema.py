import io
import random

import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

from app.llm.schemas import GenerateLLMOutput
from app.models import BrandProfile, Shop
from app.renderer.engine import render
from app.renderer.schemas import BrandSpec, RenderConfig
from app.renderer.templates import get_template
from app.services.post_generation import build_deterministic_fallback, validate_generated_copy


def _photo_bytes() -> bytes:
    rng = random.Random(11)
    img = Image.new("RGB", (900, 900), (140, 145, 150))
    d = ImageDraw.Draw(img)
    for y in range(0, 900, 18):
        for x in range(0, 900, 18):
            c = rng.randint(60, 210)
            d.rectangle([(x, y), (x + 15, y + 15)], fill=(c, (c + 30) % 255, (c + 70) % 255))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def test_v1_config_backward_compatibility_renders() -> None:
    v1_json = {
        "template_id": "new_stock_v1",
        "photo": {"zone": "photo_main", "fit": "cover", "focus": {"x": 0.5, "y": 0.5}},
        "texts": [
            {"zone": "headline", "text": "OLD POST STILL WORKS", "size": "large", "language": "en"},
            {"zone": "subtext", "text": "Legacy v1 config", "size": "medium", "language": "en"},
        ],
        "style": {"overlay": "gradient_bottom", "color_scheme": "default"},
    }
    cfg = RenderConfig.model_validate(v1_json)
    tpl = get_template(cfg.template_id)
    res = render(cfg, tpl, BrandSpec(), _photo_bytes(), quality="preview")
    assert (res.width, res.height) == (540, 540)


def test_v2_schema_caps_enforced() -> None:
    with pytest.raises(ValidationError):
        RenderConfig(
            template_id="new_stock",
            headline="One Two Three Four Five Six Seven",
        )
    with pytest.raises(ValidationError):
        RenderConfig(
            template_id="new_stock",
            badge_text="TOO MANY BADGE WORDS",
        )


def test_post_llm_copy_check_rejects_echo_and_bad_highlight() -> None:
    echo = GenerateLLMOutput(
        config=RenderConfig(
            template_id="new_stock",
            headline="Cement shop me new product",
            highlight_word="Cement",
        ),
        captions=["c1", "c2"],
    )
    with pytest.raises(ValueError, match="echoes"):
        validate_generated_copy(echo, "Cement shop me new product")

    bad_hl = GenerateLLMOutput(
        config=RenderConfig(
            template_id="new_stock",
            headline="Naya Stock Aa Gaya!",
            highlight_word="Cement",
        ),
        captions=["c1", "c2"],
    )
    with pytest.raises(ValueError, match="highlight_word"):
        validate_generated_copy(bad_hl, "Cement shop me new product")

    good = GenerateLLMOutput(
        config=RenderConfig(
            template_id="new_stock",
            headline="Naya Stock Aa Gaya!",
            highlight_word="Naya",
            subline="Fresh quality cement, fair rate",
            badge_text="NEW STOCK",
            language="hinglish",
        ),
        captions=["c1", "c2"],
    )
    validate_generated_copy(good, "Cement shop me new product")


def test_deterministic_fallback_is_punchy_not_echo() -> None:
    shop = Shop(name="Gill Store", phone="9876543210", address="Khanna")
    brand = BrandProfile(shop_id=shop.id, phone="9876543210", address="Khanna")
    out = build_deterministic_fallback(shop, brand, "new_stock", "Cement shop me new product", "hinglish")
    assert out.config.schema_version >= 2
    assert out.config.headline != "Cement shop me new product"
    assert out.config.highlight_word == "Naya"
    assert len(out.captions) == 2
