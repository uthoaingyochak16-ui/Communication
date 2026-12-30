"""বিশ্লেষণ (Settings → বিশ্লেষণ, /admin/settings?open=insights): numbers that help the team decide what to do next.

Every number comes from the database (never from a model) and is always the asking person's own scope — the same
rule as everywhere else:
  * Super Admin: everything
  * group admin: their group(s) + global (unassigned / no group), never another group
  * everyone else (communicator): only the leads / tasks / guests assigned to them

Parts (one function each, all read-only unless the name says otherwise):
  funnel          lead → contacted → call received → interested → registered → paid → attended
  sources         where leads / registrations come from (Page, form, import) and what became of them
  cohorts         guests by the month of their first registration: how many came back later
  lead_scores     open leads ranked 0–100 with the reasons + the next best action (also next_action for one guest)
  team            per staff member: leads, calls, received rate, conversions, overdue follow-ups, inbox replies
  forecast        upcoming programs: registrations so far, speed, expected total at the program date vs the limit
  districts       guests / registrations per district
  topics          what guests write about (topic words) + mood (positive / negative words) + top unanswered questions
  duplicates      guest profiles that look like the same person (same mobile / email / name + place)
  sla             conversations waiting for a reply longer than the set minutes; overdue follow-ups
  segment         filter guests (district, stage, program, inactive days, ...) → list / CSV / bulk follow-ups
  feedback        program feedback links (0–10 score + comment) and the NPS report
  weekly insight  a short summary of the week sent as a bell notification (job), also on the overview tab
Settings (`insights_settings` in app_settings): SLA minutes, alert switch, weekly summary switch / day / hour.
"""
from __future__ import annotations

import json
import logging
import re
import secrets
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Iterable, Optional

from sqlalchemy import and_, exists, func, or_
from sqlalchemy.orm import Session

from . import job_lock, models, permissions, social_access, stages
from .models import bd_now

logger = logging.getLogger(__name__)

SETTINGS_KEY = "insights_settings"
DISMISSED_KEY = "insights_dup_dismissed"
WEEKLY_MARK_KEY = "insights_weekly_last"
DEFAULTS: dict[str, Any] = {
    "sla_minutes": 30,          # a guest waiting longer than this for a reply → alert
    "sla_alerts": True,         # bell alert to the assignee (or the inbox watchers when nobody is assigned)
    "weekly_insight": True,     # weekly summary in the bell
    "weekly_day": 5,            # Python weekday: 5 = Saturday (the Bangladeshi work week starts on Saturday)
    "weekly_hour": 9,           # BD time
}
MAX_RANGE_DAYS = 370
BN_WEEKDAYS = ["সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার", "শুক্রবার", "শনিবার", "রবিবার"]
SOURCE_LABELS = {
    None: "ওয়েবসাইট ফর্ম", "": "ওয়েবসাইট ফর্ম", "ai": "AI এজেন্ট (ইনবক্স)", "api": "Partner API",
    "import": "ইমপোর্ট / শিট", "demo": "ডেমো", "manual": "হাতে এন্ট্রি", "social": "সোশ্যাল ইনবক্স",
}


# ── settings ───────────────────────────────────────────────────────────────────────────────────────────────────
def _setting_row(db: Session, key: str) -> Optional[models.AppSetting]:
    return db.query(models.AppSetting).filter(models.AppSetting.key == key).first()


def _read_json(db: Session, key: str, default: Any) -> Any:
    row = _setting_row(db, key)
    if row is None or not row.value:
        return default
    try:
        return json.loads(row.value)
    except ValueError:
        return default


def _write_json(db: Session, key: str, value: Any) -> None:
    row = _setting_row(db, key)
    text = json.dumps(value, ensure_ascii=False)
    if row is None:
        db.add(models.AppSetting(key=key, label="বিশ্লেষণ", category="internal", is_secret=False, value=text))
    else:
        row.value = text


def get_settings(db: Session) -> dict[str, Any]:
    stored = _read_json(db, SETTINGS_KEY, {})
    out = dict(DEFAULTS)
    if isinstance(stored, dict):
        out.update({k: stored[k] for k in DEFAULTS if k in stored})
    return out


def save_settings(db: Session, changes: dict[str, Any]) -> dict[str, Any]:
    current = get_settings(db)
    if "sla_minutes" in changes:
        minutes = int(changes["sla_minutes"])
        if not 5 <= minutes <= 24 * 60:
            raise ValueError("অপেক্ষার সময় ৫ থেকে ১৪৪০ মিনিটের মধ্যে দিন")
        current["sla_minutes"] = minutes
    if "weekly_day" in changes:
        day = int(changes["weekly_day"])
        if not 0 <= day <= 6:
            raise ValueError("সপ্তাহের দিন ঠিক নয়")
        current["weekly_day"] = day
    if "weekly_hour" in changes:
        hour = int(changes["weekly_hour"])
        if not 0 <= hour <= 23:
            raise ValueError("সময় ০ থেকে ২৩-এর মধ্যে দিন")
        current["weekly_hour"] = hour
    for key in ("sla_alerts", "weekly_insight"):
        if key in changes:
            current[key] = bool(changes[key])
    _write_json(db, SETTINGS_KEY, current)
    db.commit()
    return current


# ── period + scope ─────────────────────────────────────────────────────────────────────────────────────────────
def period(start: Optional[str], end: Optional[str], default_days: int = 30) -> tuple[datetime, datetime]:
    """(start, end) as BD-local datetimes, end exclusive. Strings are YYYY-MM-DD (end inclusive). ValueError when bad."""
    today = bd_now().date()
    d_end = datetime.strptime(end, "%Y-%m-%d").date() if end else today
    d_start = datetime.strptime(start, "%Y-%m-%d").date() if start else d_end - timedelta(days=default_days - 1)
    if d_start > d_end:
        raise ValueError("শুরুর তারিখ শেষের তারিখের পরে হতে পারে না")
    if (d_end - d_start).days > MAX_RANGE_DAYS:
        raise ValueError(f"সর্বোচ্চ {MAX_RANGE_DAYS} দিনের হিসাব একসাথে দেখা যায়")
    return datetime.combine(d_start, datetime.min.time()), datetime.combine(d_end + timedelta(days=1), datetime.min.time())


def scope_kind(db: Session, me: models.User) -> str:
    """all | group | own — what the numbers cover (shown on the page)."""
    from .activity_journal import admin_groups

    if me.is_super_admin or permissions.is_legacy_admin(me):
        return "all"
    return "group" if admin_groups(db, me) else "own"


def tasks_q(db: Session, me: models.User):
    """The tasks (leads / to-dos) this person may see — the Tasks page's own rule."""
    from .routers.tasks import _visible_tasks_query

    return _visible_tasks_query(db, me)


def registrations_q(db: Session, me: models.User):
    """Registrations of the programs this person may see; a communicator (own scope) only their own guests'."""
    q = db.query(models.Registration)
    hidden = permissions.hidden_project_ids_subquery(db, me)
    if hidden is not None:
        q = q.filter(or_(models.Registration.project_id.is_(None), models.Registration.project_id.not_in(hidden)))
    if scope_kind(db, me) == "own":
        mine = db.query(models.Task.customer_id).filter(models.Task.assigned_to == me.id,
                                                       models.Task.customer_id.is_not(None))
        q = q.filter(models.Registration.customer_id.in_(mine.scalar_subquery()))
    return q


def customers_q(db: Session, me: models.User):
    q = db.query(models.Customer)
    clause = permissions.customer_scope_clause(db, me)
    return q.filter(clause) if clause is not None else q


def contacts_q(db: Session, me: models.User):
    """Social Inbox conversations this person may open (nothing without the inbox permission)."""
    q = db.query(models.SocialContact)
    if not permissions.has_perm(db, me, "social.view"):
        return q.filter(models.SocialContact.id.is_(None))
    clause = social_access.visible_clause(db, me)
    return q.filter(clause) if clause is not None else q


def social_leads_q(db: Session, me: models.User):
    q = db.query(models.SocialLead)
    if not permissions.has_perm(db, me, "social.view"):
        return q.filter(models.SocialLead.id.is_(None))
    clause = social_access.lead_visible_clause(db, me)
    return q.filter(clause) if clause is not None else q


def projects_q(db: Session, me: models.User):
    return permissions.scope_projects(db.query(models.Project), db, me)


def team_ids(db: Session, me: models.User) -> Optional[set[str]]:
    """Whose work this person may compare: None = everyone (Super Admin), group admin = their groups' members, else self."""
    from .activity_journal import admin_groups

    kind = scope_kind(db, me)
    if kind == "all":
        return None
    if kind == "own":
        return {me.id}
    groups = sorted(admin_groups(db, me))
    ids = {uid for (uid,) in db.query(models.GroupMember.user_id).filter(models.GroupMember.group_id.in_(groups)).all()}
    return ids | {me.id}


def _names(db: Session, ids: Iterable[str]) -> dict[str, str]:
    ids = sorted({i for i in ids if i})
    if not ids:
        return {}
    return {u.id: (u.name or u.username or "—") for u in db.query(models.User).filter(models.User.id.in_(ids)).all()}


def _pct(part: float, whole: float) -> Optional[float]:
    return round(100.0 * part / whole, 1) if whole else None


def _chunks(items: list, size: int = 900):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def _drop_stage() -> str:
    return getattr(stages, "DROP_STAGE", "Drop")


