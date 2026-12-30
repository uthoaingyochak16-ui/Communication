import asyncio
import ipaddress
import os
import socket
import uuid
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
import httpx
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .. import models, schemas
from ..permissions import require_perm
from ..config import settings
from ..database import get_db

router = APIRouter(prefix="/api/settings", tags=["settings"], dependencies=[Depends(require_perm("settings.manage"))])
public_router = APIRouter(prefix="/api/public/appearance", tags=["public"])

LOGIN_PANEL_IMAGE_KEY = "login_panel_image_url"
LOGIN_PANEL_TITLE_KEY = "login_panel_title"
LOGIN_PANEL_SUBTITLE_KEY = "login_panel_subtitle"
LOGIN_APPEARANCE_KEYS = {LOGIN_PANEL_IMAGE_KEY, LOGIN_PANEL_TITLE_KEY, LOGIN_PANEL_SUBTITLE_KEY}


class EmailTestRequest(BaseModel):
    email: str


class LoginImageUrlRequest(BaseModel):
    url: str


class LoginPanelTextRequest(BaseModel):
    title: str
    subtitle: str


async def _download_login_image(url: str) -> tuple[bytes, str]:
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="ছবির URL সঠিক নয়") from exc

    if (
        parsed.scheme.lower() != "https"
        or not hostname
        or parsed.username
        or parsed.password
        or port not in (None, 443)
    ):
        raise HTTPException(status_code=400, detail="শুধু HTTPS ছবির URL (পোর্ট 443) ব্যবহার করুন")

    try:
        addresses = await asyncio.get_running_loop().getaddrinfo(
            hostname, 443, type=socket.SOCK_STREAM
        )
    except OSError as exc:
        raise HTTPException(status_code=400, detail="ছবির সার্ভার খুঁজে পাওয়া যায়নি") from exc
    if not addresses or any(
        not ipaddress.ip_address(address[4][0]).is_global for address in addresses
    ):
        raise HTTPException(status_code=400, detail="এই ছবির সার্ভারটি ব্যবহার করা যাবে না")

    try:
        async with httpx.AsyncClient(
            follow_redirects=False,
            timeout=httpx.Timeout(15),
            trust_env=False,
        ) as client:
            async with client.stream("GET", url, headers={"Accept": "image/jpeg,image/png,image/webp"}) as response:
                if 300 <= response.status_code < 400:
                    raise HTTPException(status_code=400, detail="রিডাইরেক্ট URL নয়, ছবির সরাসরি URL দিন")
                if response.status_code != 200:
                    raise HTTPException(status_code=400, detail="ছবির URL থেকে ছবি আনা যায়নি")
                try:
                    content_length = int(response.headers.get("content-length", "0") or "0")
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail="ছবির সার্ভারের উত্তর সঠিক নয়") from exc
                if content_length > 8 * 1024 * 1024:
                    raise HTTPException(status_code=400, detail="লগইন ছবি সর্বোচ্চ 8 MB হতে পারবে")

                content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                if content_type == "image/jpg":
                    content_type = "image/jpeg"
                chunks = []
                total = 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > 8 * 1024 * 1024:
                        raise HTTPException(status_code=400, detail="লগইন ছবি সর্বোচ্চ 8 MB হতে পারবে")
                    chunks.append(chunk)
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=400, detail="ছবির সার্ভারে সংযোগের সময় শেষ হয়েছে") from exc
    except httpx.RequestError as exc:
        raise HTTPException(status_code=400, detail="ছবির সার্ভার থেকে ডাউনলোড করা যায়নি") from exc

    from ..image_utils import validate_image_upload

    content = b"".join(chunks)
    extension = validate_image_upload(content, content_type, max_bytes=8 * 1024 * 1024)
    return content, extension


_DESTINATION_HINTS = ("host", "endpoint", "url", "server", "domain")


def _require_secret_with_new_destination(payload, existing) -> None:
    """Pointing SMTP (or any credential group) at a new server while keeping the
    stored password would hand that password to the new server. So when a
    host / endpoint / URL setting changes, the secrets of that group must be typed
    again (a blank secret means "keep the stored one")."""
    changed_categories = set()
    for item in payload:
        row = existing.get(item.key)
        if item.is_secret or not any(h in item.key.lower() for h in _DESTINATION_HINTS):
            continue
        old = (row.value or "").strip() if row else ""
        if old and (item.value or "").strip() != old:
            changed_categories.add(item.category)
    for item in payload:
        row = existing.get(item.key)
        if item.is_secret and item.category in changed_categories and not item.value and row is not None and row.value:
            raise HTTPException(
                status_code=400,
                detail=f"সার্ভার/হোস্ট বদলানো হয়েছে — নিরাপত্তার জন্য “{item.label}” আবার লিখুন।",
            )


