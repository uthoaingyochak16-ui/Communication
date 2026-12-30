"""দৈনিক রিপোর্ট — 12:00am: auto-submit for people who worked, absent for people who did not.

The report form fills itself from the day's work (routers/reports.report_prefill) and the person may change anything;
while they type, the form is saved on the server as a draft (DailyReportDraft, PUT /api/reports/draft).

When a day is over (the job runs every minute, so right after 12:00am), for every person who has to submit (the
reminders' list: reports.view, active, not Super Admin) and has no report for that day:

  The "দৈনিক কল হিসাব" (received / not received per guest type) and "সংযোগায়নের সময়" are counted by
  report_autofill.py; they follow the same rule (a box the person changed stays as written).

  * worked that day (the system's numbers: calls, done to-dos, follow-ups, registrations, lead entries; any call,
    Social Inbox reply or change of a guest / to-do / lead / registration in the change journal; or a draft with
    something in it) → the report is submitted for them: their draft + the system's numbers (a number they changed
    themselves stays theirs). submit_kind = "auto".
  * nothing at all → a row with submit_kind = "absent" (counted as absent). Not on a day off (the reminders' ছুটি).

Switches (Settings → দৈনিক রিপোর্ট): auto_submit, mark_absent (both on by default). A day before the feature started
(`report_autosubmit_since`, set on its first run) is never judged. Safe with several workers: per-person lock + the
same "one report a day" check as the form, and a per-day "done" mark.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models, permissions, report_reminders
from .models import bd_now

log = logging.getLogger(__name__)

SINCE_KEY = "report_autosubmit_since"
DONE_PREFIX = "report_autosubmit_done:"
LOOKBACK_DAYS = 3  # the server was down at midnight: the missed days are still judged (never before SINCE)
WORK_KINDS = ("task", "followup", "guest", "lead", "registration", "payment")
TEXT_FIELDS = ("purpose", "specific_program", "contact_target", "positives", "challenges", "suggestions")
COUNT_FIELDS = tuple(f"{a}_{t}" for a in ("received", "notreceived") for t in ("promaster", "graduate", "associate", "brandnew"))


def _bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, datetime.min.time())
    return start, start + timedelta(days=1)


def _setting(db: Session, key: str) -> Optional[models.AppSetting]:
    return db.query(models.AppSetting).filter(models.AppSetting.key == key).first()


def since(db: Session, today: date) -> date:
    """The first day the feature may judge — today on its very first run (yesterday is never judged after a deploy)."""
    row = _setting(db, SINCE_KEY)
    if row is None:
        db.add(models.AppSetting(key=SINCE_KEY, label="Report auto-submit: first day", category="internal",
                                 is_secret=False, value=today.isoformat()))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
        row = _setting(db, SINCE_KEY)
    try:
        return date.fromisoformat((row.value if row else "") or today.isoformat())
    except ValueError:
        return today


# ── what counts as work ────────────────────────────────────────────────────────────────────────────────────
def draft_has_data(data: Optional[dict[str, Any]]) -> bool:
    if not isinstance(data, dict):
        return False
    if any(str(data.get(k) or "").strip() for k in TEXT_FIELDS):
        return True
    if any(_int(data.get(k)) > 0 for k in COUNT_FIELDS):
        return True
    extra = data.get("extra_data") or {}
    if isinstance(extra, dict):
        auto = extra.get("__auto") or {}
        for key, value in extra.items():
            if key in ("__auto", "_custom", "connection_times"):
                continue
            if key == "stage_counts":
                stage_auto = auto.get(key) if isinstance(auto.get(key), dict) else {}
                if any(not stage_auto.get(stage) and _int(count) > 0
                       for stage, count in (value.items() if isinstance(value, dict) else [])):
                    return True
                continue
            if auto.get(key):
                continue
            if str(value or "").strip() not in ("", "0"):
                return True
        if any(isinstance(r, dict) and str(r.get("value") or "").strip() for r in extra.get("_custom") or []):
            return True
        if any(isinstance(r, dict) and (r.get("start") or r.get("note")) for r in extra.get("connection_times") or []):
            return True
    return any(str(data.get(f"time{i}_start") or "").strip() for i in (1, 2, 3))


def _int(value: Any) -> int:
    try:
        return int(float(str(value).strip() or 0))
    except (TypeError, ValueError):
        return 0


def worked(db: Session, user: models.User, day: date, activity: dict[str, Any],
           draft: Optional[models.DailyReportDraft]) -> bool:
    if any(_int(value) > 0 for key, value in activity.items() if key != "stage_counts"):
        return True
    stage_counts = activity.get("stage_counts")
    if isinstance(stage_counts, dict) and any(_int(value) > 0 for value in stage_counts.values()):
        return True
    if draft is not None and draft_has_data(draft.data):
        return True
    start, end = _bounds(day)
    M = models
    if db.query(M.CallLog.id).filter(M.CallLog.executive_id == user.id, M.CallLog.created_at >= start,
                                     M.CallLog.created_at < end).first():
        return True
    if db.query(M.SocialMessage.id).filter(M.SocialMessage.sender_user_id == user.id, M.SocialMessage.direction == "out",
                                           M.SocialMessage.created_at >= start, M.SocialMessage.created_at < end).first():
        return True
    for model in (M.ActivityEvent, M.ActivityEventArchive):
        if db.query(model.id).filter(model.actor_id == user.id, model.day == day.isoformat(),
                                     model.kind.in_(WORK_KINDS)).first():
            return True
    return False


# ── building the report ────────────────────────────────────────────────────────────────────────────────────
def _group_for(db: Session, user: models.User, wanted: Optional[str]) -> Optional[str]:
    ids = sorted(m.group_id for m in permissions.get_memberships(db, user.id))
    if wanted and wanted in ids:
        return wanted
    return ids[0] if len(ids) == 1 else (ids[0] if ids else None)


def report_fields(db: Session, user: models.User, day: date, activity: dict[str, Any],
                  draft: Optional[models.DailyReportDraft]) -> dict[str, Any]:
    """The draft (what the person wrote / changed) + the system's numbers for every auto box they did not change."""
    from . import schemas
    from .routers.reports import _clean_extra

    data = dict(draft.data or {}) if draft is not None and isinstance(draft.data, dict) else {}
    allowed = set(schemas.DailyReportCreate.model_fields) - {"report_date", "group_id", "extra_data"}
    fields: dict[str, Any] = {}
    for key in allowed:
        if key in data and data[key] is not None:
            fields[key] = data[key]
    try:
        fields = schemas.DailyReportCreate(**fields).model_dump(exclude={"report_date", "group_id", "extra_data"})
    except Exception:  # noqa: BLE001 - a broken draft: keep only its plain text
        fields = {k: str(data.get(k) or "")[:2000] for k in TEXT_FIELDS}
    for i in (1, 2, 3):  # an unfinished time pair would be refused — drop it
        s, e = fields.get(f"time{i}_start") or "", fields.get(f"time{i}_end") or ""
        if bool(s) != bool(e):
            fields[f"time{i}_start"] = fields[f"time{i}_end"] = ""
    extra_in = data.get("extra_data") if isinstance(data.get("extra_data"), dict) else {}
    auto = extra_in.get("__auto") if isinstance(extra_in.get("__auto"), dict) else {}
    extra = {k: v for k, v in extra_in.items() if k != "__auto"}
    for key, value in activity.items():
        if key == "stage_counts":
            system_counts = value if isinstance(value, dict) else {}
            saved_counts = extra.get(key) if isinstance(extra.get(key), dict) else {}
            stage_auto = auto.get(key) if isinstance(auto.get(key), dict) else {}
            merged_counts = {}
            for stage in dict.fromkeys([*system_counts, *saved_counts]):
                edited = stage in saved_counts and not stage_auto.get(stage)
                if edited:
                    merged_counts[stage] = str(_int(saved_counts[stage]))
                elif stage in system_counts:
                    merged_counts[stage] = str(_int(system_counts[stage]))
            extra[key] = merged_counts
            continue
        edited = key in extra and str(extra.get(key) or "").strip() != "" and not auto.get(key)
        if not edited:
            extra[key] = str(int(value or 0))
    try:
        clean = _clean_extra(db, extra)
    except HTTPException:  # bad connection times in the draft
        extra.pop("connection_times", None)
        clean = _clean_extra(db, extra)
    fields["extra_data"] = clean
    _system_counts_and_times(db, user, day, data, auto, fields)
    fields["designation"] = (fields.get("designation") or "").strip() or (user.designation or "")
    fields["mobile"] = (fields.get("mobile") or "").strip() or (user.phone or "")
    fields["center"] = (fields.get("center") or "").strip() or (user.center or "")
    fields["group_id"] = _group_for(db, user, (draft.group_id if draft else None) or data.get("group_id"))
    return fields


