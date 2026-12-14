import io
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_llm_provider, get_r2_storage
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.llm.base import LLMRateLimitError, LLMResult
from app.main import app
from app.models import Base
from app.services.moments import build_moment_fallback, clear_moment_caches, get_moment_ideas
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


class _ScriptedLLMProvider:
    def __init__(self, responses: list[str | Exception]) -> None:
        self.responses = list(responses)
        self.calls = 0

    def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
        self.calls += 1
        item = self.responses.pop(0) if self.responses else "{}"
        if isinstance(item, Exception):
            raise item
        return LLMResult(
            content=item,
            prompt_tokens=100,
            completion_tokens=70,
            total_tokens=170,
            model="scripted-model",
        )


def _real_photo_bytes() -> bytes:
    fixture = Path(__file__).parent / "fixtures" / "cement_bag.jpg"
    if fixture.exists():
        return fixture.read_bytes()
    im = Image.new("RGB", (1000, 1000), (180, 140, 100))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _make_client(provider: _ScriptedLLMProvider, daily_quota: int = 10):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    s3 = _InMemoryS3()
    settings = Settings(
        database_url="sqlite://",
        jwt_secret="test-secret-key-min-32-chars-long-1234",
        admin_api_key="test-admin-key",
        default_daily_llm_quota=daily_quota,
        groq_api_key="",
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
    clear_moment_caches()
    client = TestClient(app)
    return client, settings, engine


def _signup_shop(client: TestClient, settings: Settings, name: str, email: str) -> str:
    res = client.post(
        "/api/v1/admin/shops",
        headers={"X-Admin-Secret": get_settings().admin_api_key},
        json={
            "name": name,
            "business_type": "bakery",
            "what_we_sell": "fresh bread, cakes, cookies",
            "city": "Ludhiana",
            "phone": "9876543210",
            "languages": ["en", "hi", "pa"],
            "owner_email": email,
            "daily_llm_quota": settings.default_daily_llm_quota,
        },
    )
    assert res.status_code == 201, res.text
    code = res.json()["invite_code"]
    acc = client.post(
        "/api/v1/auth/accept-invite",
        json={"invite_code": code, "email": email, "password": "password123"},
    )
    assert acc.status_code in (200, 201), acc.text
    return acc.json()["access_token"]


def _upload_photo(client: TestClient, token: str) -> str:
    res = client.post(
        "/api/v1/photos",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("product.jpg", _real_photo_bytes(), "image/jpeg")},
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_moment_post_and_activity_tenant_isolation():
    valid_moment_json = json.dumps(
        {
            "headline": "Morning batch is ready",
            "highlight_word": "Morning",
            "subline": "Warm bread straight from our oven today.",
            "captions": [
                "Just pulled a fresh batch out of the oven for Ludhiana! #Ludhiana #FreshToday #LocalShop",
                "Morning prep is done and the counter is ready. #DailyMoment #Ludhiana #ShopUpdate",
            ],
        }
    )
    provider = _ScriptedLLMProvider([valid_moment_json])
    client, settings, engine = _make_client(provider)
    try:
        token_a = _signup_shop(client, settings, "Sharma Bakery", "a@shop.test")
        token_b = _signup_shop(client, settings, "Verma Sweets", "b@shop.test")
        photo_a = _upload_photo(client, token_a)

        res = client.post(
            "/api/v1/posts",
            headers={"Authorization": f"Bearer {token_a}"},
            json={
                "photo_id": photo_a,
                "description": "Baked fresh loaves this morning",
                "language": "en",
                "intent": "moment",
                "moment_type": "fresh_stock",
            },
        )
        assert res.status_code == 201, res.text
        data = res.json()
        assert data["used_fallback"] is False
        assert data["config_json"]["intent"] == "moment"
        assert data["config_json"]["moment_type"] == "fresh_stock"
        assert data["config_json"]["style_level"] == "plain"
        assert len(data["captions"]) == 2

        act_a = client.get("/api/v1/posts/activity", headers={"Authorization": f"Bearer {token_a}"})
        assert act_a.status_code == 200
        assert act_a.json() == {"posts_today": 1, "posts_this_week": 1, "posted_today": True}

        act_b = client.get("/api/v1/posts/activity", headers={"Authorization": f"Bearer {token_b}"})
        assert act_b.status_code == 200
        assert act_b.json() == {"posts_today": 0, "posts_this_week": 0, "posted_today": False}
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_moment_rejects_invented_digits_and_falls_back_cleanly():
    bad_json = json.dumps(
        {
            "headline": "50% off today only",
            "highlight_word": "today",
            "subline": "Save Rs 200 on every order.",
            "captions": ["Grab 50% off now!", "Only Rs 200 today!"],
        }
    )
    provider = _ScriptedLLMProvider([bad_json, bad_json])
    client, settings, engine = _make_client(provider)
    try:
        token = _signup_shop(client, settings, "Gupta Hardware", "gupta@shop.test")
        photo_id = _upload_photo(client, token)

        res = client.post(
            "/api/v1/posts",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "photo_id": photo_id,
                "description": "Unpacking new morning stock at the counter",
                "language": "hinglish",
                "intent": "moment",
                "moment_type": "bought_today",
            },
        )
        assert res.status_code == 201, res.text
        data = res.json()
        assert data["used_fallback"] is True
        for text_item in data["config_json"]["texts"]:
            assert not re.search(r"\d", text_item["text"]), f"Found unexpected digit in {text_item}"
        for cap in data["captions"]:
            assert not re.search(r"\d", cap), f"Found unexpected digit in caption: {cap}"
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_moment_quota_exhausted_uses_deterministic_fallback_instead_of_429():
    valid_json = json.dumps(
        {
            "headline": "Fresh batch today",
            "highlight_word": "Fresh",
            "subline": "Ready at the counter.",
            "captions": ["Fresh batch today! #LocalShop", "Visit us today! #LocalShop"],
        }
    )
    provider = _ScriptedLLMProvider([valid_json, LLMRateLimitError("429")])
    client, settings, engine = _make_client(provider, daily_quota=1)
    try:
        token = _signup_shop(client, settings, "Gill Kirana", "gill@shop.test")
        photo_id = _upload_photo(client, token)

        # Exhaust quota (1 call)
        r1 = client.post(
            "/api/v1/posts",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "photo_id": photo_id,
                "description": "Opening the shop early today",
                "language": "en",
                "intent": "moment",
                "moment_type": "shop_update",
            },
        )
        assert r1.status_code == 201, r1.text
        assert provider.calls == 1

        # Second call hits quota -> deterministic fallback, 0 extra LLM calls, no 429 crash
        res = client.post(
            "/api/v1/posts",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "photo_id": photo_id,
                "description": "Thank you all for visiting us",
                "language": "pa",
                "intent": "moment",
                "moment_type": "thank_you",
            },
        )
        assert res.status_code == 201, res.text
        data = res.json()
        assert data["used_fallback"] is True
        assert provider.calls == 1
        assert len(data["captions"]) >= 1
        for text_item in data["config_json"]["texts"]:
            assert not re.search(r"\d", text_item["text"])
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_moment_fallback_all_languages_no_digits():
    from types import SimpleNamespace
    shop = SimpleNamespace(name="Sharma Shop", city="Pune", phone="", address="", what_we_sell="", business_type="shop")
    brand = SimpleNamespace(city="Pune", phone="", address="", what_we_sell="")
    for lang in ("en", "hi", "pa", "hinglish"):
        for mtype in ("bought_today", "fresh_stock", "behind_the_scenes", "thank_you", "shop_update", "working_on", "custom"):
            out = build_moment_fallback(shop, brand, mtype, "hello", lang)
            for t in out.config.texts:
                assert not re.search(r"\d", t.text)
            for c in out.captions:
                assert not re.search(r"\d", c)


