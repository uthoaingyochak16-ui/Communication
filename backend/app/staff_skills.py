"""Everyday skills for staff — one place, used by BOTH agents: Hermes (internal chat → Hermes, slash commands + its MCP
tools) and the app's AI chat (AgentChatWidget / AI চ্যাট page). They work without any AI model.

Read (always the asking person's own scope — never wider):
    my_day          today's pending to-dos + overdue ones + today's reminders                 /today
    unread          unread notifications, chat, notices, Social Inbox                         /unread
    my_performance  my work today / this week / this month (tasks, follow-ups, calls, entries) /myperf
    guest_history   one guest's whole story: registrations, calls, notes, follow-ups, to-dos   /history
    changes         what changed on a day (দৈনিক পরিবর্তন, activity_journal.py) in my scope    /changes

Write (a preview first; nothing is saved until the person presses "হ্যাঁ" — stored as a pending HermesRun):
    followup  "/followup রহিম | কাল ১১টা | আবার কল"  → the same as Guest profile → ফলোআপ (guests.manage)
    done      "/done 123" or "/done রহিম"             → the same as marking the to-do done (its own rules apply)
    remind    "/remind কাল ১০টা | মিটিং"             → a reminder notification for myself (AgentReminder)

The write itself calls the app's own endpoint function (guests.create_customer_followup, tasks.update_task), so every
permission, group and limit check is exactly the one the page uses. A refusal comes back as that page's own message.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, time as dtime, timedelta
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from . import models, permissions
from .models import bd_now

PENDING_MINUTES = 30  # a preview older than this cannot be confirmed any more
RUN_KIND = {"hermes": "skill", "widget": "skill_w"}  # HermesRun.kind (≤10 chars) — Hermes chat / AI chat
_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

READ_COMMANDS = ("/today", "/unread", "/myperf", "/history", "/changes")
WRITE_COMMANDS = ("/followup", "/done", "/remind")
COMMANDS = [  # (command, help text, permission needed — False = everyone)
    ("/today", "আমার আজকের কাজ — আজকের ও সময় পেরোনো করণীয় / ফলোআপ, আজকের রিমাইন্ডার", False),
    ("/unread", "না-পড়া সারাংশ — নোটিফিকেশন, চ্যাট, নোটিশ, সোশ্যাল ইনবক্স", False),
    ("/myperf", "আমার পারফরম্যান্স — যেমন /myperf (আজ), /myperf সপ্তাহ, /myperf মাস", False),
    ("/history", "অতিথির পুরো ইতিহাস — যেমন /history রহিম বা /history 01711…", "guests.view"),
    ("/changes", "দৈনিক পরিবর্তন — আজ কী কী বদলেছে; /changes গতকাল বা /changes 2026-11-20", "reports.view"),
    ("/followup", "অতিথিতে ফলোআপ — /followup নাম বা ফোন | কখন | নোট (আগে প্রিভিউ)", "guests.manage"),
    ("/done", "করণীয় সম্পন্ন — /done করণীয়ের নম্বর বা অতিথির নাম (আগে প্রিভিউ)", "tasks.view"),
    ("/remind", "রিমাইন্ডার — একবার, প্রতিদিন, সাপ্তাহিক বা event condition; আগে প্রিভিউ", False),
]


class SkillError(Exception):
    """A message for the person (not a crash): missing input, nothing found, no permission."""


def _now() -> datetime:
    return bd_now().replace(tzinfo=None)


def _may(db: Session, user: models.User, need: Any) -> bool:
    if need is False or user.is_super_admin:
        return True
    return permissions.has_perm(db, user, need)


def commands_for(db: Session, user: models.User) -> list[dict[str, str]]:
    return [{"command": c, "text": t} for c, t, need in COMMANDS if _may(db, user, need)]


def _fmt(dt: Optional[datetime], with_time: bool = True) -> str:
    if not dt:
        return "তারিখ নেই"
    if with_time and (dt.hour or dt.minute):
        return dt.strftime("%d/%m/%Y %I:%M %p")
    return dt.strftime("%d/%m/%Y")


# ── when: "কাল ১১টা", "আজ বিকেল ৪টা", "শুক্রবার সকাল ১০:৩০", "15/12/2026 3pm" ───────────────────────────────
_TIME = re.compile(
    r"(?:(সকাল|ভোর|দুপুর|বিকাল|বিকেল|সন্ধ্যা|সন্ধা|রাত|sokal|dupur|bikal|bikel|sondha|raat|rat)\s*)?"
    r"(?<![\d/.-])(\d{1,2})(?:[:.](\d{2}))?\s*(টায়|টায়|টার|টা|am|pm|a\.m\.|p\.m\.)?(?![\d/])",
    re.I)
_PM_WORDS = ("দুপুর", "বিকাল", "বিকেল", "সন্ধ্যা", "সন্ধা", "রাত", "dupur", "bikal", "bikel", "sondha", "raat", "rat")


def parse_when(text: str, default_hour: int = 10) -> Optional[datetime]:
    """A date + time from everyday words (Dhaka time). Only a date → `default_hour`:00. Only a time → today
    (tomorrow when that time has passed). Nothing → None."""
    from .agent_tools import norm_date

    raw = (text or "").translate(_BN_DIGITS).strip()
    if not raw:
        return None
    day_iso = norm_date(raw)
    if day_iso is None:  # "15/12/2026 3pm": the date alone
        m = re.search(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{1,2}-\d{1,2}", raw)
        day_iso = norm_date(m.group(0)) if m else None
    rest = re.sub(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{1,2}-\d{1,2}", " ", raw)
    hour = minute = None
    for m in _TIME.finditer(rest):
        part, h, mi, suffix = m.group(1), int(m.group(2)), m.group(3), (m.group(4) or "").lower()
        if not (part or suffix or mi):
            continue  # a bare number ("১৫ ডিসেম্বর") is not a time
        if h > 23 or (mi and int(mi) > 59):
            continue
        hour, minute = h, int(mi or 0)
        word = (part or "").lower()
        late_night = word in ("রাত", "raat", "rat") and hour <= 4  # "রাত ২টা" = 2 AM
        if (suffix.startswith("p") or word in _PM_WORDS) and hour < 12 and not late_night:
            hour += 12
        if suffix.startswith("a") and hour == 12:
            hour = 0
        break
    now = _now()
    if day_iso is None and hour is None:
        return None
    if day_iso is None:
        when = datetime.combine(now.date(), dtime(hour, minute))
        return when if when > now else when + timedelta(days=1)
    day = date.fromisoformat(day_iso)
    return datetime.combine(day, dtime(hour if hour is not None else default_hour, minute or 0))


# ── guests and to-dos the person may see ────────────────────────────────────────────────────────────────────
_POSSESSIVE = re.compile(r"\s*-?(?:এর|ের|র|'s)$")


def find_guests(db: Session, user: models.User, q: str, limit: int = 5) -> list[models.Customer]:
    """Guests matching a name / phone / e-mail, within the person's own scope. "রহিমের" / "Rahim এর" also find
    "রহিম" / "Rahim" — the name as written is tried first, so "সাগর" never loses its last letter."""
    q = (q or "").strip()
    if len(q) < 2:
        raise SkillError("অতিথির নাম, ফোন বা ইমেইলের অন্তত ২টি অক্ষর লিখুন।")
    rows = _find(db, user, q, limit)
    bare = _POSSESSIVE.sub("", q).strip()
    if not rows and bare != q and len(bare) >= 2:
        rows = _find(db, user, bare, limit)
    return rows


def _find(db: Session, user: models.User, q: str, limit: int) -> list[models.Customer]:
    C = models.Customer
    digits = "".join(ch for ch in q.translate(_BN_DIGITS) if ch.isdigit())
    if len(digits) >= 6:
        cond = [C.mobile.ilike(f"%{digits[-10:]}%")]
    else:
        cond = [C.full_name.ilike(f"%{q}%"), C.email.ilike(f"%{q}%")]
    query = db.query(C).filter(or_(*cond))
    clause = permissions.customer_scope_clause(db, user)
    if clause is not None:
        query = query.filter(clause)
    return query.order_by(C.full_name.asc()).limit(limit).all()


def _one_guest(db: Session, user: models.User, q: str, cmd: str) -> models.Customer:
    rows = find_guests(db, user, q)
    if not rows:
        raise SkillError(f"\"{q}\" নামে / নম্বরে আপনার দেখার মধ্যে কোনো অতিথি পাওয়া যায়নি।")
    exact = [c for c in rows if (c.full_name or "").strip().lower() == q.strip().lower()]
    if len(rows) == 1 or len(exact) == 1:
        return rows[0] if len(rows) == 1 else exact[0]
    lines = [f"\"{q}\" নামে {len(rows)} জন পাওয়া গেছে — ফোন নম্বর দিয়ে আবার লিখুন:"]
    lines += [f"• {c.full_name or 'নামহীন'} — {c.mobile or 'ফোন নেই'}  ({cmd} {c.mobile or c.full_name})" for c in rows]
    raise SkillError("\n".join(lines))


# ── READ ────────────────────────────────────────────────────────────────────────────────────────────────────
def my_day_data(db: Session, user: models.User) -> dict[str, Any]:
    now = _now()
    start, end = now.replace(hour=0, minute=0, second=0, microsecond=0), now.replace(hour=23, minute=59, second=59)
    T = models.Task
    base = db.query(T).filter(T.assigned_to == user.id, T.status == "pending")
    overdue = base.filter(T.due_date < start).order_by(T.due_date.asc()).all()
    today = base.filter(T.due_date >= start, T.due_date <= end).order_by(T.due_date.asc()).all()
    undated = base.filter(T.due_date.is_(None)).count()
    done_today = db.query(T).filter(T.completed_by == user.id, T.completed_at >= start).count()
    reminders = (db.query(models.AgentReminder).filter(models.AgentReminder.user_id == user.id,
                                                       models.AgentReminder.remind_at >= start,
                                                       models.AgentReminder.remind_at <= end)
                 .order_by(models.AgentReminder.remind_at.asc()).all())
    automation_reminders = (db.query(models.ReminderAutomation)
                            .filter(models.ReminderAutomation.enabled.is_(True),
                                    models.ReminderAutomation.action_type == "notify",
                                    models.ReminderAutomation.next_run_at >= start,
                                    models.ReminderAutomation.next_run_at <= end)
                            .order_by(models.ReminderAutomation.next_run_at.asc()).all())
    ids = [t.customer_id for t in overdue + today if t.customer_id]
    names = {c.id: c.full_name for c in db.query(models.Customer).filter(models.Customer.id.in_(ids or ["-"]))}

    def row(t: models.Task) -> dict[str, Any]:
        return {"id": t.id, "title": names.get(t.customer_id) or t.title, "due": _fmt(t.due_date),
                "link": f"/admin/customers/{t.customer_id}" if t.customer_id else "/admin/tasks"}

    return {"today": [row(t) for t in today], "overdue": [row(t) for t in overdue], "undated": undated,
            "done_today": done_today,
            "reminders": [
                {"at": r.remind_at.strftime("%I:%M %p") if r.remind_at else "", "message": r.message or "",
                 "sent": bool(r.is_sent)} for r in reminders
            ] + [
                {"at": r.next_run_at.strftime("%I:%M %p"), "message": r.action_config.get("message") or r.title,
                 "sent": False} for r in automation_reminders
                if user.id in (r.action_config or {}).get("recipients", [])
            ]}


def my_day(db: Session, user: models.User) -> str:
    d = my_day_data(db, user)
    lines = [f"আজকের কাজ — {_now().strftime('%d/%m/%Y')}"]
    if d["overdue"]:
        lines.append(f"\nসময় পেরিয়েছে ({len(d['overdue'])}টি):")
        lines += [f"• #{r['id']} {r['title']} · {r['due']}" for r in d["overdue"][:10]]
        if len(d["overdue"]) > 10:
            lines.append(f"…আরও {len(d['overdue']) - 10}টি — করণীয় পাতায় দেখুন")
    lines.append(f"\nআজকের বাকি ({len(d['today'])}টি):" if d["today"] else "\nআজকের জন্য তারিখ দেওয়া বাকি করণীয় নেই।")
    lines += [f"• #{r['id']} {r['title']} · {r['due']}" for r in d["today"][:15]]
    if d["undated"]:
        lines.append(f"তারিখ ছাড়া বাকি: {d['undated']}টি")
    if d["reminders"]:
        lines.append("\nআজকের রিমাইন্ডার:")
        lines += [f"• {r['at']} — {r['message']}" + (" (জানানো হয়েছে)" if r["sent"] else "") for r in d["reminders"]]
    lines.append(f"\nআজ সম্পন্ন করেছেন: {d['done_today']}টি")
    if d["overdue"] or d["today"]:
        lines.append("কোনোটা শেষ হলে: /done নম্বর — যেমন /done " + str((d["overdue"] or d["today"])[0]["id"]))
    return "\n".join(lines)


def unread_data(db: Session, user: models.User) -> dict[str, Any]:
    from .routers import notifications as notif_router

    N = models.Notification
    q = db.query(N).filter(N.user_id == user.id, N.is_read.is_(False), N.type.not_in(notif_router.HIDDEN_TYPES))
    out: dict[str, Any] = {"notifications": q.count(),
                           "latest": [n.message for n in q.order_by(N.id.desc()).limit(3)]}
    if _may(db, user, "chat.use"):
        from .routers import chat as chat_router

        c = chat_router.unread_count(db=db, me=user)
        out["chat"] = int(c.get("direct_count", 0)) + int(c.get("group_count", 0))
    if _may(db, user, "social.view"):
        from .routers import social as social_router

        out["social"] = int(social_router.unread_count(db=db, me=user).get("count", 0))
    return out


def unread(db: Session, user: models.User) -> str:
    d = unread_data(db, user)
    lines = ["না-পড়া সারাংশ:", f"• নোটিফিকেশন: {d['notifications']}টি"]
    if "chat" in d:
        lines.append(f"• চ্যাট মেসেজ: {d['chat']}টি  (/admin/chat)")
    if "social" in d:
        lines.append(f"• সোশ্যাল ইনবক্স (অতিথির মেসেজ): {d['social']}টি  (/admin/social)")
    if d["latest"]:
        lines.append("\nসর্বশেষ নোটিফিকেশন:")
        lines += [f"• {m}" for m in d["latest"]]
    if not any(v for k, v in d.items() if k != "latest"):
        lines = ["সব পড়া হয়ে গেছে — না-পড়া কিছু নেই।"]
    return "\n".join(lines)


PERIODS = {"today": "আজ", "week": "এই সপ্তাহে (শেষ ৭ দিন)", "month": "এই মাসে"}


def period_of(text: str) -> str:
    t = (text or "").lower()
    if any(w in t for w in ("সপ্তাহ", "week", "soptah", "৭ দিন", "7 din")):
        return "week"
    if any(w in t for w in ("মাস", "month", "mash", "mas")):
        return "month"
    return "today"


def my_performance_data(db: Session, user: models.User, period: str = "today") -> dict[str, Any]:
    now = _now()
    start = {"today": now.replace(hour=0, minute=0, second=0, microsecond=0),
             "week": now - timedelta(days=7),
             "month": now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)}.get(period) or now
    T, CC, CL = models.Task, models.CustomerCommunication, models.CallLog
    calls = db.query(CL).filter(CL.executive_id == user.id, CL.created_at >= start)
    CR = models.CallRecord  # calls made / received in the app: another table than the form's call results
    app_calls = db.query(CR).filter(CR.user_id == user.id, CR.started_at >= start)
    return {
        "period": period if period in PERIODS else "today",
        "tasks_done": db.query(T).filter(T.completed_by == user.id, T.completed_at >= start).count(),
        "followups_set": db.query(models.CustomerFollowUp).filter(models.CustomerFollowUp.created_by == user.id,
                                                                    models.CustomerFollowUp.created_at >= start).count(),
        "communications": db.query(CC).filter(CC.executive_id == user.id, CC.communication_at >= start).count(),
        "calls": calls.count(),
        "calls_received": calls.filter(CL.received.is_(True)).count(),
        "call_minutes": int((db.query(func.coalesce(func.sum(CL.duration_seconds), 0)).filter(
            CL.executive_id == user.id, CL.created_at >= start).scalar() or 0) // 60),
        "app_calls": app_calls.count(),
        "app_calls_answered": app_calls.filter(CR.answered_at.isnot(None)).count(),
        "app_call_seconds": int(app_calls.with_entities(func.coalesce(func.sum(CR.duration_seconds), 0)).scalar() or 0),
        "registrations_entered": db.query(models.Registration).filter(models.Registration.entered_by == user.id,
                                                                      models.Registration.created_at >= start).count(),
        "pending_now": db.query(T).filter(T.assigned_to == user.id, T.status == "pending").count(),
    }


def my_performance(db: Session, user: models.User, period: str = "today") -> str:
    d = my_performance_data(db, user, period)
    return "\n".join([
        f"আমার কাজ — {PERIODS[d['period']]}:",
        f"• সম্পন্ন করণীয়: {d['tasks_done']}টি",
        f"• নতুন ফলোআপ নির্ধারণ: {d['followups_set']}টি",
        f"• যোগাযোগ লগ: {d['communications']}টি",
        f"• সফটওয়্যার থেকে কল (করা ও আসা): {d['app_calls']}টি (কথা হয়েছে {d['app_calls_answered']}টি, "
        f"মোট {d['app_call_seconds'] // 60} মিনিট {d['app_call_seconds'] % 60} সেকেন্ড)",
        f"• ফলোআপ ফর্মে লেখা কলের ফল: {d['calls']}টি (ধরেছেন {d['calls_received']}টি, মোট {d['call_minutes']} মিনিট)",
        f"• নিজে এন্ট্রি দেওয়া রেজিস্ট্রেশন: {d['registrations_entered']}টি",
        f"• এখন বাকি করণীয়: {d['pending_now']}টি",
        "বিস্তারিত গ্রাফ: আমার পারফরম্যান্স পাতা।",
    ])


def guest_history_data(db: Session, user: models.User, q: str, customer: Optional[models.Customer] = None) -> dict[str, Any]:
    """`customer`: an already found guest the caller checked is visible (hermes_assist.next_step_data)."""
    if not _may(db, user, "guests.view"):
        raise SkillError("অতিথির প্রোফাইল দেখার অনুমতি নেই (guests.view)।")
    c = customer if customer is not None else _one_guest(db, user, q, "/history")
    from .hermes_agent import _registration_out

    regs = (db.query(models.Registration).filter(models.Registration.customer_id == c.id)
            .order_by(models.Registration.created_at.desc()).limit(10).all())
    comms = (db.query(models.CustomerCommunication).filter(models.CustomerCommunication.customer_id == c.id)
             .order_by(models.CustomerCommunication.communication_at.desc()).limit(5).all())
    logs = (db.query(models.CommunicationLog).filter(models.CommunicationLog.customer_id == c.id)
            .order_by(models.CommunicationLog.created_at.desc()).limit(5).all())
    fus = (db.query(models.CustomerFollowUp).filter(models.CustomerFollowUp.customer_id == c.id)
           .order_by(models.CustomerFollowUp.scheduled_at.desc()).limit(5).all())
    tasks = (db.query(models.Task).filter(models.Task.customer_id == c.id, models.Task.status == "pending")
             .order_by(models.Task.due_date.asc()).limit(5).all())
    users = {u.id: u.name for u in db.query(models.User).filter(models.User.id.in_(
        [x.executive_id for x in comms + logs if x.executive_id] + [t.assigned_to for t in tasks if t.assigned_to] or ["-"]))}
    return {
        "id": c.id, "name": c.full_name or "", "phone": c.mobile or "", "email": c.email or "", "stage": c.stage or "",
        "link": f"/admin/customers/{c.id}",
        "registrations": [_registration_out(db, r) for r in regs],
        "communications": [{"at": _fmt(x.communication_at), "method": x.method or "", "outcome": x.outcome or "",
                            "notes": (x.notes or "")[:200], "by": users.get(x.executive_id, "")} for x in comms],
        "notes": [{"at": _fmt(x.created_at), "stage": x.stage or "", "remarks": (x.executive_remarks or "")[:200],
                   "problem": (x.customer_problem or "")[:200], "by": users.get(x.executive_id, "")} for x in logs],
        "followups": [{"at": _fmt(x.scheduled_at), "note": (x.note or "")[:200], "done": bool(x.completed)} for x in fus],
        "pending_tasks": [{"id": t.id, "title": t.title, "due": _fmt(t.due_date), "to": users.get(t.assigned_to, "")}
                          for t in tasks],
    }


def guest_history(db: Session, user: models.User, q: str) -> str:
    d = guest_history_data(db, user, q)
    lines = [f"{d['name'] or 'নামহীন'} — ফোন: {d['phone'] or '—'} · ইমেইল: {d['email'] or '—'} · স্টেজ: {d['stage'] or '—'}"]
    lines.append(f"\nরেজিস্ট্রেশন ({len(d['registrations'])}):" if d["registrations"] else "\nরেজিস্ট্রেশন নেই।")
    for r in d["registrations"]:
        pay = r["payments"][-1]["status"] if r["payments"] else "পেমেন্ট নেই"
        lines.append(f"• {r['program']} · {r['registered_at']} · {r['status']} · {pay}")
    if d["communications"]:
        lines.append("\nশেষ যোগাযোগ:")
        lines += [f"• {x['at']} · {x['method']} · {x['outcome']}" + (f" — {x['notes']}" if x["notes"] else "")
                  + (f" ({x['by']})" if x["by"] else "") for x in d["communications"]]
    if d["notes"]:
        lines.append("\nফলোআপ ফর্মের নোট:")
        lines += [f"• {x['at']} · {x['stage'] or '—'}" + (f" — {x['remarks']}" if x["remarks"] else "")
                  + (f" · সমস্যা: {x['problem']}" if x["problem"] else "") for x in d["notes"]]
    if d["followups"]:
        lines.append("\nফলোআপ:")
        lines += [f"• {x['at']} — {x['note'] or 'নোট নেই'}" + (" ✓" if x["done"] else "") for x in d["followups"]]
    if d["pending_tasks"]:
        lines.append("\nবাকি করণীয়:")
        lines += [f"• #{t['id']} {t['title']} · {t['due']}" + (f" · {t['to']}" if t["to"] else "") for t in d["pending_tasks"]]
    lines.append(f"\nপ্রোফাইল: {d['link']}")
    return "\n".join(lines)


# ── WRITE: preview → "হ্যাঁ" ──────────────────────────────────────────────────────────────────────────────────
def _parts(rest: str) -> list[str]:
    return [p.strip() for p in (rest or "").split("|")]


def _stage_for(db: Session, customer: models.Customer) -> str:
    from . import stages

    if customer.stage and stages.is_valid(db, customer.stage):
        return customer.stage
    all_stages = stages.get_stages(db)
    return all_stages[0] if all_stages else ""


def plan_followup(db: Session, user: models.User, rest: str) -> dict[str, Any]:
    if not _may(db, user, "guests.manage"):
        raise SkillError("অতিথিতে ফলোআপ দেওয়ার অনুমতি আপনার নেই (guests.manage)।")
    parts = _parts(rest)
    if len(parts) < 2 or not parts[0] or not parts[1]:
        raise SkillError("এভাবে লিখুন: /followup অতিথির নাম বা ফোন | কখন | নোট\nযেমন: /followup 01711000000 | কাল ১১টা | আবার কল করবেন")
    guest = _one_guest(db, user, parts[0], "/followup")
    when = parse_when(parts[1])
    if when is None:
        raise SkillError(f"\"{parts[1]}\" থেকে সময় বোঝা গেল না — যেমন: কাল ১১টা, শুক্রবার বিকেল ৪টা, 15/12/2026 10am")
    if when < _now() - timedelta(minutes=5):
        raise SkillError(f"{_fmt(when)} সময় পেরিয়ে গেছে — সামনের একটা সময় দিন।")
    note = " | ".join(parts[2:]).strip()[:1000]
    return {"skill": "followup", "customer_id": guest.id, "at": when.isoformat(), "note": note,
            "preview": f"অতিথি: {guest.full_name or 'নামহীন'} ({guest.mobile or 'ফোন নেই'})\nফলোআপ: {_fmt(when)}\n"
                       f"নোট: {note or '—'}\nদায়িত্বে: আপনি"}


def _pending_tasks(db: Session, user: models.User, q: str) -> list[models.Task]:
    T = models.Task
    base = db.query(T).filter(T.assigned_to == user.id, T.status == "pending")
    num = (q or "").translate(_BN_DIGITS).strip().lstrip("#")
    if num.isdigit() and len(num) < 12:
        return base.filter(T.id == int(num)).all()
    ids = [c.id for c in find_guests(db, user, q, limit=20)]
    return base.filter(or_(T.customer_id.in_(ids or ["-"]), T.title.ilike(f"%{q.strip()}%"))).order_by(T.due_date.asc()).limit(6).all()


def plan_done(db: Session, user: models.User, rest: str) -> dict[str, Any]:
    q = (rest or "").strip()
    if not q:
        raise SkillError("কোন করণীয়? যেমন: /done 123 (নম্বর /today-তে আছে) বা /done রহিম")
    rows = _pending_tasks(db, user, q)
    if not rows:
        raise SkillError(f"\"{q}\" — আপনার বাকি করণীয়ের মধ্যে পাওয়া যায়নি। /today দেখুন।")
    if len(rows) > 1:
        names = {c.id: c.full_name for c in db.query(models.Customer).filter(
            models.Customer.id.in_([t.customer_id for t in rows if t.customer_id] or ["-"]))}
        return_lines = [f"\"{q}\" — {len(rows)}টি করণীয় মিলেছে, নম্বর দিয়ে লিখুন:"]
        return_lines += [f"• /done {t.id} — {names.get(t.customer_id) or t.title} · {_fmt(t.due_date)}" for t in rows]
        raise SkillError("\n".join(return_lines))
    t = rows[0]
    who = db.get(models.Customer, t.customer_id) if t.customer_id else None
    extra = ("\nএটি অতিথির করণীয় — পাতায় ফলোআপ ফর্মে স্টেজ / ফলাফল লাগলে সেভ হবে না; তখন করণীয় পাতায় ফর্ম পূরণ করুন।"
             if t.customer_id else "")
    return {"skill": "done", "task_id": t.id,
            "preview": f"করণীয় #{t.id}: {(who.full_name if who else '') or t.title}\nতারিখ: {_fmt(t.due_date)}\nনতুন অবস্থা: সম্পন্ন{extra}"}


def plan_remind(db: Session, user: models.User, rest: str) -> dict[str, Any]:
    parts = _parts(rest)
    if len(parts) < 2 or not parts[0] or not parts[1]:
        raise SkillError("এভাবে লিখুন:\n/remind কাল সকাল ১০টা | কী মনে করাবে\n"
                         "/remind প্রতিদিন সকাল ১০টা | কী মনে করাবে\n"
                         "/remind প্রতি সপ্তাহে সোম,বৃহস্পতি সকাল ১০টা | কী মনে করাবে\n"
                         "/remind task_completed | কী মনে করাবে")
    schedule_text = parts[0].strip()
    recurring = _recurring_reminder(schedule_text)
    if recurring is not None:
        message = " | ".join(parts[1:]).strip()[:500]
        trigger = recurring
        if trigger["type"] == "event":
            preview = f"Condition reminder: {trigger['event']}\nকী: {message}\nঘটনা ঘটলে আপনার notification-এ আসবে।"
        else:
            from . import reminder_automations

            next_at = reminder_automations.next_occurrence(
                {key: value for key, value in trigger.items() if key != "type"})
            preview = (f"রিমাইন্ডার: {trigger['frequency']} — পরের সময় {_fmt(next_at)}\nকী: {message}\n"
                       "আপনার notification-এ আসবে; Settings থেকে চালু/বন্ধ বা বদলাতে পারবেন।")
        return {"skill": "remind", "automation": True, "title": message[:160],
                "trigger": trigger, "message": message, "preview": preview}
    when = parse_when(parts[0])
    if when is None:
        raise SkillError(f"\"{parts[0]}\" থেকে সময় বোঝা গেল না — যেমন: আজ বিকেল ৪টা, কাল ১০টা, 15/12/2026 9am")
    if when < _now():
        raise SkillError(f"{_fmt(when)} সময় পেরিয়ে গেছে — সামনের একটা সময় দিন।")
    message = " | ".join(parts[1:]).strip()[:500]
    return {"skill": "remind", "automation": True, "title": message[:160],
            "trigger": {"type": "schedule", "frequency": "once", "at": when.isoformat()}, "message": message,
            "preview": f"রিমাইন্ডার: {_fmt(when)}\nকী: {message}\nসময় হলে আপনার নোটিফিকেশনে আসবে।"}


_WEEKDAY_WORDS = {
    0: ("monday", "mon", "সোমবার", "সোম"),
    1: ("tuesday", "tue", "মঙ্গলবার", "মঙ্গল"),
    2: ("wednesday", "wed", "বুধবার", "বুধ"),
    3: ("thursday", "thu", "বৃহস্পতিবার", "বৃহস্পতি"),
    4: ("friday", "fri", "শুক্রবার", "শুক্র"),
    5: ("saturday", "sat", "শনিবার", "শনি"),
    6: ("sunday", "sun", "রবিবার", "রবি"),
}


def _recurring_reminder(text: str) -> dict[str, Any] | None:
    from . import reminder_automations

    raw = (text or "").translate(_BN_DIGITS).strip()
    lowered = raw.lower()
    events = {
        "task_completed": ("task_completed", "task complete", "করণীয় সম্পন্ন", "কাজ সম্পন্ন"),
        "task_due": ("task_due", "task overdue", "করণীয় due", "করণীয় overdue"),
        "guest_created": ("guest_created", "new guest", "নতুন অতিথি", "নতুন guest"),
        "registration_created": ("registration_created", "new registration", "নতুন রেজিস্ট্রেশন"),
        "guest_stage_changed": ("guest_stage_changed", "guest stage changed", "অতিথির স্টেজ বদল"),
    }
    for event_type, phrases in events.items():
        if any(phrase in lowered for phrase in phrases):
            return {"type": "event", "event": event_type}

    daily = any(phrase in lowered for phrase in ("প্রতিদিন", "daily", "every day", "everyday"))
    weekly = any(phrase in lowered for phrase in ("প্রতি সপ্তাহে", "সাপ্তাহিক", "weekly", "every week"))
    if not daily and not weekly:
        return None
    when = parse_when(raw)
    if when is None:
        raise SkillError("রিমাইন্ডারের সময় দিন — যেমন: প্রতিদিন সকাল ১০টা বা প্রতি সপ্তাহে সোম,বৃহস্পতি ১০টা।")
    if daily:
        return {"type": "schedule", "frequency": "daily", "time": when.strftime("%H:%M"),
                "start_date": _now().date().isoformat()}
    weekdays = [day for day, words in _WEEKDAY_WORDS.items() if any(word in lowered for word in words)]
    if not weekdays:
        raise SkillError("সাপ্তাহিক reminder-এ কোন দিন চান লিখুন — যেমন সোমবার,বৃহস্পতিবার।")
    interval_match = re.search(r"(?:প্রতি\s*)?(\d+)\s*(?:সপ্তাহ|week)", lowered)
    interval = int(interval_match.group(1)) if interval_match else 1
    if not 1 <= interval <= 52:
        raise SkillError("সপ্তাহের ব্যবধান ১ থেকে ৫২-এর মধ্যে দিন।")
    return {"type": "schedule", "frequency": "weekly", "time": when.strftime("%H:%M"),
            "start_date": _now().date().isoformat(), "weekdays": weekdays, "interval_weeks": interval}


PLANNERS = {"/followup": plan_followup, "/done": plan_done, "/remind": plan_remind}


def propose(db: Session, user: models.User, command: str, rest: str, source: str) -> models.HermesRun:
    """Step 1: a preview kept as a pending HermesRun; nothing changes yet. Raises SkillError with a message."""
    need = next((n for c, _t, n in COMMANDS if c == command), False)
    if not _may(db, user, need):
        raise SkillError(f"{command} ব্যবহারের অনুমতি আপনার নেই ({need}).")
    plan = PLANNERS[command](db, user, rest)
    run = models.HermesRun(kind=RUN_KIND[source], status="pending", asked_by=user.id,
                           question=json.dumps({**plan, "command": f"{command} {rest}".strip()}, ensure_ascii=False),
                           reply=plan["preview"])
    db.add(run)
    db.commit()
    return run


def _own_run(db: Session, user: models.User, run_id: int) -> models.HermesRun:
    run = db.get(models.HermesRun, run_id)
    if run is None or run.kind not in RUN_KIND.values() or run.asked_by != user.id:
        raise LookupError("এই প্রিভিউ পাওয়া যায়নি")
    return run


def confirm(db: Session, user: models.User, run_id: int) -> models.HermesRun:
    """Step 2 ("হ্যাঁ"): do it — once. The app's own endpoint decides (permissions, groups, limits)."""
    run = _own_run(db, user, run_id)
    if run.status != "pending":
        raise ValueError("এটি আগেই সেভ / বাতিল হয়েছে")
    if run.created_at and run.created_at < _now() - timedelta(minutes=PENDING_MINUTES):
        run.status = "expired"
        db.commit()
        raise ValueError(f"প্রিভিউ {PENDING_MINUTES} মিনিটের বেশি পুরনো — কমান্ডটি আবার লিখুন।")
    plan = json.loads(run.question or "{}")
    run.status = "working"  # a second click while this runs finds it not pending
    db.commit()
    try:
        result = _execute(db, user, plan)
        run.status, run.reply = "done", f"{run.reply}\n\n✓ {result}"
    except HTTPException as exc:
        db.rollback()
        run = _own_run(db, user, run_id)
        run.status, run.reply = "failed", f"{run.reply}\n\n✗ সেভ হয়নি: {exc.detail}"
    except Exception as exc:  # noqa: BLE001 - told to the person, never a crash
        db.rollback()
        run = _own_run(db, user, run_id)
        run.status, run.error, run.reply = "failed", f"{type(exc).__name__}: {exc}"[:500], f"{run.reply}\n\n✗ সেভ হয়নি ({type(exc).__name__})"
    db.commit()
    return run


