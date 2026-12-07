import io
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.models import Photo, Shop
from app.repositories.base import TenantRepository
from app.storage.r2 import R2Storage, build_shop_object_key, sanitize_filename


def test_health_endpoints() -> None:
    client = TestClient(app)

    root_resp = client.get("/health")
    assert root_resp.status_code == 200
    assert root_resp.json()["status"] == "ok"

    api_resp = client.get("/api/v1/health")
    assert api_resp.status_code == 200
    assert api_resp.json() == {"status": "ok", "api": "v1"}


def test_database_url_normalization() -> None:
    s1 = Settings(database_url="postgres://user:pass@host:5432/db")
    assert s1.database_url == "postgresql+psycopg://user:pass@host:5432/db"

    s2 = Settings(database_url="postgresql://user:pass@host:5432/db?sslmode=require")
    assert s2.database_url == "postgresql+psycopg://user:pass@host:5432/db?sslmode=require"

    s3 = Settings(database_url="sqlite:///:memory:")
    assert s3.database_url == "sqlite:///:memory:"


def test_tenant_repository_isolation(db_session) -> None:
    shop_a = Shop(name="Punjab Cement & Steel")
    shop_b = Shop(name="Ludhiana Hardware")
    db_session.add_all([shop_a, shop_b])
    db_session.flush()

    repo_a = TenantRepository(db_session, Photo, shop_a.id)
    repo_b = TenantRepository(db_session, Photo, shop_b.id)

    photo_a = Photo(shop_id=shop_a.id, storage_key="shops/a/photos/1.jpg")
    photo_b = Photo(shop_id=shop_b.id, storage_key="shops/b/photos/2.jpg")
    repo_a.add(photo_a)
    repo_b.add(photo_b)
    db_session.commit()

    assert len(repo_a.list()) == 1
    assert repo_a.get(photo_a.id) is not None
    assert repo_a.get(photo_b.id) is None
    assert repo_a.delete(photo_b.id) is False

    with pytest.raises(PermissionError):
        repo_a.add(Photo(shop_id=shop_b.id, storage_key="shops/b/photos/3.jpg"))


class _FakeS3Client:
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


def test_r2_storage_helper() -> None:
    shop_id = uuid.uuid4()
    assert sanitize_filename("../../weird name (1).jpg") == "weird_name_1_.jpg"
    key = build_shop_object_key(shop_id, "photos", "cement bag.jpg")
    assert key.startswith(f"shops/{shop_id}/photos/")
    assert key.endswith("_cement_bag.jpg")

    fake_client = _FakeS3Client()
    storage = R2Storage(settings=Settings(r2_bucket_name="postforge-test"), client=fake_client)

    storage.upload_bytes(key, b"fake-jpeg-bytes", content_type="image/jpeg")
    assert storage.download_bytes(key) == b"fake-jpeg-bytes"
    assert "postforge-test" in storage.generate_presigned_url(key, expires_in=120)
    storage.delete_object(key)
    assert (storage.settings.r2_bucket_name, key) not in fake_client.objects