def _to_out(s: models.AppSetting) -> schemas.SettingOut:
    return schemas.SettingOut(
        id=s.id,
        key=s.key,
        label=s.label,
        category=s.category,
        is_secret=s.is_secret,
        value="" if s.is_secret else (s.value or ""),
        has_value=bool(s.value),
        updated_at=s.updated_at,
    )


def _visible_settings_query(db: Session):
    # Scoped AI credentials have their own permission-aware API. Never expose
    # their metadata or accept writes through this generic admin key/value API.
    # The guest stage list has its own validated API (routers/stages.py).
    return db.query(models.AppSetting).filter(
        ~models.AppSetting.key.like("agent_service_%"), models.AppSetting.key != "guest_stages",
        models.AppSetting.key != "followup_options",  # the follow-up form dropdowns: own API (routers/stages.py)
        models.AppSetting.key != "webpush_vapid",  # the push signing key never leaves the server
        ~models.AppSetting.key.like("ui_pref:%"),  # each person's own view choices (own API)
    )


@router.get("", response_model=list[schemas.SettingOut])
def list_settings(db: Session = Depends(get_db)):
    rows = _visible_settings_query(db).order_by(models.AppSetting.category, models.AppSetting.label).all()
    return [_to_out(s) for s in rows]


@router.put("", response_model=list[schemas.SettingOut])
def replace_settings(
    payload: list[schemas.SettingIn],
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_perm("settings.manage")),
):
    if any(item.key == "guest_stages" for item in payload):
        raise HTTPException(status_code=400, detail="অতিথির স্টেজ তালিকা সেটিংস → অতিথির স্টেজ থেকে পরিবর্তন করুন।")
    if any(item.key == "followup_options" for item in payload):
        raise HTTPException(status_code=400, detail="ফলোআপ ফর্মের সমস্যা / পরামর্শ তালিকা ফর্মের ড্রপডাউনের ✎ থেকে বদলান।")
    if any(item.key.startswith("agent_service_") for item in payload):
        raise HTTPException(status_code=403, detail="গ্রুপভিত্তিক AI সেটিংস শুধু AI চ্যাট সেটিংস থেকে পরিবর্তন করা যাবে।")
    if any(item.key in LOGIN_APPEARANCE_KEYS for item in payload) and not current_user.is_super_admin:
        raise HTTPException(status_code=403, detail="শুধু সুপার এডমিন লগইন পেজের চেহারা পরিবর্তন করতে পারবেন")
    existing = {s.key: s for s in db.query(models.AppSetting).all()}
    _require_secret_with_new_destination(payload, existing)

    for item in payload:
        row = existing.get(item.key)
        # For secret fields, a blank value means "leave the stored secret alone".
        new_value = item.value
        if item.is_secret and not item.value and row is not None:
            new_value = row.value

        if row is None:
            row = models.AppSetting(
                key=item.key, label=item.label, category=item.category, is_secret=item.is_secret, value=new_value
            )
            db.add(row)
        else:
            row.label = item.label
            row.category = item.category
            row.is_secret = item.is_secret
            row.value = new_value

    db.commit()
    rows = _visible_settings_query(db).order_by(models.AppSetting.category, models.AppSetting.label).all()
    return [_to_out(s) for s in rows]


@public_router.get("/login")
def get_login_appearance(db: Session = Depends(get_db)):
    rows = {
        row.key: row.value or ""
        for row in db.query(models.AppSetting).filter(models.AppSetting.key.in_(LOGIN_APPEARANCE_KEYS)).all()
    }
    return {
        "panel_image_url": rows.get(LOGIN_PANEL_IMAGE_KEY, ""),
        "panel_title": rows.get(LOGIN_PANEL_TITLE_KEY, ""),
        "panel_subtitle": rows.get(LOGIN_PANEL_SUBTITLE_KEY, ""),
    }


@router.post("/login-image")
async def upload_login_image(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_perm("settings.manage")),
):
    if not current_user.is_super_admin:
        raise HTTPException(status_code=403, detail="শুধু সুপার এডমিন লগইন পেজের ছবি পরিবর্তন করতে পারবেন")

    allowed_types = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
    extension = allowed_types.get(file.content_type or "")
    if not extension:
        raise HTTPException(status_code=400, detail="JPG, PNG অথবা WEBP ছবি দিন")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="খালি ছবির ফাইল আপলোড করা যাবে না")
    if len(content) > 8 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="লগইন পেজের ছবি সর্বোচ্চ 8 MB হতে পারবে")
    from ..image_utils import validate_image_upload
    # the bytes must really be a JPG / PNG / WEBP image, not just labelled as one
    validate_image_upload(content, file.content_type, max_bytes=8 * 1024 * 1024)

    os.makedirs(settings.upload_dir, exist_ok=True)
    filename = f"login_panel_{uuid.uuid4().hex[:12]}{extension}"
    destination = os.path.join(settings.upload_dir, filename)
    with open(destination, "wb") as output:
        output.write(content)

    image_url = f"/uploads/{filename}"
    row = db.query(models.AppSetting).filter(models.AppSetting.key == LOGIN_PANEL_IMAGE_KEY).first()
    old_filename = os.path.basename(row.value or "") if row else ""
    if row is None:
        row = models.AppSetting(
            key=LOGIN_PANEL_IMAGE_KEY,
            label="Login Panel Image",
            category="appearance",
            is_secret=False,
            value=image_url,
        )
        db.add(row)
    else:
        row.value = image_url
        row.label = "Login Panel Image"
        row.category = "appearance"
        row.is_secret = False
    db.commit()

    if old_filename.startswith("login_panel_"):
        old_path = os.path.join(settings.upload_dir, old_filename)
        if old_path != destination and os.path.isfile(old_path):
            os.remove(old_path)

    return {"panel_image_url": image_url}


