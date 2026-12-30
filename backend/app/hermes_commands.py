"""Commands to Hermes from Telegram and Messenger (Hermes এজেন্ট → রিপোর্ট → "Telegram / Messenger থেকে কমান্ড").

Who: everyone in the report list (the user's choice, 2026-11-20) — a Telegram chat id of a Telegram item (through that
item's bot), a Messenger recipient of a Messenger item. They get Super-Admin-wide data: the question is answered as the
first active Super Admin (staff ticket). Anyone else writing to the bot only gets their own chat id back (once an hour),
so an admin can add them. Messenger people in the list are talked to by Hermes only — never also by the guest AI.

Commands: /report (today's numbers, by code — works without Hermes), /help, /id, /start; anything else is a question
for Hermes (data analysis, ≤100 rows). Every question is kept as a HermesRun (kind "command").

Telegram is read by polling (no public URL needed): every few seconds, one worker at a time (a Postgres advisory lock;
the app runs several workers), from the last offset. Reading confirms the messages at Telegram, so every update is also
kept here (the last 100 per bot) — the report inbox and "Chat ID খুঁজুন" read that log.
"""
from __future__ import annotations

import json
import logging
import mimetypes
import os
import time
from collections import defaultdict, deque
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from . import models
from .models import BD_TZ

logger = logging.getLogger(__name__)

LOG_SETTING = "hermes_tg_log_"  # + bot id: the last 100 updates of that bot (JSON list)
OFFSET_SETTING = "hermes_tg_offset_"  # + bot id: the next update id to read
LOG_SIZE = 100
LOCK_KEY = 772300117  # Postgres advisory lock: one poller at a time across workers
QUESTIONS_PER_HOUR = 30
REPLY_CHUNK = 3900

HELP = ("Hermes কমান্ড:\n"
        "/report — আজকের রিপোর্ট (সংখ্যা)\n"
        "/id — আপনার chat ID\n"
        "/help — এই তালিকা\n"
        "অন্য যেকোনো প্রশ্ন লিখুন — যেমন: \"Orientation-এ গত ৭ দিনে কতজন রেজিস্ট্রেশন করেছে?\" — Hermes ডেটা দেখে উত্তর দেবে।")

_asked: dict[str, deque] = defaultdict(deque)  # who → times of their recent questions (this process)
_told_stranger: dict[str, float] = {}  # chat id → last time we told them they are not in the list


def enabled(db: Session) -> bool:
    from . import hermes_agent as ha

    return bool(ha.load_config(db)["report"].get("commands_enabled", True))


def _setting(db: Session, key: str) -> Optional[models.AppSetting]:
    return db.query(models.AppSetting).filter(models.AppSetting.key == key).first()


def _put(db: Session, key: str, value: str, label: str) -> None:
    row = _setting(db, key)
    if row is None:
        db.add(models.AppSetting(key=key, label=label, category="other", value=value))
    else:
        row.value = value


def read_log(db: Session, bot_id: str) -> list[dict[str, Any]]:
    row = _setting(db, LOG_SETTING + bot_id)
    try:
        return json.loads(row.value) if row and row.value else []
    except ValueError:
        return []


def _remember(db: Session, bot_id: str, items: list[dict[str, Any]]) -> None:
    if not items:
        return
    log = read_log(db, bot_id)
    seen = {x.get("update_id") for x in log}
    log += [x for x in items if x.get("update_id") not in seen]
    _put(db, LOG_SETTING + bot_id, json.dumps(log[-LOG_SIZE:], ensure_ascii=False), "Hermes Telegram log")


def tg_item(update: dict[str, Any], known: set[str]) -> Optional[dict[str, Any]]:
    """One Telegram update as a plain row (who, chat id, text, time) — or None when it has no chat."""
    msg = update.get("message") or update.get("channel_post")
    member = update.get("my_chat_member")
    src = msg or member or {}
    chat = src.get("chat") or {}
    if "id" not in chat:
        return None
    who = src.get("from") or {}
    name = chat.get("title") or " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x) or chat.get("username") or ""
    if msg:
        text = msg.get("text") or msg.get("caption") or "[ছবি / স্টিকার / ফাইল]"
    else:
        status = ((member or {}).get("new_chat_member") or {}).get("status", "")
        text = {"member": "bot-কে যোগ করা হয়েছে", "administrator": "bot-কে অ্যাডমিন করা হয়েছে",
                "left": "bot-কে বের করা হয়েছে", "kicked": "bot ব্লক / বের করা হয়েছে"}.get(status, f"bot-এর অবস্থা: {status}")
    return {"update_id": update.get("update_id"), "chat_id": str(chat["id"]), "chat": name, "type": chat.get("type") or "",
            "from": " ".join(x for x in (who.get("first_name"), who.get("last_name")) if x) or who.get("username") or "",
            "text": str(text)[:500], "is_message": bool(msg and (msg.get("text") or "").strip()),
            "at": datetime.fromtimestamp(int(src.get("date") or 0), BD_TZ).isoformat() if src.get("date") else None,
            "known": str(chat["id"]) in known}


def _actor(db: Session) -> Optional[models.User]:
    return (db.query(models.User).filter(models.User.is_super_admin.is_(True), models.User.is_active.is_(True))
            .order_by(models.User.created_at.asc()).first())


def _rate_ok(who: str) -> bool:
    now = time.time()
    q = _asked[who]
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= QUESTIONS_PER_HOUR:
        return False
    q.append(now)
    return True


async def answer(db: Session, text: str, who: str, chat_id: str = "") -> str:
    """The reply to one command / question (never raises: a failure becomes a short Bangla line)."""
    from . import hermes_agent as ha

    t = (text or "").strip()
    low = t.lower().split("@", 1)[0]  # "/report@my_bot" in groups
    if low in ("/start", "start"):
        return "নমস্কার / আসসালামু আলাইকুম! আমি Hermes।\n\n" + HELP
    if low in ("/help", "help", "সাহায্য", "/সাহায্য"):
        return HELP
    if low in ("/id", "id"):
        return f"আপনার chat ID: {chat_id}" if chat_id else "এখানে chat ID নেই"
    if low in ("/report", "report", "রিপোর্ট", "/রিপোর্ট"):
        try:
            return ha.report_text(ha.report_data(db), "—")
        except Exception as exc:  # noqa: BLE001
            logger.exception("hermes command /report failed")
            return f"রিপোর্ট তৈরি করা যায়নি ({type(exc).__name__})"
    if not t:
        return HELP
    if not _rate_ok(who):
        return f"এক ঘণ্টায় {QUESTIONS_PER_HOUR}টির বেশি প্রশ্ন নয় — একটু পরে আবার লিখুন। (/report সবসময় চলে)"
    actor = _actor(db)
    if actor is None:
        return "উত্তর দেওয়ার মতো Super Admin অ্যাকাউন্ট নেই — অ্যাডমিনকে জানান।"
    started = time.monotonic()
    run = models.HermesRun(kind="command", question=f"[{who}] {t}"[:2000], asked_by=actor.id)
    try:
        run.reply, run.status = await ha.analysis(db, actor, t), "ok"
    except Exception as exc:  # noqa: BLE001 - Hermes off / slow: say so, the numbers still work
        run.status, run.error = "error", f"{type(exc).__name__}: {exc}"[:500]
    run.latency_ms = int((time.monotonic() - started) * 1000)
    db.add(run)
    db.commit()
    if run.status != "ok" or not (run.reply or "").strip():
        return "Hermes এখন উত্তর দিতে পারছে না। একটু পরে আবার চেষ্টা করুন। আজকের সংখ্যা: /report"
    return run.reply


def chunks(text: str, size: int = REPLY_CHUNK) -> list[str]:
    text = text or "—"
    out = []
    while text:
        if len(text) <= size:
            out.append(text)
            break
        cut = text.rfind("\n", 0, size)
        cut = cut if cut > size // 2 else size
        out.append(text[:cut])
        text = text[cut:].lstrip("\n")
    return out


# ── Telegram ──────────────────────────────────────────────────────────────────

def _bots(db: Session) -> dict[str, dict[str, Any]]:
    """Every bot used by a Telegram item of the report list: token → {bot_id, chats allowed to command}."""
    from . import hermes_agent as ha

    out: dict[str, dict[str, Any]] = {}
    for d in ha.load_config(db)["report"]["destinations"]:
        if d["platform"] != "telegram":
            continue
        tok = ha.dest_token(db, d)
        if not tok:
            continue
        bot = out.setdefault(tok, {"bot_id": tok.split(":", 1)[0], "chats": set()})
        bot["chats"].update(str(c) for c in d["chat_ids"])
    return out