def test_moment_ideas_static_and_weekly_cached_llm():
    ideas_json = json.dumps(
        {
            "ideas": [
                {"moment_type": "bought_today", "title": "Fresh butter", "prompt": "Picked up fresh butter this morning"},
                {"moment_type": "behind_the_scenes", "title": "Dough prep", "prompt": "Mixing dough for evening batch"},
                {"moment_type": "thank_you", "title": "Regulars", "prompt": "Grateful for our morning regulars"},
            ]
        }
    )
    provider = _ScriptedLLMProvider([ideas_json, ideas_json])
    client, settings, engine = _make_client(provider)
    try:
        token = _signup_shop(client, settings, "Daily Bread", "bread@shop.test")

        static_res = client.get(
            "/api/v1/posts/moment-ideas?language=hi",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert static_res.status_code == 200
        assert len(static_res.json()["ideas"]) >= 3
        assert provider.calls == 0

        llm_res1 = client.get(
            "/api/v1/posts/moment-ideas?language=en&use_llm=true",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert llm_res1.status_code == 200
        assert len(llm_res1.json()["ideas"]) == 3
        assert provider.calls == 1

        # Cached for the week -> no second LLM call
        llm_res2 = client.get(
            "/api/v1/posts/moment-ideas?language=en&use_llm=true",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert llm_res2.status_code == 200
        assert provider.calls == 1
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
