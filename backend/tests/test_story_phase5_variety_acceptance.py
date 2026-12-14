import io
import json
from pathlib import Path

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
from app.renderer.engine import render
from app.renderer.schemas import BrandSpec, PhotoConfig, RecipeSpec, RenderConfig
from app.renderer.templates import get_template
from app.services.grounding import validate_grounded_copy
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


class _AngleAwareLLM:
    def __init__(self) -> None:
        self.calls = 0
        self.prompts: list[dict] = []

    def complete_json(self, system_prompt: str, user_prompt: str, *, max_tokens: int = 600) -> LLMResult:
        self.calls += 1
        req = json.loads(user_prompt)
        self.prompts.append(req)
        angle = (req.get("history") or {}).get("suggested_angle") or "gratitude"
        facts = req.get("confirmed_facts") or []
        fact_snip = facts[0][:30] if facts else req["shop"]["name"]
        hook_map = {
            "gratitude": "Grateful For You",
            "behind_the_scenes": "Inside Our Counter",
            "local_pride": "Serving Our Neighborhood",
            "tip": "Quick Daily Tip",
            "customer_first": "Ready For Walk-Ins",
        }
        hook = hook_map.get(angle, f"Fresh Update {self.calls}")
        out = {
            "intent": "new_arrival",
            "mood": "warm",
            "layout_family": ["split_left", "centered_hero", "full_bleed_bottom", "polaroid_card", "minimal_editorial"][self.calls % 5],
            "background_style": "gradient",
            "type_mood": "bold_display",
            "decoration_tags": ["ribbon"],
            "palette_strategy": "analogous",
            "headline": hook,
            "highlight_word": hook.split()[0],
            "subline": f"Fresh items at {req['shop']['name']}",
            "hook": hook,
            "story_line": f"Visit {req['shop']['name']} today — {fact_snip}",
            "detail_chips": ["Fresh Stock", "Walk In"],
            "closing": "Visit Us Today",
            "narrative_angle": angle,
            "badge_text": "FRESH STOCK",
            "language": "en",
            "captions": [
                f"{hook} at {req['shop']['name']}! #LocalShop",
                f"Sharing today's update from {req['shop']['name']}. #LocalShop",
            ],
        }
        return LLMResult(content=json.dumps(out), prompt_tokens=100, completion_tokens=80, total_tokens=180, model="angle-aware")


def _photo_bytes(name: str = "cement_bag.jpg") -> bytes:
    p = Path(__file__).parent / "fixtures" / name
    if p.exists():
        return p.read_bytes()
    im = Image.new("RGB", (900, 900), (140, 140, 140))
    b = io.BytesIO()
    im.save(b, format="JPEG", quality=90)
    return b.getvalue()


def _setup(provider):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    s3 = _InMemoryS3()
    settings = Settings(
        database_url="sqlite://",
        jwt_secret="test-secret-key-min-32-chars-long-1234",
        admin_api_key="test-admin-key",
        r2_bucket_name="postforge-test",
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
    app.dependency_overrides[get_llm_provider] = lambda: provider
    clear_generate_cache()
    return TestClient(app), engine


def _signup_and_photo(client: TestClient, name: str, city: str, email: str) -> tuple[str, str]:
    res = client.post(
        "/api/v1/admin/shops",
        headers={"X-Admin-Secret": get_settings().admin_api_key},
        json={"name": name, "business_type": "retail", "city": city, "owner_email": email},
    )
    acc = client.post(
        "/api/v1/auth/accept-invite",
        json={"invite_code": res.json()["invite_code"], "email": email, "password": "password123"},
    )
    token = acc.json()["access_token"]
    up = client.post(
        "/api/v1/photos",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("p.jpg", _photo_bytes(), "image/jpeg")},
    )
    return token, up.json()["id"]


