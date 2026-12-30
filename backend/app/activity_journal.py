"""দৈনিক পরিবর্তন — the day-by-day record of what changed in the software, for people and for the AI agents.

Layer 1  journal   `activity_events`: one row per change (create / update / delete) of the things that matter (guest,
                   to-do, lead, program, report, user, group, setting, knowledge …). Written automatically by a
                   SQLAlchemy `after_flush` hook, so no router has to remember it. Only WHAT / WHO / WHICH FIELDS — never a
                   value, never a phone number or a message text. Who: the signed-in person (auth.get_current_user puts
                   them on the session); nobody = the system / AI.
Layer 2  digest    `daily_digests`: when a day is over, one summary row per day (counts per group, the foundation's
                   numbers, software updates). Kept for ever; AI reads this instead of scanning big tables.
Layer 3  archive   journal rows older than `activity_keep_days` (default 90) move to `activity_events_archive` — moved,
                   never deleted. Digests stay in place.
Versions `app_releases`: at start-up the app's code fingerprint is compared with the last one; a new version is saved
                   with the list of changed files (and shows in that day's digest).

Who sees what (the app's rule, per group): Super Admin everything; a group admin their own group(s) + global;
everyone else only their own changes. The foundation-wide numbers are Super Admin only.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import event, func, inspect as sa_inspect, insert, select, delete, or_, and_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models
from .config import settings
from .models import bd_now

log = logging.getLogger(__name__)

KEEP_SETTING = "activity_keep_days"
KEEP_DEFAULT, KEEP_MIN, KEEP_MAX = 90, 30, 3650
BACKFILL_DAYS = 7  # a missing digest of the last 7 finished days is built by the job
ARCHIVE_BATCH = 2000

# model class name -> (kind, Bangla label, the attribute that holds its group, person only)
# "person only": changes the system makes by itself (seeding, refresh, internal state) are not journal entries.
TRACKED: dict[str, tuple[str, str, Optional[str], bool]] = {
    "Customer": ("guest", "অতিথি", None, False),
    "Task": ("task", "করণীয়", "group_id", False),
    "CustomerFollowUp": ("followup", "ফলোআপ", None, False),
    "SocialLead": ("lead", "সোশ্যাল লিড", None, False),
    "Registration": ("registration", "রেজিস্ট্রেশন", None, False),
    "Payment": ("payment", "পেমেন্ট", None, False),
    "Project": ("program", "প্রোগ্রাম", "group_id", False),
    "DailyReport": ("report", "দৈনিক রিপোর্ট", "group_id", False),
    "User": ("user", "ইউজার", None, False),
    "Group": ("group", "গ্রুপ", "id", False),
    "GroupMember": ("member", "গ্রুপ সদস্য", "group_id", False),
    "BroadcastMessage": ("notice", "নোটিশ", None, False),
    "Role": ("role", "রোল / অনুমতি", None, True),
    "AppSetting": ("setting", "সেটিং", None, True),
    "SocialQA": ("knowledge", "নলেজ প্রশ্নোত্তর", None, True),
    "KnowledgeSheetRow": ("sheet_row", "নলেজ শিটের সারি", None, True),
    "AiLesson": ("ai_lesson", "AI নির্দেশ / নিয়ম / স্কিল", None, True),
}
KIND_LABEL = {kind: label for kind, label, _g, _p in TRACKED.values()}
KIND_LABEL["release"] = "সফটওয়্যার আপডেট"
ACTION_LABEL = {"create": "নতুন", "update": "বদল", "delete": "মোছা"}
# a name is kept only for things that are not a guest's personal data
LABEL_ATTR = {"Project": "name", "Group": "name", "User": "name", "Role": "name", "AppSetting": "key",
              "SocialQA": "question", "AiLesson": "title"}
SKIP_FIELDS = {"updated_at", "created_at", "updated_by", "hit_count", "index_status", "index_error", "version",
               "last_inbound_at", "last_message_at", "position"}
NUMBER_LABELS = {
    "new_guests": "নতুন অতিথি", "new_conversations": "নতুন কথোপকথন", "messages_in": "অতিথির মেসেজ",
    "messages_out": "পাঠানো উত্তর", "ai_replies": "AI-এর উত্তর", "new_leads": "নতুন লিড",
    "tasks_created": "নতুন করণীয়", "tasks_completed": "সম্পন্ন করণীয়", "followups_done": "সম্পন্ন ফলোআপ",
    "registrations": "নতুন রেজিস্ট্রেশন", "payments_success": "সফল পেমেন্ট", "reports": "জমা পড়া রিপোর্ট",
    "reports_auto": "স্বয়ংক্রিয় জমা (রাত ১২টা)", "absent": "অনুপস্থিত",
    "calls": "কল", "ai_unanswered": "AI উত্তর দিতে পারেনি", "team_messages": "টিম চ্যাট মেসেজ",
    "notices": "নোটিশ", "new_users": "নতুন ইউজার",
}
GROUP_NUMBER_KEYS = ("tasks_created", "tasks_completed", "reports", "absent")
# global (no group) changes a group admin does NOT see: system settings and roles are the Super Admin's business
SUPER_ONLY_KINDS = ("setting", "role")

_ready: Optional[bool] = None  # the journal table exists (checked once per process)


# ── Layer 1: the journal ──────────────────────────────────────────────────────────────────────────────────────
def set_actor(db: Session, user: Optional[models.User]) -> None:
    """Who is making the changes in this session (auth.get_current_user calls it for every request)."""
    if user is None:
        return
    db.info["qf_actor"] = {"id": user.id, "name": (user.name or user.username or "")[:120],
                           "super": bool(user.is_super_admin)}


def _table_ready(conn) -> bool:
    global _ready
    if _ready is None:
        try:
            _ready = sa_inspect(conn).has_table("activity_events")
        except Exception:  # noqa: BLE001 - never break a save because of the journal
            _ready = False
    return _ready


def _actor_group(session: Session, conn, actor: dict) -> Optional[str]:
    """The owner group of a change with no group of its own: the person's first group (None for a Super Admin)."""
    if actor.get("super"):
        return None
    if "group" not in actor:
        row = conn.execute(select(models.GroupMember.group_id).where(models.GroupMember.user_id == actor["id"])
                           .order_by(models.GroupMember.group_id).limit(1)).first()
        actor["group"] = row[0] if row else None
    return actor["group"]


