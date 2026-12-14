import re

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base, BrandProfile, Shop
from app.services.post_generation import GENERATE_SYSTEM_PROMPT, build_deterministic_fallback


def test_generic_shop_profile_fields_and_neutral_fallback():
    assert not re.search(r"\bcement\b", GENERATE_SYSTEM_PROMPT.lower())
    assert not re.search(r"\bsteel\b", GENERATE_SYSTEM_PROMPT.lower())

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    with Session() as db:
        shop = Shop(
            name="Mithai & Bakery",
            what_we_sell="Fresh cakes, pastries, and festive sweets",
            city="Ludhiana",
            tone="playful",
            phone="9876543210",
        )
        db.add(shop)
        db.flush()
        brand = BrandProfile(
            shop_id=shop.id,
            what_we_sell=shop.what_we_sell,
            city=shop.city,
            tone="playful",
            phone="9876543210",
        )
        db.add(brand)
        db.commit()

        for lang in ("en", "hi", "pa", "hinglish"):
            fb = build_deterministic_fallback(shop, brand, "new_stock", "Fresh items ready today", lang)  # type: ignore[arg-type]
            combined = " ".join(
                p for p in (fb.config.headline, fb.config.subline, fb.config.badge_text, fb.config.cta) if p
            ).lower()
            for banned in ("cement", "steel", "bakery", "cake", "0", "1", "2", "3", "4", "5", "6", "7", "8", "9"):
                assert banned not in combined, f"Fallback leaked '{banned}' in {lang}: {combined}"
