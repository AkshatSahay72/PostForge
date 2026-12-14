from app.models import Photo, Shop
from app.renderer.schemas import PhotoProfile


def test_photo_profile_schema_defaults_and_validation() -> None:
    prof = PhotoProfile(
        subject_bbox={"x": 0.2, "y": 0.15, "w": 0.6, "h": 0.7},
        focus_point={"x": 0.5, "y": 0.45},
        subject_size_pct=0.42,
        orientation="portrait",
        dominant_colors_subject=["#1E3A8A", "#D97706"],
        dominant_colors_background=["#E2E8F0"],
        empty_regions={"left": 0.7, "right": 0.6, "top": 0.3, "bottom": 0.8},
        category_guess="cement bag",
        confidence=0.84,
        visible_text=["ACC", "50KG"],
        cutout_available=True,
        cutout_quality={"foreground_pct": 0.42, "edges_touched": 1, "smoothness": 0.9, "accepted": True},
    )
    assert prof.schema_version == 1
    assert prof.category_guess == "cement bag"
    assert prof.cutout_quality.accepted is True


def test_old_photo_with_null_profile_still_works(db_session) -> None:
    shop = Shop(name="Legacy Shop")
    db_session.add(shop)
    db_session.flush()

    old_photo = Photo(
        shop_id=shop.id,
        storage_key="shops/old/photos/1.jpg",
        width=1000,
        height=1000,
        photo_profile=None,
    )
    db_session.add(old_photo)
    db_session.commit()
    db_session.refresh(old_photo)
    assert old_photo.photo_profile is None
