# backend/app/routers/reports.py — new file
import json
import re
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import event, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models, schemas, stages as guest_stages
from ..auth import get_current_user
from ..permissions import get_memberships, has_perm, is_legacy_admin, managed_group_ids, require_any_perm
from ..database import get_db
from .notifications import notify
from ..reporting import task_stage_summary
from ..paging import keyset_page
from ..models import BD_TZ

router = APIRouter(prefix="/api/reports", tags=["reports"])

# ── Report form fields ───────────────────────────────────────────────────
# Built-in extra fields every daily report has (stored in extra_data). The
# "auto" ones are pre-filled from the system for the chosen date.
BUILTIN_REPORT_FIELDS: list[dict[str, Any]] = [
    {"key": "calls_total", "label": "মোট কল", "type": "number", "auto": True},
    {"key": "calls_received", "label": "কল রিসিভ হয়েছে", "type": "number", "auto": True},
    {"key": "calls_not_received", "label": "কল রিসিভ হয়নি", "type": "number", "auto": True},
    {"key": "call_time_seconds", "label": "কলের মোট সময় (সেকেন্ড)", "type": "number", "auto": True},
    {"key": "contacts_completed", "label": "সম্পন্ন যোগাযোগ (করণীয়)", "type": "number", "auto": True},
    {"key": "followups_scheduled", "label": "পরের ফলোআপ নির্ধারণ", "type": "number", "auto": True},
    {"key": "new_registrations", "label": "নতুন রেজিস্ট্রেশন করানো", "type": "number", "auto": True},
    {"key": "manual_leads", "label": "হাতে লিড এন্ট্রি", "type": "number", "auto": True},
    {"key": "progress_registrations", "label": "প্রগ্রেস (পাঠানো ফর্মে রেজিস্ট্রেশন)", "type": "number", "auto": True},
    {"key": "program_invited", "label": "প্রোগ্রামে আমন্ত্রণ", "type": "number"},
    {"key": "program_confirmed", "label": "অংশগ্রহণ নিশ্চিত করেছেন", "type": "number"},
    {"key": "whatsapp_messages", "label": "WhatsApp / SMS বার্তা", "type": "number"},
    {"key": "in_person_meetings", "label": "সরাসরি সাক্ষাৎ", "type": "number"},
    {"key": "tomorrow_plan", "label": "আগামীকালের পরিকল্পনা", "type": "textarea"},
    {"key": "support_needed", "label": "যে সহযোগিতা প্রয়োজন", "type": "textarea"},
]
BUILTIN_KEYS = {f["key"] for f in BUILTIN_REPORT_FIELDS}
LEGACY_REPORT_KEYS = {"tasks_interested", "tasks_dropped"}
REPORT_FIELD_TYPES = {"text", "number", "textarea", "select", "yesno", "date", "time"}
REPORT_FIELDS_SETTING = "report_custom_fields"
MAX_REPORT_FIELDS = 40
MAX_CUSTOM_ROWS = 30
MAX_STAGE_COUNTS = 100


def _custom_report_fields(db: Session) -> list[dict[str, Any]]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == REPORT_FIELDS_SETTING).first()
    if row is None or not row.value:
        return []
    try:
        value = json.loads(row.value)
    except (TypeError, ValueError):
        return []
    return [f for f in value if isinstance(f, dict) and f.get("key") and f.get("label")] if isinstance(value, list) else []


def _can_manage_report_fields(db: Session, user: models.User) -> bool:
    return is_legacy_admin(user) or has_perm(db, user, "reports.manage_fields")


def _clean_extra(db: Session, raw: dict[str, Any] | None) -> dict[str, Any]:
    """Keep only known keys (built-in + admin fields) and the communicator's
    own "_custom" rows; every value becomes a short string."""
    raw = raw or {}
    allowed = BUILTIN_KEYS | LEGACY_REPORT_KEYS | {"stage_counts"} | {f["key"] for f in _custom_report_fields(db)}
    out: dict[str, Any] = {}
    for key, value in raw.items():
        if key == "stage_counts":
            if value is None:
                continue
            if not isinstance(value, dict) or len(value) > MAX_STAGE_COUNTS:
                raise HTTPException(status_code=400, detail="স্টেজের হিসাব ঠিক নেই")
            stage_counts = {}
            for stage, count in value.items():
                label = str(stage or "").strip()[:60]
                if not label:
                    raise HTTPException(status_code=400, detail="প্রতিটি স্টেজের নাম ঠিক থাকতে হবে")
                try:
                    number = int(str(count).strip() or "0")
                except (TypeError, ValueError) as exc:
                    raise HTTPException(status_code=400, detail=f'"{label}" স্টেজের সংখ্যা পূর্ণ সংখ্যা হতে হবে') from exc
                if number < 0 or number > 100000:
                    raise HTTPException(status_code=400, detail=f'"{label}" স্টেজের সংখ্যা ০ থেকে ১০০০০০-এর মধ্যে দিন')
                stage_counts[label] = str(number)
            if stage_counts:
                out[key] = stage_counts
            continue
        if key == "_custom" or key not in allowed or value is None:
            continue
        if isinstance(value, (dict, list)):
            continue
        text = str(value).strip()[:2000]
        if text:
            out[key] = text
    rows = []
    for item in (raw.get("_custom") or [])[:MAX_CUSTOM_ROWS]:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()[:120]
        value = str(item.get("value") or "").strip()[:2000]
        if label and value:
            rows.append({"label": label, "value": value})
    if rows:
        out["_custom"] = rows
    times = []
    raw_times = raw.get("connection_times") or []
    if not isinstance(raw_times, list) or len(raw_times) > 50:
        raise HTTPException(status_code=400, detail="সংযোগায়নের সর্বোচ্চ ৫০টি সময় দিন")
    for item in raw_times:
        if not isinstance(item, dict):
            continue
        start = str(item.get("start") or "").strip()
        end = str(item.get("end") or "").strip()
        if any(value and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value) for value in (start, end)):
            raise HTTPException(status_code=400, detail="সংযোগায়নের সঠিক সময় দিন")
        if bool(start) != bool(end):
            raise HTTPException(status_code=400, detail="প্রতিটি সময়ের শুরু ও শেষ দুটোই দিন")
        note = str(item.get("note") or "").strip()[:2000]
        if start or end or note:
            times.append({"start": start, "end": end, "note": note})
    if times:
        out["connection_times"] = times
    return out