# ── 1. funnel ──────────────────────────────────────────────────────────────────────────────────────────────────
def _task_rows(db: Session, me: models.User, start: datetime, end: datetime, project_id: Optional[str] = None):
    q = tasks_q(db, me).filter(models.Task.created_at >= start, models.Task.created_at < end)
    if project_id:
        q = q.filter(models.Task.project_id == project_id)
    return q.with_entities(models.Task.id, models.Task.customer_id, models.Task.assigned_to, models.Task.status,
                           models.Task.stage, models.Task.created_at, models.Task.project_id,
                           models.Task.followup_id, models.Task.registration_id, models.Task.auto_assign_source,
                           models.Task.manual_lead_data).limit(200_000).all()


def _calls_by_task(db: Session, task_ids: list[int]) -> dict[int, dict[str, int]]:
    out: dict[int, dict[str, int]] = {}
    for part in _chunks(task_ids):
        rows = (db.query(models.CallLog.task_id, func.count(models.CallLog.id),
                         func.sum(func.coalesce(models.CallLog.duration_seconds, 0)))
                .filter(models.CallLog.task_id.in_(part)).group_by(models.CallLog.task_id).all())
        for tid, n, secs in rows:
            out.setdefault(tid, {"calls": 0, "received": 0, "seconds": 0})
            out[tid]["calls"] = int(n or 0)
            out[tid]["seconds"] = int(secs or 0)
        rec = (db.query(models.CallLog.task_id, func.count(models.CallLog.id))
               .filter(models.CallLog.task_id.in_(part), models.CallLog.received.is_(True))
               .group_by(models.CallLog.task_id).all())
        for tid, n in rec:
            out.setdefault(tid, {"calls": 0, "received": 0, "seconds": 0})["received"] = int(n or 0)
    return out


def _calls_by_customer(db: Session, customer_ids: list[str]) -> dict[str, dict[str, int]]:
    """Every call to a guest, whichever of their leads it was logged on (score / next step look at the person)."""
    out: dict[str, dict[str, int]] = {}
    for part in _chunks(sorted(set(c for c in customer_ids if c))):
        for cid, n in (db.query(models.CallLog.customer_id, func.count(models.CallLog.id))
                       .filter(models.CallLog.customer_id.in_(part)).group_by(models.CallLog.customer_id)):
            out.setdefault(cid, {"calls": 0, "received": 0})["calls"] = int(n or 0)
        for cid, n in (db.query(models.CallLog.customer_id, func.count(models.CallLog.id))
                       .filter(models.CallLog.customer_id.in_(part), models.CallLog.received.is_(True))
                       .group_by(models.CallLog.customer_id)):
            out.setdefault(cid, {"calls": 0, "received": 0})["received"] = int(n or 0)
    return out


def _registrations_of(db: Session, customer_ids: list[str], since: datetime) -> dict[str, list[tuple]]:
    """customer_id → [(created_at, registration id, attended, project_id)] from `since` on (any program)."""
    out: dict[str, list[tuple]] = defaultdict(list)
    for part in _chunks(sorted(set(c for c in customer_ids if c))):
        rows = (db.query(models.Registration.customer_id, models.Registration.created_at, models.Registration.id,
                         models.Registration.attended, models.Registration.project_id)
                .filter(models.Registration.customer_id.in_(part), models.Registration.created_at >= since,
                        or_(models.Registration.status.is_(None), models.Registration.status != "cancelled"))
                .all())
        for cid, at, rid, attended, pid in rows:
            out[cid].append((at, rid, bool(attended), pid))
    return out


def _paid_ids(db: Session, reg_ids: list[int]) -> set[int]:
    paid: set[int] = set()
    for part in _chunks(sorted(set(reg_ids))):
        paid |= {rid for (rid,) in db.query(models.Payment.registration_id)
                 .filter(models.Payment.registration_id.in_(part), models.Payment.status == "success").all()}
    return paid


def _task_outcomes(db: Session, rows) -> dict[int, dict[str, Any]]:
    """Per task: contacted / received / interested / converted (registered after the lead) / paid / attended."""
    calls = _calls_by_task(db, [r.id for r in rows])
    first = min((r.created_at for r in rows), default=bd_now())
    regs = _registrations_of(db, [r.customer_id for r in rows], first)
    later_reg_ids = []
    for r in rows:
        for at, rid, _att, _pid in regs.get(r.customer_id, []):
            if at and r.created_at and at >= r.created_at:
                later_reg_ids.append(rid)
    paid = _paid_ids(db, later_reg_ids)
    drop = _drop_stage()
    out = {}
    for r in rows:
        c = calls.get(r.id, {})
        later = [x for x in regs.get(r.customer_id, []) if x[0] and r.created_at and x[0] >= r.created_at]
        out[r.id] = {
            "contacted": bool(c.get("calls")) or r.status == "completed" or bool(r.stage),
            "received": bool(c.get("received")),
            "calls": c.get("calls", 0), "received_calls": c.get("received", 0), "seconds": c.get("seconds", 0),
            "interested": bool(r.stage) and r.stage != drop,
            "dropped": r.stage == drop,
            "converted": bool(later),
            "paid": any(x[1] in paid for x in later),
            "attended": any(x[2] for x in later),
        }
    return out


def funnel(db: Session, me: models.User, start: datetime, end: datetime, project_id: Optional[str] = None) -> dict:
    rows = _task_rows(db, me, start, end, project_id)
    outcome = _task_outcomes(db, rows)
    count = lambda key: sum(1 for o in outcome.values() if o[key])  # noqa: E731
    leads = len(rows)
    # a real funnel: each step counts the leads that got THIS FAR OR FURTHER (a guest who registered on their own
    # counts as contacted / interested too), so a step is never bigger than the one before it.
    # Payment and attendance are then counted among the registered.
    chain = ("contacted", "received", "interested", "converted")

    def level(o: dict) -> int:
        for i in range(len(chain) - 1, -1, -1):
            if o[chain[i]]:
                return i + 1
        return 0

    levels = [level(o) for o in outcome.values()]
    reached = lambda n: sum(1 for x in levels if x >= n)  # noqa: E731
    steps_raw = [
        ("leads", "লিড / করণীয়", leads),
        ("contacted", "যোগাযোগ করা হয়েছে", reached(1)),
        ("received", "কল রিসিভ করেছেন", reached(2)),
        ("interested", "আগ্রহী (স্টেজ দেওয়া, ড্রপ নয়)", reached(3)),
        ("converted", "রেজিস্ট্রেশন করেছেন", reached(4)),
        ("paid", "পেমেন্ট করেছেন", count("paid")),
        ("attended", "প্রোগ্রামে উপস্থিত", count("attended")),
    ]
    steps, prev = [], None
    for key, label, value in steps_raw:
        steps.append({"key": key, "label": label, "count": value, "of_leads": _pct(value, leads),
                      "of_previous": _pct(value, prev) if prev is not None else None,
                      "lost": (prev - value) if prev is not None else 0})
        prev = value
    # the biggest leak: where most people are lost between two steps (lead → registration chain only)
    leak = max(steps[1:5], key=lambda s: s["lost"], default=None) if leads else None
    per_person: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        o = outcome[r.id]
        c = per_person[r.assigned_to or ""]
        c["leads"] += 1
        for key in ("contacted", "received", "interested", "converted", "paid", "attended", "dropped"):
            c[key] += int(o[key])
    names = _names(db, per_person)
    people = sorted(({"user_id": uid or None, "name": names.get(uid, "এসাইন হয়নি"), **dict(c),
                      "conversion": _pct(c["converted"], c["leads"])} for uid, c in per_person.items()),
                    key=lambda x: (-(x["converted"]), -(x["leads"])))
    inbox = contacts_q(db, me).filter(models.SocialContact.created_at >= start,
                                       models.SocialContact.created_at < end).count()
    social_leads = social_leads_q(db, me).filter(models.SocialLead.created_at >= start,
                                                  models.SocialLead.created_at < end).count()
    regs = registrations_q(db, me).filter(models.Registration.created_at >= start, models.Registration.created_at < end)
    if project_id:
        regs = regs.filter(models.Registration.project_id == project_id)
    reg_ids = [rid for (rid,) in regs.with_entities(models.Registration.id).limit(200_000).all()]
    return {
        "steps": steps,
        "leak": ({"after": steps[steps.index(leak) - 1]["label"], "step": leak["label"], "lost": leak["lost"]}
                 if leak and leak["lost"] else None),
        "people": people,
        "before_leads": {"inbox_conversations": inbox, "social_leads": social_leads},
        "programs": {"registrations": len(reg_ids), "paid": len(_paid_ids(db, reg_ids)),
                     "attended": regs.filter(models.Registration.attended.is_(True)).count()},
    }


# ── 2. sources ─────────────────────────────────────────────────────────────────────────────────────────────────
def _task_origin(r) -> str:
    if r.auto_assign_source:
        return str(r.auto_assign_source)[:60]
    if r.followup_id:
        return "ফলোআপ থেকে"
    if r.registration_id or r.project_id:
        return "প্রোগ্রাম রেজিস্ট্রেশন"
    if r.manual_lead_data:
        return "হাতে লিড এন্ট্রি"
    return "অন্যান্য"


