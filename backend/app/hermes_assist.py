"""Hermes helpers that make everyday work faster (both chats: সব চ্যাট → Hermes and the AI chat widget).

1. MORNING BRIEF (সকালের সারাংশ) — once a day after the set Dhaka time, every active staff member with something to do
   gets a short summary: overdue + today's tasks, today's reminders, Social Inbox guests waiting for a reply longer than
   `waiting_hours` (their own; unassigned too for admins), and for a Super Admin / group admin the team's overdue tasks
   per person. It lands in the bell (and in the person's Hermes chat when they may use it). Nothing goes to guests.
   Settings: AppSetting "hermes_morning_brief" {enabled, time, waiting_hours}. One run per day across workers: the
   first worker inserts the AppSetting "hermes_brief_day_<date>" (unique key); the others see it and stop.
   On demand: /brief (no model needed).

2. GUEST NEXT STEP (অতিথির পরের করণীয়) — "/next রহিম" or "রহিমের জন্য কী করব?" in the widget: the guest's facts
   (stage, last contact, open / overdue tasks, unpaid registrations, unanswered inbox messages, which channels can reach
   them) and rule-based suggestions, each with the action that does it. The widget agent turns them into a draft
   message + confirmation cards (follow-up, stage change, send) — nothing changes before the person confirms.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models
from .models import bd_now

logger = logging.getLogger(__name__)

SETTING = "hermes_morning_brief"
DAY_KEY = "hermes_brief_day_"  # + YYYY-MM-DD: this day's brief went out (one worker only)
DEFAULTS: dict[str, Any] = {"enabled": True, "time": "09:00", "waiting_hours": 24}
WAIT_LOOKBACK_DAYS = 7  # older unanswered conversations are not "waiting" any more, they are lost — the inbox shows them
HERMES_CHAT_URL = "/admin/chat?with=hermes"


def _now() -> datetime:
    return bd_now().replace(tzinfo=None)


def _fmt(dt: Optional[datetime]) -> str:
    return dt.strftime("%d/%m %I:%M %p") if dt else "—"


# ── settings ──────────────────────────────────────────────────────────────────────────────────────────────────
def load_settings(db: Session) -> dict[str, Any]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING).first()
    out = dict(DEFAULTS)
    if row and row.value:
        try:
            out.update({k: v for k, v in json.loads(row.value).items() if k in DEFAULTS})
        except ValueError:
            pass
    return out


def save_settings(db: Session, changes: dict[str, Any]) -> dict[str, Any]:
    cfg = load_settings(db)
    if "enabled" in changes:
        cfg["enabled"] = bool(changes["enabled"])
    if "time" in changes:
        t = str(changes["time"] or "").strip()
        try:
            datetime.strptime(t, "%H:%M")
        except ValueError as exc:
            raise ValueError("সময় দিন HH:MM আকারে — যেমন 09:00") from exc
        cfg["time"] = t
    if "waiting_hours" in changes:
        try:
            hours = int(changes["waiting_hours"])
        except (TypeError, ValueError) as exc:
            raise ValueError("ঘণ্টা সংখ্যায় দিন") from exc
        if not 1 <= hours <= 168:
            raise ValueError("অপেক্ষার ঘণ্টা ১ থেকে ১৬৮-এর মধ্যে দিন")
        cfg["waiting_hours"] = hours
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING).first()
    value = json.dumps(cfg, ensure_ascii=False)
    if row is None:
        db.add(models.AppSetting(key=SETTING, label="Hermes সকালের সারাংশ", category="ai", value=value))
    else:
        row.value = value
    db.commit()
    return cfg


# ── brief data ────────────────────────────────────────────────────────────────────────────────────────────────
def _unanswered(c: models.SocialContact) -> bool:
    return bool(c.last_inbound_at and (c.last_message_at is None or c.last_message_at <= c.last_inbound_at + timedelta(seconds=2)))


def waiting_contacts(db: Session, user: models.User, hours: int) -> dict[str, Any]:
    """Social Inbox conversations whose LAST message is the guest's and older than `hours` (within the last week),
    that this person may open. mine = assigned to them; unassigned = only counted for people who see others too."""
    from . import permissions, social_access

    if not (user.is_super_admin or permissions.has_perm(db, user, "social.view")):
        return {"mine": [], "unassigned": 0, "team": 0}
    now = _now()
    C, G = models.SocialContact, models.SocialGuest
    q = (db.query(C).filter(C.last_inbound_at.is_not(None), C.last_inbound_at <= now - timedelta(hours=hours),
                            C.last_inbound_at >= now - timedelta(days=WAIT_LOOKBACK_DAYS),
                            C.blocked_at.is_(None), ~C.external_id.like("aitest-%")))
    clause = social_access.visible_clause(db, user)
    if clause is not None:
        q = q.filter(clause)
    # the guest's message is the last one (no reply after it) — compared here, not in SQL (portable)
    rows = [c for c in q.order_by(C.last_inbound_at.asc()).limit(500).all() if _unanswered(c)][:300]
    guests = {g.id: g for g in db.query(G).filter(G.id.in_([c.guest_id for c in rows if c.guest_id] or [0]))}
    sees_others = social_access.allowed_assignees(db, user)
    sees_others = sees_others is None or len(sees_others) > 1
    mine, unassigned, team = [], 0, 0
    for c in rows:
        g = guests.get(c.guest_id) if c.guest_id else None
        owner = g.assigned_to if g else None
        if owner == user.id:
            mine.append({"name": (g.name if g else "") or c.name or (c.profile_name or "").lstrip("@") or "অতিথি",
                         "since": _fmt(c.last_inbound_at), "link": f"/admin/social?tab=inbox&c={c.id}"})
        elif not owner:
            unassigned += 1
        else:
            team += 1
    return {"mine": mine, "unassigned": unassigned if sees_others else 0, "team": team if sees_others else 0}


def team_overdue(db: Session, user: models.User) -> list[dict[str, Any]]:
    """Super Admin / group admin: other people's overdue tasks in their scope, per person (most first)."""
    from sqlalchemy import func

    from .routers import tasks as tasks_router

    if tasks_router._full_view_groups(db, user) == set():
        return []  # not an admin anywhere
    start = _now().replace(hour=0, minute=0, second=0, microsecond=0)
    T = models.Task
    q = tasks_router._visible_tasks_query(db, user).filter(T.status == "pending", T.due_date < start,
                                                           T.assigned_to.is_not(None), T.assigned_to != user.id)
    counts = (q.with_entities(T.assigned_to, func.count(T.id)).group_by(T.assigned_to)
              .order_by(func.count(T.id).desc()).limit(8).all())
    names = {u.id: u.name for u in db.query(models.User).filter(models.User.id.in_([a for a, _ in counts] or ["-"]))}
    return [{"name": names.get(a) or "—", "overdue": n} for a, n in counts]


