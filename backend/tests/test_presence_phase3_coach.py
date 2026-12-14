import json

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_instagram_provider, get_llm_provider
from app.core.config import get_settings
from app.core.database import get_db
from app.llm.base import LLMResult
from app.main import app
from app.models import Base
from app.presence.provider import MockInstagramProvider


class _CoachLLM:
    def __init__(self, fail: bool = False) -> None:
        self.calls = 0
        self.fail = fail

    def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
        self.calls += 1
        if self.fail:
            return LLMResult("{invalid", 10, 5, 15, "test")
        out = {
            "summary": "Badhiya shuruat! Is hafte yeh 3 aasan kaam karein.",
            "top_actions": [
                {"issue_code": "MISSING_CONTACT_IN_BIO", "title": "Bio me phone number daalein", "how_to": "Profile edit karke WhatsApp number likhein."},
                {"issue_code": "LOW_POST_FREQUENCY", "title": "Is hafte 3 post daalein", "how_to": "Har 2 din me ek real product photo post karein."},
                {"issue_code": "CAPTIONS_MISSING_CTA", "title": "Call karne ko bolein", "how_to": "Har caption ke end me apna phone likhein."},
            ],
            "suggested_bio": "Gill Cement & Steel | Khanna | Call 9876543210",
            "caption_ideas": ["Idea 1", "Idea 2", "Idea 3", "Idea 4", "Idea 5"],
        }
        return LLMResult(json.dumps(out), 140, 110, 250, "test-model")


def test_coach_report_weekly_cache_fallback_tasks_and_isolation() -> None:
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    llm = _CoachLLM()

    def _override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_instagram_provider] = lambda: MockInstagramProvider()
    app.dependency_overrides[get_llm_provider] = lambda: llm

    try:
        with TestClient(app) as client:
            admin_h = {"X-Admin-Secret": get_settings().admin_api_key}
            client.post(
                "/api/v1/admin/shops",
                headers=admin_h,
                json={"name": "Gill Cement", "business_type": "cement_steel", "phone": "9876543210", "owner_email": "c1@shop.in", "owner_password": "password123"},
            )
            client.post(
                "/api/v1/admin/shops",
                headers=admin_h,
                json={"name": "Other Shop", "owner_email": "c2@shop.in", "owner_password": "password123"},
            )
            t1 = client.post("/api/v1/auth/login", json={"email": "c1@shop.in", "password": "password123"}).json()["access_token"]
            t2 = client.post("/api/v1/auth/login", json={"email": "c2@shop.in", "password": "password123"}).json()["access_token"]
            h1 = {"Authorization": f"Bearer {t1}"}
            h2 = {"Authorization": f"Bearer {t2}"}

            # Connect + sync Shop 1
            client.post("/api/v1/presence/connect", headers=h1, json={"code": "mock_1"})
            client.post("/api/v1/presence/sync", headers=h1)

            # First report -> 1 LLM call
            r1 = client.post("/api/v1/presence/report?language=hinglish", headers=h1)
            assert r1.status_code == 200
            d1 = r1.json()
            assert llm.calls == 1
            assert d1["cached"] is False
            assert len(d1["advice"]["top_actions"]) == 3
            assert len(d1["weekly_plan"]) == 3
            assert len(d1["whatsapp_tips"]) == 4
            assert len(d1["tasks"]) == 3

            # Second call same week -> cached (0 extra LLM calls)
            r2 = client.post("/api/v1/presence/report?language=hinglish", headers=h1)
            assert r2.status_code == 200
            assert r2.json()["cached"] is True
            assert llm.calls == 1

            # Toggle task status
            task_id = d1["tasks"][0]["id"]
            upd = client.patch(f"/api/v1/presence/tasks/{task_id}", headers=h1, json={"status": "done"})
            assert upd.status_code == 200
            assert upd.json()["status"] == "done"

            # Tenant isolation: Shop 2 cannot read Shop 1's report or update Shop 1's task
            assert client.get("/api/v1/presence/report/latest", headers=h2).status_code == 404
            assert client.patch(f"/api/v1/presence/tasks/{task_id}", headers=h2, json={"status": "done"}).status_code == 404

            # Deterministic fallback when LLM fails
            llm.fail = True
            r_fb = client.post("/api/v1/presence/report?language=hinglish&force_refresh=true", headers=h1)
            assert r_fb.status_code == 200
            assert len(r_fb.json()["advice"]["top_actions"]) >= 1
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
