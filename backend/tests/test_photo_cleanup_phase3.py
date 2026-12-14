import io
import json
import uuid
from datetime import datetime, timedelta, timezone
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
from app.models import Base, Photo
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


class _DummyLLM:
    def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
        return LLMResult(
            content=json.dumps(
                {
                    "headline": "Fresh Stock Today",
                    "highlight_word": "Fresh",
                    "subline": "Visit our shop.",
                    "captions": ["Fresh stock today! #LocalShop", "Visit us! #LocalShop"],
                }
            ),
            prompt_tokens=10,
            completion_tokens=10,
            total_tokens=20,
            model="dummy",
        )


def _photo_bytes() -> bytes:
    p = Path(__file__).parent / "fixtures" / "cement_bag.jpg"
    if p.exists():
        return p.read_bytes()
    im = Image.new("RGB", (900, 900), (140, 140, 140))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _setup(storage_cap_bytes: int = 100 * 1024 * 1024):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    s3 = _InMemoryS3()
    settings = Settings(
        database_url="sqlite://",
        jwt_secret="test-secret-key-min-32-chars-long-1234",
        admin_api_key="test-admin-key",
        r2_bucket_name="postforge-test",
        shop_storage_cap_bytes=storage_cap_bytes,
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
    app.dependency_overrides[get_llm_provider] = lambda: _DummyLLM()
    return TestClient(app), TestingSession, s3, engine


def _signup(client: TestClient, name: str, email: str) -> str:
    res = client.post(
        "/api/v1/admin/shops",
        headers={"X-Admin-Secret": get_settings().admin_api_key},
        json={"name": name, "business_type": "shop", "owner_email": email},
    )
    assert res.status_code == 201, res.text
    code = res.json()["invite_code"]
    acc = client.post("/api/v1/auth/accept-invite", json={"invite_code": code, "email": email, "password": "password123"})
    assert acc.status_code in (200, 201), acc.text
    return acc.json()["access_token"]


def test_cleanup_deletes_old_unused_never_referenced_and_tenant_isolated():
    client, TestingSession, s3, engine = _setup()
    try:
        tok_a = _signup(client, "Shop A", "a@clean.test")
        tok_b = _signup(client, "Shop B", "b@clean.test")

        up_used = client.post("/api/v1/photos", headers={"Authorization": f"Bearer {tok_a}"}, files={"file": ("used.jpg", _photo_bytes(), "image/jpeg")})
        up_unused = client.post("/api/v1/photos", headers={"Authorization": f"Bearer {tok_a}"}, files={"file": ("unused.jpg", _photo_bytes(), "image/jpeg")})
        up_b = client.post("/api/v1/photos", headers={"Authorization": f"Bearer {tok_b}"}, files={"file": ("b.jpg", _photo_bytes(), "image/jpeg")})
        assert up_used.status_code == 201 and up_unused.status_code == 201 and up_b.status_code == 201

        used_id = up_used.json()["id"]
        unused_id = up_unused.json()["id"]
        b_id = up_b.json()["id"]
        unused_key = up_unused.json()["storage_key"]

        # Create a post referencing used_id
        post_res = client.post(
            "/api/v1/posts",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={"photo_id": used_id, "description": "Fresh stock arrived", "intent": "moment"},
        )
        assert post_res.status_code == 201, post_res.text

        # Age all three photos by 45 days in DB
        with TestingSession() as db:
            old_ts = datetime.now(timezone.utc) - timedelta(days=45)
            for pid in (uuid.UUID(used_id), uuid.UUID(unused_id), uuid.UUID(b_id)):
                p = db.get(Photo, pid)
                p.created_at = old_ts
            db.commit()

        # Verify linked_post_count
        list_a = client.get("/api/v1/photos", headers={"Authorization": f"Bearer {tok_a}"}).json()
        counts = {item["id"]: item["linked_post_count"] for item in list_a}
        assert counts[used_id] == 1
        assert counts[unused_id] == 0

        # Cleanup for Shop A: deletes unused_id only, preserves used_id and Shop B's photo
        cl = client.post("/api/v1/photos/cleanup?older_than_days=30", headers={"Authorization": f"Bearer {tok_a}"})
        assert cl.status_code == 200, cl.text
        assert cl.json()["deleted_count"] == 1
        assert ("postforge-test", unused_key) not in s3.objects

        list_a_after = client.get("/api/v1/photos", headers={"Authorization": f"Bearer {tok_a}"}).json()
        assert [item["id"] for item in list_a_after] == [used_id]

        list_b_after = client.get("/api/v1/photos", headers={"Authorization": f"Bearer {tok_b}"}).json()
        assert [item["id"] for item in list_b_after] == [b_id]
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_storage_cap_enforced_with_friendly_error():
    client, _, _, engine = _setup(storage_cap_bytes=1024)  # 1 KB cap
    try:
        tok = _signup(client, "Small Cap Shop", "cap@clean.test")
        res = client.post("/api/v1/photos", headers={"Authorization": f"Bearer {tok}"}, files={"file": ("big.jpg", _photo_bytes(), "image/jpeg")})
        assert res.status_code == 413
        assert "library is full" in res.json()["detail"].lower()
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
