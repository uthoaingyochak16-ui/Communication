"""Is a rule / workflow / lesson being used? (user, 21 Dec 2026: "eta use hocche kina dekhte chai")

Every guest reply's AI log keeps the ids of what the team taught for it (`social_ai_logs.sources`, entry
{"type": "taught", rules, rules_fit, skills, skill_used, lessons} — written by guest_agent._taught_ids; ids only).
This module counts them for ONE source of truth — the AI chat tools (lesson_usage / unused_lessons) and the
AI-কে শেখানো page (`/api/social/ai/lessons/usage`) call the same `usage`.

Per item, over the last `days`, only in the person's own inbox scope (social_access.visible_clause; test chats never):
  matched  workflow: offered to the model or followed; pattern rule: its WHEN fit the guest's message; lesson: shown
  used     workflow: the reply followed it (the model named it / loaded it); rule / lesson: matched and the guest got
           an answer (the model cannot say which rule it obeyed — honest approximation, named so in the text)
  failed   matched, yet the reply was a fallback / hand-off to staff = the item is not doing its job
A standing rule WITHOUT its own WHEN is in every prompt: `in_prompt` only (it cannot be measured per message).
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import models
from .models import bd_now

MAX_LOGS = 20000  # newest logs read per call (14 days of a busy inbox fit; the text says when it was cut)
FAIL_MODES = ("fallback", "handoff", "error")
KIND_BN = {"skill": "workflow", "rule": "নিয়ম", "lesson": "লেসন", "memory": "মেমরি"}
_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def bn(n: Any) -> str:
    return str(n).translate(_BN_DIGITS)


def _mask(text: str) -> str:
    from . import social_ai

    return social_ai.mask_contacts(text or "")


def _logs(db: Session, user: Optional[models.User], days: int):
    """(log id, contact id, created_at, failed?, taught entry) of the person's visible conversations, newest first."""
    from . import social_access

    since = bd_now() - timedelta(days=days)
    contacts = db.query(models.SocialContact.id).filter(~models.SocialContact.external_id.like("aitest-%"))
    visible = social_access.visible_clause(db, user) if user is not None else None
    if visible is not None:
        contacts = contacts.filter(visible)
    rows = (db.query(models.SocialAiLog.id, models.SocialAiLog.contact_id, models.SocialAiLog.created_at,
                     models.SocialAiLog.mode, models.SocialAiLog.handoff, models.SocialAiLog.sources)
            .filter(models.SocialAiLog.created_at >= since, models.SocialAiLog.sources.isnot(None),
                    models.SocialAiLog.contact_id.in_(contacts))
            .order_by(models.SocialAiLog.id.desc()).limit(MAX_LOGS).all())
    for log_id, contact_id, at, mode, handoff, sources in rows:
        taught = next((x for x in (sources or []) if isinstance(x, dict) and x.get("type") == "taught"), None)
        if taught:
            yield log_id, contact_id, at, bool(handoff) or (mode or "") in FAIL_MODES, taught


def _ids(value: Any) -> set[int]:
    return {int(v) for v in (value or []) if isinstance(v, int) or str(v).isdigit()}


def usage(db: Session, user: Optional[models.User], days: int = 14, only: Optional[int] = None,
          details: bool = False) -> dict[int, dict[str, Any]]:
    """{lesson id: {matched, used, failed, in_prompt, last, [sample_logs, failure_logs]}} — see the module text."""
    days = max(1, min(int(days or 14), 90))
    out: dict[int, dict[str, Any]] = {}
    read = 0

    def bump(item_id: int, key: str, at, log_id: int, failed: bool) -> None:
        if only is not None and item_id != only:
            return
        s = out.setdefault(item_id, {"matched": 0, "used": 0, "failed": 0, "in_prompt": 0, "last": None,
                                     "sample_logs": [], "failure_logs": []})
        s[key] += 1
        if key != "matched":
            return
        if s["last"] is None or (at and at > s["last"]):
            s["last"] = at
        if details:
            if failed and len(s["failure_logs"]) < 5:
                s["failure_logs"].append(log_id)
            elif not failed and len(s["sample_logs"]) < 3:
                s["sample_logs"].append(log_id)

    for log_id, _contact, at, failed, t in _logs(db, user, days):
        read += 1
        for rid in _ids(t.get("rules")):
            bump(rid, "in_prompt", at, log_id, failed)
        skill_used = t.get("skill_used") if isinstance(t.get("skill_used"), int) else None
        matched = (_ids(t.get("rules_fit")) | _ids(t.get("skills")) | _ids(t.get("lessons"))
                   | ({skill_used} if skill_used else set()))
        for item_id in matched:
            bump(item_id, "matched", at, log_id, failed)
            if failed:
                bump(item_id, "failed", at, log_id, failed)
            # a workflow counts as used only when the reply followed it; a rule / lesson when the guest got an answer
            elif item_id == skill_used or item_id not in _ids(t.get("skills")):
                bump(item_id, "used", at, log_id, failed)
    for s in out.values():
        s["last"] = s["last"].strftime("%Y-%m-%d %H:%M") if s["last"] else None
        s["logs_read"], s["cut"] = read, read >= MAX_LOGS
        if not details:
            s.pop("sample_logs"), s.pop("failure_logs")
    return out