def _system_counts_and_times(db: Session, user: models.User, day: date, data: dict[str, Any],
                             auto: dict[str, Any], fields: dict[str, Any]) -> None:
    """The "দৈনিক কল হিসাব" table and "সংযোগায়নের সময়" (report_autofill): a box the person changed stays theirs."""
    from . import report_autofill

    start, end = _bounds(day)
    system = report_autofill.autofill(db, user.id, start, end)
    counts_auto = auto.get("counts") if isinstance(auto.get("counts"), dict) else None
    for key, value in system["call_counts"].items():
        raw = str(data.get(key) if data.get(key) is not None else "").strip()
        if counts_auto is None:  # a draft from before the auto table: a 0 there was never typed
            typed = _int(raw) > 0
        else:
            typed = raw != "" and not counts_auto.get(key)
        if not typed:
            fields[key] = int(value)
    typed_times = any(str(fields.get(f"time{i}_start") or "").strip() for i in (1, 2, 3))
    if auto.get("times") or not typed_times:
        sittings = system["connection_times"]
        for i in (1, 2, 3):
            row = sittings[i - 1] if len(sittings) >= i else {}
            fields[f"time{i}_start"], fields[f"time{i}_end"] = row.get("start", ""), row.get("end", "")
        if sittings:
            fields["extra_data"] = {**fields["extra_data"], "connection_times": sittings}
        else:
            fields["extra_data"].pop("connection_times", None)
    # the day's AI call summaries (call_summary.py) — always the server's own list
    extra = {k: v for k, v in (fields.get("extra_data") or {}).items() if k != "call_summaries"}
    if system.get("call_summaries"):
        extra["call_summaries"] = system["call_summaries"]
    fields["extra_data"] = extra