def brief_data(db: Session, user: models.User, cfg: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    from . import staff_skills

    cfg = cfg or load_settings(db)
    day = staff_skills.my_day_data(db, user)
    return {"overdue": day["overdue"], "today": day["today"], "reminders": day["reminders"],
            "waiting": waiting_contacts(db, user, int(cfg["waiting_hours"])), "team": team_overdue(db, user),
            "hours": int(cfg["waiting_hours"])}


def has_news(d: dict[str, Any]) -> bool:
    w = d["waiting"]
    return bool(d["overdue"] or d["today"] or d["reminders"] or w["mine"] or w["unassigned"] or d["team"])


def brief_text(user: models.User, d: dict[str, Any]) -> str:
    first = (user.name or "").split()[0] if user.name else ""
    lines = [f"শুভ সকাল{' ' + first if first else ''}! আজকের সারাংশ — {_now().strftime('%d/%m/%Y')}"]
    if d["overdue"]:
        lines.append(f"\n⚠ সময় পেরোনো করণীয় ({len(d['overdue'])}টি):")
        lines += [f"• #{r['id']} {r['title']} · {r['due']}" for r in d["overdue"][:7]]
        if len(d["overdue"]) > 7:
            lines.append(f"…আরও {len(d['overdue']) - 7}টি — করণীয় পাতায়")
    if d["today"]:
        lines.append(f"\n📅 আজকের করণীয় ({len(d['today'])}টি):")
        lines += [f"• #{r['id']} {r['title']} · {r['due']}" for r in d["today"][:10]]
    if d["reminders"]:
        lines.append("\n⏰ আজকের রিমাইন্ডার:")
        lines += [f"• {r['at']} — {r['message']}" for r in d["reminders"][:6]]
    w = d["waiting"]
    if w["mine"]:
        lines.append(f"\n💬 {d['hours']} ঘণ্টার বেশি উত্তরের অপেক্ষায় আপনার অতিথি ({len(w['mine'])} জন):")
        lines += [f"• {x['name']} — শেষ মেসেজ {x['since']}" for x in w["mine"][:7]]
    if w["unassigned"]:
        lines.append(f"\n💬 দায়িত্বহীন অতিথি উত্তরের অপেক্ষায়: {w['unassigned']} জন (সোশ্যাল ইনবক্স)")
    if w["team"]:
        lines.append(f"💬 টিমের অন্যদের অতিথি উত্তরের অপেক্ষায়: {w['team']} জন")
    if d["team"]:
        lines.append("\n👥 টিমের সময় পেরোনো করণীয়:")
        lines += [f"• {x['name']}: {x['overdue']}টি" for x in d["team"]]
    if not has_news(d):
        lines.append("\nআজ বাকি কিছু নেই — দারুণ! 🎉")
    else:
        lines.append("\nকোনো অতিথির জন্য কী করবেন জানতে লিখুন: /next নাম — শেষ হলে: /done নম্বর")
    return "\n".join(lines)


def bell_text(d: dict[str, Any]) -> str:
    parts = []
    if d["overdue"]:
        parts.append(f"{len(d['overdue'])}টি সময় পেরোনো")
    if d["today"]:
        parts.append(f"আজ {len(d['today'])}টি করণীয়")
    waiting = len(d["waiting"]["mine"]) + d["waiting"]["unassigned"]
    if waiting:
        parts.append(f"{waiting} জন অতিথি উত্তরের অপেক্ষায়")
    if d["team"]:
        parts.append(f"টিমে {sum(x['overdue'] for x in d['team'])}টি সময় পেরোনো")
    if d["reminders"] and not parts:
        parts.append(f"আজ {len(d['reminders'])}টি রিমাইন্ডার")
    return "Hermes · আজকের সারাংশ: " + ", ".join(parts)


def deliver(db: Session, user: models.User, d: dict[str, Any]) -> None:
    """Bell (+ web push) and, when the person may use Hermes chat, a row there. The caller commits."""
    from . import hermes_commands as hc, web_push

    in_chat = hc.chat_allowed(db, user)
    if in_chat:
        db.add(models.HermesRun(kind="brief", status="ok", asked_by=user.id, question="", reply=brief_text(user, d)))
    url = HERMES_CHAT_URL if in_chat else "/admin/tasks"
    text = bell_text(d)
    db.add(models.Notification(user_id=user.id, message=text, type="hermes_brief", target_url=url))
    try:
        web_push.queue(db, user.id, text, url, "hermes_brief")
    except Exception:  # noqa: BLE001 - push is a bonus
        logger.warning("brief push failed for %s", user.id)


def _claim_day(db: Session, day: str) -> bool:
    db.add(models.AppSetting(key=DAY_KEY + day, label="Hermes সারাংশ পাঠানো হয়েছে", category="ai", value=_now().isoformat()))
    try:
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False


def run_brief(force: bool = False) -> Optional[int]:
    """Scheduler (every 5 minutes): after the set time, once per day. Returns how many people got one (None = not now)."""
    from .database import SessionLocal

    with SessionLocal() as db:
        cfg = load_settings(db)
        now = _now()
        if not force and (not cfg["enabled"] or now.strftime("%H:%M") < cfg["time"]):
            return None
        day = now.strftime("%Y-%m-%d")
        if db.query(models.AppSetting.id).filter(models.AppSetting.key == DAY_KEY + day).first() is not None:
            return None
        if not _claim_day(db, day):
            return None
        sent = 0
        for user in db.query(models.User).filter(models.User.is_active.is_(True)).all():
            try:
                d = brief_data(db, user, cfg)
                if not has_news(d):
                    continue
                deliver(db, user, d)
                db.commit()
                sent += 1
            except Exception:  # noqa: BLE001 - one person's data must not stop the others
                db.rollback()
                logger.exception("morning brief failed for user %s", user.id)
        logger.info("hermes morning brief: %s people", sent)
        return sent


def scheduled_brief() -> None:
    try:
        run_brief()
    except Exception:  # noqa: BLE001
        logger.exception("hermes morning brief job")


# ── guest next step ───────────────────────────────────────────────────────────────────────────────────────────
def _guest(db: Session, user: models.User, q: str) -> models.Customer:
    from . import permissions, staff_skills

    if not (user.is_super_admin or permissions.has_perm(db, user, "guests.view")):
        raise staff_skills.SkillError("অতিথির প্রোফাইল দেখার অনুমতি নেই (guests.view)।")
    q = (q or "").strip()
    found = db.get(models.Customer, q) if q else None
    if found is not None and permissions.customer_visible(db, user, found.id):
        return found
    return staff_skills._one_guest(db, user, q, "/next")


def next_step_data(db: Session, user: models.User, q: str) -> dict[str, Any]:
    """Facts about one guest + what to do next (rules, in order of urgency), each with the tool that does it."""
    from . import hermes_commands as hc, staff_skills

    c = _guest(db, user, q)
    hist = staff_skills.guest_history_data(db, user, "", customer=c)
    now = _now()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    T = models.Task
    pending = db.query(T).filter(T.customer_id == c.id, T.status == "pending").order_by(T.due_date.asc()).all()
    overdue = [t for t in pending if t.due_date and t.due_date < start]
    unpaid = (db.query(models.Registration).filter(models.Registration.customer_id == c.id,
                                                   models.Registration.complete.is_(False)).all())
    projects = {p.id: p.name for p in db.query(models.Project).filter(
        models.Project.id.in_([r.project_id for r in unpaid] or ["-"]))}
    contacts = db.query(models.SocialContact).filter(models.SocialContact.customer_id == c.id).all()
    unanswered = [x for x in contacts if _unanswered(x)]
    # last time anyone talked to this guest (a call / note / follow-up done / inbox message)
    times = [x.communication_at for x in db.query(models.CustomerCommunication.communication_at)
             .filter(models.CustomerCommunication.customer_id == c.id).all() if x.communication_at]
    times += [x.created_at for x in db.query(models.CommunicationLog.created_at)
              .filter(models.CommunicationLog.customer_id == c.id).all() if x.created_at]
    times += [x.last_message_at for x in contacts if x.last_message_at]
    last = max(times) if times else None
    days_quiet = (now - last).days if last else None
    channels = []
    if c.mobile:
        channels.append({"via": "call", "label": f"ফোন {c.mobile}"})
    if c.email:
        channels.append({"via": "email", "label": f"ইমেইল {c.email}", "to": c.email})
    for x in contacts:
        open_ = hc._window_open(x)
        channels.append({"via": x.channel, "label": f"{x.channel} ({'২৪ ঘণ্টার মধ্যে — পাঠানো যায়' if open_ else '২৪ ঘণ্টা পেরিয়েছে — Meta নেবে না'})",
                         "to": str(x.id), "open": open_})

    tips: list[dict[str, str]] = []
    if unanswered:
        tips.append({"why": f"অতিথি ইনবক্সে লিখেছেন, উত্তর দেওয়া হয়নি (শেষ মেসেজ {_fmt(unanswered[0].last_inbound_at)})",
                     "do": "এখনই ইনবক্সে উত্তর দিন", "tool": "send_message (messenger / whatsapp) বা open_page",
                     "link": f"/admin/social?tab=inbox&c={unanswered[0].id}"})
    if overdue:
        t = overdue[0]
        tips.append({"why": f"সময় পেরোনো করণীয় #{t.id} ({_fmt(t.due_date)})", "do": "আজই কল করুন, কথা শেষে করণীয় সম্পন্ন করুন",
                     "tool": "complete_task / add_followup", "link": "/admin/tasks"})
    if unpaid:
        names = ", ".join(projects.get(r.project_id, "প্রোগ্রাম") for r in unpaid[:3])
        tips.append({"why": f"রেজিস্ট্রেশন আছে কিন্তু পেমেন্ট বাকি: {names}", "do": "ভদ্রভাবে পেমেন্টের কথা মনে করিয়ে মেসেজ / কল",
                     "tool": "send_message (email / messenger) + add_followup", "link": f"/admin/customers/{c.id}"})
    if not pending and (days_quiet is None or days_quiet >= 7):
        tips.append({"why": "কোনো বাকি ফলোআপ নেই" + (f", {days_quiet} দিন যোগাযোগ নেই" if days_quiet is not None else ", কখনো যোগাযোগের রেকর্ড নেই"),
                     "do": "পরের ফলোআপের দিন ঠিক করুন" if last else "প্রথম কল করে পরিচয় দিন ও চাহিদা জানুন",
                     "tool": "add_followup", "link": f"/admin/customers/{c.id}"})
    stage = (c.stage or "").lower()
    if stage in ("interested", "আগ্রহী") and not hist["registrations"]:
        tips.append({"why": "আগ্রহী কিন্তু কোনো প্রোগ্রামে রেজিস্ট্রেশন নেই", "do": "চলমান প্রোগ্রামের তথ্য ও রেজিস্ট্রেশন লিংক পাঠান",
                     "tool": "program_stats → send_message", "link": f"/admin/customers/{c.id}"})
    if not tips:
        nxt = pending[0] if pending else None
        tips.append({"why": f"পরের ফলোআপ ঠিক করা আছে ({_fmt(nxt.due_date)})" if nxt and nxt.due_date else "সব হালনাগাদ",
                     "do": "নির্ধারিত সময়ে যোগাযোগ করুন; কথা হলে স্টেজ ও নোট হালনাগাদ করুন", "tool": "edit_guest (stage / remarks)",
                     "link": f"/admin/customers/{c.id}"})
    return {"guest": {"id": c.id, "name": c.full_name or "", "stage": c.stage or "", "mobile": c.mobile or "",
                      "email": c.email or "", "location": c.location or "", "problem": (c.customer_problem or "")[:300],
                      "link": f"/admin/customers/{c.id}"},
            "last_contact": _fmt(last) if last else "কখনো না", "days_quiet": days_quiet,
            "pending_tasks": [{"id": t.id, "title": t.title, "due": _fmt(t.due_date), "overdue": t in overdue} for t in pending[:5]],
            "registrations": hist["registrations"], "recent_notes": hist["notes"][:3], "recent_calls": hist["communications"][:3],
            "channels": channels, "suggestions": tips}


def next_step_text(d: dict[str, Any]) -> str:
    g = d["guest"]
    lines = [f"{g['name'] or 'নামহীন'} — স্টেজ: {g['stage'] or '—'} · ফোন: {g['mobile'] or '—'}",
             f"শেষ যোগাযোগ: {d['last_contact']}"]
    if g["problem"]:
        lines.append(f"চাহিদা / সমস্যা: {g['problem']}")
    lines.append("\nপরের করণীয়:")
    for i, tip in enumerate(d["suggestions"], 1):
        lines.append(f"{i}. {tip['do']} — কারণ: {tip['why']}")
    if d["channels"]:
        lines.append("\nযোগাযোগের পথ: " + " · ".join(ch["label"] for ch in d["channels"]))
    lines.append(f"\nপ্রোফাইল: {g['link']}")
    lines.append("AI চ্যাট উইজেটে লিখলে (যেমন \"রহিমের জন্য মেসেজ লিখে ফলোআপ দাও\") খসড়া লিখে দেবে ও কার্ডে অনুমতি নেবে।")
    return "\n".join(lines)
