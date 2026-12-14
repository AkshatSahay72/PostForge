import concurrent.futures
import io
import logging
from typing import Any

from PIL import Image, ImageFilter

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_REMBG_SESSION: Any = None


def _get_rembg_session(model_name: str) -> Any:
    global _REMBG_SESSION
    if _REMBG_SESSION is None:
        from rembg import new_session  # type: ignore[import-not-found]

        _REMBG_SESSION = new_session(model_name)
    return _REMBG_SESSION


def validate_cutout(cutout_bytes: bytes) -> bool:
    """Validate that a background-removed PNG cutout is clean and usable.

    Rejects cutouts that are:
    - Too small (< 8% foreground) or essentially unremoved (> 96% foreground)
    - Touching 3+ frame edges heavily (> 35% of edge pixels opaque)
    - Overly ragged / noisy
    """
    try:
        with Image.open(io.BytesIO(cutout_bytes)) as img:
            rgba = img.convert("RGBA")
            rgba.thumbnail((256, 256), Image.Resampling.BILINEAR)
            w, h = rgba.size
            alpha = rgba.split()[3]
            a_data = list(alpha.getdata())
            total = max(1, len(a_data))
            fg_count = sum(1 for a in a_data if a > 128)
            fg_ratio = fg_count / total

            if fg_ratio < 0.08 or fg_ratio > 0.96:
                return False

            # Edge-touch check across top, bottom, left, right
            top_touch = sum(1 for x in range(w) if a_data[x] > 128) / max(1, w)
            bot_touch = sum(1 for x in range(w) if a_data[(h - 1) * w + x] > 128) / max(1, w)
            left_touch = sum(1 for y in range(h) if a_data[y * w] > 128) / max(1, h)
            right_touch = sum(1 for y in range(h) if a_data[y * w + (w - 1)] > 128) / max(1, h)
            heavy_edges = sum(1 for ratio in (top_touch, bot_touch, left_touch, right_touch) if ratio > 0.35)
            if heavy_edges >= 3:
                return False

            # Raggedness check: compare edge pixels to foreground area
            edges = alpha.filter(ImageFilter.FIND_EDGES)
            edge_pixels = sum(1 for e in edges.getdata() if e > 80)
            ragged_ratio = edge_pixels / max(1, fg_count)
            if ragged_ratio > 0.55:
                return False

            return True
    except Exception:
        return False


def try_remove_background(photo_bytes: bytes) -> bytes | None:
    """Optionally run rembg with lazy loading and timeout; returns validated PNG bytes or None."""
    settings = get_settings()
    if not settings.enable_bg_removal:
        return None

    def _run() -> bytes:
        from rembg import remove  # type: ignore[import-not-found]

        session = _get_rembg_session(settings.bg_removal_model)
        return remove(photo_bytes, session=session)

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(_run)
            cutout = future.result(timeout=settings.bg_removal_timeout_seconds)
        if validate_cutout(cutout):
            return cutout
        logger.info("Cutout failed validation; falling back to full photo layout.")
        return None
    except Exception as exc:
        logger.warning("Background removal skipped: %s", exc)
        return None
