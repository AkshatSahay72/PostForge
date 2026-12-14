import hashlib
import json
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.shop_memory import ShopFact, ShopMemory
from app.repositories.base import TenantRepository

NARRATIVE_ANGLES: tuple[str, ...] = (
    "gratitude",
    "behind_the_scenes",
    "local_pride",
    "tip",
    "customer_first",
)


def get_or_create_shop_memory(db: Session, shop_id: uuid.UUID) -> ShopMemory:
    repo = TenantRepository(db, ShopMemory, shop_id)
    mem = db.execute(repo._base_stmt()).scalar_one_or_none()
    if mem is None:
        mem = ShopMemory(
            shop_id=shop_id,
            recent_topics=[],
            recent_products=[],
            last_hooks=[],
            last_openings=[],
            narrative_angles_used=[],
            last_post_date=None,
            facts_version=1,
            updated_at_ts=datetime.now(timezone.utc),
        )
        db.add(mem)
        db.flush()
    return mem


def _bump_facts_version(db: Session, shop_id: uuid.UUID) -> None:
    mem = get_or_create_shop_memory(db, shop_id)
    mem.facts_version = int(mem.facts_version or 1) + 1
    mem.updated_at_ts = datetime.now(timezone.utc)


def list_shop_facts(
    db: Session,
    shop_id: uuid.UUID,
    *,
    status: str | None = None,
) -> list[ShopFact]:
    repo = TenantRepository(db, ShopFact, shop_id)
    stmt = repo._base_stmt()
    if status is not None:
        stmt = stmt.where(ShopFact.status == status)
    stmt = stmt.order_by(ShopFact.created_at.desc())
    return list(db.execute(stmt).scalars().all())


def get_confirmed_facts(db: Session, shop_id: uuid.UUID) -> list[ShopFact]:
    """Return ONLY confirmed shop facts (suggested/rejected facts are never used in generation)."""
    return list_shop_facts(db, shop_id, status="confirmed")


def add_shop_fact(
    db: Session,
    shop_id: uuid.UUID,
    text: str,
    *,
    category: str = "general",
    source: str = "owner_edit",
    status: str = "confirmed",
) -> ShopFact:
    cleaned = " ".join(text.strip().split())[:240]
    if not cleaned:
        raise ValueError("Fact text cannot be empty")
    existing = list_shop_facts(db, shop_id)
    for f in existing:
        if f.text.strip().lower() == cleaned.lower():
            if status == "confirmed" and f.status != "confirmed":
                f.status = "confirmed"
                if f.source == "suggested_confirmed" or source == "onboarding":
                    f.source = source
                _bump_facts_version(db, shop_id)
                db.commit()
                db.refresh(f)
            return f

    fact = ShopFact(
        shop_id=shop_id,
        text=cleaned,
        category=category[:48],
        source=source[:32],
        status=status[:24],
    )
    db.add(fact)
    _bump_facts_version(db, shop_id)
    db.commit()
    db.refresh(fact)
    return fact


def update_shop_fact(
    db: Session,
    shop_id: uuid.UUID,
    fact_id: uuid.UUID,
    *,
    text: str | None = None,
    status: str | None = None,
    category: str | None = None,
) -> ShopFact | None:
    repo = TenantRepository(db, ShopFact, shop_id)
    fact = repo.get(fact_id)
    if fact is None:
        return None
    if text is not None:
        cleaned = " ".join(text.strip().split())[:240]
        if not cleaned:
            raise ValueError("Fact text cannot be empty")
        fact.text = cleaned
    if category is not None:
        fact.category = category[:48]
    if status is not None and status in ("confirmed", "suggested", "rejected"):
        if status == "confirmed" and fact.status == "suggested":
            fact.source = "suggested_confirmed"
        fact.status = status
    _bump_facts_version(db, shop_id)
    db.commit()
    db.refresh(fact)
    return fact


def delete_shop_fact(db: Session, shop_id: uuid.UUID, fact_id: uuid.UUID) -> bool:
    repo = TenantRepository(db, ShopFact, shop_id)
    deleted = repo.delete(fact_id)
    if deleted:
        _bump_facts_version(db, shop_id)
        db.commit()
    return deleted


def pick_next_narrative_angle(memory: ShopMemory) -> str:
    """Choose the next narrative angle deterministically from the 5-angle rotation."""
    used = list(memory.narrative_angles_used or [])
    for angle in NARRATIVE_ANGLES:
        if angle not in used[-4:]:
            return angle
    # Rotate past the oldest
    last = used[-1] if used else NARRATIVE_ANGLES[-1]
    idx = NARRATIVE_ANGLES.index(last) if last in NARRATIVE_ANGLES else -1
    return NARRATIVE_ANGLES[(idx + 1) % len(NARRATIVE_ANGLES)]


def _push_unique_ring(items: list[str], value: str | None, limit: int = 5) -> list[str]:
    cleaned = " ".join((value or "").strip().split())[:80]
    if not cleaned:
        return list(items)[-limit:]
    out = [x for x in items if x.lower() != cleaned.lower()]
    out.append(cleaned)
    return out[-limit:]


def update_shop_memory_from_post(
    db: Session,
    shop_id: uuid.UUID,
    *,
    topic: str | None = None,
    hook: str | None = None,
    opening: str | None = None,
    product_hint: str | None = None,
    narrative_angle: str | None = None,
    post_date: date | None = None,
) -> ShopMemory:
    """Update rolling compact summary from a saved/shared post (no LLM call)."""
    mem = get_or_create_shop_memory(db, shop_id)
    mem.recent_topics = _push_unique_ring(list(mem.recent_topics or []), topic, limit=5)
    mem.recent_products = _push_unique_ring(list(mem.recent_products or []), product_hint, limit=5)
    mem.last_hooks = _push_unique_ring(list(mem.last_hooks or []), hook, limit=5)
    mem.last_openings = _push_unique_ring(list(mem.last_openings or []), opening, limit=5)
    if narrative_angle:
        angles = list(mem.narrative_angles_used or [])
        angles.append(narrative_angle)
        mem.narrative_angles_used = angles[-5:]
    mem.last_post_date = post_date or datetime.now(timezone.utc).date()
    mem.updated_at_ts = datetime.now(timezone.utc)
    db.flush()
    return mem


def build_compact_history_summary(db: Session, shop_id: uuid.UUID) -> dict:
    """Build a compact (<250 tokens) history summary + hash + suggested angle for prompts/cache."""
    mem = get_or_create_shop_memory(db, shop_id)
    today = datetime.now(timezone.utc).date()
    days_since = (today - mem.last_post_date).days if mem.last_post_date else None
    suggested_angle = pick_next_narrative_angle(mem)

    compact = {
        "recent_topics": [t[:48] for t in list(mem.recent_topics or [])[-4:]],
        "recent_products": [p[:40] for p in list(mem.recent_products or [])[-4:]],
        "avoid_hooks": [h[:48] for h in list(mem.last_hooks or [])[-5:]],
        "days_since_last_post": days_since,
        "suggested_angle": suggested_angle,
    }
    # Trim if serialized payload is close to 250 tokens (~850 chars)
    serialized = json.dumps(compact, ensure_ascii=False)
    if len(serialized) > 850:
        compact["recent_topics"] = compact["recent_topics"][-2:]
        compact["avoid_hooks"] = compact["avoid_hooks"][-3:]
        serialized = json.dumps(compact, ensure_ascii=False)

    summary_hash = hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:12]
    return {
        **compact,
        "facts_version": int(mem.facts_version or 1),
        "summary_hash": summary_hash,
    }