@router.get("/fields")
def report_fields(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """The report form's extra fields: built-in + the ones an admin added."""
    return {
        "builtin": BUILTIN_REPORT_FIELDS,
        "custom": _custom_report_fields(db),
        "can_manage": _can_manage_report_fields(db, current_user),
    }


@router.put("/fields")
def save_report_fields(
    fields: list[schemas.ReportFieldIn],
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Admins add / remove / reorder the report form's own fields. Answers
    already given to a removed field stay on the old reports."""
    if not _can_manage_report_fields(db, current_user):
        raise HTTPException(status_code=403, detail="রিপোর্ট ফর্মের ঘর পরিবর্তনের অনুমতি নেই")
    if len(fields) > MAX_REPORT_FIELDS:
        raise HTTPException(status_code=400, detail=f"সর্বোচ্চ {MAX_REPORT_FIELDS}টি ঘর রাখা যাবে")
    existing = {f["key"]: f for f in _custom_report_fields(db)}
    out, used = [], set(BUILTIN_KEYS)
    for index, field in enumerate(fields):
        label = field.label.strip()[:120]
        if not label:
            raise HTTPException(status_code=400, detail="প্রতিটি ঘরের নাম দিন")
        if field.type not in REPORT_FIELD_TYPES:
            raise HTTPException(status_code=400, detail="ঘরের ধরন ঠিক নয়")
        key = field.key.strip() if field.key.strip() in existing else ""
        if not key:
            base = "f_" + (re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_") or f"field_{index + 1}")
            key, n = base[:60], 2
            while key in used or key in existing:
                key = f"{base[:56]}_{n}"
                n += 1
        if key in used:
            raise HTTPException(status_code=400, detail=f'"{label}" — একই ঘর দুইবার আছে')
        used.add(key)
        options = [str(o).strip()[:120] for o in field.options if str(o).strip()][:30]
        if field.type == "select" and not options:
            raise HTTPException(status_code=400, detail=f'"{label}" — বাছাইয়ের অপশন দিন')
        out.append({"key": key, "label": label, "type": field.type, "options": options, "required": bool(field.required)})
    row = db.query(models.AppSetting).filter(models.AppSetting.key == REPORT_FIELDS_SETTING).first()
    value = json.dumps(out, ensure_ascii=False)
    if row is None:
        db.add(models.AppSetting(key=REPORT_FIELDS_SETTING, label="Report form fields", category="internal", is_secret=False, value=value))
    else:
        row.value = value
    db.commit()
    return {"builtin": BUILTIN_REPORT_FIELDS, "custom": out, "can_manage": True}


# ── daily report reminders (app/report_reminders.py; Settings → দৈনিক রিপোর্টের রিমাইন্ডার) ──
@router.get("/reminders")
def get_report_reminders(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    from .. import report_reminders

    if not _can_manage_report_fields(db, current_user):
        raise HTTPException(status_code=403, detail="রিপোর্টের রিমাইন্ডার সেটিংস দেখার অনুমতি নেই")
    today = models.bd_now().date()
    missing = report_reminders.missing_users(db, today)
    return {**report_reminders.load(db), "today_missing": len(missing),
            "today_required": len(report_reminders.required_users(db))}


@router.put("/reminders")
def save_report_reminders(payload: dict[str, Any], db: Session = Depends(get_db),
                          current_user: models.User = Depends(get_current_user)):
    from .. import report_reminders

    if not _can_manage_report_fields(db, current_user):
        raise HTTPException(status_code=403, detail="রিপোর্টের রিমাইন্ডার সেটিংস বদলানোর অনুমতি নেই")
    try:
        return report_reminders.save(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _calculate_task_activity(db: Session, user_id: str, start: datetime, end: datetime) -> dict[str, Any]:
    from sqlalchemy import and_, case, func, or_

    start = start.replace(tzinfo=None)
    end = end.replace(tzinfo=None)
    # calls: the call results saved with the task form of tasks completed that
    # day — the same count Performance shows (a softphone dial log, started_at
    # set, is the same call again and is left out)
    calls_total, calls_received = (
        db.query(func.count(models.CallLog.id), func.coalesce(func.sum(case((models.CallLog.received.is_(True), 1), else_=0)), 0))
        .join(models.Task, models.Task.id == models.CallLog.task_id)
        .filter(models.CallLog.executive_id == user_id, models.CallLog.started_at.is_(None),
                models.Task.status == "completed", models.Task.completed_at >= start, models.Task.completed_at < end)
        .one()
    )
    completed = db.query(models.Task).filter(
        or_(
            models.Task.completed_by == user_id,
            and_(models.Task.completed_by.is_(None), models.Task.assigned_to == user_id),
        ),
        models.Task.status == "completed",
        models.Task.completed_at >= start, models.Task.completed_at < end,
    )
    contacts_completed = completed.count()
    followups_scheduled = completed.filter(models.Task.next_following_date.is_not(None)).count()
    stage_counts = {stage: 0 for stage in guest_stages.get_stages(db)}
    stage_names = {stage.casefold(): stage for stage in stage_counts}
    for stage, count in completed.with_entities(models.Task.stage, func.count(models.Task.id)).filter(
        models.Task.stage.is_not(None), func.trim(models.Task.stage) != "",
    ).group_by(models.Task.stage).all():
        label = str(stage or "").strip()
        if label:
            stage_name = stage_names.get(label.casefold(), label[:60])
            stage_counts[stage_name] = stage_counts.get(stage_name, 0) + int(count or 0)
    return {
        "calls_total": int(calls_total or 0),
        "calls_received": int(calls_received or 0),
        "calls_not_received": max(0, int(calls_total or 0) - int(calls_received or 0)),
        "call_time_seconds": _call_seconds(db, user_id, start, end),
        "contacts_completed": contacts_completed,
        "stage_counts": stage_counts,
        "followups_scheduled": followups_scheduled,
    }


def _report_activity(db: Session, user_id: str, start: datetime, end: datetime) -> dict[str, Any]:
    """The day's numbers from the per-user daily snapshot and registration activity."""
    start = start.replace(tzinfo=None)
    end = end.replace(tzinfo=None)
    day = start.date().isoformat()
    stored = db.query(models.DailyTaskActivity).filter(
        models.DailyTaskActivity.user_id == user_id,
        models.DailyTaskActivity.day == day,
    ).first()
    stored_stages = stored.data.get("stage_counts") if stored and isinstance(stored.data, dict) else None
    configured_stages = {stage.casefold() for stage in guest_stages.get_stages(db)}
    stored_stage_names = {str(stage).casefold() for stage in stored_stages} if isinstance(stored_stages, dict) else set()
    if stored is None or not isinstance(stored.data, dict) or not configured_stages.issubset(stored_stage_names):
        task_activity = _calculate_task_activity(db, user_id, start, end)
        _save_daily_task_activity(db, user_id, day, task_activity)
    else:
        task_activity = {}
        for key, value in stored.data.items():
            if key == "stage_counts":
                task_activity[key] = {str(stage): int(count or 0) for stage, count in value.items()}
            else:
                task_activity[key] = int(value or 0)

    new_registrations = db.query(models.Registration).filter(
        models.Registration.entered_by == user_id,
        models.Registration.created_at >= start, models.Registration.created_at < end,
    ).count()
    from .tasks import _is_manual_entry  # same "lead entered" rule as Overview / Tasks

    manual_leads = db.query(models.Task).filter(
        models.Task.created_by == user_id, models.Task.followup_id.is_(None), _is_manual_entry(),
        models.Task.created_at >= start, models.Task.created_at < end,
    ).count()
    from .tasks import progress_query  # প্রগ্রেস: the same rows as Tasks → নিজের → প্রগ্রেস
    progress_registrations = progress_query(db, user_id).filter(
        models.Registration.created_at >= start, models.Registration.created_at < end,
    ).count()
    return {**task_activity, "new_registrations": new_registrations, "manual_leads": manual_leads,
            "progress_registrations": progress_registrations}


def _save_daily_task_activity(db: Session, user_id: str, day: str, data: dict[str, Any]) -> None:
    row = db.query(models.DailyTaskActivity).filter(
        models.DailyTaskActivity.user_id == user_id,
        models.DailyTaskActivity.day == day,
    ).first()
    if row is None:
        # written at once (no autoflush): a second save for the same person / day in one request would add a second row
        # (bug 2026-12-03: "ফর্ম সম্পাদনা" never saved). Two requests at the same moment: the other one's row is enough.
        try:
            with db.begin_nested():
                db.add(models.DailyTaskActivity(user_id=user_id, day=day, data=data, updated_at=models.bd_now()))
        except IntegrityError:
            pass
        return
    row.data = data
    row.updated_at = models.bd_now()


@event.listens_for(Session, "after_flush")
def _forget_stale_activity(session: Session, _context) -> None:
    """A to-do or call changed anywhere (follow-up list, bulk delete, guest / program delete …): the saved numbers of the
    people it counts for are dropped and counted again on the next read (bug 23 Dec 2026: the form kept old numbers)."""
    users: set[str] = set()
    for row in [*session.new, *session.dirty, *session.deleted]:
        fields = (("completed_by", "assigned_to") if isinstance(row, models.Task)
                  else ("executive_id",) if isinstance(row, models.CallLog) else ())
        for field in fields:
            history = inspect(row).attrs[field].history
            users.update(u for u in (getattr(row, field), *(history.deleted or ())) if u)
    if users:
        table = models.DailyTaskActivity.__table__
        session.execute(table.delete().where(table.c.user_id.in_(users)))


def _refresh_daily_task_activity(db: Session, user_id: str | None, day: date | None) -> None:
    if not user_id or day is None:
        return
    start = datetime.combine(day, datetime.min.time())
    data = _calculate_task_activity(db, user_id, start, start + timedelta(days=1))
    _save_daily_task_activity(db, user_id, day.isoformat(), data)


def _call_seconds(db: Session, user_id: str, start: datetime, end: datetime) -> int:
    from sqlalchemy import func
    seconds = db.query(func.coalesce(func.sum(models.CallLog.duration_seconds), 0)).join(
        models.Task, models.Task.id == models.CallLog.task_id,
    ).filter(
        models.CallLog.executive_id == user_id, models.CallLog.started_at.is_(None),
        models.Task.status == "completed", models.Task.completed_at >= start, models.Task.completed_at < end,
    ).scalar()
    if seconds:
        return int(seconds)
    # Same legacy fallback as Performance for contacts recorded without a call log.
    minutes = db.query(func.coalesce(func.sum(models.CustomerCommunication.duration_minutes), 0)).filter(
        models.CustomerCommunication.executive_id == user_id,
        models.CustomerCommunication.communication_at >= start,
        models.CustomerCommunication.communication_at < end,
        models.CustomerCommunication.outcome != "missed",
    ).scalar()
    return int(round(float(minutes or 0) * 60))


# ── the form as the person left it (saved while typing) — the 12:00am auto-submit uses it (report_autosubmit.py) ──
MAX_DRAFT_BYTES = 60_000


def _draft_day(value: str) -> str:
    try:
        day = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="রিপোর্টের সঠিক তারিখ দিন") from exc
    if day > models.bd_now().date():
        raise HTTPException(status_code=400, detail="ভবিষ্যতের তারিখের খসড়া রাখা যাবে না")
    return day.isoformat()


@router.get("/draft")
def get_report_draft(report_date: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    day = _draft_day(report_date)
    row = db.query(models.DailyReportDraft).filter(models.DailyReportDraft.user_id == current_user.id,
                                                   models.DailyReportDraft.day == day).first()
    return {"date": day, "data": row.data if row else None, "group_id": row.group_id if row else None,
            "updated_at": row.updated_at.isoformat() if row and row.updated_at else None}


@router.put("/draft")
def save_report_draft(payload: dict[str, Any], db: Session = Depends(get_db),
                      current_user: models.User = Depends(get_current_user)):
    day = _draft_day(str(payload.get("report_date") or "")[:10])
    data = payload.get("data")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="খসড়া ঠিক নেই")
    if len(json.dumps(data, ensure_ascii=False)) > MAX_DRAFT_BYTES:
        raise HTTPException(status_code=400, detail="খসড়া অনেক বড়")
    start = datetime.strptime(day, "%Y-%m-%d")
    if db.query(models.DailyReport.id).filter(models.DailyReport.executive_id == current_user.id,
                                              models.DailyReport.report_date >= start,
                                              models.DailyReport.report_date < start + timedelta(days=1)).first():
        return {"saved": False, "reason": "submitted"}  # the day already has its report: nothing to keep
    group_id = payload.get("group_id") or None
    if group_id and group_id not in {m.group_id for m in get_memberships(db, current_user.id)}:
        group_id = None

    def _put() -> None:
        row = db.query(models.DailyReportDraft).filter(models.DailyReportDraft.user_id == current_user.id,
                                                       models.DailyReportDraft.day == day).first()
        if row is None:
            row = models.DailyReportDraft(user_id=current_user.id, day=day)
            db.add(row)
        row.data, row.group_id = data, group_id
        db.commit()

    from sqlalchemy.exc import IntegrityError

    try:
        _put()
    except IntegrityError:  # two tabs saved the first draft at once: the other one won — save over it
        db.rollback()
        _put()
    return {"saved": True}


@router.get("/auto-draft")
def get_auto_draft(report_date: str | None = None, db: Session = Depends(get_db),
                   current_user: models.User = Depends(get_current_user)):
    """স্বয়ংক্রিয় খসড়া: exactly what 12:00am would submit for this day if the person does not (their draft + the
    system's numbers for every box they left to the system). Read-only — nothing is saved."""
    from .. import report_autosubmit, report_reminders

    day = date.fromisoformat(_draft_day(report_date or models.bd_now().date().isoformat()))
    start, end = report_autosubmit._bounds(day)
    existing = db.query(models.DailyReport.id, models.DailyReport.submit_kind).filter(
        models.DailyReport.executive_id == current_user.id,
        models.DailyReport.report_date >= start, models.DailyReport.report_date < end,
    ).order_by(models.DailyReport.id.desc()).first()
    draft = db.query(models.DailyReportDraft).filter(models.DailyReportDraft.user_id == current_user.id,
                                                     models.DailyReportDraft.day == day.isoformat()).first()
    activity = _report_activity(db, current_user.id, start, end)
    cfg = report_reminders.load(db)
    worked = report_autosubmit.worked(db, current_user, day, activity, draft)
    fields = report_autosubmit.report_fields(db, current_user, day, activity, draft)
    stages, conversions = task_stage_summary(db, start, end, current_user.id, fields.get("group_id"))
    db.commit()
    group = db.get(models.Group, fields["group_id"]) if fields.get("group_id") else None
    return {
        "date": day.isoformat(),
        "existing_report_id": existing[0] if existing else None,
        "existing_kind": (existing[1] or "manual") if existing else None,
        "has_draft": draft is not None,
        "draft_updated_at": draft.updated_at.isoformat() if draft and draft.updated_at else None,
        "worked": worked,
        "auto_submit_on": bool(cfg.get("auto_submit", True)),
        "will_submit": worked and bool(cfg.get("auto_submit", True)) and existing is None,
        "report": {**fields, "report_date": start.isoformat(), "executive_name": current_user.name,
                   "group_name": group.name if group else "", "stage_summary": stages, "stage_conversions": conversions,
                   "call_seconds": _call_seconds(db, current_user.id, start, end), "submit_kind": "auto"},
    }


@router.get("/guest-types")
def get_guest_types(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """Settings → দৈনিক রিপোর্ট: which stage counts as which guest type in the "দৈনিক কল হিসাব" table."""
    from .. import report_autofill

    return {"map": report_autofill.guest_type_map(db), "types": report_autofill.GUEST_TYPE_LABELS,
            "can_manage": _can_manage_report_fields(db, current_user)}


@router.put("/guest-types")
def save_guest_types(payload: dict[str, Any], db: Session = Depends(get_db),
                     current_user: models.User = Depends(get_current_user)):
    from .. import report_autofill

    if not _can_manage_report_fields(db, current_user):
        raise HTTPException(status_code=403, detail="রিপোর্টের ঘর বদলানোর অনুমতি নেই")
    mapping = payload.get("map")
    if not isinstance(mapping, dict):
        raise HTTPException(status_code=400, detail="স্টেজ ও ধরনের তালিকা ঠিক নেই")
    return {"map": report_autofill.save_guest_type_map(db, mapping), "types": report_autofill.GUEST_TYPE_LABELS,
            "can_manage": True}


def notify_reviewers(db: Session, group_id: str, text: str, url: str, kind: str = "report_submitted") -> None:
    """The group's report reviewers (reports.feedback in that group, active) get a notification."""
    reviewer_ids = (
        db.query(models.GroupMember.user_id)
        .join(models.RolePermission, models.RolePermission.role_id == models.GroupMember.role_id)
        .filter(models.GroupMember.group_id == group_id, models.RolePermission.permission == "reports.feedback")
        .distinct()
    )
    for reviewer in db.query(models.User).filter(models.User.id.in_(reviewer_ids), models.User.is_active.is_(True)).all():
        notify(db, reviewer.id, text, kind, url)


@router.get("/prefill")
def report_prefill(
    report_date: str,
    group_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    try:
        selected = datetime.strptime(report_date, "%Y-%m-%d")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="রিপোর্টের সঠিক তারিখ দিন") from exc
    day_end = selected + timedelta(days=1)
    memberships = get_memberships(db, current_user.id)
    group_ids = {membership.group_id for membership in memberships}
    if group_id and group_id not in group_ids:
        raise HTTPException(status_code=403, detail="এই গ্রুপের রিপোর্টের ডেটা দেখার অনুমতি নেই")
    if group_id is None and len(group_ids) == 1:
        group_id = next(iter(group_ids))
    stages, conversions = task_stage_summary(db, selected, day_end, current_user.id, group_id)
    last = (
        db.query(models.DailyReport)
        .filter(models.DailyReport.executive_id == current_user.id)
        .order_by(models.DailyReport.created_at.desc())
        .first()
    )
    existing = db.query(models.DailyReport.id, models.DailyReport.submit_kind).filter(
        models.DailyReport.executive_id == current_user.id,
        models.DailyReport.report_date >= selected, models.DailyReport.report_date < day_end,
    ).order_by(models.DailyReport.id.desc()).first()
    activity = _report_activity(db, current_user.id, selected, day_end)
    from .. import report_autofill

    system = report_autofill.autofill(db, current_user.id, selected, day_end)
    db.commit()
    return {
        "date": report_date,
        # "দৈনিক কল হিসাব" per guest type + "সংযোগায়নের সময়" from the day's calls (report_autofill.py)
        "call_counts": system["call_counts"],
        "connection_times": system["connection_times"],
        "call_summaries": system["call_summaries"],  # AI call summaries of the day — put into the report on its own
        "existing_report_id": existing[0] if existing else None,
        "existing_kind": (existing[1] or "manual") if existing else None,  # manual | auto | absent
        "call_seconds": _call_seconds(db, current_user.id, selected, day_end),
        "name": current_user.name,
        "phone": current_user.phone or "",
        "designation": current_user.designation or "",
        "center": current_user.center or "",
        "stage_summary": stages,
        "stage_conversions": conversions,
        # numbers from the system for this day (calls, contacts, registrations …)
        "activity": activity,
        # "আগের রিপোর্ট থেকে" — the last report's reusable answers
        "previous": {
            "center": last.center or "",
            "purpose": last.purpose or "",
            "specific_program": last.specific_program or "",
            "contact_target": last.contact_target or "",
            "custom_labels": [row.get("label") for row in ((last.extra_data or {}).get("_custom") or []) if isinstance(row, dict)],
        } if last else None,
    }


@router.get("/groups", dependencies=[Depends(require_any_perm("reports.view", "reports.feedback"))])
def report_groups(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if current_user.is_super_admin:
        query = db.query(models.Group).filter(models.Group.is_active.is_(True))
    else:
        if not has_perm(db, current_user, "reports.feedback"):
            raise HTTPException(status_code=403, detail="রিপোর্ট পরিচালনার অনুমতি আপনার নেই")
        group_ids = managed_group_ids(db, current_user, "reports.feedback") or set()
        query = db.query(models.Group).filter(models.Group.id.in_(group_ids)) if group_ids else db.query(models.Group).filter(False)
    return [{"id": group.id, "name": group.name} for group in query.order_by(models.Group.name).all()]


def _user_names(db: Session, ids) -> dict[str, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict(db.query(models.User.id, models.User.name).filter(models.User.id.in_(ids)).all())


def _to_out(db: Session, r: models.DailyReport, *, include_summary: bool = True, names: dict[str, str] | None = None) -> schemas.DailyReportOut:
    if names is None:
        names = _user_names(db, (r.seen_by, r.feedback_by))
    stages, conversions = [], []
    call_seconds = 0
    if include_summary:
        selected = r.report_date or r.created_at
        day_start = selected.replace(hour=0, minute=0, second=0, microsecond=0)
        stages, conversions = task_stage_summary(db, day_start, day_start + timedelta(days=1), r.executive_id, r.group_id)
        call_seconds = _call_seconds(db, r.executive_id, day_start, day_start + timedelta(days=1))
    return schemas.DailyReportOut(
        id=r.id,
        executive_id=r.executive_id,
        executive_name=r.executive.name if r.executive else None,
        group_id=r.group_id,
        group_name=r.group.name if r.group else None,
        report_date=r.report_date,
        designation=r.designation or "",
        mobile=r.mobile or "",
        center=r.center or "",
        purpose=r.purpose or "",
        specific_program=r.specific_program or "",
        contact_target=r.contact_target or "",
        **{k: int(getattr(r, k) or 0) for k in (
            "received_promaster", "received_graduate", "received_associate", "received_brandnew",
            "notreceived_promaster", "notreceived_graduate", "notreceived_associate", "notreceived_brandnew")},
        time1_start=r.time1_start or "",
        time1_end=r.time1_end or "",
        time2_start=r.time2_start or "",
        time2_end=r.time2_end or "",
        time3_start=r.time3_start or "",
        time3_end=r.time3_end or "",
        meditation_before=r.meditation_before or "",
        prayer_after=r.prayer_after or "",
        positives=r.positives or "",
        challenges=r.challenges or "",
        suggestions=r.suggestions or "",
        admin_feedback=r.admin_feedback or "",
        seen_at=r.seen_at,
        seen_by_name=names.get(r.seen_by) if r.seen_by else None,
        feedback_at=r.feedback_at,
        feedback_by_name=names.get(r.feedback_by) if r.feedback_by else None,
        feedback_seen_at=(r.feedback_seen_at if r.feedback_seen_at and r.feedback_at and r.feedback_seen_at >= r.feedback_at
                          and r.admin_feedback else None),
        extra_data=dict(r.extra_data or {}),
        created_at=r.created_at,
        stage_summary=stages,
        stage_conversions=conversions,
        call_seconds=call_seconds,
        submit_kind=r.submit_kind or "manual",
        edited_at=r.edited_at,
    )


@router.get("", response_model=list[schemas.DailyReportOut], dependencies=[Depends(require_any_perm("reports.view", "reports.feedback"))])
def list_reports(
    response: Response,
    group_id: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    include_summary: bool = False,
    limit: int = Query(30, ge=1, le=50),
    cursor: str | None = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    q = db.query(models.DailyReport)
    if current_user.is_super_admin:
        if group_id:
            q = q.filter(models.DailyReport.group_id == group_id)
    elif has_perm(db, current_user, "reports.feedback"):
        group_ids = managed_group_ids(db, current_user, "reports.feedback") or set()
        if group_id:
            if group_id not in group_ids:
                raise HTTPException(status_code=403, detail="এই গ্রুপের রিপোর্ট দেখার অনুমতি নেই")
            q = q.filter(models.DailyReport.group_id == group_id)
        else:
            q = q.filter(models.DailyReport.group_id.in_(group_ids)) if group_ids else q.filter(False)
    else:
        q = q.filter(models.DailyReport.executive_id == current_user.id)
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=400, detail="শেষের তারিখ শুরুর তারিখের আগে হতে পারে না")
    if date_from:
        q = q.filter(models.DailyReport.report_date >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        q = q.filter(models.DailyReport.report_date < datetime.combine(date_to + timedelta(days=1), datetime.min.time()))
    reports = keyset_page(
        q, response, [models.DailyReport.created_at, models.DailyReport.id],
        desc=True, limit=limit, cursor=cursor,
    )
    names = _user_names(db, [x for r in reports for x in (r.seen_by, r.feedback_by)])
    return [_to_out(db, r, include_summary=include_summary, names=names) for r in reports]


@router.get("/mine", response_model=list[schemas.DailyReportOut])
def list_my_reports(
    response: Response,
    limit: int = Query(30, ge=1, le=50),
    cursor: str | None = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    reports = keyset_page(
        db.query(models.DailyReport).filter(models.DailyReport.executive_id == current_user.id),
        response, [models.DailyReport.created_at, models.DailyReport.id],
        desc=True, limit=limit, cursor=cursor,
    )
    names = _user_names(db, [x for r in reports for x in (r.seen_by, r.feedback_by)])
    return [_to_out(db, r, include_summary=False, names=names) for r in reports]


@router.get("/{report_id}", response_model=schemas.DailyReportOut)
def get_report(
    report_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    report = db.query(models.DailyReport).filter(models.DailyReport.id == report_id).first()
    if report is None:
        raise HTTPException(status_code=404, detail="রিপোর্ট পাওয়া যায়নি")
    can_review = (
        not current_user.is_super_admin
        and has_perm(db, current_user, "reports.feedback")
        and report.group_id in (managed_group_ids(db, current_user, "reports.feedback") or set())
    )
    if not current_user.is_super_admin and report.executive_id != current_user.id and not can_review:
        raise HTTPException(status_code=403, detail="এই রিপোর্ট দেখার অনুমতি নেই")
    if report.seen_at is None and report.executive_id != current_user.id and can_review:
        # the first reviewer to open it marks it "দেখা হয়েছে" for everyone
        report.seen_by, report.seen_at = current_user.id, datetime.now(BD_TZ).replace(tzinfo=None)
        db.commit()
        db.refresh(report)
    return _to_out(db, report)


@router.post("", response_model=schemas.DailyReportOut)
def create_report(
    payload: schemas.DailyReportCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    selected = payload.report_date or models.bd_now()
    if selected.tzinfo is not None:
        selected = selected.astimezone(BD_TZ).replace(tzinfo=None)
    selected = selected.replace(hour=0, minute=0, second=0, microsecond=0)
    if selected.date() > models.bd_now().date():
        raise HTTPException(status_code=400, detail="ভবিষ্যতের তারিখে রিপোর্ট জমা দেওয়া যাবে না")
    # Lock one user for the check + insert transaction: simultaneous submissions
    # from two tabs cannot both pass the daily duplicate check.
    db.query(models.User.id).filter(models.User.id == current_user.id).with_for_update().one()
    existing = db.query(models.DailyReport.id, models.DailyReport.submit_kind).filter(
        models.DailyReport.executive_id == current_user.id,
        models.DailyReport.report_date >= selected,
        models.DailyReport.report_date < selected + timedelta(days=1),
    ).first()
    if existing and existing[1] == "absent":
        raise HTTPException(status_code=409, detail="এই তারিখে কোনো কাজ বা রিপোর্ট না থাকায় আপনি অনুপস্থিত হিসেবে গণ্য হয়েছেন — এখন আর রিপোর্ট জমা দেওয়া যাবে না।")
    if existing:
        raise HTTPException(status_code=409, detail="এই তারিখে আপনার রিপোর্ট ইতিমধ্যে জমা হয়েছে। দিনে একটি রিপোর্ট জমা দেওয়া যাবে — বদলাতে রিপোর্টটি খুলে সম্পাদনা করুন।")
    report_data = payload.model_dump()
    report_data["report_date"] = selected
    _check_report_body(db, report_data)
    from .. import report_autofill  # the day's AI call summaries go in on their own (call_summary.py)

    report_data["extra_data"] = report_autofill.attach_call_summaries(db, current_user.id, selected, selected + timedelta(days=1),
                                                                      report_data["extra_data"])
    memberships = get_memberships(db, current_user.id)
    group_ids = {membership.group_id for membership in memberships}
    group_id = report_data.get("group_id")
    if group_id is None and len(group_ids) == 1:
        group_id = next(iter(group_ids))
    if group_id is not None and (not db.query(models.Group.id).filter(models.Group.id == group_id, models.Group.is_active.is_(True)).first()):
        raise HTTPException(status_code=404, detail="গ্রুপ পাওয়া যায়নি")
    if group_id is not None and group_id not in group_ids and not current_user.is_super_admin:
        raise HTTPException(status_code=403, detail="এই গ্রুপে রিপোর্ট জমা দেওয়ার অনুমতি নেই")
    report_data["group_id"] = group_id
    report_data["designation"] = (report_data.get("designation") or "").strip() or (current_user.designation or "")
    report_data["mobile"] = (report_data.get("mobile") or "").strip() or (current_user.phone or "")
    report_data["center"] = (report_data.get("center") or "").strip() or (current_user.center or "")
    report = models.DailyReport(executive_id=current_user.id, submit_kind="manual", **report_data)
    db.add(report)
    db.flush()
    # the server draft of that day is done with
    db.query(models.DailyReportDraft).filter(models.DailyReportDraft.user_id == current_user.id,
                                             models.DailyReportDraft.day == selected.date().isoformat()).delete(synchronize_session=False)

    if group_id:
        notify_reviewers(db, group_id, f"{current_user.name} নতুন দৈনিক রিপোর্ট জমা দিয়েছেন", f"/admin/reports?r={report.id}")

    db.commit()
    db.refresh(report)
    return _to_out(db, report)


def _check_report_body(db: Session, report_data: dict[str, Any]) -> None:
    """The same checks for a new report and an edit: time pairs, extra fields, required admin fields."""
    for i in range(1, 4):
        start_time, end_time = report_data[f"time{i}_start"], report_data[f"time{i}_end"]
        if bool(start_time) != bool(end_time) or any(value and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value) for value in (start_time, end_time)):
            raise HTTPException(status_code=400, detail="প্রতিটি সংযোগায়নের সঠিক শুরু ও শেষ সময় দিন")
    report_data["extra_data"] = _clean_extra(db, report_data.get("extra_data"))
    missing = [f["label"] for f in _custom_report_fields(db) if f.get("required") and not report_data["extra_data"].get(f["key"])]
    if missing:
        raise HTTPException(status_code=400, detail=f'"{missing[0]}" ঘরটি পূরণ করুন')


@router.patch("/{report_id}", response_model=schemas.DailyReportOut)
def edit_report(
    report_id: int,
    payload: schemas.DailyReportCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """The owner edits their own submitted report — one they submitted or one submitted for them at 12:00am.
    The date and group stay; an "absent" day has no report to edit. The group's reviewers are told."""
    report = db.query(models.DailyReport).filter(models.DailyReport.id == report_id).with_for_update().first()
    if report is None:
        raise HTTPException(status_code=404, detail="রিপোর্ট পাওয়া যায়নি")
    if report.executive_id != current_user.id:
        raise HTTPException(status_code=403, detail="শুধু নিজের রিপোর্ট সম্পাদনা করা যায়")
    if report.submit_kind == "absent":
        raise HTTPException(status_code=400, detail="এই দিন অনুপস্থিত গণ্য হয়েছে — সম্পাদনার মতো কোনো রিপোর্ট নেই")
    data = payload.model_dump(exclude={"report_date", "group_id"})
    _check_report_body(db, data)
    if report.report_date:  # the day's AI call summaries are the server's, refreshed on every edit
        from .. import report_autofill

        day_start = report.report_date.replace(hour=0, minute=0, second=0, microsecond=0)
        data["extra_data"] = report_autofill.attach_call_summaries(db, current_user.id, day_start, day_start + timedelta(days=1),
                                                                   data["extra_data"])
    data["designation"] = (data.get("designation") or "").strip() or (report.designation or current_user.designation or "")
    data["mobile"] = (data.get("mobile") or "").strip() or (report.mobile or current_user.phone or "")
    data["center"] = (data.get("center") or "").strip() or (report.center or current_user.center or "")
    for key, value in data.items():
        setattr(report, key, value)
    report.edited_at, report.edited_by = models.bd_now(), current_user.id
    if report.group_id:
        day = (report.report_date or report.created_at).strftime("%d/%m/%Y")
        notify_reviewers(db, report.group_id, f"{current_user.name} {day}-এর দৈনিক রিপোর্ট সম্পাদনা করেছেন",
                         f"/admin/reports?r={report.id}", "report_edited")
    db.commit()
    db.refresh(report)
    return _to_out(db, report)


@router.patch("/{report_id}/feedback", response_model=schemas.DailyReportOut, dependencies=[Depends(require_any_perm("reports.feedback"))])
def give_feedback(
    report_id: int,
    payload: schemas.DailyReportFeedback,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    report = db.query(models.DailyReport).filter(models.DailyReport.id == report_id).first()
    if report is None:
        raise HTTPException(status_code=404, detail="রিপোর্ট পাওয়া যায়নি")
    group_ids = managed_group_ids(db, current_user, "reports.feedback") or set()
    # a Super Admin may answer any group's report; a group admin only the reports of groups they manage
    if not current_user.is_super_admin and (not has_perm(db, current_user, "reports.feedback") or report.group_id not in group_ids):
        raise HTTPException(status_code=403, detail="এই রিপোর্টে মতামত দেওয়ার অনুমতি নেই")
    now = datetime.now(BD_TZ).replace(tzinfo=None)
    report.admin_feedback = payload.admin_feedback
    report.feedback_by, report.feedback_at = current_user.id, now
    if report.seen_at is None:
        report.seen_by, report.seen_at = current_user.id, now
    if report.executive_id == current_user.id:
        report.feedback_seen_at = now  # feedback on one's own report: they have seen it
    notify(db, report.executive_id, "আপনার রিপোর্টে এডমিন মতামত দিয়েছেন", "report_feedback", f"/admin/reports?view=detail&r={report.id}&rt=feedback")
    db.commit()
    db.refresh(report)
    return _to_out(db, report)


@router.post("/{report_id}/feedback/seen", response_model=schemas.DailyReportOut)
def mark_feedback_seen(
    report_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """The report's owner opened the admin feedback: the reviewers' "মতামত দেওয়া" list shows "দেখেছেন".
    Only the owner can mark it; a later feedback (newer feedback_at) shows as unseen again."""
    report = db.query(models.DailyReport).filter(models.DailyReport.id == report_id).first()
    if report is None:
        raise HTTPException(status_code=404, detail="রিপোর্ট পাওয়া যায়নি")
    if report.executive_id != current_user.id:
        raise HTTPException(status_code=403, detail="শুধু রিপোর্টের মালিক মতামত দেখা চিহ্নিত করতে পারেন")
    if report.admin_feedback and report.feedback_at and (report.feedback_seen_at is None or report.feedback_seen_at < report.feedback_at):
        report.feedback_seen_at = datetime.now(BD_TZ).replace(tzinfo=None)
        db.commit()
        db.refresh(report)
    return _to_out(db, report)