@router.put("/login-image-url")
async def set_login_image_url(
    payload: LoginImageUrlRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_perm("settings.manage")),
):
    if not current_user.is_super_admin:
        raise HTTPException(status_code=403, detail="শুধু সুপার এডমিন লগইন পেজের ছবি পরিবর্তন করতে পারবেন")

    image_url = payload.url.strip()
    if len(image_url) > 2048:
        raise HTTPException(status_code=400, detail="ছবির URL অনেক বড়")
    content, extension = await _download_login_image(image_url)

    os.makedirs(settings.upload_dir, exist_ok=True)
    filename = f"login_panel_{uuid.uuid4().hex[:12]}{extension}"
    destination = os.path.join(settings.upload_dir, filename)
    with open(destination, "xb") as output:
        output.write(content)
    saved_url = f"/uploads/{filename}"
    row = db.query(models.AppSetting).filter(models.AppSetting.key == LOGIN_PANEL_IMAGE_KEY).first()
    old_filename = os.path.basename(row.value or "") if row else ""
    if row is None:
        row = models.AppSetting(
            key=LOGIN_PANEL_IMAGE_KEY,
            label="Login Panel Image",
            category="appearance",
            is_secret=False,
            value=saved_url,
        )
        db.add(row)
    else:
        row.value = saved_url
        row.label = "Login Panel Image"
        row.category = "appearance"
        row.is_secret = False
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        os.remove(destination)
        raise

    if old_filename.startswith("login_panel_"):
        old_path = os.path.join(settings.upload_dir, old_filename)
        if old_path != destination and os.path.isfile(old_path):
            os.remove(old_path)

    return {"panel_image_url": saved_url}


@router.put("/login-panel-text")
def set_login_panel_text(
    payload: LoginPanelTextRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_perm("settings.manage")),
):
    if not current_user.is_super_admin:
        raise HTTPException(status_code=403, detail="শুধু সুপার এডমিন লগইন পেজের লেখা পরিবর্তন করতে পারবেন")

    title = payload.title.strip()
    subtitle = payload.subtitle.strip()
    if not title:
        raise HTTPException(status_code=400, detail="লগইন কার্ডের শিরোনাম খালি রাখা যাবে না")
    if len(title) > 160 or len(subtitle) > 240:
        raise HTTPException(status_code=400, detail="শিরোনাম অথবা উপশিরোনাম অনেক বড়")

    values = {
        LOGIN_PANEL_TITLE_KEY: ("Login Panel Title", title),
        LOGIN_PANEL_SUBTITLE_KEY: ("Login Panel Subtitle", subtitle),
    }
    existing = {
        row.key: row
        for row in db.query(models.AppSetting).filter(models.AppSetting.key.in_(values)).all()
    }
    for key, (label, value) in values.items():
        row = existing.get(key)
        if row is None:
            db.add(models.AppSetting(key=key, label=label, category="appearance", is_secret=False, value=value))
        else:
            row.label = label
            row.category = "appearance"
            row.is_secret = False
            row.value = value
    db.commit()
    return {"panel_title": title, "panel_subtitle": subtitle}


@router.post("/email/test")
def send_test_email(payload: EmailTestRequest):
    # Local import avoids coupling application startup to the public router.
    from .public import _send_email_detailed

    recipient = payload.email.strip()
    if not recipient or "@" not in recipient:
        raise HTTPException(status_code=400, detail="পরীক্ষার জন্য প্রাপকের একটি সঠিক ইমেইল লিখুন।")

    sent, error = _send_email_detailed(
        recipient,
        "Quantum CRM — SMTP পরীক্ষা সফল",
        """
        <div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;padding:24px">
          <h2 style="color:#155EEF">SMTP সংযোগ সফল হয়েছে</h2>
          <p>Quantum CRM থেকে এই পরীক্ষামূলক ইমেইল সফলভাবে পাঠানো হয়েছে।</p>
        </div>
        """,
    )
    if not sent:
        raise HTTPException(status_code=400, detail=error)
    return {"sent": True, "message": "পরীক্ষামূলক ইমেইল সফলভাবে পাঠানো হয়েছে।"}