def _changed_fields(obj) -> list[str]:
    state = sa_inspect(obj)
    out = []
    for attr in state.mapper.column_attrs:
        if attr.key in SKIP_FIELDS or attr.key.endswith("_key"):  # mobile_key / email_key: internal search keys
            continue
        if state.attrs[attr.key].history.has_changes():
            out.append("password" if attr.key == "password_hash" else attr.key)
    return out[:25]


def _row_for(session: Session, conn, obj, action: str, actor: Optional[dict], now: datetime) -> Optional[dict]:
    name = type(obj).__name__
    spec = TRACKED.get(name)
    if spec is None:
        return None
    kind, _label, group_attr, person_only = spec
    if person_only and actor is None:
        return None
    if name == "AppSetting" and (getattr(obj, "category", "") or "") == "internal":
        return None
    fields = None
    if action == "update":
        fields = _changed_fields(obj)
        if not fields:
            return None
    group = getattr(obj, group_attr, None) if group_attr else None
    if group is None and actor is not None:
        group = _actor_group(session, conn, actor)
    label = ""
    if name in LABEL_ATTR:
        label = str(getattr(obj, LABEL_ATTR[name], "") or "")
        if name == "AiLesson" and not label:
            label = str(getattr(obj, "situation", "") or "")
        label = " ".join(label.split())[:120]
    return {"at": now, "day": now.strftime("%Y-%m-%d"), "kind": kind, "action": action,
            "entity_id": str(getattr(obj, "id", "") or "")[:64], "label": label, "fields": fields,
            "group_id": str(group)[:64] if group else None,
            "actor_id": actor["id"] if actor else None, "actor_name": actor["name"] if actor else ""}


