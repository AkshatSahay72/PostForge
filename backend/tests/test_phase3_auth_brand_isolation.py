import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_r2_storage
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.main import app
from app.models import Base
from app.renderer.colors import contrast_ratio
from app.services.color_extraction import extract_logo_colors
from app.storage.r2 import R2Storage


class _InMemoryS3Client:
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


@pytest.fixture()
def api_client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    fake_s3 = _InMemoryS3Client()
    fake_storage = R2Storage(settings=Settings(r2_bucket_name="postforge-test"), client=fake_s3)

    def _override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_r2_storage] = lambda: fake_storage

    with TestClient(app) as client:
        yield client, fake_s3

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def _make_logo_bytes() -> bytes:
    img = Image.new("RGBA", (180, 180), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # Near-white outer frame (should be ignored)
    d.rectangle([(5, 5), (175, 175)], fill=(252, 252, 252, 255))
    # Dominant royal blue
    d.rectangle([(20, 20), (140, 140)], fill=(30, 58, 138, 255))
    # Secondary amber
    d.rectangle([(100, 100), (160, 160)], fill=(245, 158, 11, 255))
    # Accent emerald
    d.rectangle([(30, 120), (80, 165)], fill=(16, 185, 129, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_photo_bytes() -> bytes:
    import random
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


def test_logo_color_extraction_ignores_white_black_transparent() -> None:
    colors = extract_logo_colors(_make_logo_bytes())
    assert colors.primary_color != "#FCFCFC"
    assert colors.primary_color != "#000000"
    assert contrast_ratio(colors.on_primary, colors.primary_color) >= 4.5
    assert contrast_ratio(colors.on_secondary, colors.secondary_color) >= 4.5


def test_invite_only_auth_and_tenant_isolation(api_client) -> None:
    client, fake_s3 = api_client
    admin_headers = {"X-Admin-Secret": get_settings().admin_api_key}

    # Unauthenticated admin call rejected
    assert client.post("/api/v1/admin/shops", json={"name": "Blocked"}).status_code == 403

    # Create Shop A (invite-only)
    resp_a = client.post(
        "/api/v1/admin/shops",
        headers=admin_headers,
        json={
            "name": "Gill Cement & Steel",
            "business_type": "cement_steel",
            "phone": "9876543210",
            "languages": ["en", "pa"],
        },
    )
    assert resp_a.status_code == 201
    invite_a = resp_a.json()["invite_code"]

    # Accept invite for Shop A
    accept_resp = client.post(
        "/api/v1/auth/accept-invite",
        json={"invite_code": invite_a, "email": "gill@shop.in", "password": "strongpassword1"},
    )
    assert accept_resp.status_code == 201
    token_a = accept_resp.json()["access_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # Reusing invite code fails
    reuse_resp = client.post(
        "/api/v1/auth/accept-invite",
        json={"invite_code": invite_a, "email": "other@shop.in", "password": "strongpassword1"},
    )
    assert reuse_resp.status_code == 400

    # Login works
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "gill@shop.in", "password": "strongpassword1"},
    )
    assert login_resp.status_code == 200

    # /auth/me returns Shop A
    me_resp = client.get("/api/v1/auth/me", headers=headers_a)
    assert me_resp.status_code == 200
    assert me_resp.json()["shop_name"] == "Gill Cement & Steel"

    # Create Shop B with direct owner
    resp_b = client.post(
        "/api/v1/admin/shops",
        headers=admin_headers,
        json={
            "name": "Sharma Hardware",
            "owner_email": "sharma@shop.in",
            "owner_password": "strongpassword2",
        },
    )
    assert resp_b.status_code == 201
    token_b = client.post(
        "/api/v1/auth/login",
        json={"email": "sharma@shop.in", "password": "strongpassword2"},
    ).json()["access_token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Shop A uploads logo + updates brand color
    logo_resp = client.post(
        "/api/v1/brand/logo",
        headers=headers_a,
        files={"file": ("logo.png", _make_logo_bytes(), "image/png")},
    )
    assert logo_resp.status_code == 200
    assert logo_resp.json()["logo_key"].startswith("shops/")

    patch_brand = client.patch(
        "/api/v1/brand",
        headers=headers_a,
        json={"primary_color": "#0F172A", "font_choice": "Oswald"},
    )
    assert patch_brand.status_code == 200
    assert patch_brand.json()["on_primary"] == "#FFFFFF"

    # Shop A uploads a photo
    photo_resp = client.post(
        "/api/v1/photos",
        headers=headers_a,
        files={"file": ("cement.jpg", _make_photo_bytes(), "image/jpeg")},
    )
    assert photo_resp.status_code == 201
    photo_a_id = photo_resp.json()["id"]
    assert len(fake_s3.objects) == 3  # 1 logo + 1 original + 1 enhanced photo

    # TENANT ISOLATION CHECKS: Shop B cannot see or delete Shop A's data
    assert client.get("/api/v1/photos", headers=headers_b).json() == []
    assert client.delete(f"/api/v1/photos/{photo_a_id}", headers=headers_b).status_code == 404

    brand_b = client.get("/api/v1/brand", headers=headers_b).json()
    assert brand_b["logo_key"] is None
    assert brand_b["primary_color"] != "#0F172A"

    shop_b = client.get("/api/v1/shop", headers=headers_b).json()
    assert shop_b["name"] == "Sharma Hardware"

    # Non-admin user cannot access admin endpoints
    assert client.get("/api/v1/admin/usage", headers=headers_a).status_code == 403

    # Templates endpoint returns global starter templates for both shops
    templates_a = client.get("/api/v1/templates", headers=headers_a).json()
    assert len(templates_a) == 3
