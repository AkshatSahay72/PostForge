import json
import uuid
from unittest.mock import MagicMock

from app.llm.base import LLMResult
from app.models import BrandProfile, Shop, Template
from app.renderer.schemas import BBox, PhotoProfile
from app.renderer.templates import STARTER_TEMPLATES
from app.services.post_generation import (
    _cache_key,
    clear_generate_cache,
    generate_layout_and_captions,
    pick_fallback_recipe,
)


def _setup_shop():
    shop_id = uuid.uuid4()
    shop = Shop(id=shop_id, name="Bloom Bakery", what_we_sell="Cakes and pastries", city="Pune", tone="playful", phone="9876543210", daily_llm_quota=10)
    brand = BrandProfile(shop_id=shop_id, what_we_sell=shop.what_we_sell, city="Pune", tone="playful", phone="9876543210")
    tpl = Template(
        id=uuid.uuid4(),
        slug="new_stock",
        name="New Stock",
        description="",
        zones={k: v.model_dump() for k, v in STARTER_TEMPLATES["new_stock"].zones.items()},
        is_active=True,
    )
    return shop, brand, tpl


def test_art_director_output_parses_and_avoids_recent_recipes():
    clear_generate_cache()
    shop, brand, tpl = _setup_shop()
    db = MagicMock()
    db.execute.return_value.scalar_one.return_value = 0
    captured: list[str] = []

    class ArtDirectorStub:
        def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
            captured.append(user_prompt)
            payload = {
                "intent": "new_arrival",
                "mood": "playful",
                "layout_family": "polaroid_card",
                "background_style": "paper_grain",
                "type_mood": "rounded_friendly",
                "decoration_tags": ["tape", "sparkles"],
                "palette_strategy": "analogous",
                "headline": "Sweet Mango Treat!",
                "highlight_word": "Mango",
                "subline": "Soft sponge and real mango cream",
                "badge_text": "FRESH BATCH",
                "price": None,
                "cta": "Order Now",
                "language": "en",
                "captions": ["Fresh mango pastries #Bakery", "Order today #Pune"],
            }
            return LLMResult(content=json.dumps(payload), model="stub", prompt_tokens=10, completion_tokens=10, total_tokens=20)

    recent = [{"layout_family": "centered_hero", "background_style": "gradient"}]
    out, used_fb, _ = generate_layout_and_captions(
        db=db,
        provider=ArtDirectorStub(),
        shop=shop,
        brand=brand,
        templates=[tpl],
        preferred_template_slug="new_stock",
        description="Fresh mango pastries ready now",
        language="en",
        recent_recipes=recent,
    )
    assert not used_fb
    assert out.config.schema_version == 3
    assert out.config.recipe is not None
    assert out.config.recipe.layout_family == "polaroid_card"
    assert out.config.recipe.background_style == "paper_grain"
    assert out.config.recipe.type_pairing == "rounded_friendly"
    assert out.config.recipe.decoration_set == ["tape", "sparkles"]
    assert "recent_recipes" in json.loads(captured[0])

    k1 = _cache_key(shop.id, "new_stock", "Fresh mango pastries", "en", brand, "", [])
    k2 = _cache_key(shop.id, "new_stock", "Fresh mango pastries", "en", brand, "", recent)
    assert k1 != k2


def test_incompatible_layout_for_tall_portrait_retries_and_falls_back_safely():
    clear_generate_cache()
    shop, brand, tpl = _setup_shop()
    db = MagicMock()
    db.execute.return_value.scalar_one.return_value = 0

    tall_prof = PhotoProfile(
        orientation="portrait",
        subject_bbox=BBox(x=0.30, y=0.05, w=0.35, h=0.85),
        subject_size_pct=0.30,
    )

    class BadLayoutLLM:
        def __init__(self):
            self.calls = 0

        def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
            self.calls += 1
            payload = {
                "intent": "new_arrival",
                "mood": "bold",
                "layout_family": "diagonal_split",
                "background_style": "gradient",
                "type_mood": "bold_display",
                "decoration_tags": [],
                "palette_strategy": "complementary",
                "headline": "Fresh Pastries Ready!",
                "highlight_word": "Fresh",
                "subline": "Visit our bakery today",
                "badge_text": "NEW IN",
                "price": None,
                "cta": "Visit Today",
                "language": "en",
                "captions": ["c1", "c2"],
            }
            return LLMResult(content=json.dumps(payload), model="stub", prompt_tokens=10, completion_tokens=10, total_tokens=20)

    llm = BadLayoutLLM()
    out, used_fb, _ = generate_layout_and_captions(
        db=db,
        provider=llm,
        shop=shop,
        brand=brand,
        templates=[tpl],
        preferred_template_slug="new_stock",
        description="Fresh pastries ready now",
        language="en",
        photo_profile=tall_prof,
    )
    assert llm.calls == 2
    assert used_fb is True
    assert out.config.recipe is not None
    assert out.config.recipe.layout_family in ("split_left", "split_right", "full_bleed_bottom", "badge_sticker", "centered_hero")

    # pick_fallback_recipe avoids recent_recipes
    r1 = pick_fallback_recipe(tall_prof, "playful", recent_recipes=None, seed=1)
    r2 = pick_fallback_recipe(tall_prof, "playful", recent_recipes=[{"layout_family": r1.layout_family, "background_style": r1.background_style}], seed=2)
    assert r2.layout_family != r1.layout_family
