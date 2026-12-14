import concurrent.futures
import io
import json
import logging

import cv2
import numpy as np
from PIL import Image, ImageFilter

from app.renderer.schemas import BBox, CutoutQuality, EmptyRegions, FocusPoint, PhotoProfile

logger = logging.getLogger(__name__)


def _rgb_to_hex(rgb: np.ndarray) -> str:
    r, g, b = (int(max(0, min(255, c))) for c in rgb[:3])
    return f"#{r:02X}{g:02X}{b:02X}"


def _kmeans_colors(pixels_rgb: np.ndarray, k: int = 3) -> list[str]:
    if len(pixels_rgb) == 0:
        return []
    sample = pixels_rgb
    if len(sample) > 1500:
        idx = np.linspace(0, len(sample) - 1, 1500, dtype=int)
        sample = sample[idx]
    k_eff = min(k, len(sample))
    if k_eff <= 0:
        return []
    data = np.float32(sample)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 10, 1.0)
    _, labels, centers = cv2.kmeans(data, k_eff, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.flatten(), minlength=k_eff)
    order = np.argsort(-counts)
    return [_rgb_to_hex(centers[i]) for i in order]


def _compute_subject_mask(bgr: np.ndarray) -> np.ndarray:
    """Compute foreground subject mask via GrabCut with saliency fallback."""
    h, w = bgr.shape[:2]
    mask = np.zeros((h, w), np.uint8)
    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)
    rect = (
        max(1, int(w * 0.12)),
        max(1, int(h * 0.12)),
        max(4, int(w * 0.76)),
        max(4, int(h * 0.76)),
    )
    try:
        cv2.grabCut(bgr, mask, rect, bgd_model, fgd_model, 2, cv2.GC_INIT_WITH_RECT)
        fg_mask = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 1, 0).astype(np.uint8)
        fg_ratio = float(fg_mask.mean())
        if 0.05 <= fg_ratio <= 0.92:
            return fg_mask
    except Exception:
        pass

    # Fallback: gradient magnitude saliency around center
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    mag = cv2.GaussianBlur(mag, (15, 15), 0)
    thresh = float(np.percentile(mag, 65))
    fg_mask = (mag >= max(1.0, thresh)).astype(np.uint8)
    if float(fg_mask.mean()) < 0.05:
        fg_mask[int(h * 0.2) : int(h * 0.8), int(w * 0.2) : int(w * 0.8)] = 1
    return fg_mask