async def _send(tok: str, chat_id: str, text: str) -> None:
    from . import telegram_bot

    for part in chunks(text):
        await telegram_bot._checked(tok, "sendMessage", {"chat_id": chat_id, "text": part, "disable_web_page_preview": True})


async def poll_telegram_once(db: Session) -> int:
    """Read every report bot's new messages, answer the ones from listed chats. Returns how many were answered.
    The app's bot with "অতিথির মেসেজ ইনবক্সে আনুন" on (social_telegram.py) is read here too — one reader per bot:
    a private chat that is not in the report list becomes a Social Inbox conversation."""
    from . import social_telegram, telegram_bot

    bots = _bots(db) if enabled(db) else {}
    for ib in social_telegram.inbox_bots(db):  # the main bot + every added bot with the inbox on
        bot = bots.setdefault(ib["token"], {"bot_id": ib["bot_id"], "chats": set()})
        bot["inbox"] = True
        bot["extra"] = bot.get("extra", True) and ib["extra"] and not bot["chats"]  # an added bot never answers Hermes
    answered = 0
    for tok, bot in bots.items():
        bot_id = bot["bot_id"]
        row = _setting(db, OFFSET_SETTING + bot_id)
        offset = int(row.value) if row and (row.value or "").isdigit() else 0
        try:
            updates = await telegram_bot._checked(tok, "getUpdates", {
                "offset": offset, "timeout": 0, "limit": 50, "allowed_updates": ["message", "channel_post", "my_chat_member"]})
        except telegram_bot.TelegramError as exc:
            logger.warning("hermes commands: bot %s not read: %s", bot_id, exc)
            continue
        items = []
        for_inbox = []
        for u in updates or []:
            item = tg_item(u, bot["chats"])
            offset = max(offset, int(u.get("update_id") or 0) + 1)
            if item is None:
                continue
            if bot.get("inbox") and not item["known"] and social_telegram.to_event(u, bot_id) is not None:
                for_inbox.append(u)  # a guest: the Social Inbox answers, not Hermes
                continue
            if bot.get("extra"):
                continue  # an added inbox bot: groups / channels / its own messages are not Hermes's business
            items.append(item)
        # keep the log + offset first: a crash while answering never makes the same message run twice
        _remember(db, bot_id, items)
        _put(db, OFFSET_SETTING + bot_id, str(offset), "Hermes Telegram offset")
        db.commit()
        for u in for_inbox:
            try:
                await social_telegram.take(u, bot_id, bool(bot.get("extra")))
            except Exception as exc:  # noqa: BLE001 - one message failing must not stop the others
                logger.warning("telegram inbox: update %s not taken: %s", u.get("update_id"), exc)
        for item in items:
            if not item["is_message"] or item["chat_id"] == bot_id:
                continue
            msg_text = next(((u.get("message") or u.get("channel_post") or {}).get("text") or "" for u in updates
                             if u.get("update_id") == item["update_id"]), item["text"])
            try:
                if item["known"]:
                    reply = await answer(db, msg_text, f"tg:{item['chat_id']}", item["chat_id"])
                    await _send(tok, item["chat_id"], reply)
                    answered += 1
                elif item["type"] == "private" and time.time() - _told_stranger.get(item["chat_id"], 0) > 3600:
                    _told_stranger[item["chat_id"]] = time.time()
                    await _send(tok, item["chat_id"], f"আপনার chat ID: {item['chat_id']}\nএই chat এখনো রিপোর্ট তালিকায় নেই — "
                                                       "অ্যাডমিন যোগ করলে এখান থেকে Hermes-কে প্রশ্ন / কমান্ড দিতে পারবেন।")
            except Exception as exc:  # noqa: BLE001 - one chat failing must not stop the others
                logger.warning("hermes commands: reply to %s failed: %s", item["chat_id"], exc)
    return answered


async def poll_telegram() -> None:
    """Scheduler job (every few seconds): one worker at a time."""
    from .database import SessionLocal

    from . import job_lock

    async with job_lock.only_one(LOCK_KEY) as mine:
        if not mine:
            return
        with SessionLocal() as db:
            try:
                await poll_telegram_once(db)
            except Exception:  # noqa: BLE001
                db.rollback()
                logger.exception("hermes commands: poll")


# ── Messenger ─────────────────────────────────────────────────────────────────

def is_commander(db: Session, contact: models.SocialContact) -> bool:
    """A Messenger recipient of the report list: their messages go to Hermes (not to the guest AI)."""
    if contact.channel != "messenger" or not enabled(db):
        return False
    from . import hermes_agent as ha

    return any(d["platform"] == "messenger" and contact.id in d["contact_ids"]
               for d in ha.load_config(db)["report"]["destinations"])


async def handle_messenger(db: Session, contact: models.SocialContact, text: str) -> None:
    from . import social_bot

    reply = await answer(db, text, f"ms:{contact.id}", contact.external_id)
    for part in chunks(reply, 1900):
        try:
            pid = await social_bot.send_text("messenger", contact.external_id, part, channel_id=contact.channel_id)
            social_bot.store_message(db, contact, direction="out", sender="bot", body=part, provider_id=pid, status="sent")
        except Exception as exc:  # noqa: BLE001
            social_bot.store_message(db, contact, direction="out", sender="bot", body=part, status="failed", error=str(exc)[:500])
    db.commit()


# ── the "Hermes" profile in the app's own internal chat (সব চ্যাট → Hermes) ─────────────────────────────────
# Unlike Telegram / Messenger, the person is logged in: questions run with THEIR OWN staff ticket (their scope).
# Each exchange is one HermesRun row (kind "chat", asked_by = the person) — that is the chat history.
CHAT_COMMANDS = [
    ("/help", "কমান্ডের তালিকা", False),
    ("/report", "আজকের রিপোর্ট (সংখ্যা)", False),
    ("/mode", "এখন অতিথিদের কে উত্তর দিচ্ছে", False),
    ("/guest", "অতিথির সংক্ষিপ্ত প্রোফাইল — যেমন /guest রহিম বা /guest 01711…", False),
    ("/tasks", "আমার আজকের বাকি ফলোআপ / করণীয়", False),
    ("/brief", "আজকের সারাংশ — করণীয়, রিমাইন্ডার, উত্তরের অপেক্ষায় অতিথি (প্রতিদিন সকালেও নিজে আসে)", False),
    ("/next", "অতিথির পরের করণীয় — যেমন /next রহিম বা /next 01711… (কারণসহ পরামর্শ)", "guests.view"),
    # everyday skills (staff_skills.py — the AI chat has the same ones)
    ("/today", "আমার আজকের কাজ — আজকের ও সময় পেরোনো করণীয় / ফলোআপ, আজকের রিমাইন্ডার", False),
    ("/unread", "না-পড়া সারাংশ — নোটিফিকেশন, চ্যাট, নোটিশ, সোশ্যাল ইনবক্স", False),
    ("/myperf", "আমার পারফরম্যান্স — যেমন /myperf, /myperf সপ্তাহ, /myperf মাস", False),
    ("/history", "অতিথির পুরো ইতিহাস — যেমন /history রহিম বা /history 01711…", "guests.view"),
    ("/changes", "দৈনিক পরিবর্তন — আজ কী কী বদলেছে; /changes গতকাল বা /changes 2026-11-20", "reports.view"),
    ("/followup", "অতিথিতে ফলোআপ — /followup নাম বা ফোন | কখন | নোট (আগে প্রিভিউ, তারপর হ্যাঁ)", "guests.manage"),
    ("/done", "করণীয় সম্পন্ন — /done করণীয়ের নম্বর বা অতিথির নাম (আগে প্রিভিউ)", "tasks.view"),
    ("/remind", "নিজের রিমাইন্ডার — /remind কখন | কী মনে করাবে (আগে প্রিভিউ)", False),
    ("/program", "প্রোগ্রামের রেজিস্ট্রেশন ও পেমেন্ট — যেমন /program Orientation", False),
    ("/template", "ডেটা দেখে মেসেজের খসড়া লিখে দেবে — যেমন /template কালকের ক্লাসের রিমাইন্ডার", False),
    ("/team", "টিমের অনেককে / গ্রুপে একসাথে মেসেজ — আগে টেমপ্লেট, তারপর প্রাপক, রিভিউ ও এডিট করে পাঠান", "chat.use"),
    ("/learn", "AI-কে স্থায়ী নির্দেশ দিন — যেমন /learn ফি জিজ্ঞেস করলে সবসময় রেজিস্ট্রেশন লিংকও দেবে", "knowledge.edit"),
    ("/teach", "AI-কে উত্তর শেখান — যেমন /teach অফিস কখন খোলা = সকাল ১০টা থেকে সন্ধ্যা ৬টা", "knowledge.edit"),
    ("/rules", "AI-কে দেওয়া স্থায়ী নির্দেশ ও শেখানো উত্তরের তালিকা", "knowledge.view"),
    ("/forget", "একটি নির্দেশ / শেখানো উত্তর বন্ধ করুন — যেমন /forget 12", "knowledge.edit"),
    ("/telegram", "Telegram-এ মেসেজ পাঠান (আগে প্রিভিউ; শুধু Super Admin)", True),
    ("/messenger", "Messenger-এ নিজের গ্রুপের / গ্লোবাল অতিথিকে মেসেজ পাঠান (আগে প্রিভিউ, ২৪ ঘণ্টার নিয়ম)", "hermes.send_external"),
    ("/whatsapp", "WhatsApp-এ নিজের গ্রুপের / গ্লোবাল অতিথিকে মেসেজ পাঠান (আগে প্রিভিউ, ২৪ ঘণ্টার নিয়ম)", "hermes.send_external"),
    ("/email", "নিজের গ্রুপের / গ্লোবাল অতিথিকে ইমেইল পাঠান (আগে প্রিভিউ)", "hermes.send_external"),
    ("/notify", "নিজের গ্রুপের / গ্লোবাল অতিথিদের জানানোর তালিকার আপডেট পাঠান (আগে প্রিভিউ)", "hermes.send_external"),
    ("/test", "অতিথি হয়ে Hermes-কে প্রশ্ন (কাউকে পাঠানো হয় না) — যেমন /test কোর্স ফি কত?", True),
]
SEND_PLATFORMS = ("telegram", "messenger", "whatsapp", "email", "team", "notify")
TEAM_MAX = 200  # /team: people + groups in one send (other platforms: 20)
NAME_SLOTS = ("{নাম}", "[নাম]", "{name}")  # /team: replaced with each person's name in a direct message
CHAT_DOWN = "Hermes এখন উত্তর দিতে পারছে না। একটু পরে আবার চেষ্টা করুন। আজকের সংখ্যা: /report"