def sources(db: Session, me: models.User, start: datetime, end: datetime) -> dict:
    # leads (tasks) by where they came from
    rows = _task_rows(db, me, start, end)
    outcome = _task_outcomes(db, rows)
    by_origin: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        c = by_origin[_task_origin(r)]
        c["leads"] += 1
        c["converted"] += int(outcome[r.id]["converted"])
        c["paid"] += int(outcome[r.id]["paid"])
    task_sources = sorted(({"source": k, **dict(v), "conversion": _pct(v["converted"], v["leads"])}
                           for k, v in by_origin.items()), key=lambda x: -x["leads"])
    # Social Inbox leads by Page / number
    sl = (social_leads_q(db, me).filter(models.SocialLead.created_at >= start, models.SocialLead.created_at < end)
          .with_entities(models.SocialLead.id, models.SocialLead.channel_name, models.SocialLead.channel,
                         models.SocialLead.task_id, models.SocialLead.created_via).limit(100_000).all())
    task_customer = {}
    tids = [r.task_id for r in sl if r.task_id]
    for part in _chunks(tids):
        task_customer.update(dict(db.query(models.Task.id, models.Task.customer_id).filter(models.Task.id.in_(part)).all()))
    since = start
    regs = _registrations_of(db, list(task_customer.values()), since)
    by_page: dict[str, Counter] = defaultdict(Counter)
    for r in sl:
        key = r.channel_name or r.channel or "অজানা"
        c = by_page[key]
        c["leads"] += 1
        c["by_ai"] += int(r.created_via == "ai")
        c["sent_to_tasks"] += int(bool(r.task_id))
        c["converted"] += int(bool(r.task_id and regs.get(task_customer.get(r.task_id))))
    pages = sorted(({"page": k, **dict(v), "conversion": _pct(v["converted"], v["leads"])} for k, v in by_page.items()),
                   key=lambda x: -x["leads"])
    # registrations by how they were made + per program
    rq = registrations_q(db, me).filter(models.Registration.created_at >= start, models.Registration.created_at < end)
    reg_rows = rq.with_entities(models.Registration.id, models.Registration.source, models.Registration.project_id,
                                models.Registration.attended).limit(200_000).all()
    paid = _paid_ids(db, [r.id for r in reg_rows])
    by_src: dict[str, Counter] = defaultdict(Counter)
    by_prog: dict[str, Counter] = defaultdict(Counter)
    for r in reg_rows:
        for bucket, key in ((by_src, SOURCE_LABELS.get(r.source, r.source or "ওয়েবসাইট ফর্ম")), (by_prog, r.project_id or "")):
            c = bucket[key]
            c["registrations"] += 1
            c["paid"] += int(r.id in paid)
            c["attended"] += int(bool(r.attended))
    pnames = dict(db.query(models.Project.id, models.Project.name).filter(
        models.Project.id.in_([k for k in by_prog if k] or ["-"])).all())
    return {
        "lead_sources": task_sources,
        "pages": pages,
        "registration_sources": sorted(({"source": k, **dict(v)} for k, v in by_src.items()), key=lambda x: -x["registrations"]),
        "programs": sorted(({"project_id": k or None, "program": pnames.get(k, "প্রোগ্রাম ছাড়া"), **dict(v),
                             "attend_rate": _pct(v["attended"], v["registrations"])} for k, v in by_prog.items()),
                           key=lambda x: -x["registrations"])[:50],
    }


# ── 3. cohorts ─────────────────────────────────────────────────────────────────────────────────────────────────
def _month_key(d: datetime) -> str:
    return d.strftime("%Y-%m")


def _add_months(year: int, month: int, n: int) -> tuple[int, int]:
    m = month - 1 + n
    return year + m // 12, m % 12 + 1


def cohorts(db: Session, me: models.User, months: int = 6) -> dict:
    """Guests grouped by the month of their FIRST registration (within the window); how many registered again in
    each later month, and how many came back at all."""
    months = max(2, min(months, 12))
    today = bd_now()
    y, m = _add_months(today.year, today.month, -(months - 1))
    window_start = datetime(y, m, 1)
    q = registrations_q(db, me).filter(models.Registration.customer_id.is_not(None),
                                       or_(models.Registration.status.is_(None), models.Registration.status != "cancelled"))
    # first registration ever per guest (a guest from before the window is not "new" in it)
    firsts = dict(q.with_entities(models.Registration.customer_id, func.min(models.Registration.created_at))
                  .group_by(models.Registration.customer_id)
                  .having(func.min(models.Registration.created_at) >= window_start).limit(300_000).all())
    seen: dict[str, set[str]] = defaultdict(set)
    ids = list(firsts)
    for part in _chunks(ids):
        for cid, at in (q.filter(models.Registration.customer_id.in_(part))
                        .with_entities(models.Registration.customer_id, models.Registration.created_at).all()):
            if at:
                seen[cid].add(_month_key(at))
    labels = [f"{_add_months(y, m, i)[0]:04d}-{_add_months(y, m, i)[1]:02d}" for i in range(months)]
    table = []
    for i, label in enumerate(labels):
        members = [cid for cid, at in firsts.items() if at and _month_key(at) == label]
        size = len(members)
        row = {"month": label, "new_guests": size, "returned": 0, "returned_pct": None, "by_month": []}
        if size:
            came_back = sum(1 for cid in members if len(seen[cid]) > 1)
            row["returned"], row["returned_pct"] = came_back, _pct(came_back, size)
            for k in range(1, months - i):
                later = labels[i + k]
                n = sum(1 for cid in members if later in seen[cid])
                row["by_month"].append({"after": k, "count": n, "pct": _pct(n, size)})
        table.append(row)
    total = len(firsts)
    back = sum(1 for cid in firsts if len(seen[cid]) > 1)
    return {"months": labels, "cohorts": table, "total_new": total, "total_returned": back,
            "returned_pct": _pct(back, total)}


# ── 4 + 9. lead scores and the next best action ────────────────────────────────────────────────────────────────
STAGE_POINTS = {"interested": 20, "counselling": 25, "potential batch": 30, "course acc": 25, "associate": 15}


def _upcoming_programs(db: Session, me: models.User, limit: int = 5) -> list[models.Project]:
    now = bd_now()
    return (projects_q(db, me).filter(models.Project.published.is_(True), models.Project.event_date.is_not(None),
                                      models.Project.event_date >= now)
            .order_by(models.Project.event_date.asc()).limit(limit).all())


def _score_inputs(db: Session, customer_ids: list[str]) -> dict[str, dict[str, Any]]:
    now = bd_now()
    out: dict[str, dict[str, Any]] = defaultdict(lambda: {"regs": 0, "attended": 0, "msgs": 0, "projects": set()})
    for part in _chunks(sorted(set(c for c in customer_ids if c))):
        for cid, n in (db.query(models.Registration.customer_id, func.count(models.Registration.id))
                       .filter(models.Registration.customer_id.in_(part)).group_by(models.Registration.customer_id)):
            out[cid]["regs"] = int(n or 0)
        # attended = the flag (attend_count may stay 0 when only the flag was set)
        for cid, n in (db.query(models.Registration.customer_id, func.count(models.Registration.id))
                       .filter(models.Registration.customer_id.in_(part),
                               or_(models.Registration.attended.is_(True), models.Registration.attend_count > 0))
                       .group_by(models.Registration.customer_id)):
            out[cid]["attended"] += int(n or 0)
        for cid, n in (db.query(models.GuestProgramEntry.customer_id, func.count(models.GuestProgramEntry.id))
                       .filter(models.GuestProgramEntry.customer_id.in_(part), models.GuestProgramEntry.attended.is_(True))
                       .group_by(models.GuestProgramEntry.customer_id)):
            out[cid]["attended"] += int(n or 0)
        for cid, pid in (db.query(models.Registration.customer_id, models.Registration.project_id)
                         .filter(models.Registration.customer_id.in_(part), models.Registration.created_at >= now - timedelta(days=120))):
            out[cid]["projects"].add(pid)
        for cid, n in (db.query(models.SocialContact.customer_id, func.count(models.SocialMessage.id))
                       .join(models.SocialMessage, models.SocialMessage.contact_id == models.SocialContact.id)
                       .filter(models.SocialContact.customer_id.in_(part), models.SocialMessage.direction == "in",
                               models.SocialMessage.created_at >= now - timedelta(days=14))
                       .group_by(models.SocialContact.customer_id)):
            out[cid]["msgs"] = int(n or 0)
    # অগ্রগতি: a program suggested in a follow-up and not joined yet (app/guest_progress.py)
    from . import guest_progress

    for cid, items in guest_progress.open_suggestions(db, list(out.keys()) + list(customer_ids)).items():
        out[cid]["suggested"] = items
    return out


def _score(task, calls: dict, inp: dict, now: datetime) -> tuple[int, list[str]]:
    points, why = 10, []
    stage = (task.stage or "").strip().lower()
    if stage == _drop_stage().lower():
        return 0, ["ড্রপ স্টেজে আছেন"]
    if stage in STAGE_POINTS:
        points += STAGE_POINTS[stage]
        why.append(f"স্টেজ: {task.stage} (+{STAGE_POINTS[stage]})")
    elif stage:
        points += 10
        why.append(f"স্টেজ: {task.stage} (+10)")
    if inp.get("attended"):
        points += 20
        why.append("আগে প্রোগ্রামে উপস্থিত ছিলেন (+20)")
    regs = inp.get("regs", 0)
    if regs:
        add = min(20, regs * 10)
        points += add
        why.append(f"আগে {regs}টি রেজিস্ট্রেশন (+{add})")
    msgs = inp.get("msgs", 0)
    if msgs:
        add = min(20, msgs * 4)
        points += add
        why.append(f"গত ১৪ দিনে ইনবক্সে {msgs}টি মেসেজ (+{add})")
    if calls.get("received"):
        points += 10
        why.append("আগে কল রিসিভ করেছেন (+10)")
    missed = calls.get("calls", 0) - calls.get("received", 0)
    if missed >= 3:
        points -= 15
        why.append(f"{missed}টি কল রিসিভ হয়নি (−15)")
    if task.created_at and (now - task.created_at) <= timedelta(days=3):
        points += 10
        why.append("নতুন লিড, ৩ দিনের মধ্যে (+10)")
    if task.is_most_important:
        points += 10
        why.append("Most Important চিহ্নিত (+10)")
    suggested = inp.get("suggested") or []
    if suggested:
        points += 10
        why.append(f"পরামর্শ দেওয়া হয়েছে: {suggested[0]['suggestion']}, এখনো যোগ দেননি (+10)")
    return max(0, min(100, points)), why