def cancel(db: Session, user: models.User, run_id: int) -> models.HermesRun:
    run = _own_run(db, user, run_id)
    if run.status == "pending":
        run.status = "cancelled"
        db.commit()
    return run


def _execute(db: Session, user: models.User, plan: dict[str, Any]) -> str:
    skill = plan.get("skill")
    if skill == "followup":
        from . import schemas
        from .routers import guests as guests_router

        if not _may(db, user, "guests.manage"):
            raise HTTPException(status_code=403, detail="অতিথির প্রোফাইল পরিবর্তনের অনুমতি আপনার নেই")
        customer = guests_router._get_or_404(db, plan["customer_id"], user)
        payload = schemas.CustomerFollowUpCreate(scheduled_at=datetime.fromisoformat(plan["at"]), note=plan.get("note", ""),
                                                 result="", stage=_stage_for(db, customer), assigned_to=user.id)
        guests_router.create_customer_followup(customer.id, payload, db=db, current_user=user)
        return f"ফলোআপ সেভ হয়েছে — {customer.full_name or 'অতিথি'}, {_fmt(datetime.fromisoformat(plan['at']))}"
    if skill == "done":
        from . import schemas
        from .routers import tasks as tasks_router

        tasks_router.update_task(int(plan["task_id"]), schemas.TaskUpdate(status="completed"), db=db, current_user=user)
        return f"করণীয় #{plan['task_id']} সম্পন্ন হয়েছে"
    if skill == "remind":
        if plan.get("automation"):
            from . import reminder_automations

            rule = reminder_automations.create(db, user, {
                "title": plan.get("title") or plan.get("message") or "রিমাইন্ডার",
                "group_id": None,
                "trigger": plan["trigger"],
                "action": {"type": "notify", "recipients": [user.id], "message": plan["message"]},
            })
            return f"রিমাইন্ডার/condition সেট হয়েছে (#{rule.id})"
        when = datetime.fromisoformat(plan["at"])
        db.add(models.AgentReminder(user_id=user.id, message=plan.get("message", "")[:500], remind_at=when, is_sent=False))
        db.flush()
        return f"রিমাইন্ডার সেট হয়েছে — {_fmt(when)}"
    raise ValueError("অজানা কাজ")


