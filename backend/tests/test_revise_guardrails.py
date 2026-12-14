import io
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_llm_provider, get_r2_storage
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.llm.base import LLMResult
from app.main import app
from app.models import Base
from app.services.post_generation import clear_generate_cache
from app.services.post_revision import InvalidReviseInstructionError, validate_revise_instruction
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


class _CountingLLM:
    def __init__(self) -> None:
        self.calls = 0

    def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
        self.calls += 1
        if "current_config" in user_prompt:
            return LLMResult(
                content=json.dumps({"headline": "Shorter Headline!"}),
                model="stub",
                prompt_tokens=10,
                completion_tokens=10,
                total_tokens=20,
            )
        payload = {
            "intent": "new_arrival",
            "mood": "fresh",
            "layout_family": "centered_hero",
            "background_style": "gradient",
            "type_mood": "bold_display",
            "decoration_tags": [],
            "palette_strategy": "complementary",
            "headline": "Fresh Arrivals Today!",
            "highlight_word": "Fresh",
            "subline": "Quality products in store",
            "badge_text": "NEW IN",
            "price": None,
            "cta": "Visit Today",
            "language": "en",
            "captions": ["Fresh arrivals #Shop", "Visit today #Local"],
        }
        return LLMResult(content=json.dumps(payload), model="stub", prompt_tokens=10, completion_tokens=10, total_tokens=20)


def test_validate_revise_instruction_unit():
    for bad in ("addd", "aaaaaaaaaa", "asdfghjkl", "1234567890", "!@#$%^&*()", "hi", "ok"):
        with pytest.raises(InvalidReviseInstructionError):
            validate_revise_instruction(bad)

    assert validate_revise_instruction("Make headline shorter") == "Make headline shorter"
    assert validate_revise_instruction("हेडलाइन बड़ी करें") == "हेडलाइन बड़ी करें"
    assert validate_revise_instruction("ਹੈੱਡਲਾਈਨ ਛੋਟੀ ਕਰੋ") == "ਹੈੱਡਲਾਈਨ ਛੋਟੀ ਕਰੋ"


def test_revise_endpoint_rejects_gibberish_with_422_without_using_llm_or_revision():
    clear_generate_cache()
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    s3 = _InMemoryS3()
    storage = R2Storage(
        Settings(r2_bucket="test-bucket", r2_endpoint_url="https://r2.local", r2_access_key_id="k", r2_secret_access_key="s"),
        client=s3,
    )
    llm = _CountingLLM()

    def _db_override():
        with Session() as db:
            yield db

    app.dependency_overrides[get_db] = _db_override
    app.dependency_overrides[get_r2_storage] = lambda: storage
    app.dependency_overrides[get_llm_provider] = lambda: llm

    try:
        with TestClient(app) as client:
            admin_h = {"X-Admin-Secret": get_settings().admin_api_key}
            client.post("/api/v1/admin/shops", headers=admin_h, json={"name": "Guard Shop", "owner_email": "g@shop.in", "owner_password": "password123"})
            tok = client.post("/api/v1/auth/login", json={"email": "g@shop.in", "password": "password123"}).json()["access_token"]
            h = {"Authorization": f"Bearer {tok}"}

            photo_bytes = (Path(__file__).resolve().parent / "fixtures" / "bakery_cake.jpg").read_bytes()
            photo_id = client.post("/api/v1/photos", headers=h, files={"file": ("cake.jpg", photo_bytes, "image/jpeg")}).json()["id"]
            post = client.post("/api/v1/posts", headers=h, json={"photo_id": photo_id, "description": "Fresh cake ready", "language": "en"}).json()
            assert llm.calls == 1

            for gibberish in ("addd", "aaaaaaaaaa", "asdfghjk", "12345678"):
                r = client.post(f"/api/v1/posts/{post['id']}/revise", headers=h, json={"instruction": gibberish})
                assert r.status_code == 422
                assert llm.calls == 1  # zero LLM calls consumed

            # Verify revision_count is still 0
            fetched = client.get(f"/api/v1/posts/{post['id']}", headers=h).json()
            assert fetched["revision_count"] == 0
    finally:
        app.dependency_overrides.clear()
