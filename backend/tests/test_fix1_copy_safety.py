import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.llm.base import LLMResult
from app.llm.schemas import GenerateLLMOutput
from app.models import Base, BrandProfile, Shop, Template
from app.renderer.schemas import RenderConfig
from app.renderer.templates import STARTER_TEMPLATES
from app.services.post_generation import (
    clear_generate_cache,
    generate_layout_and_captions,
    validate_generated_copy,
)


def test_rejects_invented_numbers_percent_currency() -> None:
    bad_discount = GenerateLLMOutput(
        config=RenderConfig(
            template_id="offer",
            headline="Mega 60% Off Sale!",
            highlight_word="Mega",
            subline="Best cement rate",
        ),
        captions=["c1", "c2"],
    )
    with pytest.raises(ValueError, match="Do not invent numbers"):
        validate_generated_copy(bad_discount, "Cement shop me new product")

    bad_price = GenerateLLMOutput(
        config=RenderConfig(
            template_id="new_stock",
            headline="Naya Stock Aa Gaya!",
            highlight_word="Naya",
            price="₹390",
        ),
        captions=["c1", "c2"],
    )
    with pytest.raises(ValueError, match="Do not invent numbers"):
        validate_generated_copy(bad_price, "Cement shop me new product")


def test_hindi_and_punjabi_digits_checked() -> None:
    # Invented Devanagari digits
    hi_bad = GenerateLLMOutput(
        config=RenderConfig(
            template_id="offer",
            headline="ताज़ा स्टॉक पर ५०% छूट",
            highlight_word="ताज़ा",
            language="hi",
        ),
        captions=["c1", "c2"],
    )
    with pytest.raises(ValueError, match="Do not invent numbers"):
        validate_generated_copy(hi_bad, "सीमेंट की दुकान में नया माल")

    # Allowed when same number appears in input (even across ASCII vs Gurmukhi)
    pa_ok = GenerateLLMOutput(
        config=RenderConfig(
            template_id="offer",
            headline="ਸੀਮਿੰਟ 'ਤੇ ੨੦% ਛੋਟ!",
            highlight_word="ਛੋਟ!",
            language="pa",
        ),
        captions=["c1", "c2"],
    )
    validate_generated_copy(pa_ok, "ਸੀਮਿੰਟ 20% discount")


def test_highlight_word_cannot_be_number() -> None:
    num_hl = GenerateLLMOutput(
        config=RenderConfig(
            template_id="offer",
            headline="Flat 20% Off Today",
            highlight_word="20%",
        ),
        captions=["c1", "c2"],
    )
    with pytest.raises(ValueError, match="not a number"):
        validate_generated_copy(num_hl, "20% off sale")


class _InventiveThenGoodLLM:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
        self.prompts.append(user_prompt)
        if len(self.prompts) == 1:
            bad = {
                "config": {
                    "schema_version": 2,
                    "template_id": "offer",
                    "headline": "60% Off Cement!",
                    "highlight_word": "Cement!",
                    "subline": "Special discount today",
                    "badge_text": "60% OFF",
                    "language": "hinglish",
                },
                "captions": ["c1", "c2"],
            }
            return LLMResult(json.dumps(bad), 50, 50, 100, "test")

        good = {
            "config": {
                "schema_version": 2,
                "template_id": "new_stock",
                "headline": "Naya Stock Aa Gaya!",
                "highlight_word": "Naya",
                "subline": "Fresh quality cement, fair rate",
                "badge_text": "NEW STOCK",
                "cta": "Call Now",
                "language": "hinglish",
            },
            "captions": ["c1", "c2"],
        }
        return LLMResult(json.dumps(good), 50, 50, 100, "test")


def test_generate_retries_once_on_invented_numbers() -> None:
    clear_generate_cache()
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with Session() as db:
        shop = Shop(name="Gill Cement", phone="9876543210")
        db.add(shop)
        db.flush()
        brand = BrandProfile(shop_id=shop.id, phone="9876543210")
        db.add(brand)
        tpl = Template(
            shop_id=None,
            slug="new_stock",
            name="New Stock",
            zones={k: v.model_dump() for k, v in STARTER_TEMPLATES["new_stock"].zones.items()},
        )
        db.add(tpl)
        db.commit()

        llm = _InventiveThenGoodLLM()
        out, used_fb, _ = generate_layout_and_captions(
            db, llm, shop, brand, [tpl], "new_stock", "Cement shop me new product", "hinglish"
        )
        assert used_fb is False
        assert len(llm.prompts) == 2
        assert "Do not invent numbers" in llm.prompts[1]
        assert out.config.headline == "Naya Stock Aa Gaya!"
