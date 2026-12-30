"""উত্তর যাচাই ও স্কোরকার্ড (user's request, 11 Dec 2026, after the research on how engineers build support agents).

The method (Hamel Husain / Shreya Shankar "error analysis", Anthropic "Demystifying evals"):
  * a person reads REAL AI replies — flagged ones first, plus a random sample — and marks each pass / fail;
  * for a fail they pick the FIRST thing that went wrong (one category) and may write a note;
  * the scorecard counts the categories, so the team fixes the most common failure first, then measures again.

Nothing here changes how the agent answers. Labels live on social_ai_logs (feedback = good | bad, review_category,
review_note, reviewed_at — migration 0109). Test chats (aitest- / demo- contacts) are left out unless asked for.
Scope: only conversations the person may open (social_access.visible_clause).
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import timedelta
from typing import Any, Optional

from sqlalchemy import and_, func, not_, or_
from sqlalchemy.orm import Session

from . import models, social_access
from .models import bd_now

# the first thing that went wrong in a failed reply (one per reply)
CATEGORIES: dict[str, str] = {
    "wrong_fact": "ভুল তথ্য দিয়েছে (ফি, তারিখ, ঠিকানা, নম্বর)",
    "wrong_link": "ভুল বা অপ্রাসঙ্গিক লিংক",
    "missed_data": "আমাদের কাছে তথ্য ছিল, তবু পায়নি",
    "misunderstood": "প্রশ্ন বোঝেনি / অন্য কিছুর উত্তর দিয়েছে",
    "needless_handoff": "অকারণে স্টাফের কাছে পাঠিয়েছে",
    "should_handoff": "স্টাফের কাছে পাঠানো উচিত ছিল, পাঠায়নি",
    "reasked": "যা আগেই জানা, আবার জিজ্ঞেস করেছে",
    "too_long": "বেশি লম্বা / অপ্রয়োজনীয় কথা",
    "language": "ভাষা, বানান বা সুর খারাপ",
    "other": "অন্য কিছু (নোটে লিখুন)",
}
FLAGGED_MODES = ("fallback", "handoff", "error", "links")
TEST_PREFIXES = ("aitest-", "demo-")
AFTER_HOURS = 24  # what happened in the conversation within this long after the reply
_THANKS = re.compile(r"ধন্যবাদ|থ্যাংক|থ্যাঙ্ক|thanks?\b|thank you|thx|dhonnobad|donnobad|dhanyabad|ok\s*thanks|জাজাকাল্লাহ|jazakallah"
                     r"|পেয়েছি|peyechi|peyesi|বুঝেছি|bujhechi|bujhsi|👍|🙏", re.I)
STAFF_SENDERS = ("agent",)


def _not_test():
    """SocialContact filter: real guests only (test chats from the AI pages are aitest- / demo-)."""
    return and_(*[not_(models.SocialContact.external_id.startswith(p)) for p in TEST_PREFIXES])


def _base(db: Session, me: models.User, days: int, include_tests: bool = False):
    since = bd_now() - timedelta(days=days)
    query = (db.query(models.SocialAiLog)
             .join(models.SocialContact, models.SocialContact.id == models.SocialAiLog.contact_id)
             .filter(models.SocialAiLog.created_at >= since))
    clause = social_access.visible_clause(db, me)
    if clause is not None:
        query = query.filter(clause)
    if not include_tests:
        query = query.filter(_not_test())
    return query


def _flagged():
    log = models.SocialAiLog
    return or_(log.mode.in_(FLAGGED_MODES), log.handoff.is_(True), log.regenerated.is_(True),
               and_(log.error.isnot(None), log.error != ""))


def _after(db: Session, logs: list[models.SocialAiLog]) -> dict[int, dict[str, Any]]:
    """For each reply: did a staff member write in the conversation afterwards, did the guest write again, did the
    guest thank us — within AFTER_HOURS. One query for all the replies."""
    if not logs:
        return {}
    contact_ids = sorted({log.contact_id for log in logs})
    start = min(log.created_at for log in logs if log.created_at) if any(log.created_at for log in logs) else bd_now()
    end = max(log.created_at for log in logs if log.created_at) + timedelta(hours=AFTER_HOURS) if any(
        log.created_at for log in logs) else bd_now()
    msgs = (db.query(models.SocialMessage.contact_id, models.SocialMessage.direction, models.SocialMessage.sender,
                     models.SocialMessage.sent_by, models.SocialMessage.body, models.SocialMessage.created_at,
                     models.SocialMessage.id)
            .filter(models.SocialMessage.contact_id.in_(contact_ids),
                    models.SocialMessage.created_at >= start, models.SocialMessage.created_at <= end)
            .order_by(models.SocialMessage.created_at).all())
    by_contact: dict[int, list] = defaultdict(list)
    for row in msgs:
        by_contact[row.contact_id].append(row)
    out: dict[int, dict[str, Any]] = {}
    for log in logs:
        when = log.created_at
        info = {"staff_after": False, "guest_again": False, "thanked": False}
        if when is None:
            out[log.id] = info
            continue
        stop = when + timedelta(hours=AFTER_HOURS)
        own = {log.reply_message_id, log.inbound_message_id}
        for msg in by_contact.get(log.contact_id, []):
            if msg.created_at <= when or msg.created_at > stop or msg.id in own:
                continue
            if msg.direction == "out" and (msg.sender in STAFF_SENDERS or msg.sent_by in ("user", "staff")):
                info["staff_after"] = True
            elif msg.direction == "in":
                info["guest_again"] = True
                if _THANKS.search(msg.body or ""):
                    info["thanked"] = True
        out[log.id] = info
    return out


def outcome(info: dict[str, Any]) -> str:
    """confirmed = the guest thanked us · staff = a staff member had to write · open = the guest wrote again
    (maybe not answered) · assumed = nothing more happened (we assume it was enough)."""
    if info.get("thanked") and not info.get("staff_after"):
        return "confirmed"
    if info.get("staff_after"):
        return "staff"
    if info.get("guest_again"):
        return "open"
    return "assumed"


OUTCOMES = {
    "confirmed": "অতিথি ধন্যবাদ দিয়েছেন",
    "assumed": "অতিথি আর কিছু লেখেননি",
    "open": "অতিথি আবার লিখেছেন",
    "staff": "স্টাফকে লিখতে হয়েছে",
}


def _context(db: Session, log: models.SocialAiLog, before: int = 4) -> list[dict[str, Any]]:
    """The few messages before the guest's message, so a reviewer sees what the guest already said."""
    query = db.query(models.SocialMessage).filter(models.SocialMessage.contact_id == log.contact_id)
    if log.inbound_message_id:
        query = query.filter(models.SocialMessage.id < log.inbound_message_id)
    elif log.created_at:
        query = query.filter(models.SocialMessage.created_at < log.created_at)
    rows = query.order_by(models.SocialMessage.id.desc()).limit(before).all()
    return [{"who": "guest" if m.direction == "in" else ("ai" if m.sent_by == "ai" or m.sender == "bot" else "staff"),
             "text": (m.body or "")[:600], "at": m.created_at.isoformat() if m.created_at else None}
            for m in reversed(rows)]


