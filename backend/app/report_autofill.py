"""Daily report: the parts of the form the system can count by itself, besides ``routers.reports._report_activity``.

* ``call_counts`` — the "দৈনিক কল হিসাব" table: calls received / not received per guest type
  (প্রো-মাস্টার · গ্র্যাজুয়েট · অ্যাসোসিয়েট · নিউ). The same calls as ``calls_total`` (call results saved with
  the task form of tasks completed that day); the guest's type comes from the guest's stage through
  ``guest_type_map`` (Settings → দৈনিক রিপোর্ট → "স্টেজ থেকে অতিথির ধরন"). A stage not in the map = নিউ.
* ``connection_times`` — "সংযোগায়নের সময়": the day's calls grouped into sittings (a gap over ``GAP_MINUTES``
  starts a new one), each with its start / end and how many calls.

The form shows them with a ⚡ mark; a box the person changes stays as written (``extra_data.__auto``), and the
12:00am auto-submit (report_autosubmit.report_fields) uses the same numbers for every box left to the system.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from . import models
from . import stages as guest_stages

GUEST_TYPES = ("promaster", "graduate", "associate", "brandnew")
GUEST_TYPE_LABELS = {"promaster": "প্রো-মাস্টার", "graduate": "গ্র্যাজুয়েট", "associate": "অ্যাসোসিয়েট",
                     "brandnew": "নিউ"}
COUNT_KEYS = tuple(f"{a}_{t}" for a in ("received", "notreceived") for t in GUEST_TYPES)
MAP_KEY = "report_guest_type_map"
DEFAULT_MAP = {"QPM": "promaster", "QG": "graduate", "Quantier": "graduate", "Ardentiar": "graduate",
               "Organier": "graduate", "Associate": "associate"}
GAP_MINUTES = 30
MAX_SITTINGS = 8


# ── stage → guest type ──────────────────────────────────────────────────────


def guest_type_map(db: Session) -> dict[str, str]:
    """{stage: type} for every configured stage (unmapped = brandnew)."""
    row = db.query(models.AppSetting.value).filter(models.AppSetting.key == MAP_KEY).scalar()
    try:
        stored = json.loads(row) if row else None
    except ValueError:
        stored = None
    base = stored if isinstance(stored, dict) else DEFAULT_MAP
    folded = {str(k).casefold(): v for k, v in base.items() if v in GUEST_TYPES}
    return {stage: folded.get(stage.casefold(), "brandnew") for stage in guest_stages.get_stages(db)}


def save_guest_type_map(db: Session, mapping: dict[str, Any]) -> dict[str, str]:
    stages = guest_stages.get_stages(db)
    clean = {stage: str(mapping.get(stage) or "brandnew") for stage in stages}
    clean = {k: (v if v in GUEST_TYPES else "brandnew") for k, v in clean.items()}
    payload = json.dumps(clean, ensure_ascii=False)
    row = db.query(models.AppSetting).filter(models.AppSetting.key == MAP_KEY).first()
    if row is None:
        db.add(models.AppSetting(key=MAP_KEY, label="Report: guest type per stage", category="reports",
                                 is_secret=False, value=payload))
    else:
        row.value = payload
    db.commit()
    return guest_type_map(db)


def _type_of(stage: str | None, mapping: dict[str, str]) -> str:
    label = str(stage or "").strip().casefold()
    for key, value in mapping.items():
        if key.casefold() == label:
            return value
    return "brandnew"


# ── the counts ──────────────────────────────────────────────────────────────


def call_counts(db: Session, user_id: str, start: datetime, end: datetime) -> dict[str, int]:
    start, end = start.replace(tzinfo=None), end.replace(tzinfo=None)
    rows = _call_rows(db, user_id, start, end)
    mapping = guest_type_map(db)
    out = {key: 0 for key in COUNT_KEYS}
    for received, customer_stage, task_stage in rows:
        kind = _type_of(customer_stage or task_stage, mapping)
        out[f"{'received' if received else 'notreceived'}_{kind}"] += 1
    return out


def _call_rows(db: Session, user_id: str, start: datetime, end: datetime):
    M = models
    return (
        db.query(M.CallLog.received, M.Customer.stage, M.Task.stage)
        .join(M.Task, M.Task.id == M.CallLog.task_id)
        .outerjoin(M.Customer, M.Customer.id == M.Task.customer_id)
        .filter(M.CallLog.executive_id == user_id, M.CallLog.started_at.is_(None),
                M.Task.status == "completed", M.Task.completed_at >= start, M.Task.completed_at < end)
        .all()
    )


def connection_times(db: Session, user_id: str, start: datetime, end: datetime) -> list[dict[str, str]]:
    """The day's calls as sittings: [{start: "HH:MM", end: "HH:MM", note: "সিস্টেম: ৫টি কল"}]."""
    start, end = start.replace(tzinfo=None), end.replace(tzinfo=None)
    M = models
    spans: list[tuple[datetime, datetime, bool]] = []
    for started, ended, created, seconds in db.query(
        M.CallLog.started_at, M.CallLog.ended_at, M.CallLog.created_at, M.CallLog.duration_seconds,
    ).filter(M.CallLog.executive_id == user_id, M.CallLog.created_at >= start, M.CallLog.created_at < end).all():
        seconds = max(0, int(seconds or 0))
        created = created.replace(tzinfo=None) if created else None
        if started:  # softphone: the real start / end
            s = started.replace(tzinfo=None)
            e = ended.replace(tzinfo=None) if ended else s + timedelta(seconds=seconds)
            spans.append((s, max(s, e), False))
        elif created:  # saved with the task form right after the call
            spans.append((created - timedelta(seconds=seconds), created, True))
    if not spans:
        return []
    spans.sort()
    sittings: list[list[Any]] = []
    for s, e, counted in spans:
        if sittings and s <= sittings[-1][1] + timedelta(minutes=GAP_MINUTES):
            sittings[-1][1] = max(sittings[-1][1], e)
            sittings[-1][2] += 1 if counted else 0
            sittings[-1][3] += 1
        else:
            sittings.append([s, e, 1 if counted else 0, 1])
    out = []
    digits = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
    for s, e, counted, total in sittings[:MAX_SITTINGS]:
        s = max(s, start)
        e = min(e, end - timedelta(minutes=1))
        if e - s < timedelta(minutes=1):
            e = s + timedelta(minutes=1)
        calls = counted or total
        out.append({"start": s.strftime("%H:%M"), "end": e.strftime("%H:%M"),
                    "note": f"সিস্টেম: {str(calls).translate(digits)}টি কল"})
    return out


