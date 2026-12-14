import json
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.main import app
from app.models import Base
from app.services.shop_memory import (
    build_compact_history_summary,
    get_confirmed_facts,
    update_shop_memory_from_post,
)


def _setup():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    settings = Settings(
        database_url="sqlite://",
        jwt_secret="test-secret-key-min-32-chars-long-1234",
        admin_api_key="test-admin-key",
    )

    def _override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app), TestingSession, engine


def _signup(client: TestClient, name: str, email: str) -> tuple[str, str]:
    res = client.post(
        "/api/v1/admin/shops",
        headers={"X-Admin-Secret": get_settings().admin_api_key},
        json={"name": name, "business_type": "bakery", "owner_email": email},
    )
    assert res.status_code == 201, res.text
    code = res.json()["invite_code"]
    acc = client.post(
        "/api/v1/auth/accept-invite",
        json={"invite_code": code, "email": email, "password": "password123"},
    )
    assert acc.status_code in (200, 201), acc.text
    return acc.json()["access_token"], acc.json()["shop_id"]


def test_shop_facts_crud_confirmed_only_and_tenant_isolation():
    client, TestingSession, engine = _setup()
    try:
        tok_a, shop_a = _signup(client, "Shop A", "a@mem.test")
        tok_b, _ = _signup(client, "Shop B", "b@mem.test")

        # Add confirmed, suggested, and rejected facts for Shop A
        r1 = client.post(
            "/api/v1/shop/facts",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={"text": "Family run bakery near Clock Tower", "category": "who", "source": "onboarding", "status": "confirmed"},
        )
        r2 = client.post(
            "/api/v1/shop/facts",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={"text": "We bake sourdough every Friday", "category": "specialty", "source": "owner_edit", "status": "suggested"},
        )
        r3 = client.post(
            "/api/v1/shop/facts",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={"text": "Closed on Sundays", "category": "hours", "source": "owner_edit", "status": "rejected"},
        )
        assert r1.status_code == 201 and r2.status_code == 201 and r3.status_code == 201
        fact_suggested_id = r2.json()["id"]

        # Only confirmed facts are returned by get_confirmed_facts
        import uuid
        with TestingSession() as db:
            confirmed = get_confirmed_facts(db, uuid.UUID(shop_a))
            assert [f.text for f in confirmed] == ["Family run bakery near Clock Tower"]

        # Shop B cannot read, patch, or delete Shop A's facts
        assert client.get("/api/v1/shop/facts", headers={"Authorization": f"Bearer {tok_b}"}).json() == []
        assert client.patch(
            f"/api/v1/shop/facts/{fact_suggested_id}",
            headers={"Authorization": f"Bearer {tok_b}"},
            json={"status": "confirmed"},
        ).status_code == 404
        assert client.delete(
            f"/api/v1/shop/facts/{fact_suggested_id}",
            headers={"Authorization": f"Bearer {tok_b}"},
        ).status_code == 404

        # Shop A confirms the suggested fact -> source becomes suggested_confirmed
        conf_res = client.patch(
            f"/api/v1/shop/facts/{fact_suggested_id}",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={"status": "confirmed"},
        )
        assert conf_res.status_code == 200
        assert conf_res.json()["status"] == "confirmed"
        assert conf_res.json()["source"] == "suggested_confirmed"

        # Delete works for Shop A
        assert client.delete(f"/api/v1/shop/facts/{fact_suggested_id}", headers={"Authorization": f"Bearer {tok_a}"}).status_code == 204
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_compact_history_summary_under_250_tokens():
    client, TestingSession, engine = _setup()
    try:
        tok_a, shop_a = _signup(client, "Story Shop", "story@mem.test")
        import uuid
        sid = uuid.UUID(shop_a)
        with TestingSession() as db:
            for i in range(10):
                update_shop_memory_from_post(
                    db,
                    sid,
                    topic=f"Long morning update topic number {i} about our fresh counter",
                    hook=f"Fresh batch hook {i} ready now",
                    opening=f"Good morning everyone from our shop {i}",
                    product_hint=f"Product {i}",
                    narrative_angle=["gratitude", "behind_the_scenes", "local_pride", "tip", "customer_first"][i % 5],
                    post_date=date(2026, 12, 1 + i),
                )
            db.commit()
            summary = build_compact_history_summary(db, sid)
            serialized = json.dumps(summary, ensure_ascii=False)
            assert len(serialized) < 950  # Well under 250 tokens
            assert len(summary["avoid_hooks"]) <= 5

        mem_res = client.get("/api/v1/shop/memory", headers={"Authorization": f"Bearer {tok_a}"})
        assert mem_res.status_code == 200
        assert mem_res.json()["suggested_angle"] in ("gratitude", "behind_the_scenes", "local_pride", "tip", "customer_first")
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
