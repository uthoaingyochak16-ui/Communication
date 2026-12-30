"""Social Inbox → জানানোর তালিকা: guests who want to be told LATER about something the AI could not answer now.

* One list per topic (`notify_topics`), one row per guest on it (`notify_requests`).
* The AI adds guests itself (when the main switch "AI তালিকায় যোগ করবে" is on):
    - with a model: the guest agreed to be told later → the model sets "notify_topic" (social_ai.build_system_prompt);
    - without a model: our fallback reply offers it (`offer`), and the guest's next message saying yes / "জানাবেন"
      adds them (`take_offer`); "পরে জানাবেন" right after an unanswered question also counts.
  A similar open topic is reused (same words), otherwise a new topic is made.
* Staff add guests / topics by hand too, mark a guest সম্পন্ন (done) after they were told, close a topic.
* Update check (`run_checks`, scheduler; or "এখনই দেখুন"): new / changed PUBLIC knowledge (Q&A entries that the AI may use,
  public sheet rows — the same data the AI answers from, gated by the access board) that matches the topic and is
  newer than the requests. Found → the topic shows the update and staff are told.
* Sharing: staff press "জানান" (text editable), or the AI sends it itself when "স্বয়ংক্রিয় জানানো" is on (OFF by
  default) and the topic allows it. Meta lets us message a guest only within 24 hours of their last message — outside
  that window nothing is sent; the row says so and staff contact the guest another way, then press সম্পন্ন.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import job_lock, models
from .models import bd_now

logger = logging.getLogger(__name__)

SETTINGS_KEY = "social_notify_lists"
DEFAULTS: dict[str, Any] = {
    "ai_add": True,  # the AI offers / adds guests to the lists
    "auto_check": True,  # the AI looks for updates by itself
    "auto_share": False,  # the AI sends the update to the guests by itself (sends real messages: off until turned on)
    "check_minutes": 60,  # how often one topic is checked
}
WINDOW_HOURS = 23  # Meta: a message may go only within 24 h of the guest's last message (1 h kept as margin)
OFFER_STATE = "notify_offer"
OFFER_HOURS = 24
OFFER_SHOWN = "notify_offer_shown"

OFFER_LINE = "চাইলে তথ্যটি পাওয়া গেলে আমরা আপনাকে এখানে জানিয়ে দেব — জানাতে চাইলে \"হ্যাঁ\" লিখুন।"
CONFIRM_REPLY = "ঠিক আছে, তথ্যটি পাওয়া গেলেই আপনাকে এখানে জানিয়ে দেব। ধন্যবাদ!"
WINDOW_ERROR = "২৪ ঘণ্টার বেশি আগে শেষ মেসেজ — Meta এখন মেসেজ পাঠাতে দেয় না; ফোন বা অন্যভাবে জানিয়ে সম্পন্ন করুন"

_YES = re.compile(
    r"^(হ্যাঁ|হ্যা|হা|হাঁ|জি|জ্বি|জী|অবশ্যই|ঠিক আছে|আচ্ছা|ওকে|yes|yeah|yep|ya|haa?|hae|hya|hmm+|ji|jee|jii|ok|okay|okey|sure|"
    r"thik ase|thik ache|accha|acha|obosshoi|oboshoi|please|plz|pls)(?=$|[\s,.!?।])", re.I)
# (no \b after Bangla words: a word ending in a vowel sign / chandrabindu has no \b boundary in Python's re)
_NO = re.compile(r"(^\s*(না|no|nah|nope|na)(?=$|[\s,.!?।]))|লাগবে না|দরকার নেই|দরকার নাই|lagbe na|dorkar nai|dorkar nei|"
                 r"chai na|চাই না", re.I)
_ASKS = re.compile(
    r"জানা(বেন|ইবেন|য়ে দি|িয়ে দি|ইয়ে দি|লে খুশি)|জানিয়ে দেবেন|পরে জানা|আপডেট (দিলে|পেলে|দিবেন|জানা)|নোটিফাই|"
    r"janaben|janaiben|janay diben|janaye diben|janiye diben|janiye deben|pore janaben|update (dile|pele|diben|janaben)|"
    r"notify me|let me know|inform me|keep me (posted|updated)|tell me (when|later)", re.I)


# ── settings ─────────────────────────────────────────────────────────────


def settings(db: Session) -> dict[str, Any]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTINGS_KEY).first()
    try:
        data = json.loads(row.value) if row and row.value else {}
    except ValueError:
        data = {}
    out = dict(DEFAULTS)
    for key in ("ai_add", "auto_check", "auto_share"):
        if key in data:
            out[key] = bool(data[key])
    try:
        out["check_minutes"] = min(max(int(data.get("check_minutes", DEFAULTS["check_minutes"])), 10), 1440)
    except (TypeError, ValueError):
        pass
    return out


def save_settings(db: Session, changes: dict[str, Any]) -> dict[str, Any]:
    data = settings(db)
    for key in ("ai_add", "auto_check", "auto_share"):
        if key in changes:
            data[key] = bool(changes[key])
    if "check_minutes" in changes:
        try:
            data["check_minutes"] = min(max(int(changes["check_minutes"]), 10), 1440)
        except (TypeError, ValueError):
            pass
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTINGS_KEY).first()
    if row is None:
        db.add(models.AppSetting(key=SETTINGS_KEY, label="Social Inbox notify lists", category="social", is_secret=False,
                                 value=json.dumps(data)))
    else:
        row.value = json.dumps(data)
    db.commit()
    return data


# ── topics and guests ────────────────────────────────────────────────────


def keywords_of(text: str) -> str:
    from . import social_ai

    seen: list[str] = []
    for word in social_ai.content_terms(text or ""):
        word = word.lower()
        if word not in seen:
            seen.append(word)
    return " ".join(seen[:15])[:400]


def _same_topic(a: str, b: str) -> bool:
    x, y = set(a.split()), set(b.split())
    if not x or not y:
        return False
    return len(x & y) / min(len(x), len(y)) >= 0.5


def find_or_create_topic(db: Session, title: str, question: str = "", user: Optional[models.User] = None) -> models.NotifyTopic:
    """An open topic about the same thing (its words), else a new one."""
    title = " ".join((title or question or "").split())[:200] or "অন্যান্য"
    words = keywords_of(f"{title} {question}") if not user else keywords_of(title)
    own = keywords_of(title)
    for topic in db.query(models.NotifyTopic).filter(models.NotifyTopic.status.in_(("open", "update"))).all():
        if topic.title.strip().lower() == title.lower() or _same_topic(own or words, topic.keywords):
            return topic
    topic = models.NotifyTopic(title=title, keywords=words, created_by=user.id if user else None)
    db.add(topic)
    db.flush()
    return topic


def add_request(db: Session, contact: models.SocialContact, topic: models.NotifyTopic, question: str = "",
                user: Optional[models.User] = None) -> tuple[models.NotifyRequest, bool]:
    """One open row per guest per topic. Returns (row, created)."""
    existing = (db.query(models.NotifyRequest)
                .filter(models.NotifyRequest.topic_id == topic.id, models.NotifyRequest.contact_id == contact.id,
                        models.NotifyRequest.status.in_(("waiting", "notified"))).first())
    if existing:
        return existing, False
    row = models.NotifyRequest(topic_id=topic.id, contact_id=contact.id, question=(question or "")[:1000],
                               added_by=user.id if user else None)
    db.add(row)
    if topic.status == "done":
        topic.status, topic.closed_at = "open", None
    db.flush()
    return row, True


def ai_add(db: Session, contact: models.SocialContact, topic_title: str, question: str) -> Optional[models.NotifyRequest]:
    """The AI puts a guest on a list (main switch on; never a test conversation of the trainer)."""
    if not settings(db)["ai_add"] or not (topic_title or question):
        return None
    if str(contact.external_id or "").startswith("aitest-"):
        return None  # staff's private AI test chats never land on a real list
    try:
        topic = find_or_create_topic(db, topic_title, question)
        row, created = add_request(db, contact, topic, question)
        if created:
            from . import social_ai

            social_ai.step(contact, "ti-bell-plus", f"জানানোর তালিকায় রাখা হলো: {topic.title}", "done")
        return row
    except Exception:  # noqa: BLE001 - the reply must still go out
        logger.exception("notify list add failed for contact %s", contact.id)
        return None


# ── the offer in a reply, and the guest's answer to it ───────────────────


def offer(db: Session, contact: models.SocialContact, question: str, reply: str, topic: str = "") -> str:
    """An unanswered question: remember it for the guest's next message and offer to tell them later."""
    if not settings(db)["ai_add"] or not (question or "").strip():
        return reply
    offers = re.search(r"জানাতে চাইলে|জানিয়ে দেব|জানিয়ে দিব|janiye debo|janiye dibo|let you know", reply or "", re.I)
    state = dict(contact.bot_state or {})
    now = bd_now()
    if not offers and str(state.get(OFFER_SHOWN) or "") > (now - timedelta(hours=OFFER_HOURS)).isoformat(timespec="seconds"):
        return reply  # offered in this chat already: the same line under every reply only annoyed people (22 Dec 2026)
    stamp = now.isoformat(timespec="seconds")
    state[OFFER_STATE] = {"q": question[:500], "topic": (topic or "")[:200], "at": stamp}
    state[OFFER_SHOWN] = stamp
    contact.bot_state = state
    if offers:
        return reply  # the reply already offers it ("…আপনাকে জানাবেন" from staff is not an offer the guest can accept)
    return f"{(reply or '').rstrip()}\n\n{OFFER_LINE}".strip()


