"""The app's Telegram bot (সেটিংস → সোশ্যাল প্ল্যাটফর্ম সংযোগ → Telegram bot).

One bot for the whole app: its token is kept encrypted (vault, like every key) and never returned. Used today by the
Hermes daily report (hermes_agent.telegram_report). Telegram is not a Social Inbox channel: guests' Telegram messages
are not received here.

Every Bot API call goes through `_call` (replaced in tests: nothing leaves the machine there); the token never goes
into a log or an error text.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Optional

import httpx
from sqlalchemy.orm import Session

from . import models

TOKEN_SETTING = "telegram_bot_token"
OLD_TOKEN_SETTING = "hermes_agent_telegram_token"  # the Hermes report's own token before the shared bot (read as fallback)
INFO_SETTING = "telegram_bot_info"  # the bot's public name / username (from getMe), for the page
TOKEN_RE = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{20,80}$")


class TelegramError(ValueError):
    pass


_TOKEN_IN_URL = re.compile(r"/bot\d{5,15}:[A-Za-z0-9_-]{20,80}")


class _HideBotToken(logging.Filter):
    """httpx logs every request URL — a Telegram URL carries the bot token. Hide it before any handler sees it."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            text = record.getMessage()
        except Exception:  # noqa: BLE001 - a broken record is left as it is
            return True
        if "/bot" in text and _TOKEN_IN_URL.search(text):
            record.msg, record.args = _TOKEN_IN_URL.sub("/bot<hidden>", text), ()
        return True


for _name in ("httpx", "httpcore"):
    _log = logging.getLogger(_name)
    if not any(isinstance(f, _HideBotToken) for f in _log.filters):
        _log.addFilter(_HideBotToken())


# Telegram's own reasons → what the admin should do (Bangla)
_REASONS = (
    ("bots can't send messages to bots", "এটা একটি bot-এর ID — প্রাপকের (মানুষ / গ্রুপের) chat ID দিন"),
    ("chat not found", "এই chat ID পাওয়া যায়নি — প্রাপক আগে bot-এ /start দিন, তারপর 'Chat ID খুঁজুন' থেকে ID নিন"),
    ("bot can't initiate conversation", "প্রাপক এখনো bot-এ /start দেননি — Telegram-এ bot খুলে /start দিতে বলুন"),
    ("bot was blocked by the user", "প্রাপক bot ব্লক করেছেন — আনব্লক করে /start দিতে বলুন"),
    ("bot was kicked", "bot-কে গ্রুপ / চ্যানেল থেকে বের করা হয়েছে — আবার যোগ করুন"),
    ("not enough rights", "গ্রুপ / চ্যানেলে bot-এর মেসেজ পাঠানোর অনুমতি নেই — bot-কে অ্যাডমিন করুন"),
    ("unauthorized", "bot token ঠিক নেই বা বাতিল হয়েছে — BotFather থেকে নতুন token দিন"),
)


def explain(description: str) -> str:
    """Telegram's error text with a Bangla 'what to do' in front (the original stays at the end)."""
    low = (description or "").lower()
    for key, text in _REASONS:
        if key in low:
            return f"{text} ({description})"
    return description or "Telegram পাঠাতে পারেনি"


def token(db: Session) -> str:
    from .vault import reveal_setting

    return reveal_setting(db, TOKEN_SETTING) or reveal_setting(db, OLD_TOKEN_SETTING) or ""


def _row(db: Session, key: str) -> Optional[models.AppSetting]:
    return db.query(models.AppSetting).filter(models.AppSetting.key == key).first()


async def _call(tok: str, method: str, payload: Optional[dict[str, Any]] = None) -> tuple[int, dict[str, Any]]:
    """One Bot API call. Returns (HTTP status, JSON)."""
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(f"https://api.telegram.org/bot{tok}/{method}", json=payload or {})
    try:
        return response.status_code, response.json()
    except ValueError:
        return response.status_code, {}