def _texts(db: Session, log_ids: list[int]) -> list[dict[str, Any]]:
    rows = db.query(models.SocialAiLog).filter(models.SocialAiLog.id.in_(log_ids or [-1])).order_by(models.SocialAiLog.id.desc()).all()
    return [{"log_id": r.id, "contact": r.contact_id, "mode": r.mode, "at": r.created_at.strftime("%Y-%m-%d %H:%M") if r.created_at else "",
             "guest_asked": _mask(r.guest_text)[:300], "ai_replied": _mask(r.reply)[:300]} for r in rows]


def summary_text(row: models.AiLesson, s: dict[str, Any], days: int) -> str:
    from . import ai_learning

    d = bn(days)
    if row.kind == "rule" and not ai_learning.has_when(row):
        return (f"এই নিয়মটি সব উত্তরে থাকে (গত {d} দিনে {bn(s.get('in_prompt', 0))}টি AI উত্তরে) — এর নিজের 'কখন' নেই, "
                "তাই কোন উত্তরে কাজে লাগল আলাদা করে মাপা যায় না।")
    what = KIND_BN.get(row.kind or "lesson", "নির্দেশ")
    if not s.get("matched"):
        return f"এই {what} গত {d} দিনে একবারও মেলেনি।"
    head = (f"এই {what}" + (" ('কখন' অতিথির কথার সাথে)" if row.kind == "rule" else "") +
            f" গত {d} দিনে {bn(s['matched'])} বার মিলেছে, ")
    used = (f"{bn(s['used'])} বার উত্তরে কাজে লেগেছে" if row.kind == "skill"
            else f"{bn(s['used'])} বার অতিথি উত্তর পেয়েছেন")
    tail = f", {bn(s['failed'])} বার তবুও স্টাফে গেছে — এই {bn(s['failed'])}টা দেখুন।" if s["failed"] else "।"
    return head + used + tail


def report(db: Session, user: Optional[models.User], row: models.AiLesson, days: int = 14, with_texts: bool = True) -> dict[str, Any]:
    """One item: the numbers, the Bangla sentence, 3 samples and the replies that still went to staff (masked)."""
    days = max(1, min(int(days or 14), 90))
    s = usage(db, user, days, only=row.id, details=True).get(row.id) or {
        "matched": 0, "used": 0, "failed": 0, "in_prompt": 0, "last": None, "sample_logs": [], "failure_logs": []}
    out = {"id": row.id, "kind": row.kind, "title": row.title or (row.instruction or row.situation or "")[:120],
           "days": days, **{k: s.get(k) for k in ("matched", "used", "failed", "in_prompt", "last")},
           "summary": summary_text(row, s, days)}
    if s.get("cut"):
        out["note"] = f"সবচেয়ে নতুন {bn(MAX_LOGS)}টি AI উত্তর দেখা হয়েছে"
    if with_texts:
        out["samples"] = _texts(db, s.get("sample_logs") or [])
        out["failures"] = _texts(db, s.get("failure_logs") or [])
    return out


def unused(db: Session, user: Optional[models.User], days: int = 14) -> list[dict[str, Any]]:
    """Active workflows and pattern rules (with their own WHEN) that never matched in the last `days`."""
    from . import ai_learning

    counts = usage(db, user, days)
    rows = (db.query(models.AiLesson).filter(models.AiLesson.deleted_at.is_(None), models.AiLesson.enabled.is_(True),
                                             models.AiLesson.status == "active", models.AiLesson.kind.in_(("skill", "rule")),
                                             models.AiLesson.scope != ai_learning.ASSISTANT)
            .order_by(models.AiLesson.id).limit(1000).all())
    out = []
    for r in rows:
        if r.kind == "rule" and not ai_learning.has_when(r):
            continue
        if not (counts.get(r.id) or {}).get("matched"):
            out.append({"id": r.id, "kind": r.kind, "title": r.title or (r.instruction or "")[:100], "when": (r.situation or "")[:200],
                        "created": r.created_at.strftime("%Y-%m-%d") if r.created_at else ""})
    return out
