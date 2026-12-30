"""Social Inbox ↔ Omni Agent bridge (see omni_bridge.py).

Manager (social.manage):   GET/PUT /config, POST /test
Omni er bot user only:     POST /heartbeat, POST /contacts/{id}/reply, POST /contacts/{id}/handover
(404 is used only for "this endpoint does not exist" — Omni then falls back to the plain staff reply path.)
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, omni_bridge, social_bot, social_demo
from ..database import get_db
from ..permissions import require_perm
from .social import _window_open

router = APIRouter(prefix="/api/social/omni", tags=["social-omni"])


# ── manager ──────────────────────────────────────────────────────────────


class ConfigIn(BaseModel):
    enabled: bool = False
    omni_url: str = Field("", max_length=300)
    bot_username: str = Field("", max_length=200)
    takeover: bool = True
    notify: bool = True
    channels: dict[str, bool] = {}
    fallback_minutes: int = Field(2, ge=1, le=60)
    notify_token: Optional[str] = Field(None, max_length=300)  # empty = keep the saved one
    clear_token: bool = False
    omni_email: str = Field("", max_length=200)                 # AI এজেন্ট section: Omni login (owner / admin)
    omni_password: Optional[str] = Field(None, max_length=300)  # empty = keep the saved one
    clear_password: bool = False


@router.get("/config")
def get_config(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    return omni_bridge.status(db)


@router.put("/config")
def put_config(payload: ConfigIn, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    data = payload.model_dump(exclude={"notify_token", "clear_token", "omni_password", "clear_password"})
    try:
        omni_bridge.save_config(db, data, token=(payload.notify_token or "").strip() or None, clear_token=payload.clear_token,
                                password=payload.omni_password or None, clear_password=payload.clear_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return omni_bridge.status(db)


@router.post("/test")
async def test(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    """Notify token (Social Inbox) + Omni login (AI এজেন্ট section) — duto i alada kore."""
    out = await omni_bridge.ping(db)
    url, email, password = omni_bridge.service_config(db)
    if email or password:
        try:
            await omni_bridge.service_token(url, email, password, force=True)
            out["login_ok"] = True
        except omni_bridge.OmniUnavailable as exc:
            out["login_ok"], out["login_error"] = False, str(exc)
    return out


# ── Omni (bot user) ──────────────────────────────────────────────────────


def _bot(db: Session, me: models.User) -> dict[str, Any]:
    cfg = omni_bridge.load_config(db)
    if not omni_bridge.is_bot(cfg, me):
        raise HTTPException(status_code=403, detail="এই ইউজার Omni Agent-এর বট হিসেবে সেট করা নেই "
                                                    "(সোশ্যাল ইনবক্স → সেটআপ → Omni Agent)")
    return cfg


def _guest(db: Session, contact_id: int) -> models.SocialContact:
    contact = db.query(models.SocialContact).filter(models.SocialContact.id == contact_id).first()
    if contact is None:
        raise HTTPException(status_code=422, detail="কন্টাক্ট পাওয়া যায়নি")
    return contact


class HeartbeatIn(BaseModel):
    stats: dict[str, Any] = {}


@router.post("/heartbeat")
def heartbeat(payload: HeartbeatIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    cfg = _bot(db, me)
    omni_bridge.record_heartbeat(db, me, payload.stats)
    return {"ok": True, "enabled": cfg["enabled"], "takeover": bool(cfg["enabled"] and cfg["takeover"]),
            "channels": cfg["channels"]}


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    action_id: Optional[str] = Field(None, max_length=100)


@router.post("/contacts/{contact_id}/reply")
async def ai_reply(contact_id: int, payload: ReplyIn, db: Session = Depends(get_db),
                   me: models.User = Depends(require_perm("social.reply"))):
    """Omni's answer, sent like the built-in AI's (label "AI", the conversation is not paused)."""
    _bot(db, me)
    contact = _guest(db, contact_id)
    if payload.action_id:  # the same Omni action twice (retry after a network error) is sent once
        for m in (db.query(models.SocialMessage).filter(models.SocialMessage.contact_id == contact.id,
                                                        models.SocialMessage.direction == "out")
                  .order_by(models.SocialMessage.id.desc()).limit(30)):
            if (m.source or {}).get("via") == "omni_agent" and (m.source or {}).get("action_id") == payload.action_id:
                return {"ok": m.status != "failed", "duplicate": True, "message": {"id": m.id, "status": m.status},
                        "error": m.error or None}
    if not _window_open(contact):
        return {"ok": False, "error": "২৪ ঘণ্টার সময়সীমা শেষ — অতিথি নতুন মেসেজ দিলে তবেই উত্তর দেওয়া যাবে"}
    body = payload.text.strip()
    source = {"via": "omni_agent", "action_id": payload.action_id}
    error = ""
    try:
        provider_id = None if social_demo.is_demo(contact.external_id) else await social_bot.send_text(
            contact.channel, contact.external_id, body, channel_id=contact.channel_id)
    except social_bot.SocialSendError as exc:
        provider_id, error = None, str(exc)[:500]
    message = social_bot.store_message(db, contact, direction="out", sender="bot", body=body, provider_id=provider_id,
                                       status="failed" if error else "sent", error=error, source=source)
    state = dict(contact.bot_state or {})
    state.pop("pending_reply", None)  # answered: the built-in fallback must not answer it again
    contact.bot_state = state
    db.commit()
    db.refresh(message)
    social_bot._publish(contact.id)
    return {"ok": not error, "error": error or None, "message": {"id": message.id, "status": message.status}}


class HandoverIn(BaseModel):
    reason: str = Field("", max_length=300)
    priority: Literal["low", "normal", "high", "urgent"] = "normal"


@router.post("/contacts/{contact_id}/handover")
def handover(contact_id: int, payload: HandoverIn, db: Session = Depends(get_db),
             me: models.User = Depends(require_perm("social.view"))):
    """Omni wants a person: the inbox shows "স্টাফ দরকার" (same flag the built-in AI sets)."""
    _bot(db, me)
    contact = _guest(db, contact_id)
    state = dict(contact.bot_state or {})
    state["needs_agent"] = True
    state["handoff_reason"] = (payload.reason or "Omni Agent: মানুষ দরকার")[:300]
    state["handoff_by"] = "omni_agent"
    state["handoff_priority"] = payload.priority
    contact.bot_state = state
    db.commit()
    social_bot._publish(contact.id)
    return {"ok": True}