def question_for(db: Session, contact: models.SocialContact, text: str) -> str:
    """What the guest wants to know: this message — or, when it only says "হ্যাঁ / জানাবেন", the question asked before
    (the offer kept in the conversation, else their last unanswered question within a day)."""
    if len((text or "").split()) > 6 and not agrees(text):
        return text
    pending = (contact.bot_state or {}).get(OFFER_STATE)
    if isinstance(pending, dict) and pending.get("q"):
        return str(pending["q"])
    last = (db.query(models.AiUnanswered)
            .filter(models.AiUnanswered.contact_id == contact.id,
                    models.AiUnanswered.last_at >= bd_now() - timedelta(hours=OFFER_HOURS))
            .order_by(models.AiUnanswered.last_at.desc()).first())
    return last.question if last is not None else text


def agrees(text: str) -> bool:
    t = " ".join((text or "").strip().split())
    if not t or _NO.search(t):
        return False
    if _ASKS.search(t):
        return True
    return bool(_YES.search(t)) and len(t.split()) <= 6


def asks(text: str) -> bool:
    return bool(_ASKS.search(text or "")) and not _NO.search(text or "")


def take_offer(db: Session, contact: models.SocialContact, text: str) -> Optional[str]:
    """The guest's message after an offer (or "পরে জানাবেন" after an unanswered question): add them, return the
    confirmation. None = not about this (the offer is used up either way)."""
    state = dict(contact.bot_state or {})
    pending = state.pop(OFFER_STATE, None)
    if pending is not None:
        contact.bot_state = state
    if not settings(db)["ai_add"]:
        return None
    question, topic = "", ""
    if isinstance(pending, dict):
        try:
            fresh = bd_now() - datetime.fromisoformat(str(pending.get("at"))) < timedelta(hours=OFFER_HOURS)
        except ValueError:
            fresh = False
        if fresh and agrees(text):
            question, topic = str(pending.get("q") or ""), str(pending.get("topic") or "")
    if not question and asks(text):
        # "পরে জানাবেন" with no offer pending: the guest's last unanswered question (within a day)
        last = (db.query(models.AiUnanswered)
                .filter(models.AiUnanswered.contact_id == contact.id, models.AiUnanswered.status == "open",
                        models.AiUnanswered.last_at >= bd_now() - timedelta(hours=OFFER_HOURS))
                .order_by(models.AiUnanswered.last_at.desc()).first())
        if last is not None:
            question = last.question
    if not question:
        return None
    return CONFIRM_REPLY if ai_add(db, contact, topic, question) is not None else None


