import io
import random

import pytest
from PIL import Image, ImageDraw, ImageFilter

from app.renderer.image_utils import PhotoQualityError, preprocess_photo_pipeline
from app.services.bg_removal import validate_cutout


def _textured_photo(w: int = 960, h: int = 960) -> bytes:
    rng = random.Random(7)
    img = Image.new("RGB", (w, h), (130, 135, 140))
    d = ImageDraw.Draw(img)
    for y in range(0, h, 16):
        for x in range(0, w, 16):
            c = rng.randint(40, 225)
            d.rectangle([(x, y), (x + 13, y + 13)], fill=(c, (c + 40) % 255, (c + 85) % 255))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def test_quality_gate_rejects_small_image() -> None:
    raw = _textured_photo(300, 300)
    with pytest.raises(PhotoQualityError, match="400px"):
        preprocess_photo_pipeline(raw, enforce_quality_gate=True)


def test_quality_gate_rejects_screenshot_flat_ui() -> None:
    img = Image.new("RGB", (1080, 1920), (245, 246, 248))
    d = ImageDraw.Draw(img)
    d.rectangle([(40, 120), (1040, 260)], fill=(30, 58, 138))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    with pytest.raises(PhotoQualityError, match="screenshot"):
        preprocess_photo_pipeline(buf.getvalue(), enforce_quality_gate=True)


def test_quality_gate_rejects_blurry_photo() -> None:
    with Image.open(io.BytesIO(_textured_photo(960, 960))) as img:
        blurred = img.filter(ImageFilter.GaussianBlur(radius=18))
        buf = io.BytesIO()
        blurred.save(buf, format="JPEG")
    with pytest.raises(PhotoQualityError, match="blurry"):
        preprocess_photo_pipeline(buf.getvalue(), enforce_quality_gate=True)


def test_pipeline_accepts_good_photo_and_returns_original_and_enhanced() -> None:
    raw = _textured_photo(1000, 1000)
    orig, enhanced, w, h, ctype = preprocess_photo_pipeline(raw, enforce_quality_gate=True)
    assert (w, h, ctype) == (1000, 1000, "image/jpeg")
    assert len(orig) > 10_000
    assert len(enhanced) > 10_000
    assert orig != enhanced


def test_cutout_validation_rules() -> None:
    # 1. Valid centered product cutout (~35% foreground, no edge touches)
    good = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
    ImageDraw.Draw(good).rounded_rectangle([(60, 50), (240, 250)], radius=20, fill=(200, 120, 40, 255))
    b1 = io.BytesIO()
    good.save(b1, format="PNG")
    assert validate_cutout(b1.getvalue()) is True

    # 2. Too small (< 8% foreground)
    tiny = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
    ImageDraw.Draw(tiny).rectangle([(140, 140), (165, 165)], fill=(200, 120, 40, 255))
    b2 = io.BytesIO()
    tiny.save(b2, format="PNG")
    assert validate_cutout(b2.getvalue()) is False

    # 3. Touches all 4 edges heavily
    full = Image.new("RGBA", (300, 300), (200, 120, 40, 255))
    b3 = io.BytesIO()
    full.save(b3, format="PNG")
    assert validate_cutout(b3.getvalue()) is False