def item_out(db: Session, log: models.SocialAiLog, after: Optional[dict[str, Any]] = None,
             with_context: bool = True) -> dict[str, Any]:
    info = after or {}
    return {
        "id": log.id, "contact_id": log.contact_id, "mode": log.mode or "", "guest_text": log.guest_text or "",
        "reply": log.reply or "", "handoff": bool(log.handoff), "regenerated": bool(log.regenerated),
        "error": log.error or "", "model": log.model or "", "latency_ms": log.latency_ms or 0,
        "sources": [{"type": s.get("type"), "title": s.get("title") or s.get("id")}
                    for s in (log.sources or []) if isinstance(s, dict)][:8],
        "created_at": log.created_at.isoformat() if log.created_at else None,
        "verdict": log.feedback or "", "category": log.review_category or "", "note": log.review_note or "",
        "reviewed_at": log.reviewed_at.isoformat() if log.reviewed_at else None,
        "flagged": bool((log.mode or "") in FLAGGED_MODES or log.handoff or log.regenerated or log.error),
        "outcome": outcome(info) if after is not None else "",
        "context": _context(db, log) if with_context else [],
    }


def queue(db: Session, me: models.User, status: str = "todo", pick: str = "flagged", days: int = 14,
          include_tests: bool = False, limit: int = 20) -> dict[str, Any]:
    """Replies to review. status todo | done | all; pick flagged (hand-offs, fallbacks, errors, rewrites first) |
    random (a fair sample of everything) | newest."""
    query = _base(db, me, days, include_tests)
    log = models.SocialAiLog
    if status == "todo":
        query = query.filter(log.feedback.is_(None))
    elif status == "done":
        query = query.filter(log.feedback.isnot(None))
    query = query.filter(func.length(func.coalesce(log.reply, "")) + func.length(func.coalesce(log.guest_text, "")) > 0)
    left = query.count()
    if pick == "flagged":
        rows = query.filter(_flagged()).order_by(log.id.desc()).limit(limit).all()
        if len(rows) < limit:  # nothing flagged left → fill with a random sample
            ids = [r.id for r in rows]
            rest = query.filter(~log.id.in_(ids)) if ids else query
            rows += rest.order_by(func.random()).limit(limit - len(rows)).all()
    elif pick == "random":
        rows = query.order_by(func.random()).limit(limit).all()
    else:
        rows = query.order_by(log.reviewed_at.desc() if status == "done" else log.id.desc()).limit(limit).all()
    after = _after(db, rows)
    return {"items": [item_out(db, r, after.get(r.id, {})) for r in rows], "left": left,
            "categories": CATEGORIES, "outcomes": OUTCOMES}


