import io
import json
import random

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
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
from app.storage.r2 import R2Storage


class _MemS3:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def put_object(self, Bucket: str, Key: str, Body: bytes, ContentType: str) -> None:
        self.objects[(Bucket, Key)] = Body

    def get_object(self, Bucket: str, Key: str) -> dict:
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}

    def delete_object(self, Bucket: str, Key: str) -> None:
        self.objects.pop((Bucket, Key), None)

    def generate_presigned_url(self, ClientMethod: str, Params: dict, ExpiresIn: int) -> str:
        return f"https://r2.example/{Params['Bucket']}/{Params['Key']}"


class _OneCallLLM:
    def __init__(self) -> None:
        self.calls = 0

    def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
        self.calls += 1
        out = {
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
            "captions": ["Naya stock! #Cement", "Fresh stock! #Shop"],
        }
        return LLMResult(json.dumps(out), 100, 60, 160, "test-model")


def _photo() -> bytes:
    rng = random.Random(21)
    img = Image.new("RGB", (900, 900), (140, 145, 150))
    d = ImageDraw.Draw(img)
    for y in range(0, 900, 18):
        for x in range(0, 900, 18):
            c = rng.randint(60, 210)
            d.rectangle([(x, y), (x + 15, y + 15)], fill=(c, (c + 30) % 255, (c + 70) % 255))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def test_create_post_returns_3_variants_from_single_llm_call() -> None:
    clear_generate_cache()
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    fake_storage = R2Storage(settings=Settings(r2_bucket_name="postforge-test"), client=_MemS3())
    llm = _OneCallLLM()

    def _override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_r2_storage] = lambda: fake_storage
    app.dependency_overrides[get_llm_provider] = lambda: llm

    try:
        with TestClient(app) as client:
            admin_h = {"X-Admin-Secret": get_settings().admin_api_key}
            client.post(
                "/api/v1/admin/shops",
                headers=admin_h,
                json={"name": "Gill Store", "owner_email": "v@shop.in", "owner_password": "password123"},
            )
            tok = client.post("/api/v1/auth/login", json={"email": "v@shop.in", "password": "password123"}).json()["access_token"]
            h = {"Authorization": f"Bearer {tok}"}

            photo_id = client.post(
                "/api/v1/photos",
                headers=h,
                files={"file": ("cement.jpg", _photo(), "image/jpeg")},
            ).json()["id"]

            resp = client.post(
                "/api/v1/posts",
                headers=h,
                json={"photo_id": photo_id, "description": "Cement shop me new product", "language": "hinglish"},
            )
            assert resp.status_code == 201
            data = resp.json()
            assert llm.calls == 1
            assert len(data["variants"]) == 3
            variant_ids = [v["template_id"] for v in data["variants"]]
            assert set(variant_ids) == {"new_stock", "offer", "announcement"}

            # Switching variant uses /adjust with zero extra LLM calls
            sw = client.post(
                f"/api/v1/posts/{data['id']}/adjust",
                headers=h,
                json={"action": "change_template", "template_id": "offer"},
            )
            assert sw.status_code == 200
            assert sw.json()["config_json"]["template_id"] == "offer"
            assert llm.calls == 1
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