async def _checked(tok: str, method: str, payload: Optional[dict[str, Any]] = None) -> Any:
    try:
        status, data = await _call(tok, method, payload)
    except (httpx.HTTPError, OSError) as exc:
        raise TelegramError(f"Telegram-এর সঙ্গে সংযোগ করা যায়নি ({type(exc).__name__})") from exc
    if status >= 400 or not data.get("ok"):
        raise TelegramError(explain(str(data.get("description") or f"HTTP {status}"))[:300])
    return data.get("result")


async def send_file(tok: str, chat_id: str, *, content: bytes, mime: str, name: str) -> Any:
    """Send an uploaded image as a photo when supported, otherwise as a document."""
    photo = mime in ("image/jpeg", "image/png") and len(content) <= 10 * 1024 * 1024
    field = "photo" if photo else "document"
    method = "sendPhoto" if photo else "sendDocument"
    try:
        async with httpx.AsyncClient(timeout=45) as client:
            response = await client.post(
                f"https://api.telegram.org/bot{tok}/{method}",
                data={"chat_id": chat_id},
                files={field: (name, content, mime or "application/octet-stream")},
            )
    except (httpx.HTTPError, OSError) as exc:
        raise TelegramError(f"Telegram-এর সঙ্গে সংযোগ করা যায়নি ({type(exc).__name__})") from exc
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.status_code >= 400 or not data.get("ok"):
        raise TelegramError(explain(str(data.get("description") or f"HTTP {response.status_code}"))[:300])
    return data.get("result")


def info(db: Session) -> dict[str, Any]:
    import json

    row = _row(db, INFO_SETTING)
    try:
        bot = json.loads(row.value) if row and row.value else {}
    except ValueError:
        bot = {}
    return {"has_token": bool(token(db)), "bot": bot or None}


async def connect(db: Session, value: str) -> dict[str, Any]:
    """Checks the token with getMe, then keeps it (encrypted) and the bot's public name."""
    import json
    from .routers.agent import _upsert_setting

    tok = (value or "").strip()
    if not TOKEN_RE.match(tok):
        raise TelegramError("Telegram bot token এমন হয়: 123456789:AAE… (BotFather থেকে)")
    me = await _checked(tok, "getMe")
    bot = {"id": me.get("id"), "username": me.get("username") or "", "name": me.get("first_name") or ""}
    _upsert_setting(db, key=TOKEN_SETTING, label="Telegram bot token", value=tok, is_secret=True)
    _upsert_setting(db, key=INFO_SETTING, label="Telegram bot", value=json.dumps(bot, ensure_ascii=False))
    return {"has_token": True, "bot": bot}


def disconnect(db: Session) -> None:
    for key in (TOKEN_SETTING, OLD_TOKEN_SETTING, INFO_SETTING):
        row = _row(db, key)
        if row is not None:
            db.delete(row)


async def recent_chats(db: Session) -> list[dict[str, Any]]:
    """People / groups / channels that wrote to the bot lately (getUpdates) — to find their chat ID."""
    tok = token(db)
    if not tok:
        raise TelegramError("আগে bot token দিন")
    updates = await _checked(tok, "getUpdates", {"limit": 100, "allowed_updates": ["message", "channel_post", "my_chat_member"]})
    chats: dict[str, dict[str, Any]] = {}
    from . import hermes_commands  # the Hermes command poller confirms updates at Telegram; it keeps a copy

    for x in hermes_commands.read_log(db, tok.split(":", 1)[0]):
        chats[x["chat_id"]] = {"id": x["chat_id"], "name": x["chat"], "type": x["type"], "username": ""}
    for u in updates or []:
        msg = u.get("message") or u.get("channel_post") or u.get("my_chat_member") or {}
        chat = msg.get("chat") or {}
        if "id" not in chat:
            continue
        name = chat.get("title") or " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x) or chat.get("username") or ""
        chats[str(chat["id"])] = {"id": str(chat["id"]), "name": name, "type": chat.get("type") or "",
                                  "username": chat.get("username") or ""}
    return list(chats.values())[-30:]


async def send(db: Session, chat_id: str, text: str) -> None:
    tok = token(db)
    if not tok:
        raise TelegramError("Telegram bot token নেই")
    await _checked(tok, "sendMessage", {"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": True})