# ── looking for an update ────────────────────────────────────────────────


def _since(db: Session, topic: models.NotifyTopic) -> datetime:
    first = (db.query(models.NotifyRequest.created_at)
             .filter(models.NotifyRequest.topic_id == topic.id, models.NotifyRequest.status == "waiting")
             .order_by(models.NotifyRequest.created_at.asc()).first())
    return (first[0] if first and first[0] else None) or topic.created_at or bd_now()


def find_update(db: Session, topic: models.NotifyTopic) -> Optional[dict[str, Any]]:
    """New / changed public knowledge (that the AI may use) about the topic, newer than the waiting requests."""
    from . import ai_access, knowledge, social_ai, social_rag

    access = ai_access.load(db)
    questions = [q for (q,) in db.query(models.NotifyRequest.question)
                 .filter(models.NotifyRequest.topic_id == topic.id, models.NotifyRequest.status == "waiting").limit(3).all() if q]
    query = " ".join([topic.title, topic.keywords or ""] + questions)[:1500]
    since = _since(db, topic)
    if access.get("qa", True):
        for hit in social_ai.retrieve(db, query, top_k=5, min_score=0.3):
            row = db.get(models.SocialQA, hit["id"])
            if row is None or not knowledge.usable(row):
                continue
            changed = row.updated_at or row.created_at
            if changed and changed > since:
                answer, _used, problems = knowledge.resolve(db, row.answer)
                if problems:
                    continue  # a value that is not confirmed is never sent
                return {"kind": "qa", "id": row.id, "label": row.question[:200], "text": social_ai.short_answer(answer)}
    if access.get("sheets", True):
        for hit in social_rag.sheet_rows(db, query, top_k=5, min_score=0.3):
            row = db.get(models.KnowledgeSheetRow, hit["row_id"])
            changed = (row.updated_at or row.created_at) if row is not None else None
            if changed and changed > since:
                return {"kind": "sheet", "id": hit["row_id"], "label": hit["sheet"][:200], "text": hit["text"][:900]}
    return None