def chat_allowed(db: Session, user: models.User) -> bool:
    from . import hermes_agent as ha

    return bool(user and user.is_active and ha.may_analyse(db, user))


def may_send_external(db: Session, user: models.User, platform: str) -> bool:
    if user.is_super_admin:
        return True
    if platform == "telegram":
        return False
    if platform not in ("messenger", "whatsapp", "email", "notify"):
        return False
    from .permissions import has_perm

    return has_perm(db, user, "hermes.send_external")


def _may(db: Optional[Session], user: models.User, need: Any) -> bool:
    if need is False or user.is_super_admin:
        return True
    if need is True or db is None:
        return False
    from . import permissions

    return permissions.has_perm(db, user, need)


def chat_commands(user: models.User, db: Optional[Session] = None) -> list[dict[str, str]]:
    return [{"command": c, "text": t} for c, t, need in CHAT_COMMANDS if _may(db, user, need)]


def chat_help(user: models.User, db: Optional[Session] = None) -> str:
    lines = ["Hermes কমান্ড:"] + [f"{c['command']} — {c['text']}" for c in chat_commands(user, db)]
    lines.append("অন্য যেকোনো প্রশ্ন লিখুন — যেমন \"Orientation-এ গত ৭ দিনে কতজন রেজিস্ট্রেশন করেছে?\" — "
                 "Hermes আপনার দেখার অধিকারের ডেটা থেকে উত্তর দেয়।")
    lines.append("সফটওয়্যারের পেজ বা feature কোথায় / কীভাবে ব্যবহার করবেন তাও সরাসরি জিজ্ঞেস করুন; প্রাসঙ্গিক ডকুমেন্টেশন দেখে উত্তর দেব।")
    return "\n".join(lines)


_SOFTWARE_HELP_INTENTS = (
    "how to", "how do i", "how can i", "where is", "where can i", "where do i", "which page", "which menu",
    "kivabe", "ki vabe", "kothay", "kothae", "kothay pabo", "kivabe korbo", "ki vabe korbo",
    "কীভাবে", "কিভাবে", "কোথায়", "কোথায়", "কোন পেজ", "কোন পাতা", "কোন মেনু", "কীভাবে ব্যবহার", "কিভাবে ব্যবহার",
)
_SOFTWARE_HELP_EXPLICIT = (
    "documentation", "docs", "ডকুমেন্টেশন", "সফটওয়্যার গাইড", "software guide", "কি কি করতে পারে",
    "কী কী করতে পারে", "ki ki korte pare", "hermes ki ki kaj", "what can hermes do",
    "amar access", "আমার access", "আমার অনুমতি",
)
_SOFTWARE_HELP_TOPICS = (
    "software", "সফটওয়্যার", "app", "crm", "page", "menu", "setting", "feature", "button",
    "পেজ", "পাতা", "মেনু", "সেটিং", "ফিচার", "বোতাম", "অনুমতি", "permission", "workflow", "করণীয়",
    "task", "guest", "অতিথি", "lead", "লিড", "report", "রিপোর্ট", "filter", "ফিল্টার", "search", "খুঁজ",
    "followup", "reminder", "sheet", "চ্যাট", "widget", "উইজেট", "hermes", "হার্মিস", "ai", "এআই",
    "login", "sign in", "profile", "প্রোফাইল", "রেজিস্ট্রেশন",
)


def is_software_help_question(message: str) -> bool:
    lowered = (message or "").strip().lower()
    if any(phrase in lowered for phrase in _SOFTWARE_HELP_EXPLICIT):
        return True
    has_how_to = any(phrase in lowered for phrase in _SOFTWARE_HELP_INTENTS)
    has_software_topic = any(topic in lowered for topic in _SOFTWARE_HELP_TOPICS)
    return has_how_to and has_software_topic


def chat_row(run: models.HermesRun) -> dict[str, Any]:
    row = {"id": run.id, "kind": run.kind, "question": run.question, "reply": run.reply, "status": run.status,
           "latency_ms": run.latency_ms, "at": run.created_at.isoformat() if run.created_at else None}
    if run.kind == "send":
        try:
            row["send"] = json.loads(run.question or "{}")
        except ValueError:
            row["send"] = {}
        row["question"] = ""
    elif run.kind == "skill":  # a /followup /done /remind preview: "হ্যাঁ" / "বাতিল" in the chat (staff_skills.py)
        from . import staff_skills

        row["skill"] = staff_skills.run_out(run)
        row["question"] = row["skill"]["command"]
    return row


def chat_history(db: Session, user: models.User, limit: int = 100) -> list[dict[str, Any]]:
    rows = (db.query(models.HermesRun).filter(models.HermesRun.kind.in_(("chat", "send", "skill", "brief")),
                                              models.HermesRun.asked_by == user.id)
            .order_by(models.HermesRun.id.desc()).limit(limit).all())
    return [chat_row(r) for r in reversed(rows)]


# ── app-side tools (work without Hermes; always the caller's own scope) ─────────────────────────────────────
def _guest_lookup(db: Session, user: models.User, q: str) -> str:
    from sqlalchemy import or_

    from . import permissions

    if not (user.is_super_admin or permissions.has_perm(db, user, "guests.view")):
        return "অতিথির প্রোফাইল দেখার অনুমতি নেই (guests.view)।"
    q = (q or "").strip()
    if len(q) < 2:
        return "নাম, ফোন বা ইমেইলের অন্তত ২টি অক্ষর লিখুন — যেমন /guest রহিম"
    C = models.Customer
    digits = "".join(ch for ch in q if ch.isdigit())
    cond = [C.full_name.ilike(f"%{q}%"), C.email.ilike(f"%{q}%")]
    if len(digits) >= 4:
        cond.append(C.mobile.ilike(f"%{digits[-10:]}%"))
    query = db.query(C).filter(or_(*cond))
    clause = permissions.customer_scope_clause(db, user)
    if clause is not None:
        query = query.filter(clause)
    rows = query.order_by(C.full_name.asc()).limit(5).all()
    if not rows:
        return f"\"{q}\" নামে / নম্বরে আপনার দেখার মধ্যে কোনো অতিথি পাওয়া যায়নি।"
    out = []
    for c in rows:
        regs = db.query(models.Registration).filter(models.Registration.customer_id == c.id).count()
        task = (db.query(models.Task).filter(models.Task.customer_id == c.id, models.Task.status == "pending")
                .order_by(models.Task.due_date.asc()).first())
        line = [f"• {c.full_name or 'নামহীন'}", f"  ফোন: {c.mobile or '—'} · ইমেইল: {c.email or '—'}",
                f"  স্টেজ: {c.stage or '—'} · রেজিস্ট্রেশন: {regs}"]
        if task:
            line.append(f"  পরের ফলোআপ: {task.due_date.strftime('%d/%m/%Y') if task.due_date else 'তারিখ নেই'}")
        line.append(f"  প্রোফাইল: /admin/customers/{c.id}")
        out.append("\n".join(line))
    return "\n\n".join(out)


