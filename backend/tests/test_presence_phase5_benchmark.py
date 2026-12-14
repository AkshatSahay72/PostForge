from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_instagram_provider
from app.core.config import get_settings
from app.core.database import get_db
from app.main import app
from app.models import Base
from app.presence.provider import MockInstagramProvider


def test_benchmark_flag_and_public_metrics(monkeypatch) -> None:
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
                json={"name": "Gill Cement", "owner_email": "bm@shop.in", "owner_password": "password123"},
            )
            tok = client.post("/api/v1/auth/login", json={"email": "bm@shop.in", "password": "password123"}).json()["access_token"]
            h = {"Authorization": f"Bearer {tok}"}
            client.post("/api/v1/presence/connect", headers=h, json={"code": "mock_1"})

            # Disabled by default
            assert client.get("/api/v1/presence/benchmark?competitor_username=punjab_builders", headers=h).status_code == 403

            # Enabled via flag
            monkeypatch.setattr(get_settings(), "enable_local_benchmarking", True)
            resp = client.get("/api/v1/presence/benchmark?competitor_username=punjab_builders", headers=h)
            assert resp.status_code == 200
            data = resp.json()
            assert data["username"] == "punjab_builders"
            assert "Public Business Discovery" in data["source_note"]
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
