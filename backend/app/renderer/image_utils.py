import io

from PIL import Image, ImageOps


def preprocess_uploaded_photo(
    raw_bytes: bytes,
    *,
    max_long_edge: int = 2000,
    max_upload_bytes: int = 10 * 1024 * 1024,
) -> tuple[bytes, int, int, str]:
    """Validate, orient, resize (<= 2000px long edge), and strip EXIF from an uploaded photo."""
    if len(raw_bytes) > max_upload_bytes:
        raise ValueError(f"Uploaded file exceeds max size of {max_upload_bytes} bytes")

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            elif img.mode == "RGBA":
                # Flatten alpha onto white for JPEG storage
                bg = Image.new("RGB", img.size, (255, 255, 255))
                bg.paste(img, mask=img.split()[3])
                img = bg

            w, h = img.size
            long_edge = max(w, h)
            if long_edge > max_long_edge:
                scale = max_long_edge / long_edge
                new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
                img = img.resize(new_size, Image.Resampling.LANCZOS)

            out = io.BytesIO()
            # Saving fresh JPEG without exif= strips all EXIF metadata
            img.save(out, format="JPEG", quality=92, optimize=True)
            return out.getvalue(), img.width, img.height, "image/jpeg"
    except Exception as exc:
        if isinstance(exc, ValueError):
            raise
        raise ValueError("Invalid or unsupported image file") from exc
