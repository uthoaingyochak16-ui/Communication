"""Daily report reminders (Settings → দৈনিক রিপোর্টের রিমাইন্ডার; scheduler job "daily_report_reminders").

Every person who uses the Reports page (permission reports.view, active, not Super Admin — Super Admin's page is
read-only, they never submit) and has not submitted today's daily report gets a notification (bell + phone push) at
each set time (default 23:00, every day). The message carries the day's numbers the system already filled in, so the
form is nearly done. Afterwards (default 23:30) each group's report reviewers (reports.feedback in that group) get the
list of their members who still have not submitted.

Every app worker runs the job: a time slot is claimed once per day with a unique app_settings row
("daily_report_reminder_sent:<date>:<slot>"), so a reminder never goes twice.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models, permissions
from .models import bd_now

SETTING_KEY = "daily_report_reminder"
SENT_PREFIX = "daily_report_reminder_sent:"
DEFAULTS: dict[str, Any] = {"enabled": True, "times": ["23:00"], "admin_summary": True, "admin_time": "23:30",
                            "off_days": [],  # off_days: 0 = Monday … 6 = Sunday (Python weekday)
                            # 12:00am (report_autosubmit.py): worked but no report → submitted for them; nothing → absent
                            "auto_submit": True, "mark_absent": True}
MAX_TIMES = 4
_HHMM = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
REPORT_URL = "/admin/reports?view=form"


def load(db: Session) -> dict[str, Any]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    try:
        stored = json.loads(row.value) if row and row.value else {}
    except ValueError:
        stored = {}
    cfg = {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}
    cfg["times"] = sorted({t for t in cfg.get("times") or [] if isinstance(t, str) and _HHMM.match(t)})[:MAX_TIMES]
    if not isinstance(cfg.get("admin_time"), str) or not _HHMM.match(cfg["admin_time"]):
        cfg["admin_time"] = DEFAULTS["admin_time"]
    cfg["off_days"] = sorted({int(d) for d in cfg.get("off_days") or [] if str(d).isdigit() and 0 <= int(d) <= 6})
    for key in ("enabled", "admin_summary", "auto_submit", "mark_absent"):
        cfg[key] = bool(cfg[key])
    return cfg


def save(db: Session, changes: dict[str, Any]) -> dict[str, Any]:
    cfg = load(db)
    if "enabled" in changes:
        cfg["enabled"] = bool(changes["enabled"])
    for key in ("admin_summary", "auto_submit", "mark_absent"):
        if key in changes:
            cfg[key] = bool(changes[key])
    if "times" in changes:
        times = [str(t).strip() for t in changes["times"] or []]
        bad = [t for t in times if not _HHMM.match(t)]
        if bad:
            raise ValueError(f"সময় ঠিক নেই: {bad[0]} (যেমন 23:00)")
        times = sorted(set(times))
        if not times:
            raise ValueError("অন্তত একটি সময় দিন")
        if len(times) > MAX_TIMES:
            raise ValueError(f"দিনে {MAX_TIMES}টির বেশি রিমাইন্ডার নয়")
        cfg["times"] = times
    if "admin_time" in changes:
        t = str(changes["admin_time"] or "").strip()
        if not _HHMM.match(t):
            raise ValueError("এডমিনকে জানানোর সময় ঠিক নেই (যেমন 23:30)")
        cfg["admin_time"] = t
    if "off_days" in changes:
        days = changes["off_days"] or []
        if any(not str(d).isdigit() or not 0 <= int(d) <= 6 for d in days):
            raise ValueError("ছুটির দিন ঠিক নেই")
        cfg["off_days"] = sorted({int(d) for d in days})
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    if row is None:
        row = models.AppSetting(key=SETTING_KEY, label="Daily report reminders", category="internal", is_secret=False, value="")
        db.add(row)
    row.value = json.dumps(cfg, ensure_ascii=False)
    db.commit()
    return cfg


# ── who has to submit, who did ──────────────────────────────────────────────────────────────────────────────
def required_users(db: Session) -> list[models.User]:
    # active, not deleted, has reports.view — the app's own rule (permissions.users_with_perm); Super Admin's report
    # page is read-only, they never submit
    return [u for u in permissions.users_with_perm(db, "reports.view") if not u.is_super_admin]


def submitted_ids(db: Session, day: date) -> set[str]:
    start = datetime.combine(day, datetime.min.time())
    rows = db.query(models.DailyReport.executive_id).filter(models.DailyReport.report_date >= start,
                                                            models.DailyReport.report_date < start + timedelta(days=1))
    return {uid for (uid,) in rows}


def missing_users(db: Session, day: date) -> list[models.User]:
    done = submitted_ids(db, day)
    return [u for u in required_users(db) if u.id not in done]


# ── one slot a day, once, whichever worker comes first ─────────────────────────────────────────────────────
def _claim(db: Session, day: date, slot: str) -> bool:
    db.add(models.AppSetting(key=f"{SENT_PREFIX}{day.isoformat()}:{slot}", label="Daily report reminder sent",
                              category="internal", is_secret=False, value=bd_now().isoformat()))
    try:
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        return False


def _forget_old(db: Session, today: date) -> None:
    keep = (today - timedelta(days=7)).isoformat()
    for row in db.query(models.AppSetting).filter(models.AppSetting.key.like(f"{SENT_PREFIX}%")).all():
        if row.key[len(SENT_PREFIX):len(SENT_PREFIX) + 10] < keep:
            db.delete(row)
    db.commit()


def _user_message(db: Session, user: models.User, day: date) -> str:
    from .routers.reports import _report_activity

    start = datetime.combine(day, datetime.min.time())
    a = _report_activity(db, user.id, start, start + timedelta(days=1))
    numbers = (f"কল {a['calls_total']}টি, সম্পন্ন যোগাযোগ {a['contacts_completed']}টি, "
               f"নতুন রেজিস্ট্রেশন {a['new_registrations']}টি")
    return (f"আজকের ({day.strftime('%d/%m/%Y')}) দৈনিক রিপোর্ট এখনো জমা দেননি। সিস্টেম আজকের সংখ্যা ভরে রেখেছে "
            f"({numbers}) — বাকিটা দেখে জমা দিন।")


def remind_users(db: Session, day: date) -> int:
    from .routers.notifications import notify

    sent = 0
    for user in missing_users(db, day):
        notify(db, user.id, _user_message(db, user, day), "report_reminder", REPORT_URL)
        sent += 1
    db.commit()
    return sent


def tell_admins(db: Session, day: date) -> int:
    """Each active group: its reviewers (reports.feedback in that group) get the names of members who missed."""
    from .routers.notifications import notify

    missing = {u.id: u for u in missing_users(db, day)}
    if not missing:
        return 0
    sent = 0
    for group in db.query(models.Group).filter(models.Group.is_active.is_(True)).all():
        member_ids = [uid for (uid,) in db.query(models.GroupMember.user_id).filter(models.GroupMember.group_id == group.id)]
        late = [missing[uid].name for uid in member_ids if uid in missing]
        if not late:
            continue
        reviewer_ids = {uid for (uid,) in (
            db.query(models.GroupMember.user_id)
            .join(models.RolePermission, models.RolePermission.role_id == models.GroupMember.role_id)
            .filter(models.GroupMember.group_id == group.id, models.RolePermission.permission == "reports.feedback")
            .distinct())}
        reviewers = db.query(models.User).filter(models.User.id.in_(reviewer_ids or ["-"]), models.User.is_active.is_(True)).all()
        names = ", ".join(sorted(late)[:12]) + (f" ও আরও {len(late) - 12} জন" if len(late) > 12 else "")
        text = f"{group.name}: আজ ({day.strftime('%d/%m/%Y')}) দৈনিক রিপোর্ট জমা দেননি {len(late)} জন — {names}"
        for reviewer in reviewers:
            notify(db, reviewer.id, text, "report_missing", "/admin/reports")
            sent += 1
    db.commit()
    return sent


def _passed(now: datetime, hhmm: str) -> bool:
    h, m = map(int, hhmm.split(":"))
    return (now.hour, now.minute) >= (h, m)


def run_due(db: Session, now: Optional[datetime] = None) -> dict[str, int]:
    """Called every few minutes: sends whatever is due today and not sent yet."""
    now = (now or bd_now()).replace(tzinfo=None)
    cfg = load(db)
    out = {"users": 0, "admins": 0}
    if not cfg["enabled"] or now.weekday() in cfg["off_days"]:
        return out
    today = now.date()
    for t in cfg["times"]:
        if _passed(now, t) and _claim(db, today, t):
            out["users"] += remind_users(db, today)
    if cfg["admin_summary"] and _passed(now, cfg["admin_time"]) and _claim(db, today, "admin"):
        out["admins"] += tell_admins(db, today)
        _forget_old(db, today)
    return out


def run_job() -> None:
    import logging

    from .database import SessionLocal

    from . import report_autosubmit

    db = SessionLocal()
    try:
        report_autosubmit.run_due(db)  # right after 12:00am: yesterday's auto-submit / absent (once)
    except Exception:  # noqa: BLE001
        db.rollback()
        logging.getLogger(__name__).exception("daily report auto-submit failed")
    try:
        run_due(db)
    except Exception:  # noqa: BLE001 - a failed run is logged, the next one tries again
        db.rollback()
        logging.getLogger(__name__).exception("daily report reminders failed")
    finally:
        db.close()
