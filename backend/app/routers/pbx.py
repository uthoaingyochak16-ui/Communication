"""Settings → SIP নম্বর তালিকা → PBX সার্ভার (calls.manage_providers) and the PBX's own pull / status endpoints
(Bearer sync token, no user login). See app/pbx_manager.py."""
import os
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, pbx_manager
from ..database import get_db
from ..permissions import require_perm

router = APIRouter(prefix="/api/pbx", tags=["pbx"])
_MANAGE = Depends(require_perm("calls.manage_providers"))


class StatusIn(BaseModel):
    hash: str = Field("", max_length=64)
    version: str = Field("", max_length=200)
    contacts: str = Field("", max_length=20000)
    registrations: str = Field("", max_length=5000)
    channels: str = Field("", max_length=2000)
    error: str = Field("", max_length=2000)
    public_ip: str = Field("", max_length=45)


class UsersIn(BaseModel):
    user_ids: list[str] = Field(default_factory=list, max_length=100)


def _view(db: Session) -> dict[str, Any]:
    users = db.query(models.User).filter(models.User.is_active.is_(True), models.User.deleted_at.is_(None)).all()
    exts = pbx_manager.extensions(db)
    have = {e["user_id"] for e in exts}
    st = pbx_manager.status(db)
    online = set(st.get("online") or [])
    data, forwards = pbx_manager.load(db), pbx_manager.load_forwards(db)
    return {"settings": pbx_manager.admin_view(data), "status": st, "office_open": pbx_manager.office_open(data["after_hours"]),
            "token_set": pbx_manager._row(db, pbx_manager.TOKEN) is not None,
            "local_link": pbx_manager.ensure_local_token(),
            "trunk_is_pbx": pbx_manager.trunk_is_pbx(db), "config_hash": pbx_manager.render(db)["hash"],
            "extensions": [{**e, "online": e["extension"] in online, "forward": forwards.get(e["user_id"])} for e in exts],
            "without": [{"user_id": u.id, "name": u.name} for u in users if u.id not in have]}


def _bad(exc: ValueError):
    raise HTTPException(400, str(exc)) from exc


@router.get("")
def get_pbx(db: Session = Depends(get_db), _u=_MANAGE):
    return _view(db)


@router.put("")
def put_pbx(payload: dict[str, Any], db: Session = Depends(get_db), _u=_MANAGE):
    try:
        pbx_manager.save(db, payload)
    except ValueError as exc:
        _bad(exc)
    return _view(db)


@router.post("/token")
def make_token(db: Session = Depends(get_db), _u=_MANAGE):
    """A new sync token (the old one stops working). Shown only now."""
    return {"token": pbx_manager.new_token(db)}


@router.post("/use-as-trunk")
def use_as_trunk(db: Session = Depends(get_db), _u=_MANAGE):
    try:
        pbx_manager.use_as_trunk(db)
    except ValueError as exc:
        _bad(exc)
    return _view(db)


@router.post("/extensions")
def give_extensions(payload: UsersIn, db: Session = Depends(get_db), _u=_MANAGE):
    try:
        pbx_manager.give_extensions(db, payload.user_ids)
    except ValueError as exc:
        _bad(exc)
    return _view(db)


@router.post("/extensions/{user_id}/new-password")
def new_password(user_id: str, db: Session = Depends(get_db), _u=_MANAGE):
    try:
        pbx_manager.new_password(db, user_id)
    except ValueError as exc:
        _bad(exc)
    return _view(db)


@router.get("/config-preview")
def preview(db: Session = Depends(get_db), _u=_MANAGE):
    """The files the PBX gets, passwords hidden."""
    import re

    files = pbx_manager.render(db)["files"]
    return {k: re.sub(r"(?m)^password=.*$", "password=••••", v) for k, v in files.items()}


def _greeting_file(db: Session, voice: str = "") -> FileResponse:
    """`voice` = one of the uploaded voices; empty = the chosen one."""
    hours = pbx_manager.load(db)["after_hours"]
    path = pbx_manager.greeting_path(voice or hours["greeting"])
    if (voice and voice not in {v["id"] for v in hours["voices"]}) or not os.path.isfile(path):
        raise HTTPException(404, "ভয়েস ফাইল নেই — আবার আপলোড করুন")
    return FileResponse(path, media_type="audio/wav")


@router.post("/greeting")
def upload_greeting(file: UploadFile = File(...), db: Session = Depends(get_db), _u=_MANAGE):
    """One more voice for callers."""
    data = file.file.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(413, "ভয়েস ফাইল সর্বোচ্চ 20 MB")
    try:
        pbx_manager.save_greeting(db, data, file.filename or "")
    except ValueError as exc:
        _bad(ValueError(f"{file.filename}: {exc}"))
    return _view(db)


@router.delete("/greeting/{voice}")
def remove_greeting(voice: str, db: Session = Depends(get_db), _u=_MANAGE):
    try:
        pbx_manager.remove_greeting(db, voice)
    except ValueError as exc:
        _bad(exc)
    return _view(db)


@router.get("/greeting")
def hear_greeting(voice: str = "", db: Session = Depends(get_db), _u=_MANAGE):
    return _greeting_file(db, voice)


# ── called by the PBX server itself ──
def _pbx(db: Session, authorization: Optional[str]) -> None:
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not pbx_manager.token_ok(db, token):
        raise HTTPException(401, "PBX sync token ঠিক নেই")


@router.get("/sync")
def sync(db: Session = Depends(get_db), authorization: Optional[str] = Header(None)):
    _pbx(db, authorization)
    return pbx_manager.render(db)


@router.get("/sync/greeting")
def sync_greeting(voice: str = "", db: Session = Depends(get_db), authorization: Optional[str] = Header(None)):
    _pbx(db, authorization)
    return _greeting_file(db, voice)


@router.post("/message")
def push_message(at: int = Form(..., ge=1_700_000_000, le=9_999_999_999), phone: str = Form("", max_length=60), why: str = Form("", max_length=40),
                 file: Optional[UploadFile] = File(None), db: Session = Depends(get_db),
                 authorization: Optional[str] = Header(None)):
    """A call the auto voice answered (file = what the caller said) or that was forwarded (why = fwd-…)."""
    _pbx(db, authorization)
    return {"id": pbx_manager.save_message(db, at, phone, why, file.file.read(5 * 1024 * 1024) if file else b"")}


@router.post("/status")
def push_status(payload: StatusIn, db: Session = Depends(get_db), authorization: Optional[str] = Header(None)):
    _pbx(db, authorization)
    pbx_manager.save_status(db, payload.model_dump())
    return {"ok": True}
