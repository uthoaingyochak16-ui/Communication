"""Space saver for old chat / inbox files in UPLOAD_DIR (Settings → ডেটা কমপ্রেশন, Super Admin).

Two kinds of work, both on files of the chat history only (prefix ``chat_`` = internal chat / notices,
``social-`` = Social Inbox) and only when the file is older than the set number of days:

* files (lossless, on by default): text-like files (txt, csv, doc, xls, wav …) are gzipped to ``<name>.gz``
  and the original is removed only after the .gz was read back byte for byte. The link stays the same:
  ``/uploads/<name>`` is served from the .gz (``main.SafeUploads``) and every reader uses ``read_upload`` /
  ``upload_exists`` / ``upload_size``. "ফিরিয়ে আনুন" (``restore_all``) un-gzips everything.
* pictures (lossy, OFF by default): a photo wider / taller than ``image_max_side`` is resized and saved again
  in the same format under the same name (JPEG / WebP quality ``image_quality``). Once smaller than the edge
  it is never touched again. GIF (animation) is never touched.

Already-compressed formats (jpg, png, pdf, docx, xlsx, zip, mp4, mp3 …) gain nothing from gzip and are skipped.
"""
from __future__ import annotations

import gzip
import io
import json
import logging
import os
import shutil
import time
from typing import Any

from sqlalchemy.orm import Session

from . import models
from .config import settings

logger = logging.getLogger(__name__)

SETTINGS_KEY = "data_compression"
GZ_SUFFIX = ".gz"
CHAT_PREFIXES = ("chat_", "social-")
COMPRESSIBLE_EXT = {".txt", ".csv", ".tsv", ".json", ".log", ".doc", ".xls", ".ppt", ".rtf", ".wav", ".bmp",
                    ".tif", ".tiff", ".xml", ".md", ".bin"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
MIN_SAVING = 0.10  # keep the .gz only when it is at least 10 % smaller
MIN_BYTES = 4 * 1024  # tiny files are not worth it

DEFAULTS: dict[str, Any] = {
    "files_enabled": True,
    "files_after_days": 30,
    "images_enabled": False,
    "images_after_days": 90,
    "image_max_side": 2000,
    "image_quality": 85,
}


# ── reading files that may be stored gzipped ─────────────────────────────


def upload_exists(path: str | None) -> bool:
    return bool(path) and (os.path.isfile(path) or os.path.isfile(path + GZ_SUFFIX))


def read_upload(path: str) -> bytes:
    """The original bytes of an upload, whether it is stored plain or as <path>.gz."""
    if os.path.isfile(path):
        with open(path, "rb") as fh:
            return fh.read()
    with gzip.open(path + GZ_SUFFIX, "rb") as fh:
        return fh.read()


def upload_size(path: str) -> int:
    """Original size in bytes (gzip keeps it in its last 4 bytes; files here are far below 4 GB)."""
    if os.path.isfile(path):
        return os.path.getsize(path)
    with open(path + GZ_SUFFIX, "rb") as fh:
        fh.seek(-4, os.SEEK_END)
        return int.from_bytes(fh.read(4), "little")


def remove_upload(path: str) -> None:
    for candidate in (path, path + GZ_SUFFIX):
        if os.path.isfile(candidate):
            try:
                os.remove(candidate)
            except OSError:
                logger.warning("Could not remove upload %s", candidate)


# ── settings ──────────────────────────────────────────────────────────────


def _clamp(value: Any, low: int, high: int, default: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def _load(db: Session) -> dict[str, Any]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTINGS_KEY).first()
    try:
        data = json.loads(row.value) if row and row.value else {}
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def get_settings(db: Session) -> dict[str, Any]:
    data = _load(db)
    return {
        "files_enabled": bool(data.get("files_enabled", DEFAULTS["files_enabled"])),
        "files_after_days": _clamp(data.get("files_after_days"), 1, 3650, DEFAULTS["files_after_days"]),
        "images_enabled": bool(data.get("images_enabled", DEFAULTS["images_enabled"])),
        "images_after_days": _clamp(data.get("images_after_days"), 1, 3650, DEFAULTS["images_after_days"]),
        "image_max_side": _clamp(data.get("image_max_side"), 800, 6000, DEFAULTS["image_max_side"]),
        "image_quality": _clamp(data.get("image_quality"), 60, 95, DEFAULTS["image_quality"]),
        "last_run": data.get("last_run") or None,
        "totals": data.get("totals") or {"files": 0, "images": 0, "saved_bytes": 0},
    }


def save_settings(db: Session, **changes: Any) -> dict[str, Any]:
    data = {**get_settings(db), **{k: v for k, v in changes.items() if k in DEFAULTS or k in ("last_run", "totals")}}
    payload = json.dumps(data, ensure_ascii=False, default=str)
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTINGS_KEY).first()
    if row is None:
        db.add(models.AppSetting(key=SETTINGS_KEY, label="Data compression", category="system",
                                 is_secret=False, value=payload))
    else:
        row.value = payload
    db.commit()
    return get_settings(db)


