import io
import json

import pytest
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


class _ArtDirectorLLM:
    def __init__(self) -> None:
        self.calls = 0

    def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
        self.calls += 1
        data = json.loads(user_prompt)
        recent = data.get("recent_recipes") or []
        avoid_layouts = {r.get("layout_family") for r in recent}
        chosen_layout = "polaroid_card" if "centered_hero" in avoid_layouts else "centered_hero"
        payload = {
            "intent": "new_arrival",
            "mood": "fresh",
            "layout_family": chosen_layout,
            "background_style": "gradient",
            "type_mood": "bold_display",
            "decoration_tags": ["sparkles"],
            "palette_strategy": "complementary",
            "headline": "Fresh Arrivals Today!",
            "highlight_word": "Fresh",
            "subline": "Visit our store for quality items",
            "badge_text": "NEW IN",
            "price": None,
            "cta": "Visit Today",
            "language": "en",
            "captions": ["Fresh arrivals in store #Shop", "Visit us today #Local"],
        }
        return LLMResult(content=json.dumps(payload), model="stub", prompt_tokens=15, completion_tokens=15, total_tokens=30)


from pathlib import Path


def _photo_bytes() -> bytes:
    return (Path(__file__).resolve().parent / "fixtures" / "bakery_cake.jpg").read_bytes()


@pytest.fixture()
def phase5_recipe_env():
    clear_generate_cache()
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    s3 = _InMemoryS3()
    storage = R2Storage(
        Settings(r2_bucket="test-bucket", r2_endpoint_url="https://r2.local", r2_access_key_id="k", r2_secret_access_key="s"),
        client=s3,
    )

    def _db_override():
        with Session() as db:
            yield db

    app.dependency_overrides[get_db] = _db_override
    app.dependency_overrides[get_r2_storage] = lambda: storage
    yield
    app.dependency_overrides.clear()


def test_3_distinct_recipe_variants_anti_repetition_and_different_look(phase5_recipe_env):
    llm = _ArtDirectorLLM()
    app.dependency_overrides[get_llm_provider] = lambda: llm
    admin_headers = {"X-Admin-Secret": get_settings().admin_api_key}

    with TestClient(app) as client:
        client.post(
            "/api/v1/admin/shops",
            headers=admin_headers,
            json={"name": "Variety Store", "owner_email": "v@shop.in", "owner_password": "password123"},
        )
        tok = client.post("/api/v1/auth/login", json={"email": "v@shop.in", "password": "password123"}).json()["access_token"]
        headers = {"Authorization": f"Bearer {tok}"}

        photo_id = client.post("/api/v1/photos", headers=headers, files={"file": ("item.jpg", _photo_bytes(), "image/jpeg")}).json()["id"]

        # Post 1: 3 distinct variants (different layout_family and palette_strategy) from 1 LLM call
        p1 = client.post("/api/v1/posts", headers=headers, json={"photo_id": photo_id, "description": "New handmade soaps arrived", "language": "en"}).json()
        assert llm.calls == 1
        assert len(p1["variants"]) == 3
        layouts = [v["recipe"]["layout_family"] for v in p1["variants"]]
        palettes = [v["recipe"]["palette_strategy"] for v in p1["variants"]]
        assert len(set(layouts)) == 3
        assert len(set(palettes)) == 3

        # Post 2: consecutive post avoids repeating Post 1's recipe
        p2 = client.post("/api/v1/posts", headers=headers, json={"photo_id": photo_id, "description": "Organic candles now available", "language": "en"}).json()
        assert llm.calls == 2
        assert p2["config_json"]["recipe"]["layout_family"] != p1["config_json"]["recipe"]["layout_family"]

        # "Different look" action: zero LLM calls, new seed & layout/palette, same copy
        adj = client.post(f"/api/v1/posts/{p1['id']}/adjust", headers=headers, json={"action": "different_look"}).json()
        assert llm.calls == 2
        assert adj["config_json"]["headline"] == p1["config_json"]["headline"]
        assert adj["config_json"]["recipe"]["seed"] != p1["config_json"]["recipe"]["seed"]
        assert adj["config_json"]["recipe"]["layout_family"] != p1["config_json"]["recipe"]["layout_family"]

        # "set_recipe" action: zero LLM calls
        adj2 = client.post(
            f"/api/v1/posts/{p1['id']}/adjust",
            headers=headers,
            json={"action": "set_recipe", "recipe": {"layout_family": "minimal_editorial", "decorations_enabled": False}},
        ).json()
        assert llm.calls == 2
        assert adj2["config_json"]["recipe"]["layout_family"] == "minimal_editorial"
        assert adj2["config_json"]["recipe"]["decorations_enabled"] is False