def test_five_consecutive_posts_rotate_angles_and_hooks_without_repeat():
    provider = _AngleAwareLLM()
    client, engine = _setup(provider)
    try:
        token, photo_id = _signup_and_photo(client, "Sharma Bakery", "Pune", "five@var.test")
        hooks: list[str] = []
        angles: list[str] = []
        for i in range(5):
            r = client.post(
                "/api/v1/posts",
                headers={"Authorization": f"Bearer {token}"},
                json={"photo_id": photo_id, "description": f"Morning batch update {i} ready", "language": "en"},
            )
            assert r.status_code == 201, r.text
            cfg = r.json()["config_json"]
            hooks.append(cfg["hook"])
            angles.append(cfg["narrative_angle"])

        assert len(set(hooks)) == 5
        assert len(set(angles)) == 5

        ideas = client.get("/api/v1/posts/moment-ideas?language=en", headers={"Authorization": f"Bearer {token}"})
        assert ideas.status_code == 200
        assert len(ideas.json()["ideas"]) >= 3
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_same_description_two_shops_produces_different_shop_specific_copy():
    provider = _AngleAwareLLM()
    client, engine = _setup(provider)
    try:
        tok_a, ph_a = _signup_and_photo(client, "Anand Books", "Jaipur", "a@diff.test")
        tok_b, ph_b = _signup_and_photo(client, "Verma Pharmacy", "Indore", "b@diff.test")

        client.post("/api/v1/shop/facts", headers={"Authorization": f"Bearer {tok_a}"}, json={"text": "near Bapu Bazar", "status": "confirmed"})
        client.post("/api/v1/shop/facts", headers={"Authorization": f"Bearer {tok_b}"}, json={"text": "open for walk-ins", "status": "confirmed"})

        ra = client.post("/api/v1/posts", headers={"Authorization": f"Bearer {tok_a}"}, json={"photo_id": ph_a, "description": "Fresh items arrived today", "language": "en"})
        rb = client.post("/api/v1/posts", headers={"Authorization": f"Bearer {tok_b}"}, json={"photo_id": ph_b, "description": "Fresh items arrived today", "language": "en"})
        assert ra.status_code == 201 and rb.status_code == 201
        assert ra.json()["config_json"]["story_line"] != rb.json()["config_json"]["story_line"]
        assert "Anand Books" in ra.json()["config_json"]["story_line"]
        assert "Verma Pharmacy" in rb.json()["config_json"]["story_line"]
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_generate_story_contact_sheet_six_shops():
    tpl = get_template("new_stock")
    shops = [
        ("Gupta Stationery", "stationery_notebook.jpg", "Civil Lines", "Notebooks unpacked today", "Fresh Notebooks In", "Unpacked ruled notebooks at our Civil Lines counter today", ["Civil Lines", "School Ready"]),
        ("Sharma Bakery", "bakery_cake.jpg", "Pune", "Morning oven batch ready", "Warm Oven Batch", "Morning cakes and pastries baked fresh at our Pune counter", ["Fresh Batch", "Oven Warm"]),
        ("Mehta Boutique", "kurti_garment.jpg", "Jaipur", "Cotton kurtis arrived", "New Cotton Kurtis", "Unpacked breathable cotton kurtis at Mehta Boutique today", ["Cotton Edit", "Jaipur Store"]),
        ("Verma Pharmacy", "pharmacy_bottle.jpg", "Indore", "Daily care essentials stocked", "Daily Care Ready", "Everyday wellness bottles organized at Verma Pharmacy today", ["Daily Care", "Walk In"]),
        ("Kiran Electronics", "packaged_electronics.jpg", "Ludhiana", "Audio accessories arrived", "New Audio Gear", "Freshly unboxed audio accessories ready at Kiran Electronics", ["Box Fresh", "In Store"]),
        ("Singh Hardware", "cement_bag.jpg", "Jalandhar", "Fresh bags unloaded", "Fresh Stock Unloaded", "Morning bags stacked and ready for pickup at Singh Hardware", ["Ready Pickup", "Local Yard"]),
    ]
    amounts = ["minimal", "normal", "story"]
    cell_w, cell_h, pad, hdr = 360, 360, 18, 48
    sheet = Image.new("RGB", (pad + len(amounts) * (cell_w + pad), hdr + pad + len(shops) * (cell_h + pad)), (244, 244, 246))
    draw = ImageDraw.Draw(sheet)
    for c, amt in enumerate(amounts):
        draw.text((pad + c * (cell_w + pad) + 10, 14), f"TEXT AMOUNT: {amt.upper()}", fill=(17, 24, 39))

    for r, (sname, fname, city, req, hook, story_line, chips) in enumerate(shops):
        brand = BrandSpec(
            shop_name=sname,
            primary_color="#1E3A8A",
            secondary_color="#F59E0B",
            accent_color="#F59E0B",
            on_primary="#FFFFFF",
            on_secondary="#111827",
            background_color="#F8FAFC",
            font_choice="Poppins",
            phone="9876543210",
            address=city,
        )
        photo = _photo_bytes(fname)
        allowed = f"{req} {sname} {city} {story_line} {' '.join(chips)}"
        for c, amt in enumerate(amounts):
            cfg = RenderConfig(
                schema_version=4,
                template_id=tpl.slug,
                photo=PhotoConfig(zone="photo_main", fit="cover"),
                hook=hook,
                story_line=story_line,
                detail_chips=chips,
                closing=f"Visit {sname}",
                text_amount=amt,  # type: ignore[arg-type]
                style_level="simple" if amt == "story" else "designed",
                recipe=RecipeSpec(layout_family="split_left" if r % 2 else "full_bleed_bottom", palette_strategy="photo_only", seed=r + 1),
            )
            validate_grounded_copy(cfg, None, allowed)
            res = render(cfg, tpl, brand, photo, quality="preview", aspect="1:1")
            with Image.open(io.BytesIO(res.image_bytes)) as im:
                thumb = im.convert("RGB").resize((cell_w, cell_h), Image.Resampling.LANCZOS)
            sheet.paste(thumb, (pad + c * (cell_w + pad), hdr + pad + r * (cell_h + pad)))

    out_path = Path(__file__).resolve().parents[2] / "docs" / "samples" / "story_contact_sheet.png"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")
    assert out_path.exists() and out_path.stat().st_size > 10000