def _my_tasks(db: Session, user: models.User) -> str:
    from datetime import timedelta

    from .models import bd_now

    end = bd_now().replace(tzinfo=None, hour=23, minute=59, second=59, microsecond=0)
    rows = (db.query(models.Task).filter(models.Task.assigned_to == user.id, models.Task.status == "pending",
                                         (models.Task.due_date.is_(None)) | (models.Task.due_date <= end))
            .order_by(models.Task.due_date.asc()).limit(20).all())
    if not rows:
        return "আজ আপনার কোনো বাকি করণীয় নেই।"
    late = end - timedelta(days=1)
    names = {c.id: c.full_name for c in db.query(models.Customer).filter(
        models.Customer.id.in_([t.customer_id for t in rows if t.customer_id] or ["-"]))}
    lines = [f"আজকের বাকি করণীয় ({len(rows)}টি):"]
    for t in rows:
        due = t.due_date.strftime("%d/%m") if t.due_date else "তারিখ নেই"
        flag = " — সময় পেরিয়েছে" if t.due_date and t.due_date < late.replace(hour=0, minute=0) else ""
        lines.append(f"• {names.get(t.customer_id) or t.title} · {due}{flag}")
    return "\n".join(lines)


def _program(db: Session, user: models.User, name: str) -> str:
    from . import hermes_agent as ha

    name = (name or "").strip().lower()
    rows = ha.tool_count_by_project(db, {}, user=user, internal=True).get("results") or []
    if name:
        rows = [r for r in rows if name in str(r.get("program") or "").lower()]
    if not rows:
        return "এই নামে আপনার দেখার মধ্যে কোনো প্রোগ্রাম পাওয়া যায়নি।" if name else "কোনো প্রোগ্রামের হিসাব নেই।"
    lines = []
    for r in rows[:15]:
        pays = r.get("payments") or {}
        pay = ", ".join(f"{k}: {v}" for k, v in pays.items()) if isinstance(pays, dict) else str(pays)
        lines.append(f"• {r.get('program')}: রেজিস্ট্রেশন {r.get('registrations', 0)}" + (f" · পেমেন্ট — {pay}" if pay else ""))
    return "\n".join(lines)


TEMPLATE_INSTRUCTION = ("একটি মেসেজের খসড়া লেখো যা সরাসরি মানুষকে পাঠানো যাবে (বাংলায়, ভদ্র, ছোট)। দরকার হলে tool দিয়ে ডেটা দেখে "
                        "তারিখ / প্রোগ্রাম / সংখ্যা ঠিক বসাও। কোনো ভূমিকা বা ব্যাখ্যা নয় — শুধু মেসেজটি। "
                        "যে নাম বা তথ্য জানা নেই সেখানে [নাম] ধরনের ফাঁকা রাখো। বিষয়: ")


# ── teaching the AI from the chat (/learn /teach /rules /forget) — the same rows as AI এজেন্ট → AI-কে শেখান ──
def _teach_command(db: Session, user: models.User, word: str, rest: str) -> tuple[str, str]:
    """(status, reply). A rule is a standing instruction (always in force, built-in AI and Hermes); a lesson answers
    one kind of question. Rows are never deleted here: /forget only switches one off (it can be switched on again in
    AI এজেন্ট → AI-কে শেখান)."""
    from . import ai_learning

    need = "knowledge.view" if word == "/rules" else "knowledge.edit"
    if not _may(db, user, need):
        return "refused", f"এই কমান্ডের অনুমতি নেই ({need})।"
    if word == "/learn" and not ai_learning.may_teach_rules(db, user):  # a rule is for every guest
        return "refused", "এই কমান্ডের অনুমতি নেই (knowledge.approve) — স্থায়ী নিয়ম সব অতিথির উত্তরে লাগে।"
    if word == "/rules":
        rows = (db.query(models.AiLesson).filter(models.AiLesson.kind.in_(("rule", "lesson")), models.AiLesson.deleted_at.is_(None),
                                                 models.AiLesson.scope != ai_learning.ASSISTANT,
                                                 models.AiLesson.enabled.is_(True))
                .order_by(models.AiLesson.kind.desc(), models.AiLesson.id.desc()).limit(40).all())
        if not rows:
            return "ok", "এখনো কোনো নির্দেশ / শেখানো উত্তর নেই। নতুন: /learn … বা /teach প্রশ্ন = উত্তর"
        rules = [f"#{r.id} — {(r.instruction or '').strip()[:160]}" for r in rows if r.kind == "rule"]
        lessons = [f"#{r.id} — {(r.situation or '').strip()[:80]} → {((r.reply or r.instruction) or '').strip()[:80]}"
                   for r in rows if r.kind == "lesson"]
        parts = []
        if rules:
            parts.append("স্থায়ী নির্দেশ (সবসময় মানে):\n" + "\n".join(rules))
        if lessons:
            parts.append("শেখানো উত্তর:\n" + "\n".join(lessons))
        return "ok", "\n\n".join(parts) + "\n\nবন্ধ করতে: /forget নম্বর"
    if word == "/forget":
        num = rest.lstrip("#").strip()
        row = db.get(models.AiLesson, int(num)) if num.isdigit() else None
        if row is None or row.deleted_at is not None or row.kind not in ("rule", "lesson"):
            return "refused", "নম্বরটি ঠিক নেই — /rules দিয়ে তালিকা দেখুন, তারপর যেমন: /forget 12"
        if not ai_learning.may_teach(db, user, row.kind, row.scope):
            return "refused", "এই কমান্ডের অনুমতি নেই (knowledge.approve) — স্থায়ী নিয়ম সব অতিথির উত্তরে লাগে।"
        if not row.enabled:
            return "ok", f"#{row.id} আগেই বন্ধ আছে।"
        ai_learning.update_lesson(db, row, {"enabled": False}, user)
        return "ok", f"#{row.id} বন্ধ করা হলো — AI আর এটি মানবে না। আবার চালু: AI এজেন্ট → AI-কে শেখান।"
    if not rest or len(rest) < 4:
        return "refused", ("নির্দেশটি লিখুন — যেমন: /learn অতিথি ফি জিজ্ঞেস করলে সবসময় রেজিস্ট্রেশন লিংকও দেবে"
                           if word == "/learn" else "লিখুন: /teach অতিথি কী জিজ্ঞেস করলে = সঠিক উত্তর")
    try:
        if word == "/learn":
            out = ai_learning.save_instruction(db, {"kind": "rule", "situation": rest[:120], "instruction": rest, "scope": "all",
                                                    "source": "manual"}, user, reason="Hermes /learn")
            row = out["row"]
            if out["replaced"]:
                return "ok", (f"✓ একই বিষয়ের আগের নির্দেশ #{row.id} বদলে দেওয়া হলো (আগের লেখা ইতিহাসে আছে)।\n"
                              f"আগে ছিল: {(out['replaced'].get('instruction') or '')[:200]}\nএখন: {rest}")
            return "ok", (f"✓ নির্দেশ #{row.id} সংরক্ষণ হলো — এখন থেকে অতিথির প্রতিটি উত্তরে মানবে (বিল্ট-ইন AI ও Hermes দুটোই)।\n"
                          f"নির্দেশ: {rest}\nবন্ধ করতে: /forget {row.id}")
        for sep in ("=>", "→", "="):
            if sep in rest:
                situation, answer = (x.strip() for x in rest.split(sep, 1))
                break
        else:
            return "refused", "প্রশ্ন আর উত্তরের মাঝে = দিন — যেমন: /teach অফিস কখন খোলা = সকাল ১০টা থেকে সন্ধ্যা ৬টা"
        if len(situation) < 2 or len(answer) < 2:
            return "refused", "দুই দিকেই লিখুন — বামে অতিথি কী জিজ্ঞেস করেন, ডানে সঠিক উত্তর।"
        out = ai_learning.save_instruction(db, {"kind": "lesson", "situation": situation, "reply": answer, "scope": "all",
                                                "source": "manual"}, user, reason="Hermes /teach")
        row = out["row"]
        return "ok", (("✓ আগের উত্তর বদলে দেওয়া হলো" if out["replaced"] else "✓ শেখানো হলো") + f" (#{row.id}) — অতিথি \"{situation[:80]}\" ধরনের কিছু জিজ্ঞেস করলে AI এই উত্তর দেবে:\n{answer}\n"
                      f"বন্ধ করতে: /forget {row.id}")
    except ai_learning.NeedsChoice as exc:
        listed = "\n".join(f"#{x['id']}: {(x['text'] or x['situation'])[:120]}" for x in exc.similar)
        return "refused", ("একই বিষয়ে আগের নির্দেশ থাকতে পারে:\n" + listed
                           + "\nবদলাতে: AI এজেন্ট → AI-কে শেখানো পাতায় সেটি খুলে বদলান, বা /forget <id> দিয়ে বন্ধ করে আবার দিন।")
    except ValueError as exc:
        return "refused", str(exc)