MAX_CALL_SUMMARIES = 40


def call_summaries(db: Session, user_id: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
    """The day's AI call summaries of this person (call_summary.py) for the daily report: time, guest, summary,
    next step. Only finished summaries; the guest's NAME (no phone number — only its last 3 digits when no name)."""
    start, end = start.replace(tzinfo=None), end.replace(tzinfo=None)
    M = models
    rows = (db.query(M.CallRecord).filter(M.CallRecord.user_id == user_id, M.CallRecord.started_at >= start,
                                          M.CallRecord.started_at < end, M.CallRecord.ai_summary.isnot(None))
            .order_by(M.CallRecord.started_at).limit(500).all())
    out: list[dict[str, Any]] = []
    for row in rows:
        data = row.ai_summary if isinstance(row.ai_summary, dict) else {}
        if data.get("status") != "done" or not data.get("summary"):
            continue
        digits = "".join(ch for ch in (row.phone or "") if ch.isdigit())
        guest = (row.customer.full_name if row.customer is not None else "") or (f"…{digits[-3:]}" if digits else "অতিথি")
        out.append({"id": row.id, "at": row.started_at.strftime("%H:%M") if row.started_at else "", "guest": guest[:80],
                    "summary": str(data.get("summary") or "")[:600], "next_step": str(data.get("next_step") or "")[:300],
                    "disposition": data.get("disposition") or ""})
        if len(out) >= MAX_CALL_SUMMARIES:
            break
    return out


def autofill(db: Session, user_id: str, start: datetime, end: datetime) -> dict[str, Any]:
    return {"call_counts": call_counts(db, user_id, start, end),
            "connection_times": connection_times(db, user_id, start, end),
            "call_summaries": call_summaries(db, user_id, start, end)}


def attach_call_summaries(db: Session, user_id: str, start: datetime, end: datetime, extra: dict[str, Any]) -> dict[str, Any]:
    """The report's extra_data with the day's AI call summaries put in by the server (never what the browser sent)."""
    out = {k: v for k, v in (extra or {}).items() if k != "call_summaries"}
    items = call_summaries(db, user_id, start, end)
    if items:
        out["call_summaries"] = items
    return out
