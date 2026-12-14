from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_instagram_provider
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import decrypt_token, encrypt_token
from app.main import app
from app.models import Base
from app.models.presence import IGConnection, IGSnapshot
from app.presence.provider import MockInstagramProvider
from app.presence.sync import refresh_expiring_token


def test_fernet_token_encryption_roundtrip() -> None:
    raw = "IGQWRP_test_secret_token_98765"
    enc = encrypt_token(raw)
    assert raw not in enc
    assert decrypt_token(enc) == raw


def test_presence_oauth_sync_disconnect_and_isolation() -> None:
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_instagram_provider] = lambda: MockInstagramProvider()

    try:
        with TestClient(app) as client:
            admin_h = {"X-Admin-Secret": get_settings().admin_api_key}
            client.post(
                "/api/v1/admin/shops",
                headers=admin_h,
                json={"name": "Shop A", "owner_email": "pa@shop.in", "owner_password": "password123"},
            )
            client.post(
                "/api/v1/admin/shops",
                headers=admin_h,
                json={"name": "Shop B", "owner_email": "pb@shop.in", "owner_password": "password123"},
            )
            tok_a = client.post("/api/v1/auth/login", json={"email": "pa@shop.in", "password": "password123"}).json()["access_token"]
            tok_b = client.post("/api/v1/auth/login", json={"email": "pb@shop.in", "password": "password123"}).json()["access_token"]
            h_a = {"Authorization": f"Bearer {tok_a}"}
            h_b = {"Authorization": f"Bearer {tok_b}"}

            # Connect Shop A
            url_resp = client.get("/api/v1/presence/connect/url", headers=h_a)
            assert url_resp.status_code == 200
            assert "oauth/authorize" in url_resp.json()["auth_url"] or "mock_code_" in url_resp.json()["auth_url"]

            conn_resp = client.post("/api/v1/presence/connect", headers=h_a, json={"code": "mock_123"})
            assert conn_resp.status_code == 200
            assert conn_resp.json()["connected"] is True
            assert "mock_ig_long_lived_token" not in conn_resp.text

            # Token stored encrypted in DB
            with TestingSession() as db:
                row = db.execute(select(IGConnection)).scalar_one()
                assert "mock_ig_long_lived_token" not in row.encrypted_access_token
                assert decrypt_token(row.encrypted_access_token) == "mock_ig_long_lived_token_12345"

                # Test refresh when expiring soon
                row.expires_at = datetime.now(timezone.utc) + timedelta(days=2)
                db.commit()
                refreshed = refresh_expiring_token(db, row, MockInstagramProvider())
                assert decrypt_token(refreshed.encrypted_access_token) == "mock_ig_refreshed_token_67890"

            # Sync snapshot for Shop A
            sync_resp = client.post("/api/v1/presence/sync", headers=h_a)
            assert sync_resp.status_code == 200
            assert sync_resp.json()["media_count"] == 10

            # Tenant isolation: Shop B is still disconnected and cannot sync
            assert client.get("/api/v1/presence/connection", headers=h_b).json()["connected"] is False
            assert client.post("/api/v1/presence/sync", headers=h_b).status_code == 400

            # Disconnect Shop A deletes tokens & snapshots
            assert client.post("/api/v1/presence/disconnect?delete_snapshots=true", headers=h_a).status_code == 204
            assert client.get("/api/v1/presence/connection", headers=h_a).json()["connected"] is False
            with TestingSession() as db:
                assert db.execute(select(IGSnapshot)).scalars().all() == []
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
