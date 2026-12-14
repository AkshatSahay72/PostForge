import io
import json
import re
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_llm_provider, get_r2_storage
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.llm.base import LLMResult
from app.main import app
from app.models import Base
from app.renderer.schemas import RenderConfig
from app.services.grounding import validate_grounded_copy
from app.services.post_generation import clear_generate_cache
from app.storage.r2 import R2Storage


class _InMemoryS3:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def put_object(self, Bucket: str, Key: str, Body: bytes, ContentType: str) -> None:
        self.objects[(Bucket, Key)] = Body

    def get_object(self, Bucket: str, Key: str) -> dict:
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}

    def delete_object(self, Bucket: str, Key: str) -> None:
        self.objects.pop((Bucket, Key), None)

    def generate_presigned_url(self, ClientMethod: str, Params: dict, ExpiresIn: int) -> str:
        return f"https://r2.example/{Params['Bucket']}/{Params['Key']}?exp={ExpiresIn}"


class _ScriptedLLM:
    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.calls = 0
        self.prompts: list[str] = []

    def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
        self.calls += 1
        self.prompts.append(user_prompt)
        content = self.responses.pop(0) if self.responses else "{}"
        return LLMResult(
            content=content,
            prompt_tokens=100,
            completion_tokens=70,
            total_tokens=170,
            model="scripted-model",
        )


def _photo_bytes() -> bytes:
    p = Path(__file__).parent / "fixtures" / "cement_bag.jpg"
    if p.exists():
        return p.read_bytes()
    im = Image.new("RGB", (900, 900), (150, 150, 150))
    b = io.BytesIO()
    im.save(b, format="JPEG", quality=90)
    return b.getvalue()


def _setup(provider: _ScriptedLLM):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    s3 = _InMemoryS3()
    settings = Settings(
        database_url="sqlite://",
        jwt_secret="test-secret-key-min-32-chars-long-1234",
        admin_api_key="test-admin-key",
        r2_bucket_name="postforge-test",
    )
    storage = R2Storage(settings=settings, client=s3)

    def _override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_r2_storage] = lambda: storage
    app.dependency_overrides[get_llm_provider] = lambda: provider
    clear_generate_cache()
    return TestClient(app), engine


def _signup_and_photo(client: TestClient, email: str) -> tuple[str, str]:
    res = client.post(
        "/api/v1/admin/shops",
        headers={"X-Admin-Secret": get_settings().admin_api_key},
        json={"name": "Gupta Traders", "business_type": "hardware", "city": "Ludhiana", "owner_email": email},
    )
    assert res.status_code == 201, res.text
    acc = client.post(
        "/api/v1/auth/accept-invite",
        json={"invite_code": res.json()["invite_code"], "email": email, "password": "password123"},
    )
    token = acc.json()["access_token"]
    up = client.post(
        "/api/v1/photos",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("bag.jpg", _photo_bytes(), "image/jpeg")},
    )
    assert up.status_code == 201
    return token, up.json()["id"]


def test_grounding_validator_rejects_claims_names_years_across_languages():
    import pytest

    # English ungrounded claim
    with pytest.raises(ValueError, match="claim"):
        validate_grounded_copy(
            RenderConfig(template_id="new_stock", hook="Best Cement Store"),
            None,
            "Cement shop me new product",
        )
    # English ungrounded year
    with pytest.raises(ValueError, match="numbers"):
        validate_grounded_copy(
            RenderConfig(template_id="new_stock", hook="Trusted Since 1998"),
            None,
            "Cement shop me new product",
        )
    # English ungrounded name/place
    with pytest.raises(ValueError, match="name or place"):
        validate_grounded_copy(
            RenderConfig(template_id="new_stock", story_line="Recommended by Vikram in Chandigarh"),
            None,
            "Cement shop me new product",
        )
    # Hindi ungrounded claim
    with pytest.raises(ValueError, match="claim"):
        validate_grounded_copy(
            RenderConfig(template_id="new_stock", hook="सबसे सस्ता सीमेंट"),
            None,
            "नया सीमेंट स्टॉक",
        )
    # Punjabi ungrounded claim
    with pytest.raises(ValueError, match="claim"):
        validate_grounded_copy(
            RenderConfig(template_id="new_stock", hook="ਸਭ ਤੋਂ ਸਸਤਾ ਸਟਾਕ"),
            None,
            "ਨਵਾਂ ਸਟਾਕ ਆਇਆ",
        )