def _has_report(db: Session, user_id: str, day: date) -> bool:
    start, end = _bounds(day)
    return db.query(models.DailyReport.id).filter(models.DailyReport.executive_id == user_id,
                                                  models.DailyReport.report_date >= start,
                                                  models.DailyReport.report_date < end).first() is not None


def judge_user(db: Session, user: models.User, day: date, cfg: dict[str, Any]) -> str:
    """'' (nothing to do) | 'auto' | 'absent' — saved and committed for one person and one finished day."""
    from .routers.notifications import notify
    from .routers.reports import _report_activity, notify_reviewers

    start, end = _bounds(day)
    if user.created_at and user.created_at >= end:
        return ""  # the account did not exist yet
    db.query(models.User.id).filter(models.User.id == user.id).with_for_update().one()  # one worker per person
    if _has_report(db, user.id, day):
        db.rollback()
        return ""
    draft = db.query(models.DailyReportDraft).filter(models.DailyReportDraft.user_id == user.id,
                                                     models.DailyReportDraft.day == day.isoformat()).first()
    activity = _report_activity(db, user.id, start, end)
    label = day.strftime("%d/%m/%Y")
    if worked(db, user, day, activity, draft):
        if not cfg.get("auto_submit", True):
            db.rollback()
            return ""
        fields = report_fields(db, user, day, activity, draft)
        report = models.DailyReport(executive_id=user.id, report_date=start, submit_kind="auto", **fields)
        db.add(report)
        db.flush()
        notify(db, user.id, f"{label}-এর দৈনিক রিপোর্ট জমা দেননি, কিন্তু কাজ করেছেন — রাত ১২টায় আপনার কাজের হিসাব ও খসড়া "
                            "থেকে রিপোর্টটি স্বয়ংক্রিয়ভাবে জমা হয়েছে।", "report_auto", f"/admin/reports?view=detail&r={report.id}")
        if report.group_id:
            notify_reviewers(db, report.group_id, f"{user.name}-এর {label}-এর দৈনিক রিপোর্ট স্বয়ংক্রিয়ভাবে জমা হয়েছে",
                             f"/admin/reports?r={report.id}", "report_submitted")
        db.commit()
        return "auto"
    off = day.weekday() in (cfg.get("off_days") or [])
    if off or not cfg.get("mark_absent", True):
        db.rollback()
        return ""
    report = models.DailyReport(executive_id=user.id, report_date=start, submit_kind="absent",
                                group_id=_group_for(db, user, None), designation=user.designation or "",
                                mobile=user.phone or "", center=user.center or "", extra_data={})
    db.add(report)
    db.flush()
    notify(db, user.id, f"{label}: কোনো কাজ বা রিপোর্ট পাওয়া যায়নি — এই দিন আপনি অনুপস্থিত হিসেবে গণ্য হয়েছেন।",
           "report_absent", f"/admin/reports?view=detail&r={report.id}")
    db.commit()
    return "absent"


def judge_day(db: Session, day: date) -> dict[str, int]:
    cfg = report_reminders.load(db)
    out = {"auto": 0, "absent": 0}
    for user in report_reminders.required_users(db):
        try:
            result = judge_user(db, user, day, cfg)
        except Exception:  # noqa: BLE001 - one person's problem must not stop the others
            db.rollback()
            log.exception("report auto-submit failed for %s on %s", user.id, day)
            continue
        if result:
            out[result] += 1
    return out


def run_due(db: Session, now: Optional[datetime] = None) -> dict[str, dict[str, int]]:
    """Every finished day (yesterday, and a missed one before it) that is not done yet."""
    now = (now or bd_now()).replace(tzinfo=None)
    today = now.date()
    first = since(db, today)
    done: dict[str, dict[str, int]] = {}
    for back in range(LOOKBACK_DAYS, 0, -1):
        day = today - timedelta(days=back)
        if day < first or _setting(db, f"{DONE_PREFIX}{day.isoformat()}") is not None:
            continue
        done[day.isoformat()] = judge_day(db, day)
        db.add(models.AppSetting(key=f"{DONE_PREFIX}{day.isoformat()}", label="Report auto-submit done",
                                 category="internal", is_secret=False, value=now.isoformat()))
        db.query(models.DailyReportDraft).filter(models.DailyReportDraft.day <= day.isoformat()).delete(synchronize_session=False)
        try:
            db.commit()
        except IntegrityError:  # another worker finished the same day
            db.rollback()
    db.query(models.DailyTaskActivity).filter(models.DailyTaskActivity.day < today.isoformat()).delete(
        synchronize_session=False
    )
    db.commit()
    return done