def _team_label(db: Session, kind: str, ref: str) -> str:
    if kind == "u":
        u = db.get(models.User, ref)
        return u.name if u else ref
    g = db.get(models.Group, ref)
    return f"গ্রুপ: {g.name}" if g else ref


def _team_recipients(db: Session, user: models.User, q: str) -> list[dict[str, Any]]:
    """/team: active staff (anyone may be messaged in the internal chat) and the groups this person is in
    (Super Admin: every group). to = "u:<user id>" / "g:<group id>"."""
    from sqlalchemy import or_

    out: list[dict[str, Any]] = []
    G = models.Group
    groups = db.query(G).filter(G.is_active.is_(True))
    if not user.is_super_admin:
        mine = [gid for (gid,) in db.query(models.GroupMember.group_id).filter(models.GroupMember.user_id == user.id).all()]
        groups = groups.filter(G.id.in_(mine or ["-"]))
    if q:
        groups = groups.filter(G.name.ilike(f"%{q}%"))
    for g in groups.order_by(G.name.asc()).limit(20).all():
        n = db.query(models.GroupMember).filter(models.GroupMember.group_id == g.id).count()
        out.append({"to": f"g:{g.id}", "label": f"গ্রুপ: {g.name}", "account": "", "note": f"{n} জন সদস্য", "kind": "group"})
    U = models.User
    users = db.query(U).filter(U.is_active.is_(True), U.id != user.id)
    if q:
        users = users.filter(or_(U.name.ilike(f"%{q}%"), U.username.ilike(f"%{q}%"), U.email.ilike(f"%{q}%")))
    for u in users.order_by(U.name.asc()).limit(40).all():
        out.append({"to": f"u:{u.id}", "label": u.name or u.username, "account": "", "note": u.role or "", "kind": "user"})
    return out


def _team_resolve(db: Session, user: models.User, to: list[str]) -> list[dict[str, Any]]:
    items = []
    for raw in to:
        kind, _, ref = str(raw).partition(":")
        label = _team_label(db, kind, ref) if kind in ("u", "g") else str(raw)
        if kind == "u":
            u = db.get(models.User, ref)
            ok = bool(u and u.is_active and u.id != user.id)
            note = "" if ok else ("নিজেকে নয়" if u and u.id == user.id else "ইউজার পাওয়া যায়নি / সক্রিয় নন")
        elif kind == "g":
            g = db.get(models.Group, ref)
            member = user.is_super_admin or bool(db.query(models.GroupMember).filter(
                models.GroupMember.group_id == ref, models.GroupMember.user_id == user.id).first())
            ok = bool(g and g.is_active and member)
            note = "" if ok else ("আপনি এই গ্রুপের সদস্য নন" if g else "গ্রুপ পাওয়া যায়নি")
        else:
            ok, note = False, "প্রাপক ঠিক নেই"
        items.append({"to": str(raw), "label": label, "ok": ok, "note": note})
    return items


def personal(body: str, name: str) -> str:
    for slot in NAME_SLOTS:
        body = body.replace(slot, name)
    return body


MAX_SEND_ATTACHMENTS = 30
MAX_EMAIL_ATTACHMENT_BYTES = 18 * 1024 * 1024


def _checked_send_attachments(user_id: str, attachments: Optional[list[Any]], platform: str = "") -> list[dict[str, Any]]:
    """Keep only files uploaded by this user; derive stored size and type from the local file."""
    from .routers import chat as chat_router

    checked = []
    seen = set()
    total = 0
    for item in attachments or []:
        raw = item.model_dump() if hasattr(item, "model_dump") else item.dict() if hasattr(item, "dict") else item
        url = chat_router._checked_attachment(raw.get("url"), user_id)
        if not url or url in seen:
            continue
        seen.add(url)
        path = chat_router._attachment_path(url)
        if not path:
            raise ValueError("সংযুক্তি পাওয়া যায়নি")
        name = os.path.basename(str(raw.get("name") or os.path.basename(path)).replace("\\", "/"))
        name = name.replace("\r", "").replace("\n", "")[:255] or os.path.basename(path)
        from .upload_compression import upload_size

        size = upload_size(path)
        total += size
        ext = os.path.splitext(path)[1].lower()
        kind = "image" if ext in chat_router.IMAGE_EXTENSIONS else "file"
        mime = mimetypes.guess_type(name)[0] or str(raw.get("mime") or "application/octet-stream")
        checked.append({"url": url, "name": name, "size": size, "mime": mime[:120], "kind": kind})
    if len(checked) > MAX_SEND_ATTACHMENTS:
        raise ValueError(f"একবারে সর্বোচ্চ {MAX_SEND_ATTACHMENTS}টি সংযুক্তি পাঠানো যাবে")
    if platform == "email" and total > MAX_EMAIL_ATTACHMENT_BYTES:
        raise ValueError("ইমেইলের সব সংযুক্তি মিলিয়ে সর্বোচ্চ 18 MB হতে পারবে")
    return checked


def _read_send_attachment(item: dict[str, Any]) -> bytes:
    from .routers import chat as chat_router

    path = chat_router._attachment_path(item.get("url") or "")
    from .upload_compression import read_upload, upload_exists

    if not path or not upload_exists(path):
        raise ValueError(f"সংযুক্তি পাওয়া যায়নি: {item.get('name') or 'ফাইল'}")
    return read_upload(path)


# ── sending to platforms from the chat: a preview first, only "পাঠান" sends (Super Admin; /team: chat.use) ──────


def _window_open(contact: models.SocialContact) -> bool:
    from datetime import timedelta

    from .models import bd_now

    last = contact.last_inbound_at
    if not last:
        return False
    try:
        return bd_now() - last < timedelta(hours=24)
    except TypeError:
        return bd_now().replace(tzinfo=None) - last.replace(tzinfo=None) < timedelta(hours=24)


def _notify_list_items(db: Session, user: models.User, topic_id: str | int,
                       request_ids: Optional[list[str]] = None) -> tuple[Optional[models.NotifyTopic], list[dict[str, Any]]]:
    from . import notify_lists, social_access

    try:
        topic = db.get(models.NotifyTopic, int(topic_id))
    except (TypeError, ValueError):
        topic = None
    if request_ids is None:
        ids = ([row.id for row in db.query(models.NotifyRequest.id)
                .filter(models.NotifyRequest.topic_id == (topic.id if topic else -1),
                        models.NotifyRequest.status == "waiting").order_by(models.NotifyRequest.id).all()])
    else:
        ids = []
        for value in request_ids:
            try:
                ids.append(int(value))
            except (TypeError, ValueError):
                ids.append(-1)

    items = []
    for request_id in ids:
        req = db.get(models.NotifyRequest, request_id) if request_id > 0 else None
        if req is None or topic is None or req.topic_id != topic.id:
            items.append({"to": str(request_id), "label": "অতিথির তালিকার এন্ট্রি", "ok": False,
                          "note": "তালিকার অতিথি পাওয়া যায়নি"})
            continue
        contact = db.get(models.SocialContact, req.contact_id)
        if contact is None:
            items.append({"to": str(req.id), "label": "অতিথি", "ok": False, "note": "অতিথির কথোপকথন নেই"})
            continue
        try:
            social_access.check_contact(db, user, contact)
        except Exception:  # noqa: BLE001 - do not expose another user's contact
            items.append({"to": str(req.id), "label": "অতিথি", "ok": False, "note": "এই অতিথি আপনার দেখার মধ্যে নেই"})
            continue
        if req.status != "waiting":
            items.append({"to": str(req.id), "label": contact.profile_name or contact.name or contact.external_id,
                          "ok": False, "note": "এই অতিথি আর অপেক্ষার তালিকায় নেই"})
            continue
        if topic.status == "done":
            items.append({"to": str(req.id), "label": contact.profile_name or contact.name or contact.external_id,
                          "ok": False, "note": "বিষয়টির তালিকা বন্ধ"})
            continue
        if str(contact.external_id or "").startswith(("aitest-", "demo-")):
            items.append({"to": str(req.id), "label": contact.profile_name or contact.name or contact.external_id,
                          "ok": False, "note": "পরীক্ষা / ডেমো অতিথিকে পাঠানো যাবে না"})
            continue
        open_ = notify_lists.window_open(db, contact)
        items.append({
            "to": str(req.id),
            "label": contact.profile_name or contact.name or contact.external_id,
            "account": contact.channel,
            "ok": open_,
            "note": "" if open_ else "শেষ মেসেজের ২৩ ঘণ্টা পেরিয়েছে — Meta এখন মেসেজ নিতে নাও পারে",
            "window_open": open_,
        })
    return topic, items