def _after_flush(session: Session, _ctx) -> None:
    if session.info.get("qf_journal_off"):
        return
    if not any(type(o).__name__ in TRACKED for objs in (session.new, session.dirty, session.deleted) for o in objs):
        return  # most flushes (messages, polling state …) touch nothing tracked: no work at all
    rows: list[dict] = []
    try:
        conn = session.connection()
        if not _table_ready(conn):
            return
        actor = session.info.get("qf_actor")
        now = bd_now()
        for objs, action in ((session.new, "create"), (session.dirty, "update"), (session.deleted, "delete")):
            for obj in list(objs):
                if type(obj).__name__ not in TRACKED:
                    continue
                try:
                    if action == "update" and not session.is_modified(obj, include_collections=False):
                        continue
                    row = _row_for(session, conn, obj, action, actor, now)
                except Exception:  # noqa: BLE001 - one odd object must not lose the others
                    log.exception("activity journal: skipped one %s", type(obj).__name__)
                    continue
                if row:
                    rows.append(row)
    except Exception:  # noqa: BLE001 - building the rows must never break the save itself
        log.exception("activity journal: could not read the changes")
        return
    if rows:
        conn.execute(insert(models.ActivityEvent.__table__), rows)


def install() -> None:
    if not event.contains(Session, "after_flush", _after_flush):
        event.listen(Session, "after_flush", _after_flush)


def record(db: Session, kind: str, action: str, label: str = "", entity_id: str = "",
           group_id: Optional[str] = None, actor: Optional[models.User] = None, fields: Optional[list] = None) -> None:
    """A journal row written by code (a software update …) — the same table as the automatic ones."""
    now = bd_now()
    db.add(models.ActivityEvent(at=now, day=now.strftime("%Y-%m-%d"), kind=kind, action=action, entity_id=entity_id[:64],
                                label=label[:200], fields=fields, group_id=group_id,
                                actor_id=actor.id if actor else None, actor_name=(actor.name if actor else "")[:120]))


# ── who sees what ─────────────────────────────────────────────────────────────────────────────────────────────
def admin_groups(db: Session, user: models.User) -> set[str]:
    """Groups where this person is the group admin (their membership's role is the admin role)."""
    rows = (db.query(models.GroupMember.group_id).join(models.Role, models.Role.id == models.GroupMember.role_id)
            .filter(models.GroupMember.user_id == user.id, models.Role.key == "admin").all())
    return {g for (g,) in rows}


def scope_of(db: Session, user: models.User) -> dict[str, Any]:
    if user.is_super_admin:
        return {"kind": "all", "groups": None}
    groups = admin_groups(db, user)
    return {"kind": "group", "groups": groups} if groups else {"kind": "own", "groups": set()}


def _event_filter(model, scope: dict, user: models.User):
    if scope["kind"] == "all":
        return None
    own = model.actor_id == user.id
    if scope["kind"] == "own":
        return own
    return or_(own, model.group_id.in_(sorted(scope["groups"])),
               and_(model.group_id.is_(None), model.kind.notin_(SUPER_ONLY_KINDS)))


# ── Layer 2: the daily digest ─────────────────────────────────────────────────────────────────────────────────
def today_str() -> str:
    return bd_now().strftime("%Y-%m-%d")


def parse_day(text: Optional[str]) -> str:
    """'' / today / আজ → today; yesterday / গতকাল / kal → yesterday; YYYY-MM-DD as is. ValueError otherwise."""
    t = (text or "").strip().lower()
    today = bd_now().date()
    if t in ("", "today", "আজ", "আজকের", "aj", "ajker"):
        return today.isoformat()
    if t in ("yesterday", "গতকাল", "গতকালের", "kal", "gotokal", "গত কাল"):
        return (today - timedelta(days=1)).isoformat()
    return datetime.strptime(t, "%Y-%m-%d").date().isoformat()


def _bounds(day: str) -> tuple[datetime, datetime]:
    start = datetime.strptime(day, "%Y-%m-%d")
    return start, start + timedelta(days=1)


