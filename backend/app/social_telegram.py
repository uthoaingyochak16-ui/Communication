"""Telegram as a Social Inbox channel (user, 19 Dec 2026: "social inbox e new chanel add form diya telegram chanale add
kora jacha na").

The app's own Telegram bot (telegram_bot.py, সেটিংস → সোশ্যাল প্ল্যাটফর্ম সংযোগ) also takes guests' messages when the
switch "অতিথির মেসেজ ইনবক্সে আনুন" (AppSetting `social_telegram`) is on: a person writes to the bot in a private chat →
a Social Inbox conversation (channel "telegram"), answered by staff or the AI like Messenger.

Reading: the Hermes command poller (hermes_commands.poll_telegram_once) already reads this bot with getUpdates (no
public URL needed; one reader only — two would take each other's updates). Chats in the Hermes report list stay Hermes
commands; every other PRIVATE chat comes here. Groups / channels are not guests and are left out.
No 24-hour window (Telegram has none); no profile picture lookup; files the guest sends show as a note ([ছবি] …).

MORE BOTS (user, 19 Dec 2026: "multi telegram ... add korar feature"): extra bots only for guests (never Hermes), list in
AppSetting `social_telegram_bots` [{id, username, name, inbox, added_at, added_by}], each token encrypted under
`social_telegram_bot_<id>`. Their chats are contacts with external_id "<bot id>:<chat id>" (the same person writing to
two bots = two conversations, each answered by its own bot); the main bot's stay "<chat id>" as before.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import models

logger = logging.getLogger(__name__)

CHANNEL = "telegram"
SETTING = "social_telegram"
BOTS = "social_telegram_bots"
BOT_TOKEN = "social_telegram_bot_"  # + bot id (secret)
MAX_BOTS = 20

_MEDIA = (("photo", "[ছবি]"), ("video", "[ভিডিও]"), ("voice", "[ভয়েস মেসেজ]"), ("audio", "[অডিও]"),
          ("document", "[ফাইল]"), ("sticker", "[স্টিকার]"), ("animation", "[GIF]"), ("video_note", "[ভিডিও মেসেজ]"),
          ("contact", "[কন্টাক্ট]"), ("location", "[লোকেশন]"))


def settings(db: Session) -> dict[str, Any]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING).first()
    try:
        data = json.loads(row.value) if row and row.value else {}
    except ValueError:
        data = {}
    return {"inbox": bool(data.get("inbox", False))}


def save(db: Session, inbox: bool) -> dict[str, Any]:
    from .routers.agent import _upsert_setting

    _upsert_setting(db, key=SETTING, label="Telegram → Social Inbox", value=json.dumps({"inbox": bool(inbox)}))
    return settings(db)


def inbox_token(db: Session) -> str:
    """The bot token when guests' messages come to the inbox ("" = off / no bot)."""
    from . import telegram_bot

    return telegram_bot.token(db) if settings(db)["inbox"] else ""


# ── more bots ───────────────────────────────────────────────────────────────

def extra_bots(db: Session) -> list[dict[str, Any]]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == BOTS).first()
    try:
        data = json.loads(row.value) if row and row.value else []
    except ValueError:
        data = []
    return [b for b in data if isinstance(b, dict) and b.get("id")] if isinstance(data, list) else []


def _save_bots(db: Session, bots: list[dict[str, Any]]) -> None:
    from .routers.agent import _upsert_setting

    _upsert_setting(db, key=BOTS, label="Telegram bots (Social Inbox)", value=json.dumps(bots, ensure_ascii=False))
    db.flush()


def _bot_token(db: Session, bot_id: str) -> str:
    from .vault import reveal_setting

    return reveal_setting(db, BOT_TOKEN + str(bot_id)) or ""