def _next_action(task, calls: dict, inp: dict, upcoming: list, now: datetime, types: Optional[dict] = None) -> str:
    nxt = task.next_following_date
    if nxt and nxt < now:
        return "আজই ফলোআপ কল করুন — নির্ধারিত তারিখ পেরিয়ে গেছে"
    if not calls.get("calls"):
        return "প্রথম কল করুন — এখনো কোনো কল হয়নি"
    missed = calls.get("calls", 0) - calls.get("received", 0)
    if missed >= 2 and not calls.get("received"):
        return "কল ধরছেন না — আগে Messenger / WhatsApp-এ ছোট মেসেজ দিন, তারপর আবার কল"
    for s in inp.get("suggested") or []:
        for p in upcoming:
            if (types or {}).get(p.id, "").casefold() == s["type"] and p.id not in inp.get("projects", set()):
                when = p.event_date.strftime("%d/%m") if p.event_date else ""
                return f"পরামর্শ দেওয়া {s['suggestion']} — আসন্ন “{p.name}” ({when})-এর রেজিস্ট্রেশন লিংক দিন"
    for p in upcoming:
        if p.id not in inp.get("projects", set()):
            when = p.event_date.strftime("%d/%m") if p.event_date else ""
            return f"আসন্ন প্রোগ্রাম “{p.name}” ({when}) — রেজিস্ট্রেশনের লিংক দিন"
    if nxt:
        return f"{nxt.strftime('%d/%m')} তারিখে নির্ধারিত ফলোআপ করুন"
    return "পরের ফলোআপের তারিখ ঠিক করুন (৩ দিনের মধ্যে)"


def lead_scores(db: Session, me: models.User, limit: int = 50, assigned_to: Optional[str] = None) -> dict:
    now = bd_now()
    q = tasks_q(db, me).filter(models.Task.status == "pending", models.Task.customer_id.is_not(None))
    if assigned_to:
        q = q.filter(models.Task.assigned_to == assigned_to)
    tasks = q.order_by(models.Task.created_at.desc()).limit(1500).all()
    by_guest = _calls_by_customer(db, [t.customer_id for t in tasks])
    calls = {t.id: by_guest.get(t.customer_id, {}) for t in tasks}
    inputs = _score_inputs(db, [t.customer_id for t in tasks])
    upcoming = _upcoming_programs(db, me)
    from .guest_progress import project_type_map

    types = project_type_map(db) if upcoming else {}
    names = _names(db, [t.assigned_to for t in tasks])
    cust = {}
    for part in _chunks(sorted({t.customer_id for t in tasks})):
        cust.update({c.id: c for c in db.query(models.Customer).filter(models.Customer.id.in_(part)).all()})
    items = []
    for t in tasks:
        score, why = _score(t, calls.get(t.id, {}), inputs.get(t.customer_id, {}), now)
        c = cust.get(t.customer_id)
        items.append({
            "task_id": t.id, "customer_id": t.customer_id, "name": (c.full_name if c else "") or t.title,
            "mobile": c.mobile if c else "", "stage": t.stage or "", "assigned_to": t.assigned_to,
            "assignee": names.get(t.assigned_to, "এসাইন হয়নি"), "score": score, "reasons": why,
            "level": "hot" if score >= 60 else "warm" if score >= 35 else "cold",
            "next_action": _next_action(t, calls.get(t.id, {}), inputs.get(t.customer_id, {}), upcoming, now, types),
            "next_followup": t.next_following_date.isoformat() if t.next_following_date else None,
        })
    items.sort(key=lambda x: (-x["score"], x["task_id"]))
    levels = Counter(i["level"] for i in items)
    return {"results": items[:max(1, min(limit, 300))], "total": len(items),
            "levels": {k: levels.get(k, 0) for k in ("hot", "warm", "cold")}}


def next_action(db: Session, me: models.User, customer_id: str) -> Optional[dict]:
    """The guest profile card: score + next step from the guest's newest open lead visible to this person."""
    from .guest_progress import project_type_map

    if not permissions.customer_visible(db, me, customer_id):
        return None
    now = bd_now()
    task = (tasks_q(db, me).filter(models.Task.customer_id == customer_id, models.Task.status == "pending")
            .order_by(models.Task.created_at.desc()).first())
    inp = _score_inputs(db, [customer_id]).get(customer_id, {})
    upcoming = _upcoming_programs(db, me)
    if task is None:
        for p in upcoming:
            if p.id not in inp.get("projects", set()):
                return {"score": None, "reasons": [], "task_id": None,
                        "next_action": f"খোলা কোনো করণীয় নেই। আসন্ন প্রোগ্রাম “{p.name}”-এর কথা জানাতে পারেন"}
        return {"score": None, "reasons": [], "task_id": None, "next_action": "খোলা কোনো করণীয় নেই"}
    calls = _calls_by_customer(db, [customer_id]).get(customer_id, {})
    score, why = _score(task, calls, inp, now)
    return {"score": score, "reasons": why, "task_id": task.id,
            "level": "hot" if score >= 60 else "warm" if score >= 35 else "cold",
            "next_action": _next_action(task, calls, inp, upcoming, now, project_type_map(db) if upcoming else {})}


# ── 5. team quality ────────────────────────────────────────────────────────────────────────────────────────────
def _first_responses(db: Session, contact_ids: list[int], start: datetime, end: datetime) -> dict[str, list[float]]:
    """staff user id → minutes from a guest's message to that person's reply (AI / bot replies are not counted)."""
    out: dict[str, list[float]] = defaultdict(list)
    for part in _chunks(contact_ids, 400):
        msgs = (db.query(models.SocialMessage.contact_id, models.SocialMessage.direction,
                         models.SocialMessage.sender_user_id, models.SocialMessage.created_at)
                .filter(models.SocialMessage.contact_id.in_(part), models.SocialMessage.created_at >= start,
                        models.SocialMessage.created_at < end, models.SocialMessage.direction.in_(["in", "out"]))
                .order_by(models.SocialMessage.contact_id, models.SocialMessage.created_at).limit(200_000).all())
        waiting: dict[int, Optional[datetime]] = {}
        for cid, direction, uid, at in msgs:
            if direction == "in":
                waiting.setdefault(cid, at)
                if waiting[cid] is None:
                    waiting[cid] = at
            elif waiting.get(cid) is not None:
                if uid:  # a person answered; an AI answer just closes the wait
                    out[uid].append((at - waiting[cid]).total_seconds() / 60.0)
                waiting[cid] = None
    return out