def _count(db: Session, col, start: datetime, end: datetime, *where) -> int:
    q = db.query(func.count()).filter(col >= start, col < end, *where)
    return int(q.scalar() or 0)


def _not_absent():
    """A real report (manual or 12:00am auto), not an "absent" row (report_autosubmit.py)."""
    R = models.DailyReport
    return or_(R.submit_kind.is_(None), R.submit_kind != "absent")


def _numbers(db: Session, start: datetime, end: datetime) -> dict[str, int]:
    M = models
    return {
        "new_guests": _count(db, M.Customer.created_at, start, end),
        "new_conversations": _count(db, M.SocialContact.created_at, start, end),
        "messages_in": _count(db, M.SocialMessage.created_at, start, end, M.SocialMessage.direction == "in"),
        "messages_out": _count(db, M.SocialMessage.created_at, start, end, M.SocialMessage.direction == "out"),
        "ai_replies": _count(db, M.SocialMessage.created_at, start, end, M.SocialMessage.direction == "out",
                             M.SocialMessage.sender == "bot"),
        "new_leads": _count(db, M.SocialLead.created_at, start, end),
        "tasks_created": _count(db, M.Task.created_at, start, end),
        "tasks_completed": _count(db, M.Task.completed_at, start, end, M.Task.status == "completed"),
        "followups_done": _count(db, M.CustomerFollowUp.completed_at, start, end, M.CustomerFollowUp.completed.is_(True)),
        "registrations": _count(db, M.Registration.created_at, start, end),
        "payments_success": _count(db, M.Payment.updated_at, start, end, M.Payment.status == "success"),
        "reports": _count(db, M.DailyReport.report_date, start, end, _not_absent()),
        "reports_auto": _count(db, M.DailyReport.report_date, start, end, M.DailyReport.submit_kind == "auto"),
        "absent": _count(db, M.DailyReport.report_date, start, end, M.DailyReport.submit_kind == "absent"),
        "calls": _count(db, M.CallLog.created_at, start, end),
        "ai_unanswered": _count(db, M.AiUnanswered.first_at, start, end),
        "team_messages": _count(db, M.ChatMessage.created_at, start, end) + _count(db, M.GroupMessage.created_at, start, end),
        "notices": _count(db, M.BroadcastMessage.created_at, start, end),
        "new_users": _count(db, M.User.created_at, start, end),
    }


def _group_numbers(db: Session, start: datetime, end: datetime) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}

    def put(rows, key):
        for gid, n in rows:
            out.setdefault(gid or "", {k: 0 for k in GROUP_NUMBER_KEYS})[key] = int(n or 0)

    T, R = models.Task, models.DailyReport
    put(db.query(T.group_id, func.count()).filter(T.created_at >= start, T.created_at < end).group_by(T.group_id), "tasks_created")
    put(db.query(T.group_id, func.count()).filter(T.completed_at >= start, T.completed_at < end, T.status == "completed")
        .group_by(T.group_id), "tasks_completed")
    put(db.query(R.group_id, func.count()).filter(R.report_date >= start, R.report_date < end, _not_absent())
        .group_by(R.group_id), "reports")
    put(db.query(R.group_id, func.count()).filter(R.report_date >= start, R.report_date < end, R.submit_kind == "absent")
        .group_by(R.group_id), "absent")
    return out


def _releases(db: Session, start: datetime, end: datetime) -> list[dict[str, Any]]:
    out = []
    for r in db.query(models.AppRelease).filter(models.AppRelease.at >= start, models.AppRelease.at < end,
                                                models.AppRelease.environment == "production").order_by(models.AppRelease.at):
        ch = r.changed or {}
        out.append({"at": r.at.strftime("%H:%M"), "version": r.fingerprint[:10], "migration": r.migration,
                    "added": (ch.get("added") or [])[:40], "changed": (ch.get("changed") or [])[:60],
                    "removed": (ch.get("removed") or [])[:40], "first": bool(ch.get("first"))})
    return out


