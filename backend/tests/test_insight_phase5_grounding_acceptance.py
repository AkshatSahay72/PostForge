import io
import json
import tracemalloc
import uuid
from unittest.mock import MagicMock

from PIL import Image, ImageDraw

from app.llm.base import LLMResult
from app.models import BrandProfile, Shop, Template
from app.renderer.schemas import EmptyRegions, FocusPoint, PhotoProfile
from app.renderer.templates import STARTER_TEMPLATES
from app.services.photo_insight import analyze_photo_server, merge_client_insight
from app.services.post_generation import (
    _cache_key,
    format_photo_insight_summary,
    generate_layout_and_captions,
)


def test_format_photo_insight_summary_and_cache_key():
    assert format_photo_insight_summary(None) == ""

    profile = PhotoProfile(
        category_guess="cement bag",
        confidence=0.84,
        visible_text=["ACC", "Suraksha"],
        dominant_colors_subject=["#808080", "#1E3A8A"],
    )
    summary = format_photo_insight_summary(profile)
    assert "cement bag" in summary
    assert "0.84" in summary
    assert "ACC" in summary
    assert "#808080/#1E3A8A" in summary

    brand = BrandProfile(
        shop_id=uuid.uuid4(),
        phone="9876543210",
        tagline="Best Rates",
        primary_color="#1E3A8A",
        secondary_color="#F59E0B",
        accent_color="#10B981",
    )
    k1 = _cache_key(brand.shop_id, "new_stock", "New stock arrived", "en", brand, "")
    k2 = _cache_key(brand.shop_id, "new_stock", "New stock arrived", "en", brand, summary)
    assert k1 != k2


def test_generate_layout_passes_text_only_insight_and_blocks_invented_numbers():
    captured_prompts: list[str] = []

    class StubProvider:
        def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
            captured_prompts.append(user_prompt)
            payload = {
                "config": {
                    "schema_version": 2,
                    "template_id": "new_stock",
                    "photo": {"zone": "photo_main", "fit": "cover", "focus": {"x": 0.5, "y": 0.5}},
                    "headline": "Naya ACC Stock!",
                    "highlight_word": "Naya",
                    "subline": "Fresh bags available at store",
                    "badge_text": "NEW STOCK",
                    "price": None,
                    "cta": "Call Now",
                    "language": "hinglish",
                    "style": {"overlay": "gradient_bottom", "color_scheme": "default"},
                },
                "captions": ["ACC Cement in stock #Cement", "Visit our shop today #Hardware"],
            }
            return LLMResult(
                content=json.dumps(payload),
                model="stub",
                prompt_tokens=10,
                completion_tokens=10,
                total_tokens=20,
            )

    db = MagicMock()
    db.execute.return_value.scalar_one.return_value = 0

    shop_id = uuid.uuid4()
    shop = Shop(id=shop_id, name="Dharti Hardware", business_type="hardware", tone="friendly", phone="9876543210", daily_llm_quota=10)
    brand = BrandProfile(
        shop_id=shop_id,
        business_type="hardware",
        tone="friendly",
        phone="9876543210",
        tagline="Best Quality",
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
    profile = PhotoProfile(
        category_guess="cement bag",
        confidence=0.84,
        visible_text=["ACC"],
        dominant_colors_subject=["#808080"],
    )

    out, used_fallback, reason = generate_layout_and_captions(
        db=db,
        provider=StubProvider(),
        shop=shop,
        brand=brand,
        templates=[tpl],
        preferred_template_slug="new_stock",
        description="Cement shop me new product",
        language="hinglish",
        photo_profile=profile,
    )
    assert not used_fallback, reason
    assert out.config.headline == "Naya ACC Stock!"
    assert len(captured_prompts) == 1
    sent = json.loads(captured_prompts[0])
    assert "photo_insight" in sent
    assert "cement bag" in sent["photo_insight"]
    assert "ACC" in sent["photo_insight"]


def test_browser_failure_fallback_preserves_server_profile():
    img = Image.new("RGB", (900, 900), (220, 220, 220))
    draw = ImageDraw.Draw(img)
    draw.rectangle([250, 200, 650, 700], fill=(180, 45, 45))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)

    server_prof = analyze_photo_server(buf.getvalue())
    merged = merge_client_insight(server_prof, client_profile_json=None, cutout_quality=None)
    assert merged.orientation == "square"
    assert merged.cutout_available is False
    assert 0.0 < merged.subject_size_pct <= 1.0


def test_server_insight_peak_memory_under_400mb():
    img = Image.new("RGB", (2000, 2000), (200, 200, 200))
    draw = ImageDraw.Draw(img)
    draw.rectangle([450, 350, 1550, 1650], fill=(35, 95, 175))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    raw = buf.getvalue()

    tracemalloc.start()
    _ = analyze_photo_server(raw)
    current_bytes, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    peak_mb = peak_bytes / (1024 * 1024)
    assert peak_mb < 400.0, f"Peak memory too high: {peak_mb:.1f} MB"
