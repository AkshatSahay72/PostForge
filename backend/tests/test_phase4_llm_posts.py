import io
import json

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
            prompt_tokens=120,
            completion_tokens=90,
            total_tokens=210,
            model="test-groq-model",
        )


def _photo_bytes() -> bytes:
    import random
    from PIL import ImageDraw
    rng = random.Random(42)
    img = Image.new("RGB", (900, 900), (140, 145, 150))
    d = ImageDraw.Draw(img)
    for y in range(0, 900, 18):
        for x in range(0, 900, 18):
            c = rng.randint(60, 210)
            d.rectangle([(x, y), (x + 15, y + 15)], fill=(c, (c + 30) % 255, (c + 70) % 255))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _valid_llm_json() -> str:
    return json.dumps(
        {
            "config": {
                "template_id": "new_stock_v1",
                "photo": {"zone": "photo_main", "fit": "cover", "focus": {"x": 0.5, "y": 0.5}},
                "texts": [
                    {"zone": "headline", "text": "ULTRATECH CEMENT", "size": "large", "language": "en"},
                    {"zone": "footer", "text": "Call: 9876543210", "size": "small", "language": "en"},
                ],
                "style": {"overlay": "gradient_bottom", "color_scheme": "default"},
            },
            "captions": [
                "Fresh UltraTech Cement stock! #Cement #Punjab",
                "Fair rates on bulk cement orders. #Construction #Quality",
            ],
        }
    )


@pytest.fixture()
def phase4_env():
    clear_generate_cache()
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    fake_s3 = _InMemoryS3()
    fake_storage = R2Storage(settings=Settings(r2_bucket_name="postforge-test"), client=fake_s3)

    def _override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_r2_storage] = lambda: fake_storage

    yield engine

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def _setup_shop_and_photo(client: TestClient, email: str, quota: int = 20) -> tuple[dict[str, str], str]:
    admin_headers = {"X-Admin-Secret": get_settings().admin_api_key}
    client.post(
        "/api/v1/admin/shops",
        headers=admin_headers,
        json={
            "name": "Gill Cement",
            "phone": "9876543210",
            "daily_llm_quota": quota,
            "owner_email": email,
            "owner_password": "password123",
        },
    )
    token = client.post("/api/v1/auth/login", json={"email": email, "password": "password123"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    photo_id = client.post(
        "/api/v1/photos",
        headers=headers,
        files={"file": ("cement.jpg", _photo_bytes(), "image/jpeg")},
    ).json()["id"]
    return headers, photo_id


def test_generate_retry_cache_and_download(phase4_env) -> None:
    # First attempt invalid JSON, second attempt valid
    provider = _ScriptedLLMProvider(["not-json", _valid_llm_json(), _valid_llm_json()])
    app.dependency_overrides[get_llm_provider] = lambda: provider

    with TestClient(app) as client:
        headers, photo_id = _setup_shop_and_photo(client, "owner1@shop.in")

        resp = client.post(
            "/api/v1/posts",
            headers=headers,
            json={"photo_id": photo_id, "description": "New UltraTech cement arrived", "language": "en"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["used_fallback"] is False
        assert len(data["captions"]) == 2
        assert provider.calls == 2  # 1 failed + 1 retry

        # Identical generate_layout_and_captions call with same history hits cache -> 0 extra LLM calls
        from app.services.post_generation import generate_layout_and_captions
        from app.models import Shop, BrandProfile, Template
        from sqlalchemy import select
        with phase4_env.connect() as _:
            pass
        SessionLocal = sessionmaker(bind=phase4_env, autoflush=False, autocommit=False)
        with SessionLocal() as db:
            s = db.execute(select(Shop)).scalar_one()
            b = db.execute(select(BrandProfile)).scalar_one()
            tpls = list(db.execute(select(Template)).scalars().all())
            generate_layout_and_captions(db, provider, s, b, tpls, None, "New UltraTech cement arrived", "en")
            calls_before = provider.calls
            generate_layout_and_captions(db, provider, s, b, tpls, None, "New UltraTech cement arrived", "en")
            assert provider.calls == calls_before

        # Final download 4:5 JPEG
        dl = client.get(f"/api/v1/posts/{data['id']}/download?aspect=4:5&format=jpg", headers=headers)
        assert dl.status_code == 200
        assert dl.headers["content-type"] == "image/jpeg"
        with Image.open(io.BytesIO(dl.content)) as img:
            assert img.size == (1080, 1350)


def test_generate_deterministic_fallback_and_quota(phase4_env) -> None:
    # Both attempts fail validation -> deterministic fallback
    provider = _ScriptedLLMProvider(["{}", "{}"])
    app.dependency_overrides[get_llm_provider] = lambda: provider

    with TestClient(app) as client:
        headers, photo_id = _setup_shop_and_photo(client, "owner2@shop.in", quota=2)

        resp = client.post(
            "/api/v1/posts",
            headers=headers,
            json={"photo_id": photo_id, "description": "ਤਾਜ਼ਾ ਸੀਮਿੰਟ", "language": "pa"},
        )
        assert resp.status_code == 201
        assert resp.json()["used_fallback"] is True
        assert len(resp.json()["captions"]) == 2

        # Next distinct request exceeds quota (2 non-cached calls were already logged)
        resp_quota = client.post(
            "/api/v1/posts",
            headers=headers,
            json={"photo_id": photo_id, "description": "Steel rods offer", "language": "en"},
        )
        assert resp_quota.status_code == 429


def test_generate_rate_limit_429_from_provider(phase4_env) -> None:
    provider = _ScriptedLLMProvider([LLMRateLimitError("AI busy")])
    app.dependency_overrides[get_llm_provider] = lambda: provider

    with TestClient(app) as client:
        headers, photo_id = _setup_shop_and_photo(client, "owner3@shop.in")
        resp = client.post(
            "/api/v1/posts",
            headers=headers,
            json={"photo_id": photo_id, "description": "New cement", "language": "en"},
        )
        assert resp.status_code == 201
        assert resp.json()["used_fallback"] is True