async def add_bot(db: Session, value: str, user_id: Optional[str] = None) -> dict[str, Any]:
    """Check a BotFather token with getMe and add the bot (inbox on). The main bot / a bot already added is refused."""
    from . import telegram_bot
    from .models import bd_now
    from .routers.agent import _upsert_setting

    tok = (value or "").strip()
    if not telegram_bot.TOKEN_RE.match(tok):
        raise telegram_bot.TelegramError("Telegram bot token এমন হয়: 123456789:AAE… (BotFather থেকে)")
    bots = extra_bots(db)
    if len(bots) >= MAX_BOTS:
        raise telegram_bot.TelegramError(f"সর্বোচ্চ {MAX_BOTS}টি bot যোগ করা যায়")
    me = await telegram_bot._checked(tok, "getMe")
    bot_id = str(me.get("id") or tok.split(":", 1)[0])
    main = telegram_bot.token(db)
    if main and main.split(":", 1)[0] == bot_id:
        raise telegram_bot.TelegramError("এটি মূল bot — ওপরের \"অতিথির মেসেজ ইনবক্সে আনুন\" চালু করুন")
    bot = {"id": bot_id, "username": me.get("username") or "", "name": me.get("first_name") or "", "inbox": True,
           "added_at": bd_now().isoformat(timespec="seconds"), "added_by": user_id}
    old = next((b for b in bots if b["id"] == bot_id), None)
    if old is not None:  # the same bot again (e.g. a new token from BotFather): keep its place + switch
        bot.update(inbox=old.get("inbox", True), added_at=old.get("added_at"), added_by=old.get("added_by"))
        bots = [bot if b["id"] == bot_id else b for b in bots]
    else:
        bots.append(bot)
    _upsert_setting(db, key=BOT_TOKEN + bot_id, label=f"Telegram bot token (@{bot['username'] or bot_id})"[:120],
                    value=tok, is_secret=True)
    _save_bots(db, bots)
    return bot


def set_bot_inbox(db: Session, bot_id: str, on: bool) -> list[dict[str, Any]]:
    bots = extra_bots(db)
    if not any(b["id"] == bot_id for b in bots):
        raise LookupError(bot_id)
    _save_bots(db, [{**b, "inbox": bool(on)} if b["id"] == bot_id else b for b in bots])
    return extra_bots(db)


def remove_bot(db: Session, bot_id: str) -> list[dict[str, Any]]:
    """The bot and its token go; its conversations stay in the inbox (read only: replies say it is gone)."""
    bots = extra_bots(db)
    if not any(b["id"] == bot_id for b in bots):
        raise LookupError(bot_id)
    _save_bots(db, [b for b in bots if b["id"] != bot_id])
    row = db.query(models.AppSetting).filter(models.AppSetting.key == BOT_TOKEN + bot_id).first()
    if row is not None:
        db.delete(row)
        db.flush()
    return extra_bots(db)


def inbox_bots(db: Session) -> list[dict[str, Any]]:
    """Every bot whose guests' chats come to the inbox: [{token, bot_id, extra}] (the main bot first)."""
    out = []
    main = inbox_token(db)
    if main:
        out.append({"token": main, "bot_id": main.split(":", 1)[0], "extra": False})
    for b in extra_bots(db):
        tok = _bot_token(db, b["id"]) if b.get("inbox") else ""
        if tok:
            out.append({"token": tok, "bot_id": b["id"], "extra": True})
    return out


def split(external_id: str) -> tuple[str, str]:
    """A contact's external id → (bot id or "" for the main bot, chat id)."""
    text = str(external_id or "")
    return tuple(text.split(":", 1)) if ":" in text else ("", text)  # type: ignore[return-value]


def ready(db: Optional[Session] = None) -> bool:
    if db is None:
        from .database import SessionLocal

        with SessionLocal() as own:
            return bool(inbox_bots(own))
    return bool(inbox_bots(db))


def _name(person: dict[str, Any]) -> str:
    return (" ".join(x for x in (person.get("first_name"), person.get("last_name")) if x)
            or (f"@{person['username']}" if person.get("username") else ""))


