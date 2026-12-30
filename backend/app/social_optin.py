"""Social Inbox: the guest's own permission to be told news (opt-in) — automatic, with an expiry.

Meta's own opt-in button API (Messenger "Marketing Messages / notification_messages") was switched off on 2026-02-10 and
its successor is only for approved tech providers — so this app keeps the permission itself (the user's choice,
2026-11-21). It does NOT let us write to a guest outside Meta's 24-hour window on Messenger / Instagram; it records
that the guest agreed, so the team (and the AI) know whom they may tell news when the chat is open, and WhatsApp
templates may be used for them.

Flow (all automatic):
  * after the AI's answer to a real question (not after a plain "hi"), the guest gets a short question with buttons:
    "হ্যাঁ, জানাবেন" / "না" / "কেন?" — once; asked again at most once a day, twice without an answer, then left
  * "হ্যাঁ" → active for `months` (default 6). "কেন?" or the first "না" → the reason is explained and asked once more.
    A second "না" → declined; asked again only after `retry_days` (default 90). "বন্ধ" / "stop" any time → stopped,
    never asked again automatically ("আবার জানাবেন" turns it back on).
  * the time runs out → asked again at once if the chat is open (last guest message < 23 h), otherwise the next time the
    guest writes. A week before it runs out, a guest who writes is asked to renew.
Test chats (aitest-, demo-) are never asked. Settings: AppSetting "social_optin" (Social Inbox → জানানোর তালিকা).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import job_lock, models
from .models import bd_now

SETTING_KEY = "social_optin"
DEFAULT_ASK = ("আমাদের নতুন কোর্স, প্রোগ্রাম ও গুরুত্বপূর্ণ খবর মাঝে মাঝে এখানে আপনাকে জানাতে পারি? "
               "যেকোনো সময় \"বন্ধ\" লিখে থামাতে পারবেন।")
DEFAULT_WHY = ("কেন জানতে চাইছি: নতুন কোর্সের তারিখ, ফ্রি প্রোগ্রাম, আপনার এলাকার অনুষ্ঠান বা আপনার রেজিস্ট্রেশনের জরুরি খবর "
               "সময়মতো জানাতে চাই — কিন্তু আপনার অনুমতি ছাড়া আমরা নিজে থেকে কোনো খবর পাঠাই না। বিজ্ঞাপন বা ঘন ঘন মেসেজ নয়, "
               "আপনার তথ্য কারও সাথে শেয়ার হয় না, আর যেকোনো সময় \"বন্ধ\" লিখে থামাতে পারবেন। জানাতে দেবেন?")
DEFAULTS: dict[str, Any] = {"enabled": True, "months": 6, "retry_days": 90,
                            "channels": {"messenger": True, "instagram": True, "whatsapp": True},
                            "ask_text": DEFAULT_ASK, "why_text": DEFAULT_WHY}
YES_TITLE, NO_TITLE, WHY_TITLE = "হ্যাঁ, জানাবেন", "না", "কেন?"
BUTTONS = [(YES_TITLE, "QF_OPTIN_YES"), (NO_TITLE, "QF_OPTIN_NO"), (WHY_TITLE, "QF_OPTIN_WHY")]
THANKS = "ধন্যবাদ! নতুন খবর হলে আপনাকে এখানে জানাব। থামাতে চাইলে যেকোনো সময় \"বন্ধ\" লিখবেন।"
DECLINED = "ঠিক আছে, আপনাকে কোনো খবর পাঠাব না। পরে চাইলে \"আবার জানাবেন\" লিখবেন।"
STOPPED = "ঠিক আছে, আর কোনো খবর পাঠাব না। আবার চাইলে \"আবার জানাবেন\" লিখবেন।"
ASK_GAP_HOURS = 24  # never asked twice within a day
MAX_UNANSWERED = 2  # asks without an answer before we leave it (until the retry time)
RENEW_DAYS = 7  # a guest who writes this close to the end is asked to renew
WINDOW_HOURS = 23
SKIP_MODES = {"calm", "smalltalk", "workflow", "greeting", "handoff", "emergency", "care", "action", "notify", "restricted",
              "fallback", "cancelled", "records"}

_END = r"(?![\wঀ-৿])"
_YES = re.compile(r"^\s*(?:হ্যাঁ|হ্যা|হাঁ|জি|জ্বি|জী|ঠিক আছে|অবশ্যই|জানাবেন|জানান|yes|ok|okay|sure|hya|ha|haa|ji|jee|janaben|allow)"
                  + _END, re.I)
_NO = re.compile(r"^\s*(?:না|নাহ|নো|লাগবে না|দরকার নেই|দরকার নাই|চাই না|no|nah|nope|na|lagbe na|chai na|dorkar nai)" + _END, re.I)
_WHY = re.compile(r"(?:কেন|কেনো|কী জন্য|কিসের জন্য|কি জন্য|কারণ কী|keno|kno|why|kisher jonno|ki jonno)", re.I)
_STOP = re.compile(r"^\s*(?:বন্ধ|বন্ধ করুন|আর পাঠাবেন না|stop|unsubscribe|bondho|bondho korun)" + _END, re.I)
_RESUME = re.compile(r"^\s*(?:আবার জানাবেন|আবার চালু|start|subscribe|abar janaben)" + _END, re.I)


def _now() -> datetime:
    return bd_now().replace(tzinfo=None)


def load(db: Session) -> dict[str, Any]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    try:
        stored = json.loads(row.value) if row and row.value else {}
    except ValueError:
        stored = {}
    cfg = {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}
    cfg["channels"] = {**DEFAULTS["channels"], **(stored.get("channels") or {})}
    cfg["months"] = max(1, min(24, int(cfg.get("months") or 6)))
    cfg["retry_days"] = max(7, min(365, int(cfg.get("retry_days") or 90)))
    cfg["ask_text"] = (str(cfg.get("ask_text") or "").strip() or DEFAULT_ASK)[:600]
    cfg["why_text"] = (str(cfg.get("why_text") or "").strip() or DEFAULT_WHY)[:900]
    cfg["enabled"] = bool(cfg["enabled"])
    return cfg


def save(db: Session, changes: dict[str, Any]) -> dict[str, Any]:
    cfg = load(db)
    for key in ("enabled",):
        if key in changes:
            cfg[key] = bool(changes[key])
    for key, low, high in (("months", 1, 24), ("retry_days", 7, 365)):
        if key in changes:
            try:
                value = int(changes[key])
            except (TypeError, ValueError):
                raise ValueError("সংখ্যা ঠিক নেই")
            if not low <= value <= high:
                raise ValueError(f"{low} থেকে {high}-এর মধ্যে দিন")
            cfg[key] = value
    for key in ("ask_text", "why_text"):
        if key in changes:
            cfg[key] = str(changes[key] or "").strip()[:900]
    if "channels" in changes and isinstance(changes["channels"], dict):
        cfg["channels"] = {k: bool(changes["channels"].get(k, v)) for k, v in cfg["channels"].items()}
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    if row is None:
        row = models.AppSetting(key=SETTING_KEY, label="Social opt-in", category="internal", is_secret=False, value="")
        db.add(row)
    row.value = json.dumps(cfg, ensure_ascii=False)
    db.commit()
    return load(db)


def row_for(db: Session, contact: models.SocialContact) -> Optional[models.SocialOptin]:
    return db.query(models.SocialOptin).filter(models.SocialOptin.contact_id == contact.id).first()


def status_of(row: Optional[models.SocialOptin], now: Optional[datetime] = None) -> str:
    """none | asked | active | declined | stopped | expired (an active row past its date counts as expired)."""
    if row is None:
        return "none"
    if row.status == "active" and row.expires_at and row.expires_at <= (now or _now()):
        return "expired"
    return row.status


def public(row: Optional[models.SocialOptin]) -> dict[str, Any]:
    """What the inbox shows beside the guest."""
    status = status_of(row)
    return {"status": status,
            "expires_at": row.expires_at.isoformat() if row and row.expires_at else None,
            "answered_at": row.answered_at.isoformat() if row and row.answered_at else None,
            "asked_at": row.asked_at.isoformat() if row and row.asked_at else None}


def _test_chat(contact: models.SocialContact) -> bool:
    return (contact.external_id or "").startswith(("aitest-", "demo-"))


def _window_open(db: Session, contact: models.SocialContact) -> bool:
    last = (db.query(models.SocialMessage.created_at)
            .filter(models.SocialMessage.contact_id == contact.id, models.SocialMessage.direction == "in")
            .order_by(models.SocialMessage.id.desc()).first())
    return bool(last and last[0] and last[0] >= _now() - timedelta(hours=WINDOW_HOURS))


def due(db: Session, contact: models.SocialContact, cfg: Optional[dict[str, Any]] = None) -> bool:
    """Is it time to ask this guest (now)?"""
    cfg = cfg or load(db)
    if not cfg["enabled"] or contact.blocked_at or _test_chat(contact) or not cfg["channels"].get(contact.channel, False):
        return False
    row = row_for(db, contact)
    now = _now()
    status = status_of(row, now)
    if row is not None and row.asked_at and row.asked_at > now - timedelta(hours=ASK_GAP_HOURS):
        return False
    if status in ("none", "expired"):
        return True
    if status == "asked":
        return (row.asks or 0) < MAX_UNANSWERED
    if status == "active":
        return bool(row.expires_at and row.expires_at <= now + timedelta(days=RENEW_DAYS))
    if status == "declined":
        return bool(row.answered_at and row.answered_at <= now - timedelta(days=cfg["retry_days"]))
    return False  # stopped: only the guest turns it back on


async def _send(db: Session, contact: models.SocialContact, text: str, buttons: bool) -> bool:
    from . import social_bot

    try:
        pid = await social_bot.send_text(contact.channel, contact.external_id, text, channel_id=contact.channel_id,
                                         buttons=BUTTONS if buttons else None)
        social_bot.store_message(db, contact, direction="out", sender="bot", body=text, provider_id=pid, status="sent")
        return True
    except social_bot.SocialSendError as exc:
        social_bot.store_message(db, contact, direction="out", sender="bot", body=text, status="failed", error=str(exc)[:500])
        return False


async def ask(db: Session, contact: models.SocialContact, cfg: Optional[dict[str, Any]] = None, text: str = "") -> bool:
    """Send the question with the three buttons and remember it."""
    cfg = cfg or load(db)
    row = row_for(db, contact)
    now = _now()
    before = (row.status, row.asked_at, row.asks) if row is not None else (None, None, 0)
    if row is None:
        row = models.SocialOptin(contact_id=contact.id, status="asked", asks=0)
        db.add(row)
    elif status_of(row, now) in ("expired", "declined", "active"):
        row.explained, row.asks = False, 0  # a new round of asking
    if status_of(row, now) != "active":  # a renewal question keeps a running permission until its date
        row.status = "asked"
    row.asked_at = now
    row.asks = (row.asks or 0) + 1
    db.flush()
    sent = await _send(db, contact, text or cfg["ask_text"], buttons=True)
    if not sent:  # the guest never got the question: it does not count as asked (12 Dec 2026)
        row.status, row.asked_at, row.asks = before
        if row.status is None:
            db.delete(row)
    db.commit()
    return sent


MANUAL_GAP_MINUTES = 10  # a staff click never sends the question twice within this time


def manual_block(db: Session, contact: models.SocialContact) -> Optional[str]:
    """Why a staff member cannot ask this guest now (the inbox button), or None. The automatic rules (on / off,
    channels, once a day) do not apply: a person decided to ask (user's request 12 Dec 2026)."""
    if _test_chat(contact):
        return "পরীক্ষার / ডেমো চ্যাটে অনুমতি চাওয়া যায় না।"
    if not _window_open(db, contact):
        return "২৪ ঘণ্টার সময়সীমা শেষ — অতিথি নতুন মেসেজ দিলে তবেই অনুমতি চাওয়া যাবে।"
    row = row_for(db, contact)
    if row is not None and row.asked_at and row.asked_at > _now() - timedelta(minutes=MANUAL_GAP_MINUTES):
        return "এইমাত্র অনুমতি চাওয়া হয়েছে — অতিথির উত্তরের অপেক্ষা করুন।"
    return None


MANUAL_TEXT_MAX = 600  # a staff member's own wording of the question (pop-card, user's request 14 Dec 2026)


async def ask_manually(db: Session, contact: models.SocialContact, text: str = "") -> dict[str, Any]:
    """The inbox button "অনুমতি চান": the question with the three buttons, sent now — in the staff member's own
    words when they changed it in the pop-card (empty = the settings' text)."""
    reason = manual_block(db, contact)
    if reason:
        raise ValueError(reason)
    text = (text or "").strip()[:MANUAL_TEXT_MAX]
    if not await ask(db, contact, load(db), text=text):
        raise ValueError("প্রশ্নটি অতিথির কাছে পাঠানো যায়নি (Meta মেসেজ নেয়নি) — কিছুক্ষণ পরে আবার চেষ্টা করুন।")
    return public(row_for(db, contact))


async def maybe_ask(db: Session, contact: models.SocialContact, mode: str = "") -> bool:
    """After the AI answered a real question: ask, if it is time. Never after a plain hi / a hand-off / a confirmation."""
    if mode in SKIP_MODES or contact.bot_paused:
        return False
    cfg = load(db)
    if not due(db, contact, cfg):
        return False
    return await ask(db, contact, cfg)


def take(db: Session, contact: models.SocialContact, text: str) -> Optional[str]:
    """The guest's answer to our question (or "বন্ধ" / "আবার জানাবেন" any time) → the reply to send, or None when the
    message is not about the permission (it then goes to the AI as usual). Buttons come back as their titles."""
    t = (text or "").strip()
    if not t or len(t) > 120 or _test_chat(contact):
        return None
    cfg = load(db)
    row = row_for(db, contact)
    now = _now()
    if _STOP.match(t):
        if row is None:
            row = models.SocialOptin(contact_id=contact.id)
            db.add(row)
        row.status, row.answered_at, row.expires_at, row.asks, row.last_answer = "stopped", now, None, 0, t[:200]
        db.commit()
        return STOPPED
    if _RESUME.match(t):
        return _agree(db, contact, row, cfg, t)
    # our question is open: asked in the last 2 days and not answered since (a renewal of a running one too)
    pending = (row is not None and row.status in ("asked", "active") and row.asked_at is not None
               and row.asked_at > now - timedelta(days=2) and (row.answered_at is None or row.asked_at > row.answered_at))
    if not pending:
        return None
    words = len(t.split())
    if _WHY.search(t) and words <= 8:
        row.explained, row.last_answer = True, t[:200]
        db.commit()
        return "WHY"  # the reason, asked again with the buttons (send_answer)
    if _YES.match(t) and words <= 6:
        return _agree(db, contact, row, cfg, t)
    if _NO.match(t) and words <= 6:
        if not row.explained:  # the first "no": tell why once, ask once more
            row.explained, row.last_answer = True, t[:200]
            db.commit()
            return "WHY"
        row.status, row.answered_at, row.asks, row.last_answer = "declined", now, 0, t[:200]
        row.expires_at = None
        db.commit()
        return DECLINED
    return None


def _agree(db: Session, contact: models.SocialContact, row: Optional[models.SocialOptin], cfg: dict[str, Any], t: str) -> str:
    now = _now()
    if row is None:
        row = models.SocialOptin(contact_id=contact.id)
        db.add(row)
    row.status, row.answered_at, row.asks, row.last_answer = "active", now, 0, t[:200]
    row.expires_at = now + timedelta(days=30 * cfg["months"])
    db.commit()
    return THANKS


async def send_answer(db: Session, contact: models.SocialContact, answer: str) -> None:
    """Send what take() decided: "WHY" = the reason + the buttons again; anything else as plain text."""
    if answer == "WHY":
        cfg = load(db)
        await _send(db, contact, cfg["why_text"], buttons=True)
        row = row_for(db, contact)
        if row is not None:
            row.asked_at = _now()
    else:
        await _send(db, contact, answer, buttons=False)
    db.commit()


async def renew_expired(db: Session) -> int:
    """Scheduler: permissions whose time ran out are asked again now when the chat is open; the rest are asked the next
    time the guest writes (maybe_ask sees "expired")."""
    cfg = load(db)
    if not cfg["enabled"]:
        return 0
    now = _now()
    rows = (db.query(models.SocialOptin)
            .filter(models.SocialOptin.status == "active", models.SocialOptin.expires_at <= now).limit(200).all())
    asked = 0
    for row in rows:
        contact = db.get(models.SocialContact, row.contact_id)
        if contact is None:
            continue
        row.status = "expired"
        db.commit()
        if not contact.bot_paused and _window_open(db, contact) and due(db, contact, cfg):
            await ask(db, contact, cfg, text="আপনাকে খবর জানানোর অনুমতির মেয়াদ শেষ হয়েছে। " + cfg["ask_text"])
            asked += 1
    return asked


@job_lock.single(job_lock.OPTIN_RENEW)
async def run_job() -> None:
    """Scheduler job "social_optin_renew" (every 30 minutes)."""
    import logging

    from .database import SessionLocal

    db = SessionLocal()
    try:
        await renew_expired(db)
    except Exception:  # noqa: BLE001 - logged, the next run tries again
        db.rollback()
        logging.getLogger(__name__).exception("opt-in renew failed")
    finally:
        db.close()


def counts(db: Session) -> dict[str, int]:
    out = {"active": 0, "asked": 0, "declined": 0, "stopped": 0, "expired": 0}
    now = _now()
    for row in db.query(models.SocialOptin).all():
        s = status_of(row, now)
        out[s] = out.get(s, 0) + 1
    return out
