import io
import statistics
from dataclasses import dataclass

from PIL import Image, ImageEnhance, ImageFilter, ImageOps, ImageStat


class PhotoQualityError(ValueError):
    """Raised when an uploaded photo fails the quality gate with a coaching message."""


@dataclass(frozen=True)
class QualityCheckResult:
    status: str  # "ok" | "low_confidence"
    warning: str | None = None


def validate_photo_quality(img: Image.Image) -> QualityCheckResult:
    """Reject tiny (<400px), screenshot/terminal UI, and heavily blurred photos.

    Borderline resolution (400-799px) or borderline sharpness returns low_confidence
    instead of wrongly rejecting real phone/WhatsApp photos.
    """
    w, h = img.size
    short_side = min(w, h)
    if short_side < 400:
        raise PhotoQualityError(
            f"Photo resolution is too small ({w}x{h}; minimum 400px on the shortest side). "
            "Take the photo closer or at higher camera quality."
        )

    probe = img.copy()
    probe.thumbnail((400, 400), Image.Resampling.BILINEAR)
    rgb = probe.convert("RGB")
    gray = rgb.convert("L")
    hsv = rgb.convert("HSV")

    px = list(rgb.getdata())
    pw, ph = rgb.size
    identical_neighbors = 0
    total_pairs = max(1, len(px) - pw)
    for i in range(0, len(px) - 1, 2):
        if px[i] == px[i + 1]:
            identical_neighbors += 1
    flat_ratio = (identical_neighbors * 2) / total_pairs

    gray_vals = list(gray.getdata())
    dark_ratio = sum(1 for v in gray_vals if v < 40) / max(1, len(gray_vals))
    bright_flat_ratio = sum(1 for v in gray_vals if v > 238) / max(1, len(gray_vals))

    edges = gray.filter(ImageFilter.FIND_EDGES)
    edge_vals = list(edges.getdata())
    sharp_edge_ratio = sum(1 for e in edge_vals if e > 70) / max(1, len(edge_vals))

    sat_mean = ImageStat.Stat(hsv).mean[1]
    mean_stddev = sum(ImageStat.Stat(rgb).stddev) / 3.0

    # Terminal screenshot: dark flat background + dense high-frequency text edges
    is_terminal_screenshot = (
        (dark_ratio > 0.45 and flat_ratio > 0.45 and sharp_edge_ratio > 0.08)
        or (dark_ratio > 0.68 and sharp_edge_ratio > 0.05)
    )
    # UI screenshot: large flat regions or monochrome/bimodal UI blocks
    is_ui_screenshot = (
        mean_stddev < 8.0
        or flat_ratio > 0.78
        or (bright_flat_ratio > 0.65 and flat_ratio > 0.72)
    )
    if is_terminal_screenshot or is_ui_screenshot:
        raise PhotoQualityError(
            "This looks like a screenshot or graphic rather than a real product photo. "
            "Take the photo near a window with the product centered."
        )

    # Heavy blur heuristic via 3x3 Laplacian variance
    laplacian_kernel = ImageFilter.Kernel(
        size=(3, 3),
        kernel=(0, 1, 0, 1, -4, 1, 0, 1, 0),
        scale=1,
        offset=128,
    )
    lap = gray.filter(laplacian_kernel)
    lap_vals = list(lap.getdata())
    sampled = [v - 128 for v in lap_vals[::2]]
    lap_var = statistics.pvariance(sampled) if len(sampled) > 1 else 0.0
    if lap_var < 12.0:
        raise PhotoQualityError(
            "Photo looks too blurry. Hold your phone steady and take the photo near a window with the product centered."
        )

    if short_side < 800:
        return QualityCheckResult(
            status="low_confidence",
            warning="Photo resolution is below 800px; accepted, though a closer photo will look even sharper.",
        )
    if lap_var < 20.0:
        return QualityCheckResult(
            status="low_confidence",
            warning="Photo looks slightly soft; accepted.",
        )
    return QualityCheckResult(status="ok")


def auto_enhance_photo(img: Image.Image) -> Image.Image:
    """Apply subtle Pillow-only enhancements for richer product lighting."""
    enhanced = ImageOps.autocontrast(img, cutoff=1)
    enhanced = ImageEnhance.Contrast(enhanced).enhance(1.08)
    enhanced = ImageEnhance.Color(enhanced).enhance(1.10)
    enhanced = enhanced.filter(ImageFilter.UnsharpMask(radius=1.2, percent=70, threshold=3))
    return enhanced


def _to_rgb_flattened(img: Image.Image) -> Image.Image:
    if img.mode == "RGBA":
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[3])
        return bg
    if img.mode != "RGB":
        return img.convert("RGB")
    return img


def preprocess_photo_pipeline(
    raw_bytes: bytes,
    *,
    max_long_edge: int = 2000,
    max_upload_bytes: int = 10 * 1024 * 1024,
    enforce_quality_gate: bool = True,
) -> tuple[bytes, bytes, int, int, str]:
    """Validate, orient, resize (<=2000px), strip EXIF, and auto-enhance.

    Returns (original_clean_bytes, enhanced_bytes, width, height, content_type).
    """
    if len(raw_bytes) > max_upload_bytes:
        raise ValueError(f"Uploaded file exceeds max size of {max_upload_bytes} bytes")

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = _to_rgb_flattened(ImageOps.exif_transpose(img))
            if enforce_quality_gate:
                validate_photo_quality(img)

            w, h = img.size
            long_edge = max(w, h)
            if long_edge > max_long_edge:
                scale = max_long_edge / long_edge
                new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
                img = img.resize(new_size, Image.Resampling.LANCZOS)

            orig_buf = io.BytesIO()
            img.save(orig_buf, format="JPEG", quality=92, optimize=True)

            enhanced = auto_enhance_photo(img)
            enh_buf = io.BytesIO()
            enhanced.save(enh_buf, format="JPEG", quality=92, optimize=True)

            return orig_buf.getvalue(), enh_buf.getvalue(), img.width, img.height, "image/jpeg"
    except PhotoQualityError:
        raise
    except Exception as exc:
        if isinstance(exc, ValueError):
            raise
        raise ValueError("Invalid or unsupported image file") from exc


def preprocess_uploaded_photo(
    raw_bytes: bytes,
    *,
    max_long_edge: int = 2000,
    max_upload_bytes: int = 10 * 1024 * 1024,
) -> tuple[bytes, int, int, str]:
    """Backward-compatible wrapper returning (processed_bytes, width, height, content_type)."""
    _, enhanced_bytes, w, h, ctype = preprocess_photo_pipeline(
        raw_bytes,
        max_long_edge=max_long_edge,
        max_upload_bytes=max_upload_bytes,
        enforce_quality_gate=False,
    )
    return enhanced_bytes, w, h, ctype