def save(db: Session, me: models.User, log_id: int, verdict: str, category: str = "", note: str = "") -> dict[str, Any]:
    """Mark one reply: verdict good | bad | none (clear). A failed reply needs its first failure's category."""
    log = db.query(models.SocialAiLog).filter(models.SocialAiLog.id == log_id).first()
    if log is None:
        raise LookupError("লগটি পাওয়া যায়নি")
    contact = db.get(models.SocialContact, log.contact_id)
    if contact is not None:
        social_access.check_contact(db, me, contact)
    if verdict not in ("good", "bad", "none"):
        raise ValueError("ঠিক / ভুল বেছে নিন")
    if verdict == "bad" and category not in CATEGORIES:
        raise ValueError("ভুলটা কী ধরনের, বেছে নিন")
    if verdict == "none":
        log.feedback = log.review_category = log.review_note = log.reviewed_at = None
    else:
        log.feedback = verdict
        log.review_category = category if verdict == "bad" else None
        log.review_note = (note or "").strip()[:2000] or None
        log.reviewed_at = bd_now()
    log.feedback_by = me.id
    db.commit()
    return item_out(db, log, with_context=False)


def _pct(part: int, whole: int) -> Optional[float]:
    return round(100.0 * part / whole, 1) if whole else None


def scorecard(db: Session, me: models.User, days: int = 30, include_tests: bool = False,
              max_rows: int = 5000) -> dict[str, Any]:
    """The numbers that say whether the agent is getting better (what the research says to report together):
    replies, hand-offs and why, what happened afterwards (confirmed / assumed / staff had to write), the reviewed
    pass rate, and the most common failures — per week, so a change shows up."""
    rows = _base(db, me, days, include_tests).order_by(models.SocialAiLog.id.desc()).limit(max_rows).all()
    after = _after(db, rows)
    total = len(rows)
    handed = [r for r in rows if r.handoff or (r.mode or "") in ("handoff", "fallback", "error")]
    handed_ids = {r.id for r in handed}
    why = Counter((r.mode or "অজানা") for r in handed)
    outcomes = Counter(outcome(after.get(r.id, {})) for r in rows)
    reviewed = [r for r in rows if r.feedback in ("good", "bad")]
    good = sum(1 for r in reviewed if r.feedback == "good")
    fails = Counter(r.review_category or "other" for r in reviewed if r.feedback == "bad")
    latencies = sorted(r.latency_ms for r in rows if r.latency_ms)
    weeks: dict[str, dict[str, int]] = defaultdict(lambda: {"replies": 0, "handoff": 0, "staff": 0, "reviewed": 0, "good": 0})
    for r in rows:
        if not r.created_at:
            continue
        start = (r.created_at - timedelta(days=r.created_at.weekday())).date().isoformat()
        w = weeks[start]
        w["replies"] += 1
        w["handoff"] += int(r.id in handed_ids)
        w["staff"] += int(outcome(after.get(r.id, {})) == "staff")
        if r.feedback in ("good", "bad"):
            w["reviewed"] += 1
            w["good"] += int(r.feedback == "good")
    return {
        "days": days, "replies": total, "capped": total >= max_rows,
        "handoff": len(handed), "handoff_pct": _pct(len(handed), total),
        "handoff_why": [{"mode": k, "count": v} for k, v in why.most_common()],
        "outcomes": {k: {"label": OUTCOMES[k], "count": outcomes.get(k, 0), "pct": _pct(outcomes.get(k, 0), total)}
                     for k in OUTCOMES},
        "reviewed": len(reviewed), "reviewed_pct": _pct(len(reviewed), total),
        "pass": good, "pass_pct": _pct(good, len(reviewed)),
        "failures": [{"key": k, "label": CATEGORIES.get(k, k), "count": v, "pct": _pct(v, len(reviewed))}
                     for k, v in fails.most_common()],
        "latency_median_ms": latencies[len(latencies) // 2] if latencies else None,
        "weeks": [{"week": k, **v, "pass_pct": _pct(v["good"], v["reviewed"])} for k, v in sorted(weeks.items())],
        "enough": len(reviewed) >= 30,  # under 30 reviewed replies the pass rate says little
    }
