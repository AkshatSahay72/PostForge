import io
import json
from pathlib import Path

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
from app.services.photo_insight import (
    analyze_photo_server,
    assess_cutout_quality,
    merge_client_insight,
)
from app.storage.r2 import R2Storage

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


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


def test_server_classical_analysis_extracts_all_metrics() -> None:
    photo = (FIXTURES_DIR / "cement_bag.jpg").read_bytes()
    prof = analyze_photo_server(photo)
    assert prof.orientation == "square"
    assert 0.0 <= prof.brightness <= 1.0
    assert 0.0 <= prof.contrast <= 1.0
    assert 0.0 <= prof.sharpness <= 1.0
    assert 0.0 <= prof.background_busyness <= 1.0
    assert 0.05 <= prof.subject_size_pct <= 0.95
    assert len(prof.dominant_colors_subject) >= 1
    assert len(prof.dominant_colors_background) >= 1


def test_client_cutout_validation_and_server_override_safety() -> None:
    # Good cutout
    good = Image.new("RGBA", (240, 240), (0, 0, 0, 0))
    ImageDraw.Draw(good).rounded_rectangle([(50, 40), (190, 200)], radius=16, fill=(200, 120, 40, 255))
    b1 = io.BytesIO()
    good.save(b1, format="PNG")
    q_good = assess_cutout_quality(b1.getvalue())
    assert q_good.accepted is True

    # Bad cutout (too small)
    bad = Image.new("RGBA", (240, 240), (0, 0, 0, 0))
    ImageDraw.Draw(bad).rectangle([(110, 110), (125, 125)], fill=(200, 120, 40, 255))
    b2 = io.BytesIO()
    bad.save(b2, format="PNG")
    q_bad = assess_cutout_quality(b2.getvalue())
    assert q_bad.accepted is False

    # Server metrics cannot be spoofed by client_profile
    server_prof = analyze_photo_server((FIXTURES_DIR / "cement_bag.jpg").read_bytes())
    spoof = json.dumps({
        "sharpness": 0.99,
        "subject_size_pct": 0.99,
        "category_guess": "cement bag",
        "confidence": 0.88,
        "visible_text": ["ACC", "50KG"],
    })
    merged = merge_client_insight(server_prof, spoof, q_bad)
    assert merged.sharpness == server_prof.sharpness
    assert merged.subject_size_pct == server_prof.subject_size_pct
    assert merged.category_guess == "cement bag"
    assert merged.visible_text == ["ACC", "50KG"]
    assert merged.cutout_available is False


def test_upload_stores_photo_profile_and_supports_override() -> None:
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    fake_storage = R2Storage(settings=Settings(r2_bucket_name="postforge-test"), client=_MemS3())

    def _override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_r2_storage] = lambda: fake_storage

    try:
        with TestClient(app) as client:
            admin_h = {"X-Admin-Secret": get_settings().admin_api_key}
            client.post(
                "/api/v1/admin/shops",
                headers=admin_h,
                json={"name": "Gill Cement", "owner_email": "ins@shop.in", "owner_password": "password123"},
            )
            tok = client.post("/api/v1/auth/login", json={"email": "ins@shop.in", "password": "password123"}).json()["access_token"]
            h = {"Authorization": f"Bearer {tok}"}

            photo_bytes = (FIXTURES_DIR / "cement_bag.jpg").read_bytes()
            resp = client.post(
                "/api/v1/photos",
                headers=h,
                files={"file": ("cement.jpg", photo_bytes, "image/jpeg")},
                data={"client_profile": json.dumps({"category_guess": "cement bag", "confidence": 0.84})},
            )
            assert resp.status_code == 201
            data = resp.json()
            assert data["photo_profile"]["category_guess"] == "cement bag"

            # Owner corrects category guess
            patch = client.patch(
                f"/api/v1/photos/{data['id']}/insight",
                headers=h,
                json={"category_guess": "UltraTech Cement Bag"},
            )
            assert patch.status_code == 200
            assert patch.json()["photo_profile"]["category_guess"] == "UltraTech Cement Bag"
            assert patch.json()["photo_profile"]["confidence"] == 1.0
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