def _event_counts(db: Session, day: str) -> tuple[dict, dict, int]:
    """{group: {kind.action: n}}, {group: {actor_id: n}}, total — from the journal and its archive."""
    events: dict[str, dict[str, int]] = {}
    people: dict[str, dict[str, int]] = {}
    total = 0
    for model in (models.ActivityEvent, models.ActivityEventArchive):
        for gid, kind, action, n in (db.query(model.group_id, model.kind, model.action, func.count())
                                     .filter(model.day == day).group_by(model.group_id, model.kind, model.action)):
            key = f"{kind}.{action}"
            bucket = events.setdefault(gid or "", {})
            bucket[key] = bucket.get(key, 0) + int(n)
            total += int(n)
        for gid, actor, n in (db.query(model.group_id, model.actor_id, func.count()).filter(model.day == day)
                              .group_by(model.group_id, model.actor_id)):
            bucket = people.setdefault(gid or "", {})
            bucket[actor or ""] = bucket.get(actor or "", 0) + int(n)
    return events, people, total


def build_data(db: Session, day: str) -> dict[str, Any]:
    start, end = _bounds(day)
    events, people, total = _event_counts(db, day)
    return {"day": day, "events": events, "people": people, "total": total, "numbers": _numbers(db, start, end),
            "group_numbers": _group_numbers(db, start, end), "releases": _releases(db, start, end)}


def digest_for(db: Session, day: str) -> tuple[dict[str, Any], bool]:
    """(data, live). A finished day: the saved digest (built and saved now when missing). Today: built live."""
    if day >= today_str():
        return build_data(db, day), True
    row = db.query(models.DailyDigest).filter(models.DailyDigest.day == day).first()
    if row is not None:
        return row.data, False
    data = build_data(db, day)
    try:
        db.add(models.DailyDigest(day=day, data=data, events=data["total"]))
        db.commit()
    except IntegrityError:  # another worker saved it at the same moment
        db.rollback()
    return data, False


def _merge(target: dict[str, int], src: dict[str, int]) -> None:
    for k, v in (src or {}).items():
        target[k] = target.get(k, 0) + int(v)


def _names(db: Session, ids) -> dict[str, str]:
    ids = [i for i in ids if i]
    if not ids:
        return {}
    return {uid: (name or "") for uid, name in db.query(models.User.id, models.User.name).filter(models.User.id.in_(ids))}