def recipients(db: Session, user: models.User, platform: str, q: str = "") -> list[dict[str, Any]]:
    """Who can be picked for a platform (search). Telegram: chats of the report list + chats that wrote to its bots."""
    from sqlalchemy import or_

    from . import hermes_agent as ha, social_access

    q = (q or "").strip().lower()
    out: list[dict[str, Any]] = []
    if platform == "team":
        return _team_recipients(db, user, q)
    if platform == "notify":
        from . import notify_lists

        topics = (db.query(models.NotifyTopic).filter(models.NotifyTopic.status.in_(("open", "update")))
                  .order_by(models.NotifyTopic.id.desc()).limit(500).all())
        for topic in topics:
            if q and q not in f"{topic.title} {topic.keywords or ''}".lower():
                continue
            if user.is_super_admin:
                count = notify_lists.waiting_count(db, topic)
            else:
                visible = social_access.visible_clause(db, user)
                waiting = (db.query(models.NotifyRequest.id)
                           .join(models.SocialContact, models.SocialContact.id == models.NotifyRequest.contact_id)
                           .filter(models.NotifyRequest.topic_id == topic.id,
                                   models.NotifyRequest.status == "waiting"))
                if visible is not None:
                    waiting = waiting.filter(visible)
                count = waiting.count()
            if count:
                out.append({"to": str(topic.id), "label": topic.title, "account": str(topic.id),
                            "note": f"{count} জন অপেক্ষায়", "count": count})
        return out[:100]
    if platform == "telegram":
        seen = set()
        for d in ha.load_config(db)["report"]["destinations"]:
            if d["platform"] != "telegram":
                continue
            for c in d["chat_ids"]:
                key = (d["id"], c)
                if key not in seen:
                    seen.add(key)
                    out.append({"to": c, "label": f"{c} · {d['name']}", "account": d["id"], "note": "রিপোর্ট তালিকা"})
        for tok, bot in _bots(db).items():
            for x in read_log(db, bot["bot_id"]):
                if x["chat_id"] == bot["bot_id"] or any(o["to"] == x["chat_id"] for o in out):
                    continue
                acc = next((d["id"] for d in ha.load_config(db)["report"]["destinations"]
                            if d["platform"] == "telegram" and ha.dest_token(db, d) == tok), "shared")
                out.append({"to": x["chat_id"], "label": f"{x['chat'] or x['chat_id']} ({x['chat_id']})", "account": acc,
                            "note": "bot-এ লিখেছেন"})
        if q:
            out = [o for o in out if q in o["label"].lower()]
        return out[:30]
    if platform in ("messenger", "whatsapp"):
        C = models.SocialContact
        query = db.query(C).filter(C.channel == platform, C.blocked_at.is_(None), ~C.external_id.like("aitest-%"), ~C.external_id.like("demo-%"))
        if q:
            query = query.filter(or_(C.profile_name.ilike(f"%{q}%"), C.name.ilike(f"%{q}%"), C.phone.ilike(f"%{q}%"),
                                     C.external_id.ilike(f"%{q}%")))
        clause = social_access.visible_clause(db, user)
        if clause is not None:
            query = query.filter(clause)
        rows = query.order_by(C.last_message_at.desc().nullslast()).limit(60).all()
        for c in rows:
            try:
                social_access.check_contact(db, user, c)
            except Exception:  # noqa: BLE001 - not this person's guest
                continue
            out.append({"to": str(c.id), "label": c.profile_name or c.name or c.external_id, "account": str(c.channel_id or ""),
                        "note": "২৪ ঘণ্টা খোলা" if _window_open(c) else "২৪ ঘণ্টা বন্ধ", "window_open": _window_open(c)})
        return out[:30]
    if platform == "email":
        from . import permissions

        C = models.Customer
        query = db.query(C).filter(C.email.isnot(None), C.email != "")
        if q:
            query = query.filter(or_(C.full_name.ilike(f"%{q}%"), C.email.ilike(f"%{q}%")))
        clause = permissions.customer_scope_clause(db, user)
        if clause is not None:
            query = query.filter(clause)
        return [{"to": c.email, "label": f"{c.full_name or c.email} <{c.email}>", "account": "", "note": "অতিথি"}
                for c in query.order_by(C.full_name.asc()).limit(30).all()]
    return []