def check_topic(db: Session, topic: models.NotifyTopic) -> Optional[dict[str, Any]]:
    """Look once; a found update is kept on the topic (status "update") and staff are told."""
    topic.checked_at = bd_now()
    found = find_update(db, topic)
    if found is None:
        db.flush()
        return None
    topic.update_text, topic.update_at = found["text"], bd_now()
    topic.update_source = {k: found[k] for k in ("kind", "id", "label")}
    topic.status = "update"
    db.flush()
    _tell_staff(db, topic, f"‘{topic.title}’ বিষয়ে নতুন তথ্য পাওয়া গেছে — {waiting_count(db, topic)} জন অতিথি জানার অপেক্ষায়")
    return found


def _tell_staff(db: Session, topic: models.NotifyTopic, text: str) -> None:
    try:
        from . import social_access

        for user_id in social_access._ids_with(db, "social.notify"):
            social_access._upsert(db, user_id, "social_notify_list", f"/admin/social?tab=notify&topic={topic.id}", text)
    except Exception:  # noqa: BLE001 - never lose the update over a notification
        logger.exception("notify list staff notification failed")


def waiting_count(db: Session, topic: models.NotifyTopic) -> int:
    return (db.query(models.NotifyRequest)
            .filter(models.NotifyRequest.topic_id == topic.id, models.NotifyRequest.status == "waiting").count())


# ── telling the guests ───────────────────────────────────────────────────


def message_for(topic: models.NotifyTopic, request: models.NotifyRequest, text: str) -> str:
    asked = " ".join((request.question or topic.title).split())[:160]
    return f"আপনি জানতে চেয়েছিলেন: “{asked}”\nএখন তথ্যটি পাওয়া গেছে:\n{text.strip()}"


def window_open(db: Session, contact: models.SocialContact) -> bool:
    last_in = (db.query(models.SocialMessage.created_at)
               .filter(models.SocialMessage.contact_id == contact.id, models.SocialMessage.direction == "in")
               .order_by(models.SocialMessage.created_at.desc()).first())
    return bool(last_in and last_in[0] and bd_now() - last_in[0] < timedelta(hours=WINDOW_HOURS))


async def share(db: Session, topic: models.NotifyTopic, text: str, requests: list[models.NotifyRequest],
                user: Optional[models.User] = None) -> dict[str, int]:
    """Send `text` to every waiting guest given. Outside Meta's 24-hour window nothing is sent (the row says why)."""
    from . import social_bot

    text = (text or "").strip()
    out = {"sent": 0, "window_closed": 0, "failed": 0}
    if not text:
        return out
    for req in requests:
        if req.status != "waiting":
            continue
        contact = db.get(models.SocialContact, req.contact_id)
        if contact is None:
            continue
        if not window_open(db, contact):
            req.error = WINDOW_ERROR[:300]
            out["window_closed"] += 1
            continue
        body = message_for(topic, req, text)
        message = await social_bot.deliver_bot_reply(db, contact, body, "notify_list")
        if message.status == "failed":
            req.error = (message.error or "পাঠানো যায়নি")[:300]
            out["failed"] += 1
            continue
        req.status, req.notified_at, req.sent_text, req.error = "notified", bd_now(), body, ""
        req.sent_by = user.id if user else None
        out["sent"] += 1
    db.commit()
    if out["sent"]:
        try:
            social_bot._publish(0)
        except Exception:  # noqa: BLE001
            pass
    return out


