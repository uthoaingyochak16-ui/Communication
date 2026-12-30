"""Shared validation for user-uploaded images (profile photos, e-cards, ...).

Checking only the client-sent Content-Type header is not enough — a client can
send any header it likes with any bytes. Every upload endpoint should also
verify the bytes actually decode as an image before writing them to disk, and
should always derive the file extension from the checked type (never from the
client-supplied filename).
"""
import io

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError

ALLOWED_IMAGE_TYPES: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


def validate_image_upload(content: bytes, content_type: str | None, *, max_bytes: int = 5 * 1024 * 1024) -> str:
    """Validate an uploaded image's declared type, size and actual content.

    Returns the file extension to use (derived from the *checked* type, never
    from the client-supplied filename). Raises HTTPException(400) on any
    problem, so callers can just do: ext = validate_image_upload(content, file.content_type)
    """
    extension = ALLOWED_IMAGE_TYPES.get(content_type or "")
    if not extension:
        raise HTTPException(status_code=400, detail="JPG, PNG, WEBP অথবা GIF ছবি দিন")

    if len(content) > max_bytes:
        mb = max_bytes // (1024 * 1024)
        raise HTTPException(status_code=400, detail=f"ছবি সর্বোচ্চ {mb} MB হতে পারবে")

    try:
        with Image.open(io.BytesIO(content)) as img:
            img.verify()
    except Exception:  # any decoder error (SyntaxError, DecompressionBombError …) = not an image
        raise HTTPException(status_code=400, detail="ফাইলটি সঠিক ছবি নয়")

    return extension


async def save_image_pair(file, original, prefix: str, upload_dir: str) -> tuple[str, str]:
    """Save the (cropped) upload and, when sent, the untouched original next to it.
    Returns (url, original_url); original_url is "" when no original was sent."""
    import os
    import uuid

    content = await file.read()
    extension = validate_image_upload(content, file.content_type)
    os.makedirs(upload_dir, exist_ok=True)
    token = uuid.uuid4().hex[:10]
    filename = f"{prefix}_{token}{extension}"
    with open(os.path.join(upload_dir, filename), "wb") as output:
        output.write(content)
    original_url = ""
    if original is not None:
        raw = await original.read()
        if raw:
            ext2 = validate_image_upload(raw, original.content_type, max_bytes=15 * 1024 * 1024)
            orig_name = f"{prefix}_{token}_orig{ext2}"
            with open(os.path.join(upload_dir, orig_name), "wb") as output:
                output.write(raw)
            original_url = f"/uploads/{orig_name}"
    return f"/uploads/{filename}", original_url


def remove_old_upload(upload_dir: str, url: str, prefix: str, keep: set[str]) -> None:
    """Delete a previous upload (and its _orig twin) that belongs to `prefix`."""
    import os

    name = os.path.basename(url or "")
    if not name.startswith(prefix):
        return
    path = os.path.join(upload_dir, name)
    if path not in keep and os.path.isfile(path):
        os.remove(path)


_PIL_TO_EXT = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif"}


def prepare_event_image(content: bytes, *, max_bytes: int = 20 * 1024 * 1024, max_side: int = 2000) -> tuple[bytes, str]:
    """Event card image from a local file: the type is read from the bytes
    (phones often send an empty or generic Content-Type), big camera photos
    are resized to max_side and re-compressed so the landing page stays fast.
    Returns (bytes_to_save, extension)."""
    from PIL import ImageOps

    if not content:
        raise HTTPException(status_code=400, detail="ফাইলটি খালি — আবার একটি ছবি বেছে নিন")
    if len(content) > max_bytes:
        raise HTTPException(status_code=400, detail=f"ছবি সর্বোচ্চ {max_bytes // (1024 * 1024)} MB হতে পারবে")
    try:
        with Image.open(io.BytesIO(content)) as probe:
            fmt = (probe.format or "").upper()
            probe.verify()
    except (UnidentifiedImageError, OSError, ValueError):
        raise HTTPException(status_code=400, detail="ফাইলটি সঠিক ছবি নয় (JPG, PNG, WEBP বা GIF দিন; iPhone-এর HEIC ছবি হলে JPG হিসেবে সংরক্ষণ করে দিন)")
    ext = _PIL_TO_EXT.get(fmt)
    if not ext:
        raise HTTPException(status_code=400, detail="JPG, PNG, WEBP অথবা GIF ছবি দিন")
    if fmt == "GIF":
        return content, ext  # keep animation
    with Image.open(io.BytesIO(content)) as img:
        img = ImageOps.exif_transpose(img)  # phone photos: honour rotation
        too_big = max(img.size) > max_side or len(content) > 1_500_000
        if not too_big:
            return content, ext
        img.thumbnail((max_side, max_side))
        out = io.BytesIO()
        if img.mode in ("RGBA", "LA", "P") and fmt in ("PNG", "WEBP"):
            img.save(out, format="WEBP", quality=88, method=4)
            return out.getvalue(), ".webp"
        img.convert("RGB").save(out, format="JPEG", quality=86, optimize=True, progressive=True)
        return out.getvalue(), ".jpg"


def upload_public_url(path: str | None) -> str | None:
    """Stored upload path -> URL the browser can load on whatever domain the
    site is opened from (relative, served by the /uploads mount)."""
    if not path:
        return None
    import os
    return f"/uploads/{os.path.basename(path)}"