def run_out(run: models.HermesRun) -> dict[str, Any]:
    """What the chat shows for a preview row (both chats)."""
    try:
        plan = json.loads(run.question or "{}")
    except ValueError:
        plan = {}
    return {"id": run.id, "kind": run.kind, "status": run.status, "skill": plan.get("skill", ""),
            "command": plan.get("command", ""), "preview": run.reply,
            "at": run.created_at.isoformat() if run.created_at else None}


# ── one entry for both chats: a command or an everyday sentence → a reply ───────────────────────────────────
def read_command(db: Session, user: models.User, command: str, rest: str) -> str:
    need = next((n for c, _t, n in COMMANDS if c == command), False)
    if not _may(db, user, need):
        return f"{command} ব্যবহারের অনুমতি আপনার নেই ({need})."
    try:
        if command == "/today":
            return my_day(db, user)
        if command == "/unread":
            return unread(db, user)
        if command == "/myperf":
            return my_performance(db, user, period_of(rest))
        if command == "/history":
            if not rest.strip():
                return "কার ইতিহাস? যেমন: /history রহিম বা /history 01711000000"
            return guest_history(db, user, rest)
        if command == "/changes":
            return changes_text(db, user, rest)
    except SkillError as exc:
        return str(exc)
    return ""


_SAY = {
    "/today": ("আজকের কাজ", "আজ কী কাজ", "আজকে কী কাজ", "আমার আজকের", "আজকের করণীয়", "আজকের ফলোআপ", "আজ কী করতে হবে",
               "ajker kaj", "aj ki kaj", "my day", "today's tasks", "todays tasks", "what do i have today"),
    "/unread": ("না পড়া", "না-পড়া", "নাপড়া", "অপঠিত", "unread", "na pora", "napora", "কী কী নতুন এসেছে"),
    "/myperf": ("আমার পারফরম্যান্স", "আমার পারফর্মেন্স", "আমার পারফরমেন্স", "my performance", "amar performance",
                "আমি আজ কতগুলো", "আমি আজ কয়টা", "আমার কাজের হিসাব"),
}
_SAY["/changes"] = ("আজ কী বদলেছে", "আজ কি বদলেছে", "আজকের পরিবর্তন", "দৈনিক পরিবর্তন", "কী কী পরিবর্তন হয়েছে",
                    "কি কি পরিবর্তন হয়েছে", "গতকাল কী বদলেছে", "গতকালের পরিবর্তন", "what changed today", "daily changes",
                    "ajker change", "aj ki change", "ki ki change hoyeche", "gotokal ki change")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def changes_text(db: Session, user: models.User, rest: str) -> str:
    """/changes [আজ | গতকাল | YYYY-MM-DD] — the day's summary in this person's own scope (activity_journal.view)."""
    from . import activity_journal

    low = (rest or "").translate(_BN_DIGITS).lower()
    found = _DATE.search(low)
    if found:
        word = found.group(0)
    elif any(w in low for w in ("গতকাল", "yesterday", "gotokal", "kalke", "গত কাল")):
        word = "yesterday"
    else:
        word = ""
    try:
        day = activity_journal.parse_day(word)
    except ValueError:
        raise SkillError("তারিখ এভাবে দিন: /changes 2026-11-20 বা /changes গতকাল")
    return activity_journal.view(db, user, day)["text"]