def team(db: Session, me: models.User, start: datetime, end: datetime) -> dict:
    rows = _task_rows(db, me, start, end)
    outcome = _task_outcomes(db, rows)
    allowed = team_ids(db, me)
    stats: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        if not r.assigned_to:
            continue
        o, c = outcome[r.id], stats[r.assigned_to]
        c["leads"] += 1
        c["completed"] += int(r.status == "completed")
        c["converted"] += int(o["converted"])
        c["dropped"] += int(o["dropped"])
    # every call made in the period (not only on this period's leads)
    cq = db.query(models.CallLog.executive_id, func.count(models.CallLog.id),
                  func.sum(func.coalesce(models.CallLog.duration_seconds, 0))).filter(
        models.CallLog.created_at >= start, models.CallLog.created_at < end)
    if allowed is not None:
        cq = cq.filter(models.CallLog.executive_id.in_(sorted(allowed)))
    for uid, n, secs in cq.group_by(models.CallLog.executive_id).all():
        if uid:
            stats[uid]["calls"] += int(n or 0)
            stats[uid]["call_seconds"] += int(secs or 0)
    rq = db.query(models.CallLog.executive_id, func.count(models.CallLog.id)).filter(
        models.CallLog.created_at >= start, models.CallLog.created_at < end, models.CallLog.received.is_(True))
    if allowed is not None:
        rq = rq.filter(models.CallLog.executive_id.in_(sorted(allowed)))
    for uid, n in rq.group_by(models.CallLog.executive_id).all():
        if uid:
            stats[uid]["received"] += int(n or 0)
    # overdue follow-ups right now (visible open tasks whose next date has passed)
    now = bd_now()
    for uid, n in (tasks_q(db, me).filter(models.Task.status == "pending", models.Task.next_following_date.is_not(None),
                                          models.Task.next_following_date < now)
                   .with_entities(models.Task.assigned_to, func.count(models.Task.id))
                   .group_by(models.Task.assigned_to).all()):
        if uid:
            stats[uid]["overdue"] += int(n or 0)
    # Social Inbox: replies sent and how fast
    contact_ids = [cid for (cid,) in contacts_q(db, me).filter(models.SocialContact.last_message_at >= start)
                   .with_entities(models.SocialContact.id).limit(20_000).all()]
    waits = _first_responses(db, contact_ids, start, end)
    for uid, mins in waits.items():
        stats[uid]["replies"] += len(mins)
    if allowed is not None:
        stats = {k: v for k, v in stats.items() if k in allowed}
    names = _names(db, stats)
    people = []
    for uid, c in stats.items():
        mins = sorted(waits.get(uid, []))
        people.append({
            "user_id": uid, "name": names.get(uid, "—"), "leads": c["leads"], "completed": c["completed"],
            "converted": c["converted"], "conversion": _pct(c["converted"], c["leads"]), "dropped": c["dropped"],
            "calls": c["calls"], "received": c["received"], "received_rate": _pct(c["received"], c["calls"]),
            "avg_call_minutes": round(c["call_seconds"] / 60.0 / c["received"], 1) if c["received"] else None,
            "overdue": c["overdue"], "inbox_replies": c["replies"],
            "median_reply_minutes": round(mins[len(mins) // 2], 1) if mins else None,
        })
    people.sort(key=lambda p: (-p["converted"], -p["calls"], p["name"]))
    return {"people": people}


# ── 6. forecast ────────────────────────────────────────────────────────────────────────────────────────────────
def forecast(db: Session, me: models.User) -> dict:
    now = bd_now()
    today = now.date()
    out = []
    for p in _upcoming_programs(db, me, limit=20):
        rq = registrations_q(db, me).filter(models.Registration.project_id == p.id,
                                            or_(models.Registration.status.is_(None), models.Registration.status != "cancelled"))
        total = rq.count()
        per_day = dict((str(d), int(n)) for d, n in rq.filter(models.Registration.created_at >= now - timedelta(days=30))
                       .with_entities(func.date(models.Registration.created_at), func.count(models.Registration.id))
                       .group_by(func.date(models.Registration.created_at)).all())
        last7 = sum(n for d, n in per_day.items() if d >= str(today - timedelta(days=6)))
        prev7 = sum(n for d, n in per_day.items() if str(today - timedelta(days=13)) <= d < str(today - timedelta(days=6)))
        speed = round(last7 / 7.0, 2)
        days_left = max(0, (p.event_date.date() - today).days)
        expected = int(round(total + speed * days_left))
        target = p.max_registrations or None
        series, running = [], total - sum(per_day.values())
        for i in range(29, -1, -1):
            d = str(today - timedelta(days=i))
            running += per_day.get(d, 0)
            series.append({"date": d, "count": per_day.get(d, 0), "total": running})
        status = "no_target"
        if target:
            status = "full" if total >= target else "on_track" if expected >= target else "behind"
        need = round((target - total) / days_left, 1) if target and days_left and total < target else None
        out.append({"project_id": p.id, "program": p.name, "event_date": p.event_date.isoformat(), "days_left": days_left,
                    "registrations": total, "last7": last7, "prev7": prev7, "per_day": speed, "expected": expected,
                    "target": target, "status": status, "need_per_day": need, "series": series})
    return {"programs": out}


# ── 7. districts ───────────────────────────────────────────────────────────────────────────────────────────────
_district_cache: dict[str, str] = {}


def district_of(text: Optional[str]) -> str:
    t = (text or "").strip()
    if not t:
        return ""
    key = t.lower()[:120]
    if key not in _district_cache:
        from .social_ai import find_district

        found = ""
        try:
            found = find_district(t) or ""
            if not found:  # "Mirpur, Dhaka" → try each part
                for part in re.split(r"[,;/|\-]+", t):
                    found = find_district(part.strip()) or ""
                    if found:
                        break
        except Exception:  # pragma: no cover - a bad district table never breaks the page
            found = ""
        if len(_district_cache) > 20_000:
            _district_cache.clear()
        _district_cache[key] = found
    return _district_cache[key]


def districts(db: Session, me: models.User, start: datetime, end: datetime) -> dict:
    guests = Counter()
    unknown_guests = 0
    for loc, n in customers_q(db, me).with_entities(models.Customer.location, func.count(models.Customer.id)) \
            .group_by(models.Customer.location).limit(50_000).all():
        d = district_of(loc)
        if d:
            guests[d] += int(n)
        else:
            unknown_guests += int(n)
    regs = Counter()
    unknown_regs = 0
    for loc, n in (registrations_q(db, me).filter(models.Registration.created_at >= start, models.Registration.created_at < end)
                   .outerjoin(models.Customer, models.Customer.id == models.Registration.customer_id)
                   .with_entities(models.Customer.location, func.count(models.Registration.id))
                   .group_by(models.Customer.location).limit(50_000).all()):
        d = district_of(loc)
        if d:
            regs[d] += int(n)
        else:
            unknown_regs += int(n)
    names = sorted(set(guests) | set(regs), key=lambda d: (-guests[d], d))
    total = sum(guests.values())
    return {"rows": [{"district": d, "guests": guests[d], "share": _pct(guests[d], total), "registrations": regs[d]}
                     for d in names],
            "unknown_guests": unknown_guests, "unknown_registrations": unknown_regs}


# ── 8. topics + mood ───────────────────────────────────────────────────────────────────────────────────────────
TOPICS: dict[str, tuple[str, ...]] = {
    "প্রোগ্রাম / কোর্স": ("course", "কোর্স", "program", "প্রোগ্রাম", "batch", "ব্যাচ", "seminar", "সেমিনার", "workshop", "কর্মশালা"),
    "রেজিস্ট্রেশন": ("registration", "register", "রেজিস্ট্রেশন", "নিবন্ধন", "ভর্তি", "vorti", "form", "ফর্ম"),
    "ফি / টাকা": ("fee", "ফি", "taka", "টাকা", "price", "দাম", "dam", "koto", "কত", "bkash", "বিকাশ", "payment", "পেমেন্ট"),
    "তারিখ / সময়": ("date", "তারিখ", "tarikh", "kobe", "কবে", "time", "সময়", "somoy", "কখন", "kokhon", "schedule"),
    "ঠিকানা / অফিস": ("address", "ঠিকানা", "thikana", "office", "অফিস", "kothay", "কোথায়", "branch", "শাখা", "location"),
    "বই / অডিও": ("book", "বই", "boi", "audio", "অডিও", "app", "অ্যাপ"),
    "মেডিটেশন / স্বাস্থ্য": ("meditation", "মেডিটেশন", "ধ্যান", "health", "স্বাস্থ্য", "রোগ", "অসুখ", "rog", "stress", "টেনশন", "tension", "ঘুম", "ghum"),
    "অভিযোগ / সমস্যা": ("problem", "সমস্যা", "somossa", "complain", "অভিযোগ", "kaj korche na", "কাজ করছে না", "error", "পাইনি", "paini"),
}
POSITIVE = ("ধন্যবাদ", "dhonnobad", "thanks", "thank", "valo", "ভালো", "bhalo", "khub valo", "অসাধারণ", "great", "good",
            "nice", "excellent", "love", "জাযাকাল্লাহ", "alhamdulillah", "আলহামদুলিল্লাহ", "উপকার", "upokar", "শান্তি", "😊", "❤", "👍")
NEGATIVE = ("খারাপ", "kharap", "bad", "worst", "বিরক্ত", "birokto", "fraud", "প্রতারণা", "ফালতু", "faltu", "রাগ",
            "angry", "refund", "ফেরত", "সমস্যা", "problem", "অভিযোগ", "complain", "কেউ ধরে না", "keu dhore na",
            "উত্তর দেন না", "reply den na", "late", "দেরি", "deri", "😡", "👎")


_word_res: dict[str, re.Pattern] = {}


def _has(text: str, words: Iterable[str]) -> bool:
    """A Latin-letter word must start a word ("bad" is not found in "dhonnobad", "rog" not in "program");
    Bangla words and emoji match anywhere (Bangla endings are glued to the word)."""
    for w in words:
        if w.isascii() and w[:1].isalpha():
            pat = _word_res.get(w)
            if pat is None:
                pat = _word_res[w] = re.compile(r"(?<![a-z])" + re.escape(w))
            if pat.search(text):
                return True
        elif w in text:
            return True
    return False


def mood_of(text: str) -> str:
    t = (text or "").lower()
    neg, pos = _has(t, NEGATIVE), _has(t, POSITIVE)
    if neg and not pos:
        return "negative"
    if pos and not neg:
        return "positive"
    return "neutral"


def topics(db: Session, me: models.User, start: datetime, end: datetime) -> dict:
    contact_ids = contacts_q(db, me).filter(models.SocialContact.last_message_at >= start) \
        .with_entities(models.SocialContact.id).limit(50_000).all()
    ids = [cid for (cid,) in contact_ids]
    counts, moods = Counter(), Counter()
    weekly: dict[str, Counter] = defaultdict(Counter)
    negatives = []
    scanned = 0
    for part in _chunks(ids, 500):
        if scanned >= 8000:
            break
        msgs = (db.query(models.SocialMessage.contact_id, models.SocialMessage.body, models.SocialMessage.created_at)
                .filter(models.SocialMessage.contact_id.in_(part), models.SocialMessage.direction == "in",
                        models.SocialMessage.created_at >= start, models.SocialMessage.created_at < end)
                .order_by(models.SocialMessage.created_at.desc()).limit(8000 - scanned).all())
        for cid, body, at in msgs:
            scanned += 1
            text = (body or "").lower()
            if not text.strip():
                continue
            for topic, words in TOPICS.items():
                if _has(text, words):
                    counts[topic] += 1
            mood = mood_of(text)
            moods[mood] += 1
            week = (at.date() - timedelta(days=at.weekday())).isoformat() if at else ""
            weekly[week][mood] += 1
            if mood == "negative" and len(negatives) < 15:
                negatives.append({"contact_id": cid, "text": (body or "")[:140], "at": at.isoformat() if at else None})
    total = sum(moods.values())
    unanswered = []
    if permissions.has_perm(db, me, "social.view"):
        uq = db.query(models.AiUnanswered).filter(models.AiUnanswered.status == "open")
        if scope_kind(db, me) != "all":
            uq = uq.filter(or_(models.AiUnanswered.contact_id.is_(None),
                               models.AiUnanswered.contact_id.in_(contacts_q(db, me).with_entities(models.SocialContact.id))))
        unanswered = [{"question": u.question[:200], "count": u.count, "last_at": u.last_at.isoformat() if u.last_at else None}
                      for u in uq.order_by(models.AiUnanswered.count.desc(), models.AiUnanswered.last_at.desc()).limit(10)]
    return {
        "messages": total,
        "topics": [{"topic": k, "count": v, "share": _pct(v, total)} for k, v in counts.most_common()],
        "mood": {k: moods.get(k, 0) for k in ("positive", "neutral", "negative")},
        "mood_pct": {k: _pct(moods.get(k, 0), total) for k in ("positive", "neutral", "negative")},
        "weekly": [{"week": w, **{k: c.get(k, 0) for k in ("positive", "neutral", "negative")}} for w, c in sorted(weekly.items()) if w],
        "negative_examples": negatives,
        "top_unanswered": unanswered,
    }


# ── 10. duplicates ─────────────────────────────────────────────────────────────────────────────────────────────
def _pair_key(ids: list[str]) -> str:
    return "|".join(sorted(ids))


def duplicates(db: Session, me: models.User, limit: int = 100) -> dict:
    base = customers_q(db, me)
    dismissed = set(_read_json(db, DISMISSED_KEY, []) or [])
    groups: list[dict] = []
    seen_sets: set[str] = set()

    def add(reason: str, ids: list[str]):
        key = _pair_key(ids)
        if len(ids) < 2 or key in seen_sets or key in dismissed:
            return
        seen_sets.add(key)
        groups.append({"reason": reason, "key": key, "ids": sorted(ids)})

    for col, label in ((models.Customer.mobile_key, "একই মোবাইল নম্বর"), (models.Customer.email_key, "একই ইমেইল")):
        keys = [k for (k,) in base.filter(col.is_not(None), col != "").with_entities(col).group_by(col)
                .having(func.count(models.Customer.id) > 1).limit(limit * 2).all()]
        for part in _chunks(keys, 500):
            found: dict[str, list[str]] = defaultdict(list)
            for cid, k in base.filter(col.in_(part)).with_entities(models.Customer.id, col).all():
                found[k].append(cid)
            for ids in found.values():
                add(label, ids)
    name = func.lower(func.trim(models.Customer.full_name))
    loc = func.lower(func.trim(models.Customer.location))
    pairs = (base.filter(models.Customer.full_name.is_not(None), models.Customer.full_name != "",
                         models.Customer.location.is_not(None), models.Customer.location != "")
             .with_entities(name, loc).group_by(name, loc).having(func.count(models.Customer.id) > 1).limit(limit).all())
    for n, lc in pairs:
        ids = [cid for (cid,) in base.filter(name == n, loc == lc).with_entities(models.Customer.id).limit(10).all()]
        add("একই নাম ও এলাকা", ids)
    groups = groups[:limit]
    all_ids = sorted({i for g in groups for i in g["ids"]})
    info = {}
    for part in _chunks(all_ids):
        for c in db.query(models.Customer).filter(models.Customer.id.in_(part)).all():
            info[c.id] = {"id": c.id, "name": c.full_name, "mobile": c.mobile, "email": c.email, "location": c.location,
                          "created_at": c.created_at.isoformat() if c.created_at else None}
    for g in groups:
        g["guests"] = [info[i] for i in g["ids"] if i in info]
    return {"groups": groups, "total": len(groups)}


def dismiss_duplicate(db: Session, me: models.User, ids: list[str]) -> None:
    """"এরা আলাদা মানুষ" — the group is not suggested again (for everyone)."""
    ids = sorted({str(i) for i in ids if i})
    if len(ids) < 2:
        raise ValueError("অন্তত দুটি প্রোফাইল দিন")
    for cid in ids:
        if not permissions.customer_visible(db, me, cid):
            raise PermissionError("প্রোফাইল পাওয়া যায়নি")
    keep = list(_read_json(db, DISMISSED_KEY, []) or [])
    key = _pair_key(ids)
    if key not in keep:
        keep.append(key)
    _write_json(db, DISMISSED_KEY, keep[-5000:])
    db.commit()


# ── 13. SLA ────────────────────────────────────────────────────────────────────────────────────────────────────
def _waiting_contacts(db: Session, q, minutes: int, now: datetime) -> list[tuple]:
    """(contact, waiting minutes) for conversations whose last guest message has no reply yet for `minutes`."""
    last_out = (db.query(models.SocialMessage.contact_id.label("cid"), func.max(models.SocialMessage.created_at).label("at"))
                .filter(models.SocialMessage.direction == "out").group_by(models.SocialMessage.contact_id).subquery())
    rows = (q.outerjoin(last_out, last_out.c.cid == models.SocialContact.id)
            .filter(models.SocialContact.last_inbound_at.is_not(None),
                    models.SocialContact.last_inbound_at <= now - timedelta(minutes=minutes),
                    models.SocialContact.last_inbound_at >= now - timedelta(days=3),
                    or_(last_out.c.at.is_(None), last_out.c.at < models.SocialContact.last_inbound_at))
            .order_by(models.SocialContact.last_inbound_at.asc()).limit(300).all())
    return [(c, int((now - c.last_inbound_at).total_seconds() // 60)) for c in rows]


def sla(db: Session, me: models.User) -> dict:
    s = get_settings(db)
    now = bd_now()
    waiting = _waiting_contacts(db, contacts_q(db, me), s["sla_minutes"], now)
    guest_ids = [c.guest_id for c, _ in waiting if c.guest_id]
    assigned = dict(db.query(models.SocialGuest.id, models.SocialGuest.assigned_to)
                    .filter(models.SocialGuest.id.in_(guest_ids or [-1])).all())
    names = _names(db, assigned.values())
    overdue = (tasks_q(db, me).filter(models.Task.status == "pending", models.Task.next_following_date.is_not(None),
                                      models.Task.next_following_date < now)
               .with_entities(models.Task.assigned_to, func.count(models.Task.id)).group_by(models.Task.assigned_to).all())
    onames = _names(db, [u for u, _ in overdue])
    return {
        "sla_minutes": s["sla_minutes"],
        "waiting": [{"contact_id": c.id, "name": c.name or c.profile_name or "অতিথি", "channel": c.channel,
                     "minutes": mins, "assignee": names.get(assigned.get(c.guest_id), "এসাইন হয়নি")}
                    for c, mins in waiting],
        "overdue_followups": sorted(({"user_id": u, "name": onames.get(u, "এসাইন হয়নি"), "count": int(n)} for u, n in overdue),
                                    key=lambda x: -x["count"]),
    }


@job_lock.single(job_lock.INSIGHTS_SLA)
def run_sla_job() -> None:
    """Every 10 minutes: a guest waiting longer than the set time → one bell alert per waiting message to the person
    who looks after them (or to the inbox watchers when nobody is assigned). Twice the time → their group admin too."""
    from .database import SessionLocal
    from .activity_journal import admin_groups  # noqa: F401  (import check)

    db = SessionLocal()
    try:
        s = get_settings(db)
        if not s["sla_alerts"]:
            return
        now = bd_now()
        waiting = _waiting_contacts(db, db.query(models.SocialContact), s["sla_minutes"], now)
        if not waiting:
            return
        admin_role = db.query(models.Role.id).filter(models.Role.key == "admin").scalar()
        watchers = None
        for contact, mins in waiting:
            url = f"/admin/social?tab=inbox&c={contact.id}"
            assignee = None
            if contact.guest_id:
                assignee = db.query(models.SocialGuest.assigned_to).filter(models.SocialGuest.id == contact.guest_id).scalar()
            if assignee:
                targets = {assignee}
                if mins >= 2 * s["sla_minutes"] and admin_role:
                    groups = [g for (g,) in db.query(models.GroupMember.group_id).filter(models.GroupMember.user_id == assignee)]
                    if groups:
                        targets |= {u for (u,) in db.query(models.GroupMember.user_id).filter(
                            models.GroupMember.group_id.in_(groups), models.GroupMember.role_id == admin_role)}
            else:
                if watchers is None:
                    watchers = set(social_access._ids_with(db, "social.notify"))
                targets = set(watchers)
            who = contact.name or contact.profile_name or "একজন অতিথি"
            text = f"⏱ {who} {mins} মিনিট ধরে উত্তরের অপেক্ষায় আছেন"
            for uid in targets:
                already = (db.query(models.Notification.id)
                           .filter(models.Notification.user_id == uid, models.Notification.type == "sla_inbox",
                                   models.Notification.target_url == url,
                                   models.Notification.created_at >= contact.last_inbound_at).first())
                if already is None:
                    db.add(models.Notification(user_id=uid, message=text, type="sla_inbox", target_url=url))
        db.commit()
    except Exception:  # pragma: no cover - a job never crashes the scheduler
        db.rollback()
        logger.exception("insights SLA job failed")
    finally:
        db.close()


# ── 11. weekly insight ─────────────────────────────────────────────────────────────────────────────────────────
def _change(now_value: float, before: float) -> str:
    if not before:
        return "" if not now_value else " (আগের সপ্তাহে ০)"
    diff = round(100.0 * (now_value - before) / before)
    return f" ({'+' if diff >= 0 else ''}{diff}%)"


def weekly_insight(db: Session, me: models.User, today: Optional[date] = None) -> dict:
    """This week (the last 7 days) against the 7 days before — short sentences, in this person's scope."""
    today = today or bd_now().date()
    end = datetime.combine(today + timedelta(days=1), datetime.min.time())
    mid, begin = end - timedelta(days=7), end - timedelta(days=14)
    regs_now = registrations_q(db, me).filter(models.Registration.created_at >= mid, models.Registration.created_at < end).count()
    regs_before = registrations_q(db, me).filter(models.Registration.created_at >= begin, models.Registration.created_at < mid).count()
    leads_now = tasks_q(db, me).filter(models.Task.created_at >= mid, models.Task.created_at < end).count()
    leads_before = tasks_q(db, me).filter(models.Task.created_at >= begin, models.Task.created_at < mid).count()
    f = funnel(db, me, mid, end)
    lines = [
        f"রেজিস্ট্রেশন {regs_now}টি{_change(regs_now, regs_before)}",
        f"নতুন লিড {leads_now}টি{_change(leads_now, leads_before)}",
    ]
    conv = f["steps"][4]["of_leads"]
    if leads_now:
        lines.append(f"লিড থেকে রেজিস্ট্রেশন {conv or 0}%")
    if f.get("leak"):
        lines.append(f"সবচেয়ে বেশি হারাচ্ছে: “{f['leak']['after']}” থেকে “{f['leak']['step']}” — {f['leak']['lost']} জন")
    best = next((p for p in f["people"] if p.get("user_id") and p.get("converted")), None)
    if best and scope_kind(db, me) != "own":
        lines.append(f"সেরা: {best['name']} — {best['converted']}টি রেজিস্ট্রেশন")
    overdue = sum(x["count"] for x in sla(db, me)["overdue_followups"])
    if overdue:
        lines.append(f"পেরিয়ে যাওয়া ফলোআপ {overdue}টি")
    behind = [p for p in forecast(db, me)["programs"] if p["status"] == "behind"]
    if behind:
        p = behind[0]
        lines.append(f"“{p['program']}” লক্ষ্যের পেছনে: আনুমানিক {p['expected']}/{p['target']}, দিনে {p['need_per_day']}টি দরকার")
    top_q = topics(db, me, mid, end)["top_unanswered"][:1]
    if top_q:
        lines.append(f"AI উত্তর দিতে পারেনি: “{top_q[0]['question'][:60]}” ({top_q[0]['count']} বার)")
    return {"from": mid.date().isoformat(), "to": today.isoformat(), "lines": lines}


@job_lock.single(job_lock.INSIGHTS_WEEKLY)
def run_weekly_job() -> None:
    """Hourly: on the set weekday after the set hour, once per week — the summary to every Super Admin (whole
    foundation) and every group admin (their own groups)."""
    from .activity_journal import admin_groups
    from .database import SessionLocal

    db = SessionLocal()
    try:
        s = get_settings(db)
        now = bd_now()
        if not s["weekly_insight"] or now.weekday() != s["weekly_day"] or now.hour < s["weekly_hour"]:
            return
        week = now.date().isoformat()
        if _read_json(db, WEEKLY_MARK_KEY, "") == week:
            return
        _write_json(db, WEEKLY_MARK_KEY, week)
        db.commit()  # marked first: two workers never send it twice
        people = db.query(models.User).filter(models.User.is_active.is_(True)).all()
        for u in people:
            if not (u.is_super_admin or admin_groups(db, u)):
                continue
            try:
                summary = weekly_insight(db, u, now.date())
            except Exception:  # pragma: no cover
                logger.exception("weekly insight for %s failed", u.id)
                continue
            text = "📊 সাপ্তাহিক সারাংশ: " + " · ".join(summary["lines"])
            db.add(models.Notification(user_id=u.id, message=text[:900], type="weekly_insight",
                                       target_url="/admin/settings?open=insights&tab=overview"))
        db.commit()
    except Exception:  # pragma: no cover
        db.rollback()
        logger.exception("insights weekly job failed")
    finally:
        db.close()


# ── 12. segments ───────────────────────────────────────────────────────────────────────────────────────────────
def segment_query(db: Session, me: models.User, f: dict[str, Any]):
    q = customers_q(db, me)
    now = bd_now()
    district = str(f.get("district") or "").strip()
    if district:
        q = q.filter(models.Customer.location.ilike(f"%{district[:60]}%"))
    stage = str(f.get("stage") or "").strip()
    if stage:
        q = q.filter(models.Customer.stage == stage)
    reg = models.Registration
    attended_pid = str(f.get("attended_project") or "").strip()
    if attended_pid:
        q = q.filter(exists().where(reg.customer_id == models.Customer.id, reg.project_id == attended_pid,
                                    reg.attended.is_(True)))
    registered_pid = str(f.get("registered_project") or "").strip()
    if registered_pid:
        q = q.filter(exists().where(reg.customer_id == models.Customer.id, reg.project_id == registered_pid))
    not_pid = str(f.get("not_registered_project") or "").strip()
    if not_pid:
        q = q.filter(~exists().where(reg.customer_id == models.Customer.id, reg.project_id == not_pid))
    inactive = int(f.get("inactive_days") or 0)
    if inactive > 0:
        cut = now - timedelta(days=inactive)
        q = q.filter(~exists().where(reg.customer_id == models.Customer.id, reg.created_at >= cut),
                     ~exists().where(models.Task.customer_id == models.Customer.id, models.Task.created_at >= cut),
                     or_(models.Customer.updated_at.is_(None), models.Customer.updated_at < cut))
    min_regs = int(f.get("min_registrations") or 0)
    if min_regs > 0:
        counted = (db.query(reg.customer_id).filter(reg.customer_id.is_not(None)).group_by(reg.customer_id)
                   .having(func.count(reg.id) >= min_regs))
        q = q.filter(models.Customer.id.in_(counted.scalar_subquery()))
    if f.get("has_mobile"):
        q = q.filter(models.Customer.mobile.is_not(None), models.Customer.mobile != "")
    return q


def segment(db: Session, me: models.User, f: dict[str, Any], limit: int = 200) -> dict:
    q = segment_query(db, me, f)
    total = q.count()
    rows = q.order_by(models.Customer.created_at.desc()).limit(max(1, min(limit, 1000))).all()
    regs = dict(db.query(models.Registration.customer_id, func.count(models.Registration.id))
                .filter(models.Registration.customer_id.in_([c.id for c in rows] or ["-"]))
                .group_by(models.Registration.customer_id).all())
    return {"total": total, "results": [{
        "id": c.id, "name": c.full_name, "mobile": c.mobile, "email": c.email, "location": c.location,
        "stage": c.stage, "registrations": int(regs.get(c.id, 0)),
        "created_at": c.created_at.isoformat() if c.created_at else None} for c in rows]}


def segment_followups(db: Session, me: models.User, f: dict[str, Any], assigned_to: str, when: datetime,
                      note: str, max_rows: int = 500) -> dict:
    """Bulk: one follow-up (+ its to-do) per guest of the segment for one staff member. Nothing is sent to guests."""
    from .routers.guests import _validate_followup_assignee
    from .routers.notifications import notify
    from .routers.tasks import _validate_assignment_capacity

    allowed = team_ids(db, me)
    if allowed is not None and assigned_to not in allowed:
        raise PermissionError("এই ব্যক্তিকে ফলোআপ দেওয়ার অনুমতি আপনার নেই")
    if assigned_to != me.id and not permissions.sees_all_tasks(db, me):
        raise PermissionError("অন্যকে ফলোআপ দিতে “করণীয় এসাইন” অনুমতি লাগে")
    _validate_followup_assignee(db, assigned_to)
    customers = segment_query(db, me, f).order_by(models.Customer.created_at.desc()).limit(max_rows + 1).all()
    if len(customers) > max_rows:
        raise ValueError(f"একসাথে সর্বোচ্চ {max_rows} জন — ফিল্টার আরও ছোট করুন")
    if not customers:
        return {"created": 0}
    _validate_assignment_capacity(db, assigned_to, additional=len(customers))
    group_id = permissions.actor_group_id(db, me)
    note = (note or "").strip()[:500] or "সেগমেন্ট থেকে ফলোআপ"
    for c in customers:
        item = models.CustomerFollowUp(customer_id=c.id, assigned_to=assigned_to, created_by=me.id,
                                       scheduled_at=when, note=note, result="", stage=c.stage or "")
        db.add(item)
        db.flush()
        task = models.Task(group_id=group_id, title=f"Follow-up — {c.full_name or 'Client'}", description=note,
                           assigned_to=assigned_to, assigned_at=bd_now(), created_by=me.id, customer_id=c.id,
                           followup_id=item.id, due_date=when, stage=c.stage or "", status="pending")
        db.add(task)
        db.flush()
        task.root_task_id = task.id
        c.followup_active = True
        c.next_following_date = when
    notify(db, assigned_to, f"সেগমেন্ট থেকে {len(customers)}টি ফলোআপ এসাইন হয়েছে", "task_assigned", "/admin/followups")
    db.commit()
    return {"created": len(customers)}


# ── 14. program feedback (NPS) ─────────────────────────────────────────────────────────────────────────────────
def feedback_links(db: Session, me: models.User, project_id: str, attended_only: bool = True) -> dict:
    """One personal link per registration of the program (made once, kept). Nothing is sent: staff share the links."""
    project = projects_q(db, me).filter(models.Project.id == project_id).first()
    if project is None:
        raise LookupError("প্রোগ্রাম পাওয়া যায়নি")
    rq = registrations_q(db, me).filter(models.Registration.project_id == project_id)
    if attended_only:
        rq = rq.filter(models.Registration.attended.is_(True))
    regs = rq.limit(5000).all()
    have = {r.registration_id: r for r in db.query(models.ProgramFeedback)
            .filter(models.ProgramFeedback.project_id == project_id).all() if r.registration_id}
    made = 0
    for r in regs:
        if r.id in have:
            continue
        row = models.ProgramFeedback(project_id=project_id, registration_id=r.id, customer_id=r.customer_id,
                                     token=secrets.token_urlsafe(12), created_by=me.id)
        db.add(row)
        have[r.id] = row
        made += 1
    db.commit()
    names = {}
    for part in _chunks(sorted({r.customer_id for r in regs if r.customer_id})):
        names.update({c.id: (c.full_name, c.mobile) for c in db.query(models.Customer).filter(models.Customer.id.in_(part))})
    out = []
    for r in regs:
        fb = have[r.id]
        name, mobile = names.get(r.customer_id, ((r.data or {}).get("name") if isinstance(r.data, dict) else "", ""))
        out.append({"registration_id": r.id, "name": name or "", "mobile": mobile or "", "token": fb.token,
                    "answered": fb.submitted_at is not None})
    return {"program": project.name, "created": made, "links": out}


def feedback_public(db: Session, token: str) -> Optional[dict]:
    row = db.query(models.ProgramFeedback).filter(models.ProgramFeedback.token == token).first()
    if row is None:
        return None
    project = db.query(models.Project).filter(models.Project.id == row.project_id).first()
    return {"program": project.name if project else "", "answered": row.submitted_at is not None}


def feedback_submit(db: Session, token: str, score: int, comment: str) -> bool:
    if not 0 <= int(score) <= 10:
        raise ValueError("০ থেকে ১০-এর মধ্যে একটি নম্বর দিন")
    row = db.query(models.ProgramFeedback).filter(models.ProgramFeedback.token == token).first()
    if row is None:
        raise LookupError("লিংকটি সঠিক নয়")
    if row.submitted_at is not None:
        return False
    row.score = int(score)
    row.comment = (comment or "").strip()[:2000]
    row.submitted_at = bd_now()
    db.commit()
    return True


def feedback_report(db: Session, me: models.User, project_id: Optional[str] = None) -> dict:
    visible = projects_q(db, me).with_entities(models.Project.id)
    q = db.query(models.ProgramFeedback).filter(models.ProgramFeedback.project_id.in_(visible.scalar_subquery()))
    if scope_kind(db, me) == "own":
        q = q.filter(models.ProgramFeedback.registration_id.in_(registrations_q(db, me).with_entities(models.Registration.id).scalar_subquery()))
    if project_id:
        q = q.filter(models.ProgramFeedback.project_id == project_id)
    rows = q.limit(50_000).all()
    by: dict[str, list] = defaultdict(list)
    for r in rows:
        by[r.project_id].append(r)
    pnames = dict(db.query(models.Project.id, models.Project.name).filter(models.Project.id.in_(list(by) or ["-"])).all())
    out = []
    for pid, items in by.items():
        scores = [r.score for r in items if r.submitted_at is not None and r.score is not None]
        n = len(scores)
        promoters = sum(1 for s in scores if s >= 9)
        detractors = sum(1 for s in scores if s <= 6)
        out.append({
            "project_id": pid, "program": pnames.get(pid, ""), "links": len(items), "answers": n,
            "answer_rate": _pct(n, len(items)), "average": round(sum(scores) / n, 1) if n else None,
            "nps": round(100.0 * (promoters - detractors) / n) if n else None,
            "promoters": promoters, "passives": n - promoters - detractors, "detractors": detractors,
            "comments": [{"score": r.score, "comment": r.comment, "at": r.submitted_at.isoformat()}
                         for r in sorted(items, key=lambda x: x.submitted_at or datetime.min, reverse=True)
                         if r.submitted_at and r.comment][:30],
        })
    out.sort(key=lambda x: -x["answers"])
    return {"programs": out}


# ── 15. saved views + the overview cards ───────────────────────────────────────────────────────────────────────
OVERVIEW_CARDS = ["leads", "registrations", "conversion", "paid", "attended", "inbox", "waiting", "overdue", "hot_leads", "negative_mood"]


def overview(db: Session, me: models.User, start: datetime, end: datetime) -> dict:
    f = funnel(db, me, start, end)
    s = sla(db, me)
    steps = {x["key"]: x for x in f["steps"]}
    mood = topics(db, me, start, end)
    hot = lead_scores(db, me, limit=1)["levels"]["hot"]
    cards = {
        "leads": {"label": "নতুন লিড", "value": steps["leads"]["count"]},
        "registrations": {"label": "রেজিস্ট্রেশন", "value": f["programs"]["registrations"]},
        "conversion": {"label": "লিড → রেজিস্ট্রেশন", "value": steps["converted"]["of_leads"], "suffix": "%"},
        "paid": {"label": "পেমেন্ট", "value": f["programs"]["paid"]},
        "attended": {"label": "উপস্থিত", "value": f["programs"]["attended"]},
        "inbox": {"label": "নতুন কথোপকথন", "value": f["before_leads"]["inbox_conversations"]},
        "waiting": {"label": f"{s['sla_minutes']} মিনিটের বেশি অপেক্ষায়", "value": len(s["waiting"]), "alert": bool(s["waiting"])},
        "overdue": {"label": "পেরিয়ে যাওয়া ফলোআপ", "value": sum(x["count"] for x in s["overdue_followups"])},
        "hot_leads": {"label": "হট লিড (৬০+ স্কোর)", "value": hot},
        "negative_mood": {"label": "অসন্তুষ্ট মেসেজ", "value": mood["mood"]["negative"], "suffix": f" / {mood['messages']}"},
    }
    return {"cards": cards, "insight": weekly_insight(db, me), "scope": scope_kind(db, me)}


def by_time(db: Session, me: models.User, start: datetime, end: datetime) -> list[dict]:
    """The overview's own numbers in steps of time (day / 7 days / month), for a graph: the steps add up to the cards."""
    end = min(end, bd_now().replace(tzinfo=None, hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1))
    days = (end - start).days
    rows, at = [], start
    while at < end:
        if days <= 14:
            nxt, label = at + timedelta(days=1), at.strftime("%d/%m")
        elif days <= 100:
            nxt = min(at + timedelta(days=7), end)
            label = f"{at:%d/%m}–{nxt - timedelta(days=1):%d/%m}"
        else:
            nxt, label = datetime(at.year + at.month // 12, at.month % 12 + 1, 1), at.strftime("%m/%Y")
        nxt = min(nxt, end)
        f = funnel(db, me, at, nxt)
        rows.append({"time": label, "leads": next(s["count"] for s in f["steps"] if s["key"] == "leads"),
                     "registrations": f["programs"]["registrations"], "inbox": f["before_leads"]["inbox_conversations"]})
        at = nxt
    return rows


def views(db: Session, me: models.User) -> list[dict]:
    return [{"id": v.id, "name": v.name, "config": v.config or {}, "is_dashboard": bool(v.is_dashboard)}
            for v in db.query(models.InsightView).filter(models.InsightView.user_id == me.id)
            .order_by(models.InsightView.is_dashboard.desc(), models.InsightView.name).all()]


def save_view(db: Session, me: models.User, name: str, config: dict, is_dashboard: bool = False) -> dict:
    name = (name or "").strip()[:80]
    if is_dashboard:
        row = db.query(models.InsightView).filter(models.InsightView.user_id == me.id,
                                                  models.InsightView.is_dashboard.is_(True)).first()
        cards = [c for c in (config or {}).get("cards", []) if c in OVERVIEW_CARDS]
        config = {"cards": cards}
        name = name or "আমার ড্যাশবোর্ড"
    else:
        if not name:
            raise ValueError("একটি নাম দিন")
        row = db.query(models.InsightView).filter(models.InsightView.user_id == me.id, models.InsightView.name == name,
                                                  models.InsightView.is_dashboard.is_(False)).first()
        if row is None and db.query(models.InsightView).filter(models.InsightView.user_id == me.id).count() >= 50:
            raise ValueError("সর্বোচ্চ ৫০টি সেভ করা ফিল্টার রাখা যায়")
    text = json.dumps(config or {}, ensure_ascii=False)
    if len(text) > 8000:
        raise ValueError("ফিল্টার খুব বড়")
    if row is None:
        row = models.InsightView(user_id=me.id, name=name, config=config or {}, is_dashboard=is_dashboard)
        db.add(row)
    else:
        row.config = config or {}
        row.updated_at = bd_now()
    db.commit()
    return {"id": row.id, "name": row.name, "config": row.config, "is_dashboard": bool(row.is_dashboard)}


def delete_view(db: Session, me: models.User, view_id: int) -> bool:
    row = db.query(models.InsightView).filter(models.InsightView.id == view_id, models.InsightView.user_id == me.id).first()
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True