# ── the work ──────────────────────────────────────────────────────────────


def _chat_files(directory: str):
    try:
        entries = list(os.scandir(directory))
    except FileNotFoundError:
        return
    for entry in entries:
        if entry.is_file(follow_symlinks=False) and entry.name.startswith(CHAT_PREFIXES) and not entry.name.endswith(".tmp"):
            yield entry


def _old(entry: os.DirEntry, days: int, now: float) -> bool:
    try:
        return entry.stat(follow_symlinks=False).st_mtime <= now - days * 86400
    except OSError:
        return False


def gzip_file(path: str) -> int:
    """Gzip one file losslessly; returns bytes saved (0 = left as it was)."""
    size = os.path.getsize(path)
    if size < MIN_BYTES:
        return 0
    with open(path, "rb") as fh:
        raw = fh.read()
    packed = gzip.compress(raw, compresslevel=9, mtime=0)
    if len(packed) > size * (1 - MIN_SAVING):
        return 0
    if gzip.decompress(packed) != raw:  # never drop the original unless the copy is exact
        return 0
    target = path + GZ_SUFFIX
    tmp = f"{target}.{os.getpid()}.tmp"
    with open(tmp, "wb") as fh:
        fh.write(packed)
    stat = os.stat(path)
    os.replace(tmp, target)
    os.utime(target, (stat.st_atime, stat.st_mtime))  # keep the age: "older than N days" still holds
    with gzip.open(target, "rb") as fh:
        if fh.read() != raw:
            os.remove(target)
            return 0
    os.remove(path)
    return size - len(packed)


def shrink_image(path: str, max_side: int, quality: int) -> int:
    """Resize a big photo in place (same name, same format); returns bytes saved (0 = untouched)."""
    from PIL import Image, ImageOps

    ext = os.path.splitext(path)[1].lower()
    if ext not in IMAGE_EXT:
        return 0
    size = os.path.getsize(path)
    try:
        with Image.open(path) as image:
            fmt = (image.format or "").upper()
            if fmt not in ("JPEG", "PNG", "WEBP") or getattr(image, "is_animated", False):
                return 0
            if max(image.size) <= max_side:
                return 0
            image = ImageOps.exif_transpose(image)
            image.thumbnail((max_side, max_side))
            out = io.BytesIO()
            if fmt == "JPEG":
                image.convert("RGB").save(out, "JPEG", quality=quality, optimize=True, progressive=True)
            elif fmt == "WEBP":
                image.save(out, "WEBP", quality=quality, method=4)
            else:
                image.save(out, "PNG", optimize=True)
    except Exception:  # noqa: BLE001 — a broken picture is left as it is
        logger.warning("Could not shrink image %s", path, exc_info=True)
        return 0
    data = out.getvalue()
    if len(data) >= size:
        return 0
    stat = os.stat(path)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)
    os.utime(path, (stat.st_atime, stat.st_mtime))
    return size - len(data)


class _Busy(Exception):
    pass


class _OneAtATime:
    """Every backend worker runs the scheduler: only one may walk the files at a time."""

    def __init__(self, directory: str):
        import hashlib
        import tempfile

        key = hashlib.sha1(os.path.realpath(directory).encode()).hexdigest()[:12]
        self.path = os.path.join(tempfile.gettempdir(), f"qf_compress_{key}.lock")

    def __enter__(self):
        try:
            if time.time() - os.path.getmtime(self.path) > 3600:  # a worker died mid-run
                os.remove(self.path)
        except OSError:
            pass
        try:
            os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            raise _Busy() from None
        return self

    def __exit__(self, *exc):
        try:
            os.remove(self.path)
        except OSError:
            pass


