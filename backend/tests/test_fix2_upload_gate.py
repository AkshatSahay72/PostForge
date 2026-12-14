import io
import random
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.renderer.image_utils import PhotoQualityError, validate_photo_quality

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _make_terminal_screenshot() -> Image.Image:
    """Dark background + dense monospace-like small colored text lines."""
    img = Image.new("RGB", (1000, 900), (10, 14, 20))
    d = ImageDraw.Draw(img)
    for row in range(25, 860, 18):
        line_len = 620 if row < 650 else 480
        color = (230, 195, 75) if row < 600 else (140, 190, 220)
        for col in range(20, line_len, 10):
            if (col + row) % 3 != 0:
                d.rectangle([(col, row), (col + 7, row + 11)], fill=color)
    return img


def _make_phone_ui_screenshot() -> Image.Image:
    """Flat light UI background + header bar + button blocks."""
    img = Image.new("RGB", (1080, 1920), (248, 250, 252))
    d = ImageDraw.Draw(img)
    d.rectangle([(0, 0), (1080, 160)], fill=(30, 58, 138))
    d.rounded_rectangle([(40, 220), (1040, 420)], radius=20, fill=(255, 255, 255), outline=(226, 232, 240))
    d.rounded_rectangle([(40, 460), (1040, 580)], radius=16, fill=(30, 58, 138))
    return img


def test_terminal_and_phone_ui_screenshots_rejected() -> None:
    with pytest.raises(PhotoQualityError, match="screenshot"):
        validate_photo_quality(_make_terminal_screenshot())

    with pytest.raises(PhotoQualityError, match="screenshot"):
        validate_photo_quality(_make_phone_ui_screenshot())


def test_whatsapp_sized_real_photo_accepted_as_low_confidence() -> None:
    rng = random.Random(99)
    img = Image.new("RGB", (728, 900), (150, 145, 140))
    d = ImageDraw.Draw(img)
    for y in range(0, 900, 14):
        for x in range(0, 728, 14):
            c = rng.randint(50, 220)
            d.rectangle([(x, y), (x + 12, y + 12)], fill=(c, (c + 35) % 255, (c + 75) % 255))
    res = validate_photo_quality(img)
    assert res.status == "low_confidence"


def test_real_product_fixtures_pass() -> None:
    for fname in ("cement_bag.jpg", "tmt_bars.jpg", "generic_product.jpg"):
        with Image.open(FIXTURES_DIR / fname) as img:
            res = validate_photo_quality(img)
            assert res.status == "ok"