@job_lock.single(job_lock.NOTIFY_LISTS)
async def run_checks() -> dict[str, int]:
    """Scheduler: every open topic with waiting guests is checked (at most every `check_minutes`); an update found is
    sent to the guests only when "স্বয়ংক্রিয় জানানো" is on and the topic allows it."""
    from .database import SessionLocal

    db = SessionLocal()
    totals = {"checked": 0, "found": 0, "sent": 0, "window_closed": 0}
    try:
        cfg = settings(db)
        if not cfg["auto_check"]:
            return totals
        due = bd_now() - timedelta(minutes=cfg["check_minutes"])
        topics = db.query(models.NotifyTopic).filter(models.NotifyTopic.status.in_(("open", "update"))).all()
        for topic in topics:
            if not waiting_count(db, topic):
                continue
            if topic.status == "open":
                if topic.checked_at and topic.checked_at > due:
                    continue
                totals["checked"] += 1
                if check_topic(db, topic) is None:
                    db.commit()
                    continue
                totals["found"] += 1
                db.commit()
            source_kind = (topic.update_source or {}).get("kind") if isinstance(topic.update_source, dict) else None
            if cfg["auto_share"] and topic.auto_share and topic.update_text and source_kind == "qa":
                # only an answer written for guests (Q&A) goes out by itself; a table row ("ধরন: associate-program …")
                # waits for staff, who write the message (bug 12 Dec 2026: a raw program row reached a guest)
                waiting = (db.query(models.NotifyRequest)
                           .filter(models.NotifyRequest.topic_id == topic.id, models.NotifyRequest.status == "waiting",
                                   models.NotifyRequest.error == "").all())
                result = await share(db, topic, topic.update_text, waiting)
                totals["sent"] += result["sent"]
                totals["window_closed"] += result["window_closed"]
                if result["window_closed"]:
                    _tell_staff(db, topic, f"‘{topic.title}’: {result['window_closed']} জনকে মেসেজে জানানো যায়নি "
                                           "(২৪ ঘণ্টা পার) — ফোন বা অন্যভাবে জানান")
                    db.commit()
        return totals
    except Exception:  # noqa: BLE001 - a scheduled job must never crash the scheduler
        logger.exception("notify list check failed")
        db.rollback()
        return totals
    finally:
        db.close()


# ── output ───────────────────────────────────────────────────────────────


def topic_out(db: Session, topic: models.NotifyTopic, counts: Optional[dict[str, int]] = None) -> dict[str, Any]:
    creator = db.get(models.User, topic.created_by) if topic.created_by else None
    return {"id": topic.id, "title": topic.title, "keywords": topic.keywords or "", "status": topic.status,
            "auto_share": bool(topic.auto_share), "update_text": topic.update_text or "",
            "update_source": topic.update_source or None, "update_at": topic.update_at, "checked_at": topic.checked_at,
            "created_by": creator.name if creator else None, "by_ai": topic.created_by is None,
            "created_at": topic.created_at, "counts": counts or {}}


def request_out(db: Session, req: models.NotifyRequest) -> dict[str, Any]:
    contact = db.get(models.SocialContact, req.contact_id)
    names = {}
    for key in ("added_by", "sent_by", "done_by"):
        uid = getattr(req, key)
        if uid:
            u = db.get(models.User, uid)
            names[key] = u.name if u else ""
    return {"id": req.id, "topic_id": req.topic_id, "contact_id": req.contact_id,
            "name": ((contact.name or contact.profile_name or "") if contact else "") or "অতিথি",
            "channel": contact.channel if contact else "", "question": req.question or "", "status": req.status,
            "by_ai": req.added_by is None, "added_by": names.get("added_by"), "sent_text": req.sent_text or "",
            "sent_by": names.get("sent_by") if req.sent_by else ("AI" if req.notified_at else None),
            "done_by": names.get("done_by"), "error": req.error or "",
            "window_open": window_open(db, contact) if contact and req.status == "waiting" else None,
            "created_at": req.created_at, "notified_at": req.notified_at, "done_at": req.done_at}