def run(db: Session, *, directory: str | None = None, now: float | None = None) -> dict[str, Any]:
    """One pass over the chat files with the saved switches (busy = another worker is on it)."""
    directory = directory or settings.upload_dir
    try:
        with _OneAtATime(directory):
            return _run(db, directory, now)
    except _Busy:
        return {"files": 0, "images": 0, "saved_bytes": 0, "errors": 0, "busy": True}


def _run(db: Session, directory: str, now: float | None) -> dict[str, Any]:
    conf = get_settings(db)
    now = time.time() if now is None else now
    result = {"files": 0, "images": 0, "saved_bytes": 0, "errors": 0}
    for entry in _chat_files(directory):
        ext = os.path.splitext(entry.name)[1].lower()
        try:
            if conf["files_enabled"] and ext in COMPRESSIBLE_EXT and _old(entry, conf["files_after_days"], now):
                saved = gzip_file(entry.path)
                if saved:
                    result["files"] += 1
                    result["saved_bytes"] += saved
            elif conf["images_enabled"] and ext in IMAGE_EXT and _old(entry, conf["images_after_days"], now):
                saved = shrink_image(entry.path, conf["image_max_side"], conf["image_quality"])
                if saved:
                    result["images"] += 1
                    result["saved_bytes"] += saved
        except OSError:
            result["errors"] += 1
            logger.warning("Compression failed for %s", entry.path, exc_info=True)
    totals = conf["totals"]
    totals = {"files": int(totals.get("files", 0)) + result["files"],
              "images": int(totals.get("images", 0)) + result["images"],
              "saved_bytes": int(totals.get("saved_bytes", 0)) + result["saved_bytes"]}
    from .models import bd_now

    save_settings(db, last_run={**result, "at": bd_now().isoformat(timespec="seconds")}, totals=totals)
    return result


def restore_all(db: Session, directory: str | None = None) -> dict[str, Any]:
    """Un-gzip every compressed chat file (pictures that were resized cannot be made bigger again)."""
    directory = directory or settings.upload_dir
    restored = 0
    for entry in list(_chat_files(directory)):
        if not entry.name.endswith(GZ_SUFFIX):
            continue
        plain = entry.path[: -len(GZ_SUFFIX)]
        stat = os.stat(entry.path)
        tmp = f"{plain}.{os.getpid()}.tmp"
        with gzip.open(entry.path, "rb") as src, open(tmp, "wb") as dst:
            shutil.copyfileobj(src, dst)
        os.replace(tmp, plain)
        os.utime(plain, (stat.st_atime, stat.st_mtime))
        os.remove(entry.path)
        restored += 1
    conf = get_settings(db)
    totals = dict(conf["totals"])
    totals["files"] = 0
    save_settings(db, files_enabled=False, totals=totals)
    return {"restored": restored}


def status(db: Session, directory: str | None = None) -> dict[str, Any]:
    directory = directory or settings.upload_dir
    stored = {"count": 0, "bytes": 0, "original_bytes": 0}
    waiting = {"count": 0, "bytes": 0}
    conf = get_settings(db)
    now = time.time()
    for entry in _chat_files(directory):
        try:
            if entry.name.endswith(GZ_SUFFIX):
                stored["count"] += 1
                stored["bytes"] += entry.stat().st_size
                stored["original_bytes"] += upload_size(entry.path[: -len(GZ_SUFFIX)])
            elif os.path.splitext(entry.name)[1].lower() in COMPRESSIBLE_EXT and entry.stat().st_size >= MIN_BYTES \
                    and not _old(entry, conf["files_after_days"], now):
                waiting["count"] += 1
                waiting["bytes"] += entry.stat().st_size
        except OSError:
            continue
    return {**conf, "compressed_files": stored, "waiting_files": waiting}


def run_job() -> None:
    """Scheduler: once a night (02:30 BD)."""
    from .database import SessionLocal

    with SessionLocal() as db:
        conf = get_settings(db)
        if not conf["files_enabled"] and not conf["images_enabled"]:
            return
        result = run(db)
        if result["files"] or result["images"]:
            logger.info("Data compression: %s", result)