def test_cement_input_no_facts_rejects_ungrounded_and_falls_back_cleanly():
    bad_llm = json.dumps(
        {
            "intent": "new_arrival",
            "mood": "bold",
            "layout_family": "centered_hero",
            "background_style": "gradient",
            "type_mood": "bold_display",
            "decoration_tags": ["ribbon"],
            "palette_strategy": "complementary",
            "headline": "Best Cement Since 1995",
            "highlight_word": "Cement",
            "subline": "Cheapest rates by Sharma in Chandigarh",
            "badge_text": "NUMBER ONE",
            "language": "hinglish",
            "captions": ["Best cement since 1995! #Cement"],
        }
    )
    provider = _ScriptedLLM([bad_llm, bad_llm])
    client, engine = _setup(provider)
    try:
        token, photo_id = _signup_and_photo(client, "cement@ground.test")
        res = client.post(
            "/api/v1/posts",
            headers={"Authorization": f"Bearer {token}"},
            json={"photo_id": photo_id, "description": "Cement shop me new product", "language": "hinglish"},
        )
        assert res.status_code == 201, res.text
        data = res.json()
        assert data["used_fallback"] is True
        assert provider.calls == 2  # initial + 1 retry
        cfg = data["config_json"]
        all_txt = " ".join(
            [
                cfg.get("headline") or "",
                cfg.get("subline") or "",
                cfg.get("hook") or "",
                cfg.get("story_line") or "",
                *data["captions"],
            ]
        )
        assert not re.search(r"\d", all_txt)
        for bad_word in ("best", "cheapest", "1995", "sharma", "chandigarh", "number one"):
            assert bad_word not in all_txt.lower()
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_confirmed_facts_used_suggested_excluded_and_new_suggested_saved():
    good_llm = json.dumps(
        {
            "intent": "new_arrival",
            "mood": "warm",
            "layout_family": "split_left",
            "background_style": "gradient",
            "type_mood": "bold_display",
            "decoration_tags": ["ribbon"],
            "palette_strategy": "analogous",
            "headline": "Fresh Arrivals Ready",
            "highlight_word": "Fresh",
            "subline": "Visit us near Clock Tower today",
            "hook": "Fresh Arrivals Ready",
            "story_line": "Stop by our counter near Clock Tower for fresh items today",
            "detail_chips": ["Clock Tower", "Fresh Stock"],
            "closing": "Visit Gupta Traders",
            "narrative_angle": "local_pride",
            "suggested_facts": ["We deliver across Model Town"],
            "badge_text": "NEW STOCK",
            "language": "en",
            "captions": [
                "Fresh arrivals ready near Clock Tower! #Ludhiana #LocalShop",
                "Stop by Gupta Traders near Clock Tower today. #Ludhiana #ShopUpdate",
            ],
        }
    )
    provider = _ScriptedLLM([good_llm, good_llm])
    client, engine = _setup(provider)
    try:
        token, photo_id = _signup_and_photo(client, "facts@ground.test")

        # Add one confirmed fact and one suggested (unconfirmed) fact
        client.post(
            "/api/v1/shop/facts",
            headers={"Authorization": f"Bearer {token}"},
            json={"text": "Located near Clock Tower", "status": "confirmed"},
        )
        client.post(
            "/api/v1/shop/facts",
            headers={"Authorization": f"Bearer {token}"},
            json={"text": "UNCONFIRMED SECRET FACT", "status": "suggested"},
        )

        res1 = client.post(
            "/api/v1/posts",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "photo_id": photo_id,
                "description": "New stock arrived and we deliver across Model Town",
                "language": "en",
                "text_amount": "story",
            },
        )
        assert res1.status_code == 201, res1.text
        data1 = res1.json()
        assert data1["used_fallback"] is False
        assert len(data1["suggested_facts"]) == 1
        assert data1["suggested_facts"][0]["status"] == "suggested"
        assert "Located near Clock Tower" in provider.prompts[0]
        assert "UNCONFIRMED SECRET FACT" not in provider.prompts[0]

        # Changing text_amount invalidates cache -> triggers second LLM call
        res2 = client.post(
            "/api/v1/posts",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "photo_id": photo_id,
                "description": "New stock arrived and we deliver across Model Town",
                "language": "en",
                "text_amount": "minimal",
            },
        )
        assert res2.status_code == 201
        assert provider.calls == 2
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