def to_event(update: dict[str, Any], bot_id: str = "", extra: bool = False) -> Optional[dict[str, Any]]:
    """One Telegram update → the inbox's inbound event (None: not a guest's private message). `extra` = one of the
    added bots: the conversation is "<bot id>:<chat id>"."""
    msg = update.get("message") or {}
    chat = msg.get("chat") or {}
    if chat.get("type") != "private" or "id" not in chat or str(chat["id"]) == str(bot_id):
        return None
    sender = msg.get("from") or {}
    if sender.get("is_bot"):
        return None
    text = (msg.get("text") or msg.get("caption") or "").strip()
    media = next((label for key, label in _MEDIA if msg.get(key)), "")
    if text.lower().split("@")[0] == "/start":
        text = "হ্যালো"  # Telegram's "Start" button: the guest opened the chat
    if media:
        text = f"{media} {text}".strip()
    if not text:
        return None
    reply = msg.get("reply_to_message") or {}
    ext = f"{bot_id}:{chat['id']}" if extra and bot_id else str(chat["id"])
    return {
        "kind": "message", "channel": CHANNEL, "channel_id": None, "external_id": ext,
        "profile_name": _name(sender) or _name(chat), "text": text,
        "mid": f"tg:{ext}:{msg.get('message_id')}",
        "reply_to_mid": f"tg:{ext}:{reply['message_id']}" if reply.get("message_id") else None,
        "username": sender.get("username") or "",
    }


def _token(external_id: str = "") -> str:
    """The token to answer this conversation with: its own bot (an added bot), else the main bot ("" = none)."""
    from .database import SessionLocal

    bot_id, _ = split(external_id)
    with SessionLocal() as db:
        if bot_id:
            return _bot_token(db, bot_id) if any(b["id"] == bot_id for b in extra_bots(db)) else ""
        return inbox_token(db)


async def send_text(chat_id: str, text: str, reply_to: Optional[str] = None) -> Optional[str]:
    """`chat_id` = the contact's external id ("<chat>" or "<bot id>:<chat>")."""
    from . import telegram_bot
    from .social_bot import SocialSendError

    tok = _token(chat_id)
    if not tok:
        raise SocialSendError("এই Telegram bot ইনবক্সে চালু নেই বা সরানো হয়েছে — সেটিংস → সোশ্যাল প্ল্যাটফর্ম সংযোগ → Telegram bot")
    _, chat = split(chat_id)
    body: dict[str, Any] = {"chat_id": chat, "text": text[:4096], "disable_web_page_preview": False}
    if reply_to and reply_to.startswith(f"tg:{chat_id}:"):
        body["reply_parameters"] = {"message_id": int(reply_to.rsplit(":", 1)[1]), "allow_sending_without_reply": True}
    try:
        result = await telegram_bot._checked(tok, "sendMessage", body)
    except telegram_bot.TelegramError as exc:
        raise SocialSendError(str(exc)) from exc
    return f"tg:{chat_id}:{(result or {}).get('message_id')}"


async def send_file(chat_id: str, *, content: bytes, mime: str, name: str, caption: str = "") -> Optional[str]:
    from . import telegram_bot
    from .social_bot import SocialSendError

    tok = _token(chat_id)
    if not tok:
        raise SocialSendError("এই Telegram bot ইনবক্সে চালু নেই বা সরানো হয়েছে")
    try:
        result = await telegram_bot.send_file(tok, split(chat_id)[1], content=content, mime=mime, name=name)
    except telegram_bot.TelegramError as exc:
        raise SocialSendError(str(exc)) from exc
    if caption:
        await send_text(chat_id, caption)
    return f"tg:{chat_id}:{(result or {}).get('message_id')}"


async def send_typing(chat_id: str) -> None:
    from . import telegram_bot

    tok = _token(chat_id)
    if tok:
        try:
            await telegram_bot._checked(tok, "sendChatAction", {"chat_id": split(chat_id)[1], "action": "typing"})
        except telegram_bot.TelegramError:
            pass  # only a hint


async def take(update: dict[str, Any], bot_id: str, extra: bool = False) -> bool:
    """The poller hands every update of an inbox bot here; True = it became an inbox message."""
    from . import social_bot

    event = to_event(update, bot_id, extra)
    if event is None:
        return False
    await social_bot.ingest_inbound(event)
    return True
