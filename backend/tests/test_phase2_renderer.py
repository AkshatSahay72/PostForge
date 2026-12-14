import io
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image

from app.renderer.colors import compute_on_color, contrast_ratio, ensure_wcag_aa, resolve_palette
from app.renderer.engine import render
from app.renderer.image_utils import preprocess_uploaded_photo
from app.renderer.schemas import BrandSpec, RenderConfig, TemplateSpec, ZoneSpec
from app.renderer.templates import STARTER_TEMPLATES, get_template

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "assets" / "samples"


def _solid_photo_bytes(width: int = 1200, height: int = 900, color: tuple[int, int, int] = (40, 60, 90)) -> bytes:
    img = Image.new("RGB", (width, height), color)
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def test_config_ignores_raw_coordinates() -> None:
    raw = {
        "template_id": "new_stock_v1",
        "x": 999,
        "width": 500,
        "photo": {"zone": "photo_main", "fit": "cover", "focus": {"x": 0.5, "y": 0.5}, "x": 10, "y": 20},
        "texts": [
            {"zone": "headline", "text": "HELLO", "size": "large", "language": "en", "x": 0.1, "y": 0.2, "width": 0.8, "height": 0.3}
        ],
        "style": {"overlay": "gradient_bottom", "color_scheme": "default", "width": 100},
    }
    cfg = RenderConfig.model_validate(raw)
    dumped = cfg.model_dump()
    assert "x" not in dumped
    assert "width" not in dumped
    assert "x" not in dumped["photo"]
    assert "x" not in dumped["texts"][0]
    assert "width" not in dumped["style"]


def test_wcag_contrast_and_on_colors() -> None:
    assert compute_on_color("#1E3A8A") == "#FFFFFF"
    assert compute_on_color("#F59E0B") == "#111827"

    brand = BrandSpec(primary_color="#1E3A8A", secondary_color="#F59E0B", accent_color="#10B981")
    palette = resolve_palette(brand)
    assert contrast_ratio(palette["on_primary"], palette["primary"]) >= 4.5
    assert contrast_ratio(palette["on_secondary"], palette["secondary"]) >= 4.5

    # Low contrast yellow on white should switch to dark text
    chosen, switched, ratio = ensure_wcag_aa("#FACC15", (255, 255, 255), palette, large_text=False)
    assert switched is True
    assert chosen == "#111827"
    assert ratio >= 4.5


def test_autofit_warns_on_unreadable_overflow() -> None:
    brand = BrandSpec()
    template = get_template("offer_banner_v1")
    huge_text = " ".join(["CEMENT"] * 120)
    cfg = RenderConfig(
        template_id="offer_banner_v1",
        texts=[{"zone": "badge", "text": huge_text, "size": "medium", "language": "en"}],
    )
    res = render(cfg, template, brand, _solid_photo_bytes(), quality="final")
    codes = [w.code for w in res.warnings]
    assert "text_overflow" in codes


def test_collision_focus_region_triggers_fallback_zone() -> None:
    brand = BrandSpec()
    template = TemplateSpec(
        slug="overlay_test",
        name="Overlay Test",
        zones={
            "photo_main": ZoneSpec(name="photo_main", kind="photo", x=0.0, y=0.0, width=1.0, height=1.0),
            "headline": ZoneSpec(
                name="headline",
                kind="text",
                x=0.055,
                y=0.64,
                width=0.89,
                height=0.14,
                fallback_zone="headline_top",
                overlaps_photo=True,
            ),
            "headline_top": ZoneSpec(
                name="headline_top",
                kind="text",
                x=0.055,
                y=0.12,
                width=0.89,
                height=0.14,
                overlaps_photo=True,
            ),
        },
    )
    cfg = RenderConfig(
        template_id="overlay_test",
        photo={"zone": "photo_main", "fit": "cover", "focus": {"x": 0.5, "y": 0.70}},
        texts=[{"zone": "headline", "text": "NEW STOCK ARRIVED", "size": "large", "language": "en"}],
        style={"overlay": "gradient_bottom", "color_scheme": "default"},
    )
    res = render(cfg, template, brand, _solid_photo_bytes(), quality="final")
    codes = [w.code for w in res.warnings]
    assert "fallback_zone_used" in codes


