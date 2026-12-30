"""/api/social/telegram — the app's Telegram bot (সেটিংস → সোশ্যাল প্ল্যাটফর্ম সংযোগ). Needs social.setup."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import models, social_telegram, telegram_bot
from ..database import get_db
from ..permissions import require_perm

router = APIRouter(prefix="/api/social/telegram", tags=["telegram"])


@router.get("")
def status(db: Session = Depends(get_db), _: models.User = Depends(require_perm("social.setup"))):
    return _out(db)


def _out(db: Session) -> dict:
    """The main bot + every added inbox bot (no tokens)."""
    return {**telegram_bot.info(db), **social_telegram.settings(db), "bots": social_telegram.extra_bots(db)}


class InboxIn(BaseModel):
    on: bool


@router.put("/inbox")
def inbox(payload: InboxIn, db: Session = Depends(get_db), _: models.User = Depends(require_perm("social.setup"))):
    """অতিথির মেসেজ ইনবক্সে আনুন: guests' private chats with the bot become Social Inbox conversations."""
    if payload.on and not telegram_bot.token(db):
        raise HTTPException(status_code=400, detail="আগে Telegram bot token দিয়ে সংযোগ করুন")
    social_telegram.save(db, payload.on)
    db.commit()
    return _out(db)


class TokenIn(BaseModel):
    token: str


@router.put("")
async def connect(payload: TokenIn, db: Session = Depends(get_db), _: models.User = Depends(require_perm("social.setup"))):
    try:
        out = await telegram_bot.connect(db, payload.token)
    except telegram_bot.TelegramError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    db.commit()
    return out


@router.delete("")
def disconnect(db: Session = Depends(get_db), _: models.User = Depends(require_perm("social.setup"))):
    telegram_bot.disconnect(db)
    social_telegram.save(db, False)  # no bot → no guests' messages either
    db.commit()
    return _out(db)


@router.get("/chats")
async def chats(db: Session = Depends(get_db), _: models.User = Depends(require_perm("social.setup"))):
    try:
        return await telegram_bot.recent_chats(db)
    except telegram_bot.TelegramError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


class TestIn(BaseModel):
    chat_id: str


@router.post("/test")
async def test(payload: TestIn, db: Session = Depends(get_db), _: models.User = Depends(require_perm("social.setup"))):
    chat = (payload.chat_id or "").strip()
    if not chat:
        raise HTTPException(status_code=400, detail="chat ID দিন")
    try:
        await telegram_bot.send(db, chat, "Quantum Foundation CRM — Telegram bot সংযোগ পরীক্ষা ✓")
    except telegram_bot.TelegramError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return {"ok": True}


# ── more bots for the inbox (user, 19 Dec 2026: "multi telegram ... add korar feature") ──
@router.post("/bots")
async def add_bot(payload: TokenIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.setup"))):
    try:
        await social_telegram.add_bot(db, payload.token, me.id)
    except telegram_bot.TelegramError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    db.commit()
    return _out(db)


@router.put("/bots/{bot_id}/inbox")
def bot_inbox(bot_id: str, payload: InboxIn, db: Session = Depends(get_db),
              _: models.User = Depends(require_perm("social.setup"))):
    try:
        social_telegram.set_bot_inbox(db, bot_id, payload.on)
    except LookupError:
        raise HTTPException(status_code=404, detail="এই bot নেই")
    db.commit()
    return _out(db)


@router.delete("/bots/{bot_id}")
def remove_bot(bot_id: str, db: Session = Depends(get_db), _: models.User = Depends(require_perm("social.setup"))):
    try:
        social_telegram.remove_bot(db, bot_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="এই bot নেই")
    db.commit()
    return _out(db)