def _own_counts(db: Session, user: models.User, day: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for model in (models.ActivityEvent, models.ActivityEventArchive):
        for kind, action, n in (db.query(model.kind, model.action, func.count())
                                .filter(model.day == day, model.actor_id == user.id).group_by(model.kind, model.action)):
            key = f"{kind}.{action}"
            out[key] = out.get(key, 0) + int(n)
    return out


def view(db: Session, user: Optional[models.User], day: str) -> dict[str, Any]:
    """The digest of one day as this person may see it (+ a ready Bangla text for the chats / AI).
    user None = the report job (Hermes' daily report): everything, like a Super Admin."""
    scope = {"kind": "all", "groups": None} if user is None else scope_of(db, user)
    data, live = digest_for(db, day)
    counts: dict[str, int] = {}
    people: dict[str, int] = {}
    group_numbers: dict[str, dict[str, int]] = {}
    if scope["kind"] == "own":
        counts = _own_counts(db, user, day)
        if counts:
            people[user.id] = sum(counts.values())
    else:
        keys = None if scope["kind"] == "all" else set(scope["groups"]) | {""}
        for gid, bucket in (data.get("events") or {}).items():
            if keys is None or gid in keys:
                if keys is not None and gid == "":
                    bucket = {k: v for k, v in bucket.items() if k.partition(".")[0] not in SUPER_ONLY_KINDS}
                _merge(counts, bucket)
        for gid, bucket in (data.get("people") or {}).items():
            if keys is None or gid in keys:
                _merge(people, bucket)
        if scope["kind"] == "group":
            gn = data.get("group_numbers") or {}
            group_numbers = {g: gn[g] for g in sorted(scope["groups"]) if g in gn}
    names = _names(db, people.keys())
    group_names = dict(db.query(models.Group.id, models.Group.name).filter(models.Group.id.in_(list(group_numbers) or [""])))
    by_kind: dict[str, dict[str, int]] = {}
    for key, n in counts.items():
        kind, _, action = key.partition(".")
        by_kind.setdefault(kind, {})[action] = by_kind.get(kind, {}).get(action, 0) + n
    changes = sorted(({"kind": k, "label": KIND_LABEL.get(k, k), **{a: v.get(a, 0) for a in ACTION_LABEL},
                       "total": sum(v.values())} for k, v in by_kind.items()), key=lambda r: -r["total"])
    top = sorted(({"id": uid, "name": names.get(uid, "") if uid else "সিস্টেম / AI", "n": n}
                  for uid, n in people.items()), key=lambda r: -r["n"])[:10]
    out = {
        "day": day, "live": live, "scope": scope["kind"],
        "total": sum(counts.values()),
        "actions": {a: sum(c.get(a, 0) for c in by_kind.values()) for a in ACTION_LABEL},
        "changes": changes, "people": top,
        "numbers": data.get("numbers") if scope["kind"] == "all" else None,
        "group_numbers": [{"group_id": g, "name": group_names.get(g, g), **v} for g, v in group_numbers.items()],
        "releases": data.get("releases") or [],
    }
    out["text"] = render_text(out)
    return out


def render_text(v: dict[str, Any]) -> str:
    head = {"all": "পুরো ফাউন্ডেশন", "group": "আপনার গ্রুপ", "own": "আপনার নিজের"}[v["scope"]]
    lines = [f"📅 {v['day']} — দৈনিক পরিবর্তন ({head}){' · এখন পর্যন্ত' if v['live'] else ''}"]
    a = v["actions"]
    if v["total"]:
        lines.append(f"মোট পরিবর্তন: {v['total']} (নতুন {a['create']} · বদল {a['update']} · মোছা {a['delete']})")
        for c in v["changes"][:12]:
            parts = [f"{ACTION_LABEL[x]} {c[x]}" for x in ACTION_LABEL if c[x]]
            lines.append(f"• {c['label']}: " + ", ".join(parts))
    else:
        lines.append("এই দিনে কোনো পরিবর্তন লেখা হয়নি।")
    if v.get("numbers"):
        nums = [f"{NUMBER_LABELS[k]} {n}" for k, n in v["numbers"].items() if n]
        if nums:
            lines.append("সংখ্যা: " + " · ".join(nums))
    for g in v.get("group_numbers") or []:
        lines.append(f"{g['name']}: নতুন করণীয় {g['tasks_created']} · সম্পন্ন {g['tasks_completed']} · রিপোর্ট {g['reports']}"
                     + (f" · অনুপস্থিত {g.get('absent', 0)}" if g.get("absent") else ""))
    for r in v.get("releases") or []:
        n = len(r["added"]) + len(r["changed"]) + len(r["removed"])
        lines.append(f"🛠 সফটওয়্যার আপডেট {r['at']}: " + ("প্রথম রেকর্ড" if r["first"] else f"{n}টি ফাইল বদলেছে")
                     + (f" (database {r['migration']})" if r["migration"] else ""))
    if v["people"]:
        lines.append("সবচেয়ে বেশি কাজ: " + ", ".join(f"{p['name'] or '—'} ({p['n']})" for p in v["people"][:5]))
    return "\n".join(lines)


def days_list(db: Session, user: models.User, limit: int = 30) -> list[dict[str, Any]]:
    """The last `limit` days with their change count for this person (today first)."""
    today = bd_now().date()
    days = [(today - timedelta(days=i)).isoformat() for i in range(limit)]
    scope = scope_of(db, user)
    out = []
    saved = {r.day: r for r in db.query(models.DailyDigest).filter(models.DailyDigest.day.in_(days))}
    for d in days:
        if scope["kind"] == "all" and d in saved:
            n = saved[d].events
        else:
            n = 0
            for model in (models.ActivityEvent, models.ActivityEventArchive):
                q = db.query(func.count()).select_from(model).filter(model.day == d)
                cond = _event_filter(model, scope, user)
                if cond is not None:
                    q = q.filter(cond)
                n += int(q.scalar() or 0)
        out.append({"day": d, "events": n, "saved": d in saved})
    return out


def events_list(db: Session, user: models.User, day: str, kind: str = "", offset: int = 0,
                limit: int = 100) -> dict[str, Any]:
    """The journal rows of one day this person may see (archive included), newest first."""
    scope = scope_of(db, user)
    rows = []
    total = 0
    for model in (models.ActivityEvent, models.ActivityEventArchive):
        q = db.query(model).filter(model.day == day)
        cond = _event_filter(model, scope, user)
        if cond is not None:
            q = q.filter(cond)
        if kind:
            q = q.filter(model.kind == kind)
        total += q.count()
        rows.extend(q.order_by(model.at.desc(), model.id.desc()).limit(offset + limit).all())
    rows.sort(key=lambda r: (r.at, r.id), reverse=True)
    rows = rows[offset:offset + limit]
    groups = dict(db.query(models.Group.id, models.Group.name).filter(
        models.Group.id.in_([r.group_id for r in rows if r.group_id] or [""])))
    return {"total": total, "results": [{
        "id": r.id, "at": r.at.strftime("%H:%M:%S"), "kind": r.kind, "kind_label": KIND_LABEL.get(r.kind, r.kind),
        "action": r.action, "action_label": ACTION_LABEL.get(r.action, r.action), "entity_id": r.entity_id,
        "label": r.label, "fields": r.fields or [], "group": groups.get(r.group_id, "") if r.group_id else "",
        "actor": r.actor_name or ("সিস্টেম / AI" if not r.actor_id else ""),
    } for r in rows]}


# ── Layer 3: archive ──────────────────────────────────────────────────────────────────────────────────────────
def keep_days(db: Session) -> int:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == KEEP_SETTING).first()
    try:
        n = int((row.value if row else "") or KEEP_DEFAULT)
    except ValueError:
        n = KEEP_DEFAULT
    return max(KEEP_MIN, min(KEEP_MAX, n))