def _resolve(db: Session, user: models.User, platform: str, account: str, to: list[str]) -> tuple[str, list[dict[str, Any]]]:
    """(from-account label, recipients with ok / note) — nothing is sent here."""
    from . import hermes_agent as ha, social_access, telegram_bot

    items: list[dict[str, Any]] = []
    if platform == "team":
        return "অভ্যন্তরীণ চ্যাট (আপনার নামে)", _team_resolve(db, user, to)
    if platform == "notify":
        topic, items = _notify_list_items(db, user, account, to)
        return f"জানানোর তালিকা · {topic.title}" if topic else "জানানোর তালিকা", items
    if platform == "telegram":
        d = next((x for x in ha.load_config(db)["report"]["destinations"] if x["id"] == account and x["platform"] == "telegram"), None)
        tok = ha.dest_token(db, d) if d else telegram_bot.token(db)
        bot_id = tok.split(":", 1)[0] if tok else ""
        name = (d["name"] + " — " if d else "") + ("আলাদা bot" if d and d.get("bot") == "own" else "সেটিংসের bot")
        for c in to:
            c = str(c).strip()
            if not tok:
                items.append({"to": c, "label": c, "ok": False, "note": "Telegram bot সংযুক্ত নেই"})
            elif c == bot_id:
                items.append({"to": c, "label": c, "ok": False, "note": "এটা bot-এর নিজের ID — প্রাপকের ID দিন"})
            elif not (c.lstrip("-").isdigit() or (c.startswith("@") and len(c) > 5)):
                items.append({"to": c, "label": c, "ok": False, "note": "chat ID সংখ্যা বা @channel হবে"})
            else:
                items.append({"to": c, "label": c, "ok": True, "note": ""})
        return name, items
    if platform in ("messenger", "whatsapp"):
        account_name = ""
        for c in to:
            contact = db.get(models.SocialContact, int(c)) if str(c).isdigit() else None
            if contact is None or contact.channel != platform:
                items.append({"to": str(c), "label": str(c), "ok": False, "note": "কথোপকথন পাওয়া যায়নি"})
                continue
            try:
                social_access.check_contact(db, user, contact)
            except Exception:  # noqa: BLE001
                items.append({"to": str(c), "label": str(c), "ok": False, "note": "এই অতিথি আপনার দেখার মধ্যে নেই"})
                continue
            ch = db.get(models.SocialChannel, contact.channel_id) if contact.channel_id else None
            account_name = account_name or (ch.display_name or ch.external_id if ch else platform)
            open_ = _window_open(contact)
            items.append({"to": str(contact.id), "label": contact.profile_name or contact.name or contact.external_id, "ok": open_,
                          "note": "" if open_ else ("২৪ ঘণ্টার বেশি আগে শেষ মেসেজ — Meta এখন পৌঁছাতে দেবে না" if platform == "messenger"
                                                     else "২৪ ঘণ্টার বাইরে — শুধু অনুমোদিত template যায়, সাধারণ লেখা নয়")})
        return account_name or platform, items
    # e-mail
    import re as _re
    from sqlalchemy import func

    for c in to:
        c = str(c).strip().lower()
        valid = bool(_re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", c))
        if valid and not user.is_super_admin:
            from . import permissions

            visible_customer = db.query(models.Customer.id).filter(func.lower(models.Customer.email) == c)
            scope = permissions.customer_scope_clause(db, user)
            if scope is not None:
                visible_customer = visible_customer.filter(scope)
            valid = visible_customer.first() is not None
        note = "" if valid else ("অতিথির ইমেইল আপনার গ্রুপ / গ্লোবাল scope-এ নেই" if _re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", c)
                                 else "ইমেইল ঠিক নেই")
        items.append({"to": c, "label": c, "ok": valid, "note": note})
    return "ইমেইল (SMTP)", items


def send_preview(db: Session, user: models.User, platform: str, account: str, to: list[str], text: str,
                 subject: str = "", attachments: Optional[list[Any]] = None) -> dict[str, Any]:
    """Step 1: what WOULD go where — stored as a pending HermesRun (kind "send"); nothing leaves the app."""
    if platform not in SEND_PLATFORMS:
        raise ValueError("প্ল্যাটফর্ম: telegram, messenger, whatsapp, email, team বা notify")
    to = list(dict.fromkeys(str(x).strip() for x in (to or []) if str(x).strip()))
    if platform == "notify" and len(to) > 1:
        raise ValueError("একবারে একটি বিষয়ের জানানোর তালিকা বাছুন")
    to = to[:TEAM_MAX if platform == "team" else 20]
    text = (text or "").strip()[:4000]
    attachments = _checked_send_attachments(user.id, attachments, platform)
    if not to:
        raise ValueError("অন্তত একজন প্রাপক বাছুন")
    if platform == "notify" and attachments:
        raise ValueError("জানানোর তালিকায় আপাতত শুধু লেখা পাঠানো যাবে")
    if not text and not attachments:
        raise ValueError("মেসেজ লিখুন বা সংযুক্তি যোগ করুন")
    if platform == "notify":
        if account and account != to[0]:
            raise ValueError("বাছা বিষয়ের তালিকা মেলেনি")
        topic_id = to[0]
        topic, items = _notify_list_items(db, user, topic_id)
        if topic is None or topic.status == "done":
            raise ValueError("খোলা বিষয়ের তালিকা বাছুন")
        if not items:
            raise ValueError("এই বিষয়ের অপেক্ষার তালিকায় কোনো অতিথি নেই")
        account = str(topic.id)
        acc_name = f"Social Inbox · {topic.title}"
    else:
        acc_name, items = _resolve(db, user, platform, account, to)
    meta = {"platform": platform, "account": account or "", "account_name": acc_name, "recipients": items,
            "subject": (subject or "").strip()[:200], "attachments": attachments, "result": []}
    run = models.HermesRun(kind="send", status="pending", asked_by=user.id, question=json.dumps(meta, ensure_ascii=False), reply=text)
    db.add(run)
    db.commit()
    return chat_row(run)


async def send_confirm(db: Session, user: models.User, run_id: int, text: Optional[str] = None) -> dict[str, Any]:
    """Step 2 ("পাঠান"): send the stored preview — once. Each recipient's result is kept on the row."""
    from . import email_outbox, hermes_agent as ha, social_bot, telegram_bot

    run = db.get(models.HermesRun, run_id)
    if run is None or run.kind != "send" or run.asked_by != user.id:
        raise LookupError("এই প্রিভিউ পাওয়া যায়নি")
    if run.status != "pending":
        raise ValueError("এটি আগেই পাঠানো / বাতিল হয়েছে")
    meta = json.loads(run.question or "{}")
    if text is not None and text.strip():
        run.reply = text.strip()[:4000]
    body = run.reply or ""
    attachments = _checked_send_attachments(user.id, meta.get("attachments") or [], meta.get("platform") or "")
    meta["attachments"] = attachments
    if not body and not attachments:
        raise ValueError("মেসেজ লিখুন বা সংযুক্তি যোগ করুন")
    # recheck now (the window may have closed, a token removed) — the preview's ok flags are not trusted
    _, items = _resolve(db, user, meta["platform"], meta.get("account", ""), [r["to"] for r in meta["recipients"]])
    results = []
    started = time.monotonic()
    for it in items:
        if not it["ok"]:
            results.append({"to": it["to"], "label": it["label"], "ok": False, "note": it["note"] or "পাঠানো যায়নি"})
            continue
        try:
            if meta["platform"] == "team":
                from .routers import chat as chat_router

                kind, _, ref = it["to"].partition(":")
                if kind == "u":
                    peer = db.get(models.User, ref)
                    chat_router.post_direct(db, user, ref, personal(body, (peer.name if peer else "") or ""), attachments)
                else:
                    chat_router.post_group(db, user, ref, personal(body, "সবাই"), attachments)
            elif meta["platform"] == "telegram":
                d = next((x for x in ha.load_config(db)["report"]["destinations"] if x["id"] == meta.get("account")), None)
                tok = ha.dest_token(db, d) if d else telegram_bot.token(db)
                if body:
                    for part in chunks(body):
                        await telegram_bot._checked(tok, "sendMessage", {"chat_id": it["to"], "text": part, "disable_web_page_preview": False})
                for attachment in attachments:
                    await telegram_bot.send_file(tok, it["to"], content=_read_send_attachment(attachment),
                                                 mime=attachment["mime"], name=attachment["name"])
            elif meta["platform"] == "notify":
                from . import notify_lists

                topic = db.get(models.NotifyTopic, int(meta.get("account") or 0))
                req = db.get(models.NotifyRequest, int(it["to"]))
                if topic is None or req is None or req.topic_id != topic.id:
                    raise ValueError("জানানোর তালিকার অতিথি পাওয়া যায়নি")
                result = await notify_lists.share(db, topic, body, [req], user)
                if result["sent"] != 1:
                    raise ValueError(req.error or "অতিথিকে জানানো যায়নি")
            elif meta["platform"] in ("messenger", "whatsapp"):
                contact = db.get(models.SocialContact, int(it["to"]))
                for attachment in attachments:
                    mime = attachment["mime"]
                    kind = social_bot.file_kind(mime)
                    if kind == "image" and mime not in ("image/jpeg", "image/png"):
                        kind = "file"
                    from . import social_persona  # sent for this staff member: their persona / name line

                    pid = await social_persona.send_file_as(db, contact, user, content=_read_send_attachment(attachment),
                                                            mime=mime, name=attachment["name"], kind=kind)
                    social_bot.store_message(
                        db, contact, direction="out", sender="agent", body=f"📎 {attachment['name']}",
                        provider_id=pid, status="sent", user_id=user.id,
                        attachments=[{"type": kind, "url": attachment["url"], "name": attachment["name"]}],
                    )
                if body:
                    from . import social_persona

                    pid = await social_persona.send_text_as(db, contact, user, body)
                    social_bot.store_message(db, contact, direction="out", sender="agent", body=body, provider_id=pid, status="sent",
                                             user_id=user.id)
            else:
                import html as _html

                html = "<p>" + _html.escape(body).replace("\n", "<br>") + "</p>"
                oid = email_outbox.enqueue(db, None, it["to"], meta.get("subject") or "Quantum Foundation", html, None,
                                           attachments=attachments)
                db.commit()
                try:
                    email_outbox.kick(oid)
                except Exception:  # noqa: BLE001 - the outbox job retries every minute
                    pass
            note = ("জানানো হয়েছে" if meta["platform"] == "notify" else
                    "ইমেইল লাইনে দেওয়া হয়েছে" if meta["platform"] == "email" else "গেছে")
            results.append({"to": it["to"], "label": it["label"], "ok": True, "note": note})
        except Exception as exc:  # noqa: BLE001 - one recipient failing must not stop the others
            results.append({"to": it["to"], "label": it["label"], "ok": False, "note": str(exc)[:200]})
    meta["result"] = results
    meta["recipients"] = items
    ok = sum(1 for r in results if r["ok"])
    run.status = "sent" if ok == len(results) and ok else ("partial" if ok else "failed")
    run.question = json.dumps(meta, ensure_ascii=False)
    run.latency_ms = int((time.monotonic() - started) * 1000)
    db.commit()
    return chat_row(run)


def send_cancel(db: Session, user: models.User, run_id: int) -> dict[str, Any]:
    run = db.get(models.HermesRun, run_id)
    if run is None or run.kind != "send" or run.asked_by != user.id:
        raise LookupError("এই প্রিভিউ পাওয়া যায়নি")
    if run.status == "pending":
        run.status = "cancelled"
        db.commit()
    return chat_row(run)


async def _chat_test(db: Session, user: models.User, guest_text: str) -> tuple[str, str]:
    """/test: Hermes answers as it would answer a guest, on this person's private test contact (nothing is sent)."""
    from . import hermes_agent as ha

    ext = f"aitest-hermes-{user.id}"
    contact = db.query(models.SocialContact).filter(models.SocialContact.external_id == ext).first()
    if contact is None:
        contact = models.SocialContact(channel="messenger", external_id=ext, profile_name="Hermes test", bot_paused=True)
        db.add(contact)
    db.commit()  # nothing may stay locked while Hermes works (its tools write to this database)
    raw = await ha.guest_answer(db, contact, guest_text, None, timeout=60)
    would = ha.clean_reply(contact, raw) if raw else ""
    reply = f"Hermes: {raw or '—'}\n\nঅতিথি পেতেন: {would or '— (পাঠানোর উপযুক্ত নয়, পুরনো agent উত্তর দিত)'}"
    return reply, ("ok" if would else "fallback")


async def chat_send(db: Session, user: models.User, text: str) -> dict[str, Any]:
    """One message to Hermes from the internal chat: a command or a question. Never raises for Hermes trouble."""
    from . import hermes_agent as ha, staff_skills

    t = (text or "").strip()[:2000]
    word = t.split(maxsplit=1)[0].lower() if t else ""
    rest = t.split(maxsplit=1)[1].strip() if len(t.split(maxsplit=1)) > 1 else ""
    started = time.monotonic()
    run = models.HermesRun(kind="chat", question=t, asked_by=user.id, status="ok")
    if word in ("/help", "/start", "help", "সাহায্য", "/সাহায্য") or not t:
        run.reply = chat_help(user, db)
    elif word == "/mode":
        run.reply = "এখন অতিথিদের উত্তর দিচ্ছে: " + ha.MODE_LABELS.get(ha.mode(db), ha.mode(db))
    elif word in ("/report", "রিপোর্ট", "/রিপোর্ট"):
        try:
            run.reply = ha.report_text(ha.report_data(db), "—")
        except Exception as exc:  # noqa: BLE001
            logger.exception("hermes chat /report failed")
            run.status, run.reply = "error", f"রিপোর্ট তৈরি করা যায়নি ({type(exc).__name__})"
    elif word == "/guest":
        run.reply = _guest_lookup(db, user, rest)
    elif word == "/tasks":
        run.reply = _my_tasks(db, user)
    elif word == "/brief":
        from . import hermes_assist

        run.reply = hermes_assist.brief_text(user, hermes_assist.brief_data(db, user))
    elif word == "/next":
        from . import hermes_assist

        if not _may(db, user, "guests.view"):
            run.status, run.reply = "refused", "এই কমান্ডের অনুমতি নেই (guests.view)।"
        elif not rest:
            run.status, run.reply = "refused", "কোন অতিথি? যেমন: /next রহিম বা /next 01711000000"
        else:
            try:
                run.reply = hermes_assist.next_step_text(hermes_assist.next_step_data(db, user, rest))
            except staff_skills.SkillError as exc:
                run.status, run.reply = "refused", str(exc)
    elif word == "/program":
        try:
            run.reply = _program(db, user, rest)
        except Exception as exc:  # noqa: BLE001
            logger.exception("hermes chat /program failed")
            run.status, run.reply = "error", f"হিসাব তৈরি করা যায়নি ({type(exc).__name__})"
    elif word in ("/telegram", "/messenger", "/whatsapp", "/email", "/notify"):
        # the page opens the send form for these; typed here they only explain it
        run.status = "refused"
        platform = word[1:]
        run.reply = ("এটি শুধু Super Admin ব্যবহার করতে পারেন।" if not may_send_external(db, user, platform) and platform == "telegram" else
                     "বাইরের মেসেজ পাঠানোর অনুমতি নেই (hermes.send_external)।" if not may_send_external(db, user, platform) else
                     f"{word} বাছলে প্রাপক ও লেখা দেওয়ার ঘর খোলে; আগে প্রিভিউ, তারপর 'পাঠান'।")
    elif word == "/template":
        if not rest:
            run.status, run.reply = "refused", "কী নিয়ে মেসেজ লিখবেন লিখুন — যেমন: /template কালকের Orientation ক্লাসের রিমাইন্ডার"
        elif not _rate_ok(f"chat:{user.id}"):
            run.status, run.reply = "refused", f"এক ঘণ্টায় {QUESTIONS_PER_HOUR}টির বেশি প্রশ্ন নয় — একটু পরে আবার লিখুন।"
        else:
            db.commit()
            try:
                reply = await ha.analysis(db, user, TEMPLATE_INSTRUCTION + rest)
                run.reply = reply if (reply or "").strip() else CHAT_DOWN
                run.status = "ok" if (reply or "").strip() else "error"
            except Exception as exc:  # noqa: BLE001
                run.status, run.error, run.reply = "error", f"{type(exc).__name__}: {exc}"[:500], CHAT_DOWN
    elif word in ("/learn", "/teach", "/rules", "/forget"):
        run.status, run.reply = _teach_command(db, user, word, rest)
    elif word == "/team":
        # the page opens the template → recipients → review steps; typed here it only explains it
        run.status = "refused"
        run.reply = ("/team বাছলে ধাপগুলো খোলে: ১) টেমপ্লেট (মূল মেসেজ) লিখুন বা Hermes-কে দিয়ে লেখান, ২) মানুষ / গ্রুপ বাছুন, "
                     "৩) রিভিউ করুন — দরকারে এডিট — তারপর 'পাঠান'।")
    elif word == "/test":
        if not user.is_super_admin:
            run.status, run.reply = "refused", "/test শুধু Super Admin ব্যবহার করতে পারেন।"
        elif not rest:
            run.status, run.reply = "refused", "অতিথির প্রশ্নটি লিখুন — যেমন: /test কোর্স ফি কত?"
        elif not _rate_ok(f"chat:{user.id}"):
            run.status, run.reply = "refused", f"এক ঘণ্টায় {QUESTIONS_PER_HOUR}টির বেশি প্রশ্ন নয় — একটু পরে আবার লিখুন।"
        else:
            try:
                run.reply, run.status = await _chat_test(db, user, rest)
            except Exception as exc:  # noqa: BLE001
                run.status, run.error, run.reply = "error", f"{type(exc).__name__}: {exc}"[:500], CHAT_DOWN
    elif word in staff_skills.READ_COMMANDS:
        run.reply = staff_skills.read_command(db, user, word, rest)
    elif word in staff_skills.WRITE_COMMANDS:
        try:
            return chat_row(staff_skills.propose(db, user, word, rest, "hermes"))  # a preview row, nothing saved yet
        except staff_skills.SkillError as exc:
            run.status, run.reply = "refused", str(exc)
    elif word.startswith("/"):
        run.status, run.reply = "refused", f"এই কমান্ড নেই: {word}\n\n" + chat_help(user, db)
    elif (staff_skills.take(db, user, t) or ("",))[0] in staff_skills.READ_COMMANDS:
        # "আজকের কাজ", "না-পড়া", "আমার পারফরম্যান্স", "রহিমের ইতিহাস" — answered from the data, no model needed
        cmd, arg = staff_skills.take(db, user, t)
        run.reply = staff_skills.read_command(db, user, cmd, arg)
    elif not _rate_ok(f"chat:{user.id}"):
        run.status, run.reply = "refused", f"এক ঘণ্টায় {QUESTIONS_PER_HOUR}টির বেশি প্রশ্ন নয় — একটু পরে আবার লিখুন। (/report সবসময় চলে)"
    else:
        db.commit()
        try:
            reply = await ha.analysis(db, user, t)  # this person's own staff ticket = their own scope
            run.reply = reply if (reply or "").strip() else CHAT_DOWN
            run.status = "ok" if (reply or "").strip() else "error"
        except Exception as exc:  # noqa: BLE001 - Hermes off / slow: say so, the numbers still work
            run.status, run.error, run.reply = "error", f"{type(exc).__name__}: {exc}"[:500], CHAT_DOWN
    run.latency_ms = int((time.monotonic() - started) * 1000)
    db.add(run)
    db.commit()
    return chat_row(run)