def test_contrast_protection_on_bright_photo_with_no_overlay() -> None:
    brand = BrandSpec(primary_color="#1E3A8A", secondary_color="#F59E0B")
    template = TemplateSpec(
        slug="bright_test",
        name="Bright Test",
        zones={
            "photo_main": ZoneSpec(name="photo_main", kind="photo", x=0.0, y=0.0, width=1.0, height=1.0),
            "headline": ZoneSpec(
                name="headline",
                kind="text",
                x=0.055,
                y=0.64,
                width=0.89,
                height=0.14,
                color_role="on_primary",
                overlaps_photo=True,
            ),
        },
    )
    bright_photo = _solid_photo_bytes(color=(250, 250, 250))
    cfg = RenderConfig(
        template_id="bright_test",
        texts=[{"zone": "headline", "text": "ULTRA CEMENT", "size": "large", "language": "en"}],
        style={"overlay": "none", "color_scheme": "default"},
    )
    res = render(cfg, template, brand, bright_photo, quality="final")
    codes = [w.code for w in res.warnings]
    assert "contrast_color_switched" in codes or "contrast_band_added" in codes


def test_quality_and_aspect_dimensions() -> None:
    brand = BrandSpec()
    template = get_template("product_showcase_v1")
    cfg = RenderConfig(
        template_id="product_showcase_v1",
        texts=[{"zone": "headline", "text": "STEEL RODS", "size": "large", "language": "en"}],
    )
    photo = _solid_photo_bytes()

    p1 = render(cfg, template, brand, photo, quality="preview", aspect="1:1")
    assert (p1.width, p1.height, p1.mime_type) == (540, 540, "image/jpeg")

    p2 = render(cfg, template, brand, photo, quality="preview", aspect="4:5")
    assert (p2.width, p2.height, p2.mime_type) == (540, 675, "image/jpeg")

    f1 = render(cfg, template, brand, photo, quality="final", aspect="1:1")
    assert (f1.width, f1.height, f1.mime_type) == (1080, 1080, "image/png")

    f2 = render(cfg, template, brand, photo, quality="final", aspect="4:5")
    assert (f2.width, f2.height, f2.mime_type) == (1080, 1350, "image/png")


def test_sample_templates_en_hi_pa_render_cleanly() -> None:
    brand = BrandSpec.model_validate_json((SAMPLES_DIR / "brand_punjab.json").read_text(encoding="utf-8"))
    photo = (SAMPLES_DIR / "cement_bags.jpg").read_bytes()
    logo = (SAMPLES_DIR / "shop_logo.png").read_bytes()

    assert set(STARTER_TEMPLATES.keys()) == {"new_stock", "offer", "announcement"}
    assert get_template("new_stock_v1").slug == "new_stock"

    for sample_name in ("sample_en.json", "sample_hi.json", "sample_pa.json"):
        cfg = RenderConfig.model_validate_json((SAMPLES_DIR / sample_name).read_text(encoding="utf-8"))
        tpl = get_template(cfg.template_id)
        res = render(cfg, tpl, brand, photo, quality="final", logo_bytes=logo)
        assert res.width == 1080
        assert res.height == 1080
        assert len(res.image_bytes) > 10_000
        # Verify valid PNG output
        with Image.open(io.BytesIO(res.image_bytes)) as out_img:
            assert out_img.size == (1080, 1080)


def test_preprocess_uploaded_photo_resizes_and_strips_exif() -> None:
    large = Image.new("RGB", (3200, 2400), (100, 120, 140))
    exif = Image.Exif()
    exif[274] = 1  # Orientation tag
    buf = io.BytesIO()
    large.save(buf, format="JPEG", exif=exif.tobytes())

    processed, w, h, ctype = preprocess_uploaded_photo(buf.getvalue())
    assert ctype == "image/jpeg"
    assert max(w, h) == 2000
    assert (w, h) == (2000, 1500)
    with Image.open(io.BytesIO(processed)) as cleaned:
        assert len(cleaned.getexif()) == 0


def test_cli_renders_to_file(tmp_path: Path) -> None:
    out_file = tmp_path / "post_pa.png"
    cmd = [
        sys.executable,
        "-m",
        "app.renderer.cli",
        "--config",
        str(SAMPLES_DIR / "sample_pa.json"),
        "--photo",
        str(SAMPLES_DIR / "cement_bags.jpg"),
        "--brand",
        str(SAMPLES_DIR / "brand_punjab.json"),
        "--logo",
        str(SAMPLES_DIR / "shop_logo.png"),
        "--out",
        str(out_file),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    assert "Rendered 1080x1080" in proc.stdout
    assert out_file.exists() and out_file.stat().st_size > 10_000