def _analyze_sync(photo_bytes: bytes) -> PhotoProfile:
    arr = np.frombuffer(photo_bytes, dtype=np.uint8)
    bgr_full = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr_full is None:
        return PhotoProfile()

    orig_h, orig_w = bgr_full.shape[:2]
    if orig_h > orig_w * 1.05:
        orientation = "portrait"
    elif orig_w > orig_h * 1.05:
        orientation = "landscape"
    else:
        orientation = "square"

    # Downsample to max 320px for low RAM & fast analysis
    max_side = max(orig_w, orig_h)
    scale = min(1.0, 320.0 / max(1, max_side))
    small_w = max(32, int(round(orig_w * scale)))
    small_h = max(32, int(round(orig_h * scale)))
    bgr = cv2.resize(bgr_full, (small_w, small_h), interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

    fg_mask = _compute_subject_mask(bgr)
    ys, xs = np.where(fg_mask > 0)
    if len(xs) > 0:
        x1, x2 = int(xs.min()), int(xs.max())
        y1, y2 = int(ys.min()), int(ys.max())
        bbox = BBox(
            x=round(x1 / small_w, 3),
            y=round(y1 / small_h, 3),
            w=round(max(1, x2 - x1 + 1) / small_w, 3),
            h=round(max(1, y2 - y1 + 1) / small_h, 3),
        )
        focus = FocusPoint(
            x=round(float(xs.mean()) / small_w, 3),
            y=round(float(ys.mean()) / small_h, 3),
        )
        subject_size_pct = round(float(fg_mask.mean()), 3)
    else:
        bbox = BBox()
        focus = FocusPoint()
        subject_size_pct = 0.5

    subj_pixels = rgb[fg_mask > 0]
    bg_pixels = rgb[fg_mask == 0]
    dom_subj = _kmeans_colors(subj_pixels, k=3)
    dom_bg = _kmeans_colors(bg_pixels, k=3)

    brightness = round(float(gray.mean()) / 255.0, 3)
    contrast = round(min(1.0, float(gray.std()) / 90.0), 3)

    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    sharpness = round(min(1.0, lap_var / 500.0), 3)
    blur_score = round(max(0.0, 1.0 - sharpness), 3)

    edges = cv2.Canny(gray, 80, 160)
    edge_bin = (edges > 0).astype(np.float32)

    bg_mask = (fg_mask == 0)
    if bg_mask.any():
        bg_busyness = round(float(edge_bin[bg_mask].mean()), 3)
    else:
        bg_busyness = round(float(edge_bin.mean()), 3)

    q_w = max(1, small_w // 4)
    q_h = max(1, small_h // 4)
    empty = EmptyRegions(
        left=round(max(0.0, 1.0 - float(edge_bin[:, :q_w].mean()) * 4.0), 3),
        right=round(max(0.0, 1.0 - float(edge_bin[:, -q_w:].mean()) * 4.0), 3),
        top=round(max(0.0, 1.0 - float(edge_bin[:q_h, :].mean()) * 4.0), 3),
        bottom=round(max(0.0, 1.0 - float(edge_bin[-q_h:, :].mean()) * 4.0), 3),
    )

    return PhotoProfile(
        schema_version=1,
        subject_bbox=bbox,
        focus_point=focus,
        subject_size_pct=subject_size_pct,
        orientation=orientation,
        brightness=brightness,
        contrast=contrast,
        sharpness=sharpness,
        blur_score=blur_score,
        dominant_colors_subject=dom_subj,
        dominant_colors_background=dom_bg,
        background_busyness=bg_busyness,
        empty_regions=empty,
    )


def analyze_photo_server(photo_bytes: bytes, *, timeout_seconds: float = 10.0) -> PhotoProfile:
    """Run classical OpenCV/NumPy photo analysis with a timeout guard."""
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(_analyze_sync, photo_bytes).result(timeout=timeout_seconds)
    except Exception as exc:
        logger.warning("Server photo analysis timed out or failed: %s", exc)
        return PhotoProfile()


def assess_cutout_quality(cutout_bytes: bytes) -> CutoutQuality:
    """Validate a foreground cutout PNG (at least ~8% fg, <= 2 heavy edges, smooth mask)."""
    try:
        with Image.open(io.BytesIO(cutout_bytes)) as img:
            rgba = img.convert("RGBA")
            rgba.thumbnail((256, 256), Image.Resampling.BILINEAR)
            w, h = rgba.size
            alpha = rgba.split()[3]
            a_np = np.array(alpha, dtype=np.uint8)
            fg = a_np > 128
            fg_pct = round(float(fg.mean()), 3)

            edges_touched = sum(
                1
                for edge_slice in (fg[0, :], fg[-1, :], fg[:, 0], fg[:, -1])
                if float(edge_slice.mean()) > 0.35
            )
            edges_img = alpha.filter(ImageFilter.FIND_EDGES)
            edge_px = float((np.array(edges_img, dtype=np.uint8) > 80).sum())
            fg_px = max(1.0, float(fg.sum()))
            ragged = edge_px / fg_px
            smoothness = round(max(0.0, min(1.0, 1.0 - ragged)), 3)

            accepted = (0.08 <= fg_pct <= 0.95) and (edges_touched <= 2) and (ragged <= 0.55)
            return CutoutQuality(
                foreground_pct=fg_pct,
                edges_touched=edges_touched,
                smoothness=smoothness,
                accepted=accepted,
            )
    except Exception:
        return CutoutQuality(accepted=False)


def merge_client_insight(
    server_profile: PhotoProfile,
    client_profile_json: str | None,
    cutout_quality: CutoutQuality | None,
) -> PhotoProfile:
    """Safely merge client semantic hints (category/OCR) onto server-verified metrics."""
    data = server_profile.model_dump()
    if client_profile_json:
        try:
            raw = json.loads(client_profile_json)
            if isinstance(raw, dict):
                if isinstance(raw.get("category_guess"), str) and raw["category_guess"].strip():
                    data["category_guess"] = raw["category_guess"].strip()[:80]
                if isinstance(raw.get("confidence"), (int, float)):
                    data["confidence"] = round(max(0.0, min(1.0, float(raw["confidence"]))), 3)
                if isinstance(raw.get("visible_text"), list):
                    cleaned = [str(t).strip()[:40] for t in raw["visible_text"] if str(t).strip()]
                    data["visible_text"] = cleaned[:8]
        except Exception:
            pass

    if cutout_quality is not None:
        data["cutout_quality"] = cutout_quality.model_dump()
        data["cutout_available"] = bool(cutout_quality.accepted)

    return PhotoProfile.model_validate(data)
