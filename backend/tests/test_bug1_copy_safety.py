import json
import uuid
from unittest.mock import MagicMock

from app.llm.base import LLMResult
from app.models import BrandProfile, Shop, Template
from app.renderer.schemas import FocusPoint, PhotoConfig, RenderConfig, StyleConfig
from app.renderer.templates import STARTER_TEMPLATES
from app.services.post_generation import (
    build_deterministic_fallback,
    clear_generate_cache,
    generate_layout_and_captions,
)
from app.services.post_revision import revise_config_with_llm


def _has_digit_or_pct(text: str | None) -> bool:
    if not text:
        return False
    return any(ch.isdigit() or ch in "%₹$€£" for ch in text)


def _make_shop_brand_tpl():
    shop_id = uuid.uuid4()
    shop = Shop(id=shop_id, name="Dharti Shop", business_type="hardware", tone="friendly", phone="", daily_llm_quota=10)
    brand = BrandProfile(
        shop_id=shop_id,
        business_type="hardware",
        tone="friendly",
        phone="",
        tagline="50% off everything",
        primary_color="#1E3A8A",
        secondary_color="#F59E0B",
        accent_color="#10B981",
    )
    tpl = Template(
        id=uuid.uuid4(),
        slug="new_stock",
        name="New Stock",
        description="",
        zones={k: v.model_dump() for k, v in STARTER_TEMPLATES["new_stock"].zones.items()},
        is_active=True,
    )
    return shop, brand, tpl


def test_cement_input_never_produces_digits_on_llm_or_fallback():
    clear_generate_cache()
    shop, brand, tpl = _make_shop_brand_tpl()
    db = MagicMock()
    db.execute.return_value.scalar_one.return_value = 0

    class InventiveProvider:
        def __init__(self):
            self.calls = 0

        def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
            self.calls += 1
            bad_payload = {
                "config": {
                    "schema_version": 2,
                    "template_id": "new_stock",
                    "photo": {"zone": "photo_main", "fit": "cover", "focus": {"x": 0.5, "y": 0.5}},
                    "headline": "Naya Stock Aa Gaya!",
                    "highlight_word": "Naya",
                    "subline": "69% off next sale today",
                    "badge_text": "NEW STOCK",
                    "price": None,
                    "cta": "Visit Today",
                    "language": "hinglish",
                    "style": {"overlay": "gradient_bottom", "color_scheme": "default"},
                },
                "captions": ["69% off next sale #Shop", "Best stock in store #Local"],
            }
            return LLMResult(content=json.dumps(bad_payload), model="stub", prompt_tokens=10, completion_tokens=10, total_tokens=20)

    provider = InventiveProvider()
    out, used_fallback, _ = generate_layout_and_captions(
        db=db,
        provider=provider,
        shop=shop,
        brand=brand,
        templates=[tpl],
        preferred_template_slug="new_stock",
        description="Cement shop me new product",
        language="hinglish",
    )
    assert provider.calls == 2  # retried once, then fell back
    assert used_fallback is True
    for field in ("headline", "subline", "badge_text", "price", "cta"):
        assert not _has_digit_or_pct(getattr(out.config, field)), f"{field} leaked digits"
    for item in out.config.texts:
        assert not _has_digit_or_pct(item.text), f"{item.zone} leaked digits"

    # Direct fallback check even with digits in brand.tagline
    fb = build_deterministic_fallback(shop, brand, "new_stock", "Cement shop me new product", "en")
    for field in ("headline", "subline", "badge_text", "price", "cta"):
        assert not _has_digit_or_pct(getattr(fb.config, field))


def test_revise_rejects_invented_numbers_in_subline_or_texts():
    shop, _, tpl = _make_shop_brand_tpl()
    db = MagicMock()
    db.execute.return_value.scalar_one.return_value = 0

    current = RenderConfig(
        template_id="new_stock",
        photo=PhotoConfig(zone="photo_main", fit="cover", focus=FocusPoint(x=0.5, y=0.5)),
        headline="Naya Stock Aa Gaya!",
        highlight_word="Naya",
        subline="Best quality in store",
        badge_text="NEW STOCK",
        style=StyleConfig(overlay="gradient_bottom", color_scheme="default"),
    )

    class ReviseBadThenGood:
        def __init__(self):
            self.calls = 0

        def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
            self.calls += 1
            if self.calls == 1:
                patch = {"subline": "69% off next sale"}
            else:
                patch = {"subline": "Fresh quality stock in store"}
            return LLMResult(content=json.dumps(patch), model="stub", prompt_tokens=5, completion_tokens=5, total_tokens=10)

    updated, _ = revise_config_with_llm(db, ReviseBadThenGood(), shop, [tpl], current, "make subline punchier")
    assert updated.subline == "Fresh quality stock in store"
    assert not _has_digit_or_pct(updated.subline)