_HISTORY = re.compile(r"^(.+?)\s*(?:পুরো\s+)?(?:ইতিহাস|history|itihas|হিস্টরি|হিস্ট্রি)\s*(?:দেখাও|দাও|দেখান|বলো)?\s*[?।]?$", re.I)


def intent(message: str) -> tuple[str, str] | None:
    """(command, rest) for a slash command or an everyday sentence; None when it is none of these."""
    t = (message or "").strip()
    word, _, rest = t.partition(" ")
    if word.lower() in READ_COMMANDS + WRITE_COMMANDS:
        return word.lower(), rest.strip()
    low = t.lower()
    for cmd, phrases in _SAY.items():
        if any(p in low for p in phrases):
            return cmd, t
    m = _HISTORY.match(t)
    if m and len(m.group(1).strip()) >= 2:
        return "/history", m.group(1).strip()
    return None


def take(db: Session, user: models.User, message: str) -> tuple[str, str] | None:
    """intent() — but an everyday "… ইতিহাস / history" sentence is taken only when it names a guest this person can
    see ("payment history দেখাও" stays an ordinary question). Slash commands are always taken."""
    found = intent(message)
    if found is None or found[0] != "/history" or (message or "").strip().startswith("/"):
        return found
    try:
        return found if find_guests(db, user, found[1], limit=1) else None
    except SkillError:
        return None


def help_text(db: Session, user: models.User) -> str:
    return "\n".join(f"{c['command']} — {c['text']}" for c in commands_for(db, user))
