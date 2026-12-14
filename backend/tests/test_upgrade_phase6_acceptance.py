import hashlib
import io
from pathlib import Path

from PIL import Image

from app.renderer.engine import render
from app.renderer.image_utils import validate_photo_quality
from app.renderer.schemas import BrandSpec, RenderConfig
from app.renderer.templates import get_template

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
SAMPLES_DIR = Path(__file__).resolve().parents[1] / "assets" / "samples"


def _brand() -> BrandSpec:
    return BrandSpec(
        shop_name="Gill Cement & Steel Store",
        primary_color="#1E3A8A",
        secondary_color="#F59E0B",
        accent_color="#10B981",
        font_choice="Poppins",
        phone="98765-43210",
        address="GT Road, Khanna",
    )


def test_fixtures_pass_photo_quality_gate() -> None:
    for fname in ("cement_bag.jpg", "tmt_bars.jpg", "generic_product.jpg"):
        path = FIXTURES_DIR / fname
        assert path.exists()
        with Image.open(path) as img:
            validate_photo_quality(img)


def test_deterministic_golden_hashes_all_templates_and_aspects() -> None:
    photo = (FIXTURES_DIR / "cement_bag.jpg").read_bytes()
    logo = (SAMPLES_DIR / "shop_logo.png").read_bytes()
    brand = _brand()

    configs = {
        "new_stock": RenderConfig(
            template_id="new_stock",
            headline="Naya Stock Aa Gaya!",
            highlight_word="Naya",
            subline="Best quality cement, best rate",
            badge_text="NEW STOCK",
            cta="Call Now",
            language="hinglish",
        ),
        "offer": RenderConfig(
            template_id="offer",
            headline="Mega Festive Offer!",
            highlight_word="Offer!",
            subline="Bulk & retail orders open today",
            badge_text="LIMITED OFFER",
            price="20% OFF",
            cta="Visit Store",
            language="en",
        ),
        "announcement": RenderConfig(
            template_id="announcement",
            headline="Open All 7 Days!",
            highlight_word="Open",
            subline="Fast same-day delivery across Punjab",
            badge_text="STORE UPDATE",
            cta="Call Today",
            language="en",
        ),
    }

    for tpl_id, cfg in configs.items():
        tpl = get_template(tpl_id)
        for aspect in ("1:1", "4:5"):
            r1 = render(cfg, tpl, brand, photo, quality="final", logo_bytes=logo, aspect=aspect)
            r2 = render(cfg, tpl, brand, photo, quality="final", logo_bytes=logo, aspect=aspect)
            assert hashlib.sha256(r1.image_bytes).hexdigest() == hashlib.sha256(r2.image_bytes).hexdigest()
            expected_size = (1080, 1080) if aspect == "1:1" else (1080, 1350)
            assert (r1.width, r1.height) == expected_size
            bad_warnings = [w for w in r1.warnings if w.code in ("collision", "text_overflow")]
            assert bad_warnings == []


def test_devanagari_and_gurmukhi_v2_render_cleanly() -> None:
    photo = (FIXTURES_DIR / "tmt_bars.jpg").read_bytes()
    brand = _brand()

    hi_cfg = RenderConfig(
        template_id="new_stock",
        headline="ताज़ा सरिया स्टॉक आ गया!",
        highlight_word="ताज़ा",
        subline="थोक और खुदरा बिक्री - सही दाम",
        badge_text="नया स्टॉक",
        cta="संपर्क करें",
        language="hi",
    )
    pa_cfg = RenderConfig(
        template_id="new_stock",
        headline="ਨਵਾਂ ਸਰੀਆ ਸਟਾਕ ਆ ਗਿਆ!",
        highlight_word="ਨਵਾਂ",
        subline="ਵਧੀਆ ਕੁਆਲਿਟੀ ਤੇ ਸਹੀ ਰੇਟ",
        badge_text="ਨਵਾਂ ਸਟਾਕ",
        cta="ਹੁਣੇ ਕਾਲ ਕਰੋ",
        language="pa",
    )

    for cfg in (hi_cfg, pa_cfg):
        res = render(cfg, get_template("new_stock"), brand, photo, quality="final")
        assert (res.width, res.height) == (1080, 1080)
        assert not any(w.code in ("collision", "text_overflow") for w in res.warnings)
