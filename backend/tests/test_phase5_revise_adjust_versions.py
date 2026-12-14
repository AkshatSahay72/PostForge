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
from app.llm.base import LLMResult
from app.llm.schemas import RenderPatch
from app.main import app
from app.models import Base
from app.renderer.schemas import RenderConfig
from app.services.post_generation import clear_generate_cache
from app.services.post_revision import apply_render_patch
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


class _MockLLM:
    def __init__(self) -> None:
        self.calls = 0

    def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
        self.calls += 1
        if "current_config" in user_prompt:
            # Revise patch response (only changed fields + stray raw coords that must be ignored)
            patch = {
                "texts_upsert": [
                    {
                        "zone": "headline",
                        "text": f"UPDATED HEADLINE {self.calls}",
                        "size": "xlarge",
                        "language": "en",
                        "x": 0.99,
                        "width": 0.1,
                    }
                ],
                "style": {"overlay": "band", "height": 999},
            }
            return LLMResult(json.dumps(patch), 80, 40, 120, "test-model")

        gen = {
            "config": {
                "template_id": "new_stock_v1",
                "photo": {"zone": "photo_main", "fit": "cover", "focus": {"x": 0.5, "y": 0.5}},
                "texts": [
                    {"zone": "headline", "text": "STEEL RODS", "size": "large", "language": "en"},
                    {"zone": "subtext", "text": "TMT Bars Available", "size": "medium", "language": "en"},
                ],
                "style": {"overlay": "gradient_bottom", "color_scheme": "default"},
            },
            "captions": ["Fresh TMT Steel Rods! #Steel #Punjab", "Best prices! #TMT #Construction"],
        }
        return LLMResult(json.dumps(gen), 100, 60, 160, "test-model")


@pytest.fixture()
def phase5_env():
    clear_generate_cache()
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    fake_storage = R2Storage(settings=Settings(r2_bucket_name="postforge-test"), client=_InMemoryS3())

    def _override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_r2_storage] = lambda: fake_storage
    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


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


def test_patch_validation_ignores_raw_coords() -> None:
    base = RenderConfig.model_validate(
        {
            "template_id": "new_stock_v1",
            "texts": [{"zone": "headline", "text": "OLD", "size": "medium", "language": "en"}],
        }
    )
    patch = RenderPatch.model_validate(
        {
            "texts_upsert": [{"zone": "headline", "text": "NEW", "size": "large", "language": "en", "x": 123}],
            "style": {"overlay": "band", "width": 456},
        }
    )
    updated = apply_render_patch(base, patch, {"new_stock_v1", "offer_banner_v1"})
    assert updated.texts[0].text == "NEW"
    assert updated.style.overlay == "band"
    assert "x" not in updated.texts[0].model_dump()


def test_revise_limit_adjust_undo_approve_and_isolation(phase5_env) -> None:
    llm = _MockLLM()
    app.dependency_overrides[get_llm_provider] = lambda: llm
    admin_headers = {"X-Admin-Secret": get_settings().admin_api_key}

    with TestClient(app) as client:
        # Setup Shop A and Shop B
        client.post(
            "/api/v1/admin/shops",
            headers=admin_headers,
            json={"name": "Shop A", "owner_email": "a@shop.in", "owner_password": "password123"},
        )
        client.post(
            "/api/v1/admin/shops",
            headers=admin_headers,
            json={"name": "Shop B", "owner_email": "b@shop.in", "owner_password": "password123"},
        )
        tok_a = client.post("/api/v1/auth/login", json={"email": "a@shop.in", "password": "password123"}).json()["access_token"]
        tok_b = client.post("/api/v1/auth/login", json={"email": "b@shop.in", "password": "password123"}).json()["access_token"]
        h_a = {"Authorization": f"Bearer {tok_a}"}
        h_b = {"Authorization": f"Bearer {tok_b}"}

        photo_id = client.post(
            "/api/v1/photos",
            headers=h_a,
            files={"file": ("steel.jpg", _photo_bytes(), "image/jpeg")},
        ).json()["id"]

        post = client.post(
            "/api/v1/posts",
            headers=h_a,
            json={"photo_id": photo_id, "description": "Steel rods", "language": "en"},
        ).json()
        post_id = post["id"]
        assert llm.calls == 1

        # Quick-adjust buttons make ZERO LLM calls
        adj1 = client.post(f"/api/v1/posts/{post_id}/adjust", headers=h_a, json={"action": "move_headline_top"})
        assert adj1.status_code == 200
        assert adj1.json()["config_json"]["texts"][0]["zone"] == "headline_top"
        assert adj1.json()["revision_count"] == 0
        assert llm.calls == 1

        adj2 = client.post(
            f"/api/v1/posts/{post_id}/adjust",
            headers=h_a,
            json={"action": "change_template", "template_id": "offer"},
        )
        assert adj2.status_code == 200
        assert adj2.json()["config_json"]["template_id"] == "offer"
        assert llm.calls == 1

        # Restore v1 (undo)
        restored = client.post(f"/api/v1/posts/{post_id}/restore/1", headers=h_a)
        assert restored.status_code == 200
        assert restored.json()["config_json"]["template_id"] == "new_stock"
        assert restored.json()["current_version"] == 4

        # Max 5 AI revisions
        for i in range(5):
            r = client.post(
                f"/api/v1/posts/{post_id}/revise",
                headers=h_a,
                json={"instruction": f"Make headline bolder #{i+1}"},
            )
            assert r.status_code == 200
            assert r.json()["revision_count"] == i + 1

        r6 = client.post(
            f"/api/v1/posts/{post_id}/revise",
            headers=h_a,
            json={"instruction": "6th revision should be blocked"},
        )
        assert r6.status_code == 400

        # Versions history
        versions = client.get(f"/api/v1/posts/{post_id}/versions", headers=h_a).json()
        assert len(versions) == 9  # 1 initial + 2 adjust + 1 restore + 5 revise

        # Approve
        approved = client.post(f"/api/v1/posts/{post_id}/approve", headers=h_a)
        assert approved.status_code == 200
        assert approved.json()["status"] == "approved"

        # Tenant isolation: Shop B cannot touch Shop A's post
        assert client.post(f"/api/v1/posts/{post_id}/adjust", headers=h_b, json={"action": "toggle_overlay"}).status_code == 404
        assert client.post(f"/api/v1/posts/{post_id}/revise", headers=h_b, json={"instruction": "hack"}).status_code == 404
        assert client.get(f"/api/v1/posts/{post_id}/versions", headers=h_b).status_code == 404
        assert client.post(f"/api/v1/posts/{post_id}/restore/1", headers=h_b).status_code == 404
        assert client.post(f"/api/v1/posts/{post_id}/approve", headers=h_b).status_code == 404