def save_keep_days(db: Session, days: int) -> int:
    if not KEEP_MIN <= int(days) <= KEEP_MAX:
        raise ValueError(f"{KEEP_MIN} থেকে {KEEP_MAX} দিনের মধ্যে দিন")
    row = db.query(models.AppSetting).filter(models.AppSetting.key == KEEP_SETTING).first()
    if row is None:
        row = models.AppSetting(key=KEEP_SETTING, label="দৈনিক পরিবর্তন: মূল তালিকায় কত দিন", category="activity",
                                is_secret=False, value="")
        db.add(row)
    row.value = str(int(days))
    db.commit()
    return int(days)


def archive_old(db: Session, today: Optional[date] = None) -> int:
    """Move journal rows older than the keep time into the archive table (same ids). Nothing is deleted for good."""
    today = today or bd_now().date()
    cutoff = (today - timedelta(days=keep_days(db))).isoformat()
    E, A = models.ActivityEvent, models.ActivityEventArchive
    cols = [c.name for c in E.__table__.columns]
    moved = 0
    while True:
        ids = [i for (i,) in db.query(E.id).filter(E.day < cutoff).order_by(E.id).limit(ARCHIVE_BATCH)]
        if not ids:
            break
        have = {i for (i,) in db.query(A.id).filter(A.id.in_(ids))}  # moved earlier but not deleted (a crash between)
        todo = [i for i in ids if i not in have]
        if todo:
            db.execute(insert(A.__table__).from_select(cols, select(*[E.__table__.c[c] for c in cols]).where(E.id.in_(todo))))
        db.execute(delete(E.__table__).where(E.id.in_(ids)))
        db.commit()
        moved += len(ids)
    return moved


