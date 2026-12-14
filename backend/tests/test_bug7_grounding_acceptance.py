import io
import json
import uuid
from pathlib import Path
from unittest.mock import MagicMock

from PIL import Image, ImageDraw

from app.llm.base import LLMResult
from app.models import BrandProfile, Shop, Template
from app.renderer.engine import render
from app.renderer.schemas import BrandSpec, FocusPoint, PhotoConfig, PhotoProfile, RenderConfig, StyleConfig
from app.renderer.templates import STARTER_TEMPLATES
from app.services.photo_insight import analyze_photo_server
from app.services.post_generation import (
    build_deterministic_fallback,
    clear_generate_cache,
    detect_category_mismatch,
    generate_layout_and_captions,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _make_studio_tube_bytes() -> bytes:
    img = Image.new("RGB", (1000, 1000), (252, 252, 252))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([350, 120, 650, 880], radius=45, fill=(220, 110, 55))
    draw.rectangle([380, 280, 620, 480], fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def test_category_mismatch_triggers_neutral_grounding_note():
    clear_generate_cache()
    tube_prof = PhotoProfile(category_guess="face wash tube", confidence=0.82)
    cement_prof = PhotoProfile(category_guess="cement bag", confidence=0.85)
    assert detect_category_mismatch("cement & steel hardware", tube_prof) is True
    assert detect_category_mismatch("cement & steel hardware", cement_prof) is False

    captured: list[str] = []

    class StubLLM:
        def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
            captured.append(user_prompt)
            payload = {
                "config": {
                    "schema_version": 2,
                    "template_id": "new_stock",
                    "photo": {"zone": "photo_main", "fit": "cover", "focus": {"x": 0.5, "y": 0.5}},
                    "headline": "Fresh Stock Available!",
                    "highlight_word": "Fresh",
                    "subline": "Visit our store today",
                    "badge_text": "NEW ARRIVAL",
                    "price": None,
                    "cta": "Visit Today",
                    "language": "en",
                    "style": {"overlay": "gradient_bottom", "color_scheme": "default"},
                },
                "captions": ["Fresh stock in store #Local", "Visit us today #Shop"],
            }
            return LLMResult(content=json.dumps(payload), model="stub", prompt_tokens=10, completion_tokens=10, total_tokens=20)

    db = MagicMock()
    db.execute.return_value.scalar_one.return_value = 0
    shop_id = uuid.uuid4()
    shop = Shop(id=shop_id, name="Dharti Shop", business_type="cement & steel", tone="friendly", phone="9876543210", daily_llm_quota=10)
    brand = BrandProfile(shop_id=shop_id, business_type="cement & steel", tone="friendly", phone="9876543210")
    tpl = Template(
        id=uuid.uuid4(),
        slug="new_stock",
        name="New Stock",
        description="",
        zones={k: v.model_dump() for k, v in STARTER_TEMPLATES["new_stock"].zones.items()},
        is_active=True,
    )
    out, _, _ = generate_layout_and_captions(
        db=db,
        provider=StubLLM(),
        shop=shop,
        brand=brand,
        templates=[tpl],
        preferred_template_slug="new_stock",
        description="Fresh stock available now",
        language="en",
        photo_profile=tube_prof,
    )
    sent = json.loads(captured[0])
    assert sent.get("category_mismatch") is True
    assert "grounding_note" in sent
    assert "cement" not in (out.config.headline or "").lower()

    fb = build_deterministic_fallback(shop, brand, "new_stock", "Fresh stock available now", "en")
    assert "cement" not in (fb.config.headline or "").lower()
    assert "steel" not in (fb.config.headline or "").lower()


def test_acceptance_all_10_fixtures_plus_studio_shot_across_templates_and_aspects():
    fixtures = [(p.name, p.read_bytes()) for p in sorted(FIXTURES_DIR.glob("*.jpg"))]
    fixtures.append(("studio_tube.jpg", _make_studio_tube_bytes()))
    assert len(fixtures) >= 11

    brand = BrandSpec(
        shop_name="Dharti",
        phone="9876543210",
        address="GT Road, Ludhiana",
        primary_color="#1E3A8A",
        secondary_color="#F59E0B",
    )

    for fname, photo_bytes in fixtures:
        prof = analyze_photo_server(photo_bytes)
        for slug, tpl in STARTER_TEMPLATES.items():
            for aspect in ("1:1", "4:5"):
                cfg = RenderConfig(
                    template_id=slug,
                    photo=PhotoConfig(
                        zone="photo_main" if "photo_main" in tpl.zones else "none",
                        fit="cover",
                        focus=FocusPoint(x=0.5, y=0.5),
                    ),
                    headline="Naya Stock Aa Gaya!",
                    highlight_word="Naya",
                    subline="Best quality in store today",
                    badge_text="NEW STOCK",
                    price="SPECIAL" if slug == "offer" else None,
                    style=StyleConfig(overlay="gradient_bottom", color_scheme="default"),
                )
                res = render(cfg, tpl, brand, photo_bytes, quality="preview", aspect=aspect, photo_profile=prof)
                bad_warns = [w for w in res.warnings if w.code in ("collision", "text_overflow")]
                assert not bad_warns, f"{fname} {slug} {aspect} failed: {bad_warns}"
                im = Image.open(io.BytesIO(res.image_bytes)).convert("RGB")
                bg_ref = im.getpixel((4, im.height - 2))
                for x in range(10, im.width - 10, 20):
                    px = im.getpixel((x, im.height - 2))
                    assert abs(px[0] - bg_ref[0]) + abs(px[1] - bg_ref[1]) + abs(px[2] - bg_ref[2]) < 18
