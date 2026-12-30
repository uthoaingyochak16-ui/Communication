"""AI data filtering: "Dhaka-র Interested guest-দের list দাও", "গত মাসে কে কতগুলো
manual lead দিয়েছে", "Orientation 2026-এর payment pending registration" …

A request becomes a small, validated *spec*:

    {"module": "guests",
     "filters": [{"field": "stage", "op": "eq", "value": "Interested"},
                 {"field": "location", "op": "contains", "value": "Dhaka"}],
     "columns": ["name", "mobile", "stage"], "sort": "-created", "limit": 200}

The spec comes from the LLM (``spec_prompt`` → JSON) or, without an AI key,
from simple rules (``spec_from_rules``). ``run`` executes it with whitelisted
fields only, inside the same permission / group scope the normal pages use —
the AI never sees or invents a row the user could not open themselves.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from sqlalchemy import false, func, or_
from sqlalchemy.orm import Session, selectinload

from .. import models, permissions
from ..models import BD_TZ
from ..search_text import BN_DIGITS, ilike, json_text_match

MAX_ROWS = 500
DEFAULT_ROWS = 200

LIST_WORDS = ("তালিকা", "লিস্ট", "list", "table", "টেবিল", "ফিল্টার", "filter", "বের করো", "বের কর", "দেখাও", "দেখান",
              "দাও", "দিন", "show", "find", "খুঁজে", "খুজে", "যাদের", "যারা", "কারা", "sheet", "শিট", "export", "এক্সপোর্ট")

DATE_TOKENS = ("today", "yesterday", "last_7_days", "this_week", "this_month", "last_month", "last_30_days", "this_year")
DROP_STAGE_RE = re.compile(r"(?<![A-Za-z])(?:drop|dropped)(?![A-Za-z])|ড্রপ", re.I)


# ── modules ──────────────────────────────────────────────────────────────


@dataclass
class Field:
    key: str
    label: str
    kind: str = "text"  # text | number | date | bool | choice
    choices: tuple[str, ...] = ()


@dataclass
class Module:
    key: str
    label: str
    words: tuple[str, ...]
    perms: tuple[str, ...]          # any of these (legacy admins always pass)
    access: str                     # AI resource switch (Settings → AI setup)
    fields: list[Field]
    default_columns: list[str]
    route: str = ""
    runner: Optional[Callable] = None
    extra: dict = field(default_factory=dict)


def _f(key, label, kind="text", choices=()):
    return Field(key, label, kind, tuple(choices))


MODULES: dict[str, Module] = {}


def _register(module: Module):
    MODULES[module.key] = module
    return module


# ── helpers ──────────────────────────────────────────────────────────────


def _now() -> datetime:
    return datetime.now(BD_TZ).replace(tzinfo=None)


def date_range(token: str) -> tuple[Optional[datetime], Optional[datetime]]:
    """[start, end) for a relative token or an ISO date ("2026-10-01" or
    "2026-10-01..2026-10-31")."""
    today = _now().replace(hour=0, minute=0, second=0, microsecond=0)
    token = (token or "").strip().lower()
    if token == "today":
        return today, today + timedelta(days=1)
    if token == "yesterday":
        return today - timedelta(days=1), today
    if token in ("last_7_days", "this_week"):
        return today - timedelta(days=6), today + timedelta(days=1)
    if token == "last_30_days":
        return today - timedelta(days=29), today + timedelta(days=1)
    if token == "this_month":
        return today.replace(day=1), today + timedelta(days=1)
    if token == "last_month":
        first = today.replace(day=1)
        prev_last = first - timedelta(days=1)
        return prev_last.replace(day=1), first
    if token == "this_year":
        return today.replace(month=1, day=1), today + timedelta(days=1)
    parts = [p.strip() for p in token.split("..")]
    try:
        start = datetime.fromisoformat(parts[0][:10]) if parts[0] else None
        end = datetime.fromisoformat(parts[1][:10]) + timedelta(days=1) if len(parts) > 1 and parts[1] else (
            start + timedelta(days=1) if start and len(parts) == 1 else None)
        return start, end
    except ValueError:
        return None, None


def _fmt(value) -> Any:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, bool):
        return "হ্যাঁ" if value else "না"
    return value


def _apply_text(column, op: str, value: str):
    value = str(value or "").strip()
    if not value:
        return None
    if op == "eq":
        return func.lower(column) == value.lower()
    return ilike(column, value)


# A smart free-text filter may contain several related spellings joined by |.
# It is deliberately bounded: an AI response can broaden a search, but never
# turn a request into an unbounded collection of database predicates.
def _smart_terms(value: object) -> list[str]:
    raw = str(value or "")
    terms = [part.strip() for part in re.split(r"[|\n]+", raw) if part.strip()]
    lowered = raw.lower()
    # Common health phrasing is entered inconsistently across forms.  These
    # variants make the requested “headache / migraine” example useful even
    # when the original profile wording was different.
    if any(word in lowered for word in ("migraine", "headache", "মাইগ্রেন", "মাথাব্যথা", "মাথা ব্যথা")):
        terms.extend(["migraine", "headache", "head pain", "মাইগ্রেন", "মাথাব্যথা", "মাথা ব্যথা"])
    return list(dict.fromkeys(terms))[:12]


def _guest_smart_match(db: Session, terms: list[str]):
    """Match a guest's profile and the data collected around that profile.

    Registration answers, manual leads and follow-up notes are all part of a
    guest's usable profile history.  Each term is an alternative (OR), while
    separate filters in the request remain combined (AND).
    """
    conditions = []
    for term in terms:
        conditions.extend((
            ilike(models.Customer.full_name, term),
            ilike(models.Customer.location, term),
            ilike(models.Customer.profession, term),
            ilike(models.Customer.email, term),
            json_text_match(models.Customer.extra_data, term),
            models.Customer.id.in_(db.query(models.Registration.customer_id).filter(json_text_match(models.Registration.data, term))),
            models.Customer.id.in_(db.query(models.Task.customer_id).filter(json_text_match(models.Task.manual_lead_data, term))),
            models.Customer.id.in_(db.query(models.CustomerFollowUp.customer_id).filter(ilike(models.CustomerFollowUp.note, term))),
        ))
    return or_(*conditions) if conditions else None


def _apply_date(column, value):
    start, end = date_range(str(value))
    conds = []
    if start is not None:
        conds.append(column >= start)
    if end is not None:
        conds.append(column < end)
    return conds


def _apply_number(column, op: str, value):
    try:
        number = float(str(value).translate(BN_DIGITS))
    except (TypeError, ValueError):
        return None
    return {"gte": column >= number, "lte": column <= number, "gt": column > number, "lt": column < number}.get(op, column == number)


def _bool(value) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes", "হ্যাঁ", "y")


def _user_ids_named(db: Session, name: str):
    return db.query(models.User.id).filter(ilike(models.User.name, name))


def _project_ids_named(db: Session, name: str):
    return db.query(models.Project.id).filter(ilike(models.Project.name, name))


# ── runners (every one stays inside the user's permission scope) ─────────


def _run_guests(db: Session, user, spec: dict) -> tuple[list, int, list[str]]:
    q = db.query(models.Customer)
    scope = permissions.customer_scope_clause(db, user)
    if scope is not None:
        q = q.filter(scope)
    for flt in spec["filters"]:
        key, op, value = flt["field"], flt["op"], flt["value"]
        cond = None
        if key == "name":
            cond = _apply_text(models.Customer.full_name, op, value)
        elif key == "mobile":
            digits = re.sub(r"\D", "", str(value).translate(BN_DIGITS)).lstrip("0")
            cond = models.Customer.mobile_key.like(f"%{digits}%") if digits else None
        elif key == "email":
            cond = _apply_text(models.Customer.email, op, value)
        elif key == "location":
            cond = _apply_text(models.Customer.location, op, value)
        elif key == "profession":
            cond = _apply_text(models.Customer.profession, op, value)
        elif key == "stage":
            cond = func.lower(models.Customer.stage) == str(value).lower()
        elif key == "age":
            cond = _apply_number(models.Customer.age, op, value)
        elif key == "created":
            for c in _apply_date(models.Customer.created_at, value):
                q = q.filter(c)
        elif key == "any":
            cond = _guest_smart_match(db, _smart_terms(value))
        if cond is not None:
            q = q.filter(cond)
    total = q.count()
    order = models.Customer.full_name.asc() if spec["sort"] == "name" else models.Customer.created_at.desc()
    rows = q.order_by(order).limit(spec["limit"]).all()
    columns = spec["columns"]
    getters = {
        "name": lambda c: c.full_name, "mobile": lambda c: c.mobile, "email": lambda c: c.email,
        "location": lambda c: c.location, "profession": lambda c: c.profession, "age": lambda c: c.age,
        "stage": lambda c: c.stage, "created": lambda c: c.created_at,
    }
    return [[_fmt(getters[c](r)) for c in columns] for r in rows], total, [r.id for r in rows]


def _task_base(db: Session, user, manual_only: bool):
    from ..routers.tasks import _is_manual_entry, _visible_tasks_query

    q = _visible_tasks_query(db, user)
    if manual_only:
        q = q.filter(models.Task.followup_id.is_(None), _is_manual_entry())
    return q


def _run_tasks(db: Session, user, spec: dict, manual_only: bool = False) -> tuple[list, int, list]:
    from ..routers.tasks import _tab_filter

    q = _task_base(db, user, manual_only)
    for flt in spec["filters"]:
        key, op, value = flt["field"], flt["op"], flt["value"]
        cond = None
        if key == "status":
            v = str(value).lower()
            if v in ("unassigned", "pending", "completed", "followups"):
                cond = _tab_filter(v)
        elif key == "stage":
            cond = func.lower(models.Task.stage) == str(value).lower()
        elif key == "assigned_to":
            cond = models.Task.assigned_to.in_(_user_ids_named(db, str(value)))
        elif key == "entered_by":
            cond = models.Task.created_by.in_(_user_ids_named(db, str(value)))
        elif key == "program":
            cond = models.Task.project_id.in_(_project_ids_named(db, str(value)))
        elif key == "guest":
            cond = or_(ilike(models.Task.title, str(value)),
                       models.Task.customer_id.in_(db.query(models.Customer.id).filter(ilike(models.Customer.full_name, str(value)))),
                       json_text_match(models.Task.manual_lead_data, str(value)))
        elif key == "created":
            for c in _apply_date(models.Task.created_at, value):
                q = q.filter(c)
        elif key == "completed":
            for c in _apply_date(models.Task.completed_at, value):
                q = q.filter(c)
        elif key == "important":
            cond = models.Task.is_most_important.is_(_bool(value))
        if cond is not None:
            q = q.filter(cond)
    total = q.count()
    rows = (q.options(selectinload(models.Task.customer), selectinload(models.Task.assignee),
                      selectinload(models.Task.creator), selectinload(models.Task.project))
            .order_by(models.Task.created_at.desc()).limit(spec["limit"]).all())
    columns = spec["columns"]

    def data(t, *keys):
        d = t.manual_lead_data or {}
        for k in keys:
            if d.get(k):
                return d[k]
        return ""

    getters = {
        "guest": lambda t: (t.customer.full_name if t.customer else "") or data(t, "full_name") or t.title,
        "mobile": lambda t: (t.customer.mobile if t.customer else "") or data(t, "mobile"),
        "program": lambda t: t.project.name if t.project else ("হাতে এন্ট্রি" if t.manual_lead_data else ""),
        "status": lambda t: "সম্পন্ন" if t.status == "completed" else ("এসাইন হয়নি" if not t.assigned_to else "বাকি"),
        "stage": lambda t: t.stage,
        "assigned_to": lambda t: t.assignee.name if t.assignee else "",
        "entered_by": lambda t: t.creator.name if t.creator else "",
        "created": lambda t: t.created_at,
        "completed": lambda t: t.completed_at,
        "location": lambda t: (t.customer.location if t.customer else "") or data(t, "location"),
        "profession": lambda t: (t.customer.profession if t.customer else "") or data(t, "profession"),
    }
    return [[_fmt(getters[c](r)) for c in columns] for r in rows], total, [r.id for r in rows]


def _run_manual(db, user, spec):
    return _run_tasks(db, user, spec, manual_only=True)


def _run_registrations(db: Session, user, spec: dict) -> tuple[list, int, list]:
    q = db.query(models.Registration).join(models.Project, models.Project.id == models.Registration.project_id)
    q = permissions.scope_projects(q, db, user)
    want_payment = None
    for flt in spec["filters"]:
        key, op, value = flt["field"], flt["op"], flt["value"]
        cond = None
        if key == "program":
            cond = ilike(models.Project.name, str(value))
        elif key in ("name", "any"):
            cond = json_text_match(models.Registration.data, str(value))
        elif key == "mobile":
            digits = re.sub(r"\D", "", str(value).translate(BN_DIGITS)).lstrip("0")
            cond = models.Registration.mobile_key.like(f"%{digits}%") if digits else None
        elif key == "complete":
            cond = models.Registration.complete.is_(_bool(value))
        elif key == "payment":
            want_payment = str(value).lower()
        elif key == "entered_by":
            cond = models.Registration.entered_by.in_(_user_ids_named(db, str(value)))
        elif key == "created":
            for c in _apply_date(models.Registration.created_at, value):
                q = q.filter(c)
        if cond is not None:
            q = q.filter(cond)
    if want_payment:
        latest = db.query(models.Payment.registration_id).filter(func.lower(models.Payment.status) == want_payment)
        q = q.filter(models.Registration.id.in_(latest))
    total = q.count()
    rows = q.options(selectinload(models.Registration.project)).order_by(models.Registration.created_at.desc()).limit(spec["limit"]).all()
    pays = {}
    if rows:
        for pay in db.query(models.Payment).filter(models.Payment.registration_id.in_([r.id for r in rows])).order_by(models.Payment.id).all():
            pays[pay.registration_id] = pay.status
    users = {u.id: u.name for u in db.query(models.User.id, models.User.name).filter(
        models.User.id.in_({r.entered_by for r in rows if r.entered_by})).all()} if rows else {}
    getters = {
        "reg_id": lambda r: r.reg_id, "program": lambda r: r.project.name if r.project else "",
        "name": lambda r: (r.data or {}).get("full_name") or (r.data or {}).get("name") or "",
        "mobile": lambda r: (r.data or {}).get("mobile") or "", "email": lambda r: (r.data or {}).get("email") or "",
        "payment": lambda r: pays.get(r.id, ""), "complete": lambda r: r.complete,
        "entered_by": lambda r: users.get(r.entered_by, ""), "created": lambda r: r.created_at,
    }
    return [[_fmt(getters[c](r)) for c in spec["columns"]] for r in rows], total, [r.id for r in rows]


def _run_followups(db: Session, user, spec: dict) -> tuple[list, int, list]:
    q = db.query(models.CustomerFollowUp).join(models.Customer)
    scope = permissions.customer_scope_clause(db, user)
    if scope is not None:
        q = q.filter(scope)
    if not permissions.sees_all_tasks(db, user):
        q = q.filter(models.CustomerFollowUp.assigned_to == user.id)
    for flt in spec["filters"]:
        key, op, value = flt["field"], flt["op"], flt["value"]
        cond = None
        if key == "guest":
            cond = ilike(models.Customer.full_name, str(value))
        elif key == "stage":
            cond = func.lower(models.CustomerFollowUp.stage) == str(value).lower()
        elif key == "assigned_to":
            cond = models.CustomerFollowUp.assigned_to.in_(_user_ids_named(db, str(value)))
        elif key == "completed":
            cond = models.CustomerFollowUp.completed.is_(_bool(value))
        elif key == "scheduled":
            for c in _apply_date(models.CustomerFollowUp.scheduled_at, value):
                q = q.filter(c)
        if cond is not None:
            q = q.filter(cond)
    total = q.count()
    rows = (q.options(selectinload(models.CustomerFollowUp.customer), selectinload(models.CustomerFollowUp.assignee))
            .order_by(models.CustomerFollowUp.scheduled_at.desc()).limit(spec["limit"]).all())
    getters = {
        "guest": lambda f: f.customer.full_name if f.customer else "", "mobile": lambda f: f.customer.mobile if f.customer else "",
        "stage": lambda f: f.stage, "scheduled": lambda f: f.scheduled_at, "completed": lambda f: f.completed,
        "assigned_to": lambda f: f.assignee.name if f.assignee else "", "note": lambda f: f.note,
    }
    return [[_fmt(getters[c](r)) for c in spec["columns"]] for r in rows], total, [r.id for r in rows]


def _run_reports(db: Session, user, spec: dict) -> tuple[list, int, list]:
    q = db.query(models.DailyReport)
    if not user.is_super_admin:
        if permissions.has_perm(db, user, "reports.feedback"):
            groups = permissions.managed_group_ids(db, user, "reports.feedback") or set()
            q = q.filter(or_(models.DailyReport.group_id.in_(groups) if groups else false(),
                             models.DailyReport.executive_id == user.id))
        else:
            q = q.filter(models.DailyReport.executive_id == user.id)
    for flt in spec["filters"]:
        key, op, value = flt["field"], flt["op"], flt["value"]
        cond = None
        if key == "communicator":
            cond = models.DailyReport.executive_id.in_(_user_ids_named(db, str(value)))
        elif key == "center":
            cond = ilike(models.DailyReport.center, str(value))
        elif key == "purpose":
            cond = or_(ilike(models.DailyReport.purpose, str(value)), ilike(models.DailyReport.specific_program, str(value)))
        elif key == "date":
            for c in _apply_date(models.DailyReport.report_date, value):
                q = q.filter(c)
        if cond is not None:
            q = q.filter(cond)
    total = q.count()
    rows = q.options(selectinload(models.DailyReport.executive)).order_by(models.DailyReport.report_date.desc()).limit(spec["limit"]).all()
    getters = {
        "communicator": lambda r: r.executive.name if r.executive else "", "date": lambda r: r.report_date,
        "center": lambda r: r.center, "purpose": lambda r: r.purpose, "program": lambda r: r.specific_program,
        "feedback": lambda r: r.admin_feedback,
    }
    return [[_fmt(getters[c](r)) for c in spec["columns"]] for r in rows], total, [r.id for r in rows]


def _run_programs(db: Session, user, spec: dict) -> tuple[list, int, list]:
    from ..routers.projects import is_running

    q = permissions.scope_projects(db.query(models.Project), db, user)
    running_filter = None
    for flt in spec["filters"]:
        key, op, value = flt["field"], flt["op"], flt["value"]
        if key == "name":
            q = q.filter(ilike(models.Project.name, str(value)))
        elif key == "published":
            q = q.filter(models.Project.published.is_(_bool(value)))
        elif key == "running":
            running_filter = _bool(value)
        elif key == "event_date":
            for c in _apply_date(models.Project.event_date, value):
                q = q.filter(c)
    rows = q.order_by(models.Project.created_at.desc()).all()
    if running_filter is not None:
        rows = [p for p in rows if is_running(p) == running_filter]
    total = len(rows)
    rows = rows[:spec["limit"]]
    getters = {
        "name": lambda p: p.name, "published": lambda p: p.published, "running": lambda p: is_running(p),
        "published_at": lambda p: p.published_at, "event_date": lambda p: p.event_date,
        "registrations": lambda p: int(p.registration_total or 0), "place": lambda p: p.place,
    }
    return [[_fmt(getters[c](r)) for c in spec["columns"]] for r in rows], total, [r.id for r in rows]


def _run_users(db: Session, user, spec: dict) -> tuple[list, int, list]:
    q = db.query(models.User).filter(models.User.is_active.is_(True))
    for flt in spec["filters"]:
        key, value = flt["field"], flt["value"]
        if key == "name":
            q = q.filter(ilike(models.User.name, str(value)))
        elif key == "designation":
            q = q.filter(ilike(models.User.designation, str(value)))
        elif key == "center":
            q = q.filter(ilike(models.User.center, str(value)))
        elif key == "group":
            q = q.filter(models.User.id.in_(
                db.query(models.GroupMember.user_id).join(models.Group, models.Group.id == models.GroupMember.group_id)
                .filter(ilike(models.Group.name, str(value)))))
    total = q.count()
    rows = q.order_by(models.User.name).limit(spec["limit"]).all()
    contacts = user.is_super_admin or permissions.has_perm(db, user, "users.view_contacts")
    getters = {
        "name": lambda u: u.name, "designation": lambda u: u.designation, "center": lambda u: u.center,
        "mobile": lambda u: u.phone if contacts else "—", "email": lambda u: u.email if contacts else "—",
    }
    return [[_fmt(getters[c](r)) for c in spec["columns"]] for r in rows], total, [r.id for r in rows]


_register(Module(
    "guests", "অতিথি", ("guest", "গেস্ট", "অতিথি", "customer", "গ্রাহক", "profile", "প্রোফাইল"),
    ("guests.view",), "guests",
    [_f("name", "নাম"), _f("mobile", "মোবাইল"), _f("email", "ইমেইল"), _f("location", "এলাকা"), _f("profession", "পেশা"),
     _f("age", "বয়স", "number"), _f("stage", "স্টেজ", "choice"), _f("created", "যোগ হওয়ার তারিখ", "date"), _f("any", "স্মার্ট প্রোফাইল খোঁজ")],
    ["name", "mobile", "location", "profession", "age", "stage"], "/admin/customers", _run_guests))
_register(Module(
    "tasks", "করণীয় / লিড", ("task", "টাস্ক", "করণীয়", "লিড", "lead", "কাজ"),
    ("tasks.view", "tasks.manual_entry"), "tasks",
    [_f("status", "অবস্থা", "choice", ("unassigned", "pending", "followups", "completed")), _f("stage", "স্টেজ", "choice"),
     _f("assigned_to", "বাণীবাহক"), _f("entered_by", "এন্ট্রি করেছেন"), _f("program", "প্রোগ্রাম"), _f("guest", "অতিথি"),
     _f("location", "এলাকা"), _f("profession", "পেশা"),
     _f("created", "তৈরির তারিখ", "date"), _f("completed", "সম্পন্নের তারিখ", "date"), _f("important", "গুরুত্বপূর্ণ", "bool")],
    ["guest", "mobile", "program", "status", "stage", "assigned_to", "created"], "/admin/tasks", _run_tasks))
_register(Module(
    "manual_entries", "হাতে এন্ট্রি (ম্যানুয়াল লিড)", ("manual", "ম্যানুয়াল", "হাতে এন্ট্রি", "হাতে লিড", "ডেটা এন্ট্রি", "data entry", "ইউজার এন্ট্রি"),
    ("tasks.view", "tasks.manual_entry"), "tasks",
    [_f("entered_by", "এন্ট্রি করেছেন"), _f("assigned_to", "বাণীবাহক"), _f("status", "অবস্থা", "choice", ("unassigned", "pending", "completed")),
     _f("stage", "স্টেজ", "choice"), _f("guest", "অতিথি"), _f("location", "এলাকা"), _f("profession", "পেশা"),
     _f("created", "এন্ট্রির তারিখ", "date")],
    ["guest", "mobile", "location", "entered_by", "assigned_to", "status", "created"], "/admin/tasks?tab=data_entries", _run_manual))
_register(Module(
    "registrations", "রেজিস্ট্রেশন", ("registration", "রেজিস্ট্রেশন", "নিবন্ধন", "registered", "payment", "পেমেন্ট"),
    ("events.registrations",), "registrations",
    [_f("program", "প্রোগ্রাম"), _f("name", "নাম"), _f("mobile", "মোবাইল"), _f("payment", "পেমেন্ট", "choice", ("success", "pending", "failed", "cancelled")),
     _f("complete", "সম্পূর্ণ", "bool"), _f("entered_by", "শেয়ার লিংক / এন্ট্রি"), _f("created", "রেজিস্ট্রেশনের তারিখ", "date"), _f("any", "যেকোনো তথ্য")],
    ["reg_id", "program", "name", "mobile", "payment", "created"], "/admin/events", _run_registrations))
_register(Module(
    "followups", "ফলোআপ", ("followup", "follow-up", "follow up", "ফলোআপ", "ফলো-আপ"),
    ("followups.view",), "tasks",
    [_f("guest", "অতিথি"), _f("stage", "স্টেজ", "choice"), _f("assigned_to", "বাণীবাহক"), _f("completed", "সম্পন্ন", "bool"),
     _f("scheduled", "ফলোআপের তারিখ", "date")],
    ["guest", "mobile", "stage", "scheduled", "completed", "assigned_to"], "/admin/followups", _run_followups))
_register(Module(
    "reports", "দৈনিক রিপোর্ট", ("report", "রিপোর্ট", "প্রতিবেদন"),
    ("reports.view", "reports.feedback"), "reports",
    [_f("communicator", "বাণীবাহক"), _f("center", "সেন্টার"), _f("purpose", "উদ্দেশ্য / প্রোগ্রাম"), _f("date", "রিপোর্টের তারিখ", "date")],
    ["communicator", "date", "center", "purpose", "program"], "/admin/reports", _run_reports))
_register(Module(
    "programs", "প্রোগ্রাম", ("program", "প্রোগ্রাম", "event", "ইভেন্ট", "অনুষ্ঠান"),
    ("events.view", "events.create"), "events",
    [_f("name", "নাম"), _f("published", "প্রকাশিত", "bool"), _f("running", "চলমান", "bool"), _f("event_date", "প্রোগ্রামের তারিখ", "date")],
    ["name", "published", "running", "published_at", "event_date", "registrations"], "/admin/events", _run_programs))
_register(Module(
    "users", "ইউজার", ("user", "ইউজার", "staff", "স্টাফ", "communicator list", "বাণীবাহকদের তালিকা", "member", "সদস্য"),
    ("user_list.view",), "communicators",
    [_f("name", "নাম"), _f("designation", "পদবী"), _f("center", "সেন্টার"), _f("group", "গ্রুপ")],
    ["name", "designation", "center", "mobile"], "/admin/users", _run_users))

COLUMN_LABELS = {
    "name": "নাম", "mobile": "মোবাইল", "email": "ইমেইল", "location": "এলাকা", "profession": "পেশা", "age": "বয়স",
    "stage": "স্টেজ", "created": "তারিখ", "guest": "অতিথি", "program": "প্রোগ্রাম", "status": "অবস্থা",
    "assigned_to": "বাণীবাহক", "entered_by": "এন্ট্রি করেছেন", "completed": "সম্পন্ন", "reg_id": "রেজিস্ট্রেশন আইডি",
    "payment": "পেমেন্ট", "complete": "সম্পূর্ণ", "scheduled": "ফলোআপের তারিখ", "note": "নোট", "communicator": "বাণীবাহক",
    "date": "তারিখ", "center": "সেন্টার", "purpose": "উদ্দেশ্য", "feedback": "মতামত", "published": "প্রকাশিত",
    "running": "চলমান", "published_at": "প্রকাশের তারিখ", "event_date": "প্রোগ্রামের তারিখ", "registrations": "রেজিস্ট্রেশন",
    "place": "স্থান", "designation": "পদবী", "important": "গুরুত্বপূর্ণ",
}

# columns each module can show (filters + display-only extras)
MODULE_COLUMNS = {
    "guests": ["name", "mobile", "email", "location", "profession", "age", "stage", "created"],
    "tasks": ["guest", "mobile", "program", "status", "stage", "assigned_to", "entered_by", "location", "profession", "created", "completed"],
    "manual_entries": ["guest", "mobile", "program", "status", "stage", "assigned_to", "entered_by", "location", "profession", "created", "completed"],
    "registrations": ["reg_id", "program", "name", "mobile", "email", "payment", "complete", "entered_by", "created"],
    "followups": ["guest", "mobile", "stage", "scheduled", "completed", "assigned_to", "note"],
    "reports": ["communicator", "date", "center", "purpose", "program", "feedback"],
    "programs": ["name", "published", "running", "published_at", "event_date", "registrations", "place"],
    "users": ["name", "designation", "center", "mobile", "email"],
}

OPS = {"eq", "contains", "gte", "lte", "gt", "lt", "in"}

VALUE_LABELS = {
    "today": "আজ", "yesterday": "গতকাল", "last_7_days": "গত ৭ দিন", "this_week": "গত ৭ দিন", "last_30_days": "গত ৩০ দিন",
    "this_month": "এই মাস", "last_month": "গত মাস", "this_year": "এই বছর", "true": "হ্যাঁ", "false": "না",
    "pending": "বাকি", "completed": "সম্পন্ন", "unassigned": "এসাইন হয়নি", "followups": "ফলোআপ",
    "success": "পরিশোধিত", "failed": "ব্যর্থ", "cancelled": "বাতিল",
}


def allowed_modules(db: Session, user, access: dict[str, bool]) -> list[Module]:
    perms = permissions.get_effective_permissions(db, user)
    out = []
    for module in MODULES.values():
        has = user.is_super_admin or permissions.is_legacy_admin(user) or bool(set(module.perms) & perms)
        if has and access.get(module.access, True):
            out.append(module)
    return out


def validate(spec: dict, modules: list[Module]) -> Optional[dict]:
    """A clean spec, or None when the module is unknown / not allowed."""
    if not isinstance(spec, dict):
        return None
    by_key = {m.key: m for m in modules}
    module = by_key.get(str(spec.get("module") or ""))
    if module is None:
        return None
    field_keys = {f.key for f in module.fields}
    filters = []
    for raw in spec.get("filters") or []:
        if not isinstance(raw, dict):
            continue
        key = str(raw.get("field") or "")
        op = str(raw.get("op") or "eq").lower()
        value = raw.get("value")
        if key not in field_keys or value in (None, "", []):
            continue
        if op not in OPS:
            op = "contains"
        if isinstance(value, list):
            value = value[0]
        filters.append({"field": key, "op": op, "value": str(value)[:200]})
    possible = MODULE_COLUMNS[module.key]
    columns = [c for c in (spec.get("columns") or []) if c in possible] or list(module.default_columns)
    try:
        limit = max(1, min(MAX_ROWS, int(spec.get("limit") or DEFAULT_ROWS)))
    except (TypeError, ValueError):
        limit = DEFAULT_ROWS
    return {"module": module.key, "filters": filters, "columns": columns, "sort": str(spec.get("sort") or ""), "limit": limit}


def run(db: Session, user, spec: dict) -> dict:
    """Execute a validated spec → a chat table block."""
    module = MODULES[spec["module"]]
    rows, total, _ids = module.runner(db, user, spec)
    labels = [COLUMN_LABELS.get(c, c) for c in spec["columns"]]
    described = ", ".join(
        f"{next((f.label for f in module.fields if f.key == x['field']), x['field'])}: {VALUE_LABELS.get(str(x['value']).lower(), x['value'])}"
        for x in spec["filters"]
    )
    title = module.label + (f" — {described}" if described else "")
    suffix = f" (প্রথম {len(rows)}টি, মোট {total})" if total > len(rows) else f" ({total}টি)"
    return {
        "type": "table", "title": title + suffix, "columns": labels, "rows": rows, "total": total,
        "editable": True, "module": module.key, "spec": spec, "route": module.route,
    }


# ── turning a request into a spec ─────────────────────────────────────────


def wants_filtered_list(message: str) -> bool:
    text = message.lower()
    return any(w in text for w in LIST_WORDS)


def is_drop_stage_request(message: str) -> bool:
    return bool(DROP_STAGE_RE.search(message or ""))


def spec_prompt(modules: list[Module], stage_names: list[str], message: str) -> str:
    lines = []
    for m in modules:
        fields = "; ".join(
            f"{f.key} ({f.label}, {f.kind}{': ' + '/'.join(f.choices) if f.choices else ''})" for f in m.fields
        )
        lines.append(f'- "{m.key}" = {m.label}. filters: {fields}. columns: {", ".join(MODULE_COLUMNS[m.key])}')
    today = _now().strftime("%Y-%m-%d")
    return (
        "You turn a CRM user's request into ONE JSON object (no prose, no markdown) that filters a list.\n"
        f"Today (Dhaka) is {today}. Allowed modules:\n" + "\n".join(lines) + "\n\n"
        f"Known guest stages: {', '.join(stage_names) or '—'}.\n"
        "Format: {\"module\": \"<key>\", \"filters\": [{\"field\": \"<key>\", \"op\": \"eq|contains|gte|lte\", \"value\": \"...\"}], "
        "\"columns\": [\"...\"], \"limit\": 200}\n"
        f"Date fields take one of: {', '.join(DATE_TOKENS)}, an ISO date (2026-10-01) or a range (2026-10-01..2026-10-31).\n"
        "For guests, the `any` field is a smart profile search across profile fields, registrations, manual leads and follow-up notes. "
        "When a request describes a concept (symptoms, needs, interests), use `any` and join useful Bangla/English synonyms with `|`; those terms are alternatives, not separate required filters. "
        "Natural-language rules: infer the module from ordinary wording; a request about people/guests/profiles or phrased as 'those who / যারা / যাদের / কারা' normally means `guests`. "
        "Extract EVERY independent condition stated by the user (for example stage, place, age, date and a profile concept) into separate filters. "
        "For an unstructured profile concept, never put the whole sentence in `any`: reduce it to short search terms and common variants joined with `|`. "
        "Do not require the user to know field names or keyword syntax. "
        "Bool fields take true/false. Use only fields listed for the chosen module. If nothing fits, return {\"module\": \"\"}.\n\n"
        f"Request: {message}"
    )


def parse_llm_spec(text: str) -> Optional[dict]:
    if not text:
        return None
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except ValueError:
        return None


DATE_WORDS = (
    (("আজকের", "আজ ", "আজকে", "today"), "today"),
    (("গতকাল", "গতকালের", "yesterday", "আগের দিন"), "yesterday"),
    (("এই সপ্তাহ", "গত ৭ দিন", "গত সাত দিন", "this week", "last 7 days", "last week", "সপ্তাহের"), "last_7_days"),
    (("গত মাস", "last month"), "last_month"),
    (("এই মাস", "চলতি মাস", "this month", "মাসের"), "this_month"),
    (("গত ৩০ দিন", "last 30 days"), "last_30_days"),
    (("এই বছর", "this year", "বছরের"), "this_year"),
)


def spec_from_rules(db: Session, user, modules: list[Module], message: str, stage_names: list[str]) -> Optional[dict]:
    """No AI key: module words, stage names, dates, program / people names."""
    text = f" {message.lower()} "
    chosen = None
    best = 0
    for m in modules:
        hits = sum(2 if len(w) > 5 else 1 for w in m.words if w in text)
        if hits > best:
            chosen, best = m, hits
    if chosen is None and any(
        term in text for term in ("migraine", "headache", "মাইগ্রেন", "মাথাব্যথা", "মাথা ব্যথা")
    ):
        chosen = next((module for module in modules if module.key == "guests"), None)
    if chosen is None and is_drop_stage_request(message):
        chosen = next((module for module in modules if module.key == "guests"), None)
    if chosen is None:
        return None
    filters: list[dict] = []
    field_keys = {f.key for f in chosen.fields}
    for stage in stage_names:
        if stage and stage.lower() in text and "stage" in field_keys:
            filters.append({"field": "stage", "op": "eq", "value": stage})
            break
    if "stage" in field_keys and not any(item["field"] == "stage" for item in filters) and is_drop_stage_request(message):
        dropped = next((stage for stage in stage_names if stage.lower() == "dropped"), None)
        if dropped:
            filters.append({"field": "stage", "op": "eq", "value": dropped})
    date_field = next((f.key for f in chosen.fields if f.kind == "date"), None)
    if date_field:
        for words, token in DATE_WORDS:
            if any(w in text for w in words):
                filters.append({"field": date_field, "op": "eq", "value": token})
                break
    if "status" in field_keys:
        if any(w in text for w in ("pending", "বাকি")):
            filters.append({"field": "status", "op": "eq", "value": "pending"})
        elif any(w in text for w in ("completed", "সম্পন্ন")):
            filters.append({"field": "status", "op": "eq", "value": "completed"})
        elif any(w in text for w in ("unassigned", "এসাইন হয়নি", "নতুন লিড", "new lead")):
            filters.append({"field": "status", "op": "eq", "value": "unassigned"})
    if "payment" in field_keys:
        for word, status in (("pending", "pending"), ("বাকি", "pending"), ("success", "success"), ("পরিশোধ", "success"), ("failed", "failed")):
            if word in text:
                filters.append({"field": "payment", "op": "eq", "value": status})
                break
    if "running" in field_keys and any(w in text for w in ("চলমান", "running", "চলছে")):
        filters.append({"field": "running", "op": "eq", "value": "true"})
    if chosen.key == "guests" and "any" in field_keys:
        health_terms = _smart_terms(message)
        if len(health_terms) > 1 and any(term in message.lower() for term in ("migraine", "headache", "মাইগ্রেন", "মাথাব্যথা", "মাথা ব্যথা")):
            filters.append({"field": "any", "op": "contains", "value": "|".join(health_terms)})
    if "program" in field_keys:
        for (name,) in permissions.scope_projects(db.query(models.Project.name), db, user).all():
            if name and name.lower() in text:
                filters.append({"field": "program", "op": "contains", "value": name})
                break
    person_field = "entered_by" if "entered_by" in field_keys and any(w in text for w in ("এন্ট্রি", "entered", "দিয়েছেন", "দিয়েছে")) else (
        "assigned_to" if "assigned_to" in field_keys else ("communicator" if "communicator" in field_keys else None))
    if person_field:
        for (name,) in db.query(models.User.name).filter(models.User.is_active.is_(True)).limit(2000).all():
            if name and len(name) >= 3 and name.lower() in text:
                filters.append({"field": person_field, "op": "contains", "value": name})
                break
    loc = re.search(r"(?:এলাকা|location|থেকে আসা|ঠিকানা)\s*[:：]?\s*([\wঀ-৿]+)", message, re.I)
    if loc and "location" in field_keys:
        filters.append({"field": "location", "op": "contains", "value": loc.group(1)})
    return {"module": chosen.key, "filters": filters, "columns": [], "limit": DEFAULT_ROWS}