def build_missing(db: Session, today: Optional[date] = None) -> list[str]:
    """Save the digest of each finished day of the last week that has none yet."""
    today = today or bd_now().date()
    days = [(today - timedelta(days=i)).isoformat() for i in range(1, BACKFILL_DAYS + 1)]
    have = {d for (d,) in db.query(models.DailyDigest.day).filter(models.DailyDigest.day.in_(days))}
    built = []
    for d in sorted(set(days) - have):
        data = build_data(db, d)
        try:
            db.add(models.DailyDigest(day=d, data=data, events=data["total"]))
            db.commit()
            built.append(d)
        except IntegrityError:
            db.rollback()
    return built


def run_job() -> None:
    """Scheduler (every 15 minutes): yesterday's (and any missing) digest, then the archive move."""
    from .database import SessionLocal

    db = SessionLocal()
    db.info["qf_journal_off"] = True
    try:
        build_missing(db)
        archive_old(db)
    except Exception:  # noqa: BLE001
        db.rollback()
        log.exception("activity journal job failed")
    finally:
        db.close()


# ── software versions ─────────────────────────────────────────────────────────────────────────────────────────
APP_DIR = Path(__file__).resolve().parent
CODE_DIRS = (APP_DIR, APP_DIR.parent / "migrations" / "versions")


def code_files() -> dict[str, str]:
    out = {}
    for base in CODE_DIRS:
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if p.suffix not in (".py", ".md", ".json") or "__pycache__" in p.parts or not p.is_file():
                continue
            rel = p.relative_to(APP_DIR.parent).as_posix()
            out[rel] = hashlib.sha1(p.read_bytes()).hexdigest()[:10]
    return out


def _migration_head(db: Session) -> str:
    from sqlalchemy import text

    try:
        if not sa_inspect(db.connection()).has_table("alembic_version"):
            return ""
        row = db.execute(text("SELECT version_num FROM alembic_version")).first()
        return str(row[0]) if row and row[0] else ""
    except Exception:  # noqa: BLE001 - no alembic table (tests)
        db.rollback()
        return ""


def record_release(db: Session, files: Optional[dict[str, str]] = None,
                   environment: Optional[str] = None) -> Optional[models.AppRelease]:
    """At start-up: a new code fingerprint = a new software version (saved once, with the changed files).

    Each version is tagged with its environment; the change-history report shows only "production" (the host),
    so test / dev runs never show up there (user 23 Dec 2026)."""
    env = environment or ("production" if settings.environment.lower() == "production" else "development")
    files = files if files is not None else code_files()
    fingerprint = hashlib.sha1("\n".join(f"{k}:{v}" for k, v in sorted(files.items())).encode()).hexdigest()
    if db.query(models.AppRelease.id).filter(models.AppRelease.fingerprint == fingerprint).first():
        return None
    prev = (db.query(models.AppRelease).filter(models.AppRelease.environment == env)
            .order_by(models.AppRelease.at.desc(), models.AppRelease.id.desc()).first())
    old = (prev.files or {}) if prev else {}
    changed = {"added": sorted(set(files) - set(old)), "removed": sorted(set(old) - set(files)),
               "changed": sorted(k for k in set(files) & set(old) if files[k] != old[k]), "first": prev is None}
    if prev is None:
        changed["added"] = []  # the first record is the starting point, not "every file is new"
    row = models.AppRelease(fingerprint=fingerprint, migration=_migration_head(db), files=files, changed=changed,
                            at=bd_now(), environment=env)
    db.add(row)
    n = len(changed["added"]) + len(changed["changed"]) + len(changed["removed"])
    record(db, "release", "create", label="প্রথম রেকর্ড" if prev is None else f"{n}টি ফাইল বদলেছে",
           entity_id=fingerprint[:10])
    try:
        db.commit()
    except IntegrityError:  # another worker recorded the same version
        db.rollback()
        return None
    return row


def record_release_on_start() -> None:
    from .database import SessionLocal

    db = SessionLocal()
    try:
        row = record_release(db)
        if row is not None:
            log.info("New software version recorded: %s", row.fingerprint[:10])
    except Exception:  # noqa: BLE001 - table missing before the migration, etc.
        db.rollback()
        log.exception("Software version record skipped")
    finally:
        db.close()


install()
