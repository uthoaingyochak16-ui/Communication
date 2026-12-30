"""কল ম্যানেজমেন্ট (/admin/calls): SIP trunk call dashboard, records, call details, live calls,
employee tracking, monthly bill, call rates and per-person limits.

Who sees what (call_center.scope_query): Super Admin → every call; calls.recordings → the calls of their own
group(s)' members; calls.make only → their own calls. Rates / budget / limits: calls.billing.
"""
from __future__ import annotations

import asyncio
import csv
import io
import os
import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from .. import call_center, call_providers, call_summary, models, permissions
from ..auth import get_current_user
from ..config import settings
from ..database import get_db

router = APIRouter(prefix="/api/calls", tags=["call_center"])

SECTION_PERMS = ("calls.make", "calls.recordings", "calls.billing")
STATUS_LABELS = {"answered": "রিসিভ হয়েছে", "missed": "রিসিভ হয়নি", "failed": "ব্যর্থ", "calling": "রিং হচ্ছে",
                 "talking": "কথা চলছে"}


def section_user(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)) -> models.User:
    if current_user.is_super_admin or any(permissions.has_perm(db, current_user, p) for p in SECTION_PERMS):
        return current_user
    raise HTTPException(status_code=403, detail="কল ম্যানেজমেন্ট দেখার অনুমতি নেই")


def _cell(value: Any) -> Any:
    """CSV: a text cell starting with = + - @ would run as a formula in Excel — keep it as text."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def _money(value: float) -> float:
    return round(value or 0.0, 2)


def _row_out(row: models.CallRecord, now: datetime) -> dict[str, Any]:
    return {
        "id": row.id, "user_id": row.user_id, "user_name": row.user.name if row.user else "",
        "user_image": (row.user.profile_image_url or "") if row.user else "",
        "customer_id": row.customer_id, "customer_name": row.customer.full_name if row.customer else "",
        "task_id": row.task_id, "phone": row.phone, "provider": row.provider, "sip_number": row.sip_number,
        "direction": row.direction or "out", "status": call_center.status_of(row, now), "end_cause": row.end_cause,
        "started_at": row.started_at, "answered_at": row.answered_at, "ended_at": row.ended_at,
        "duration_seconds": row.duration_seconds or 0, "billable_seconds": row.billable_seconds or 0,
        "rate_per_min": row.rate_per_min, "rate_name": row.rate_name or "", "cost": _money(row.cost or 0),
        "disposition": row.disposition or "", "note": row.note or "",
        "recording_available": bool(row.recording_file), "record_requested": bool(row.record_requested),
    }


def _filtered(db: Session, user: models.User, start: Optional[str], end: Optional[str], user_id: str = "",
              status: str = "", q: str = "", recording: str = "", disposition: str = "", direction: str = ""):
    t0, t1, _d0, _d1 = call_center.period(start, end)
    query = call_center.scope_query(db.query(models.CallRecord), db, user).filter(
        models.CallRecord.started_at >= t0, models.CallRecord.started_at < t1)
    if user_id:
        if not call_center.may_see_user(db, user, user_id):
            raise HTTPException(status_code=403, detail="এই কর্মীর কল দেখার অনুমতি নেই")
        query = query.filter(models.CallRecord.user_id == user_id)
    if status == "failed":
        stale = models.bd_now() - call_center.STALE_AFTER
        query = query.filter(or_(models.CallRecord.status == "failed",
                                 (models.CallRecord.status.in_(("calling", "talking")) & models.CallRecord.ended_at.is_(None)
                                  & (models.CallRecord.started_at < stale))))
    elif status in ("answered", "missed"):
        query = query.filter(models.CallRecord.status == status)
    if direction in ("in", "out"):  # ইনকামিং / আউটগোয়িং
        query = query.filter(models.CallRecord.direction == direction)
    if recording == "yes":
        query = query.filter(models.CallRecord.recording_file.isnot(None))
    if disposition:
        query = query.filter(models.CallRecord.disposition == disposition)
    text = (q or "").strip()
    if text:
        like = f"%{text}%"
        digits = call_providers.clean_phone(text).lstrip("+")
        conds = [models.CallRecord.phone.ilike(like), models.CallRecord.note.ilike(like),
                 models.CallRecord.customer.has(models.Customer.full_name.ilike(like)),
                 models.CallRecord.user.has(models.User.name.ilike(like))]
        if len(digits) >= 4:
            conds.append(models.CallRecord.phone.ilike(f"%{digits[-10:]}%"))
        query = query.filter(or_(*conds))
    return query


@router.get("/me")
def my_access(db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    rates = call_center.load_rates(db)
    limit = (call_center.load_limits(db).get(user.id) or {}).get("monthly_minutes") or 0
    return {
        "sees_team": call_center.sees_team(db, user),
        "can_billing": permissions.has_perm(db, user, "calls.billing"),
        "can_call": permissions.has_perm(db, user, "calls.make"),
        "can_numbers": permissions.has_perm(db, user, "calls.view_numbers") or permissions.has_perm(db, user, "calls.manage_providers"),
        # a group admin SEES the call settings (their own group's people only); changing them: calls.billing / Super Admin
        "can_recording_settings": call_center.sees_team(db, user),
        "can_add_contact": permissions.has_perm(db, user, "guests.manage") or permissions.has_perm(db, user, "tasks.manual_entry"),
        "currency": rates["currency"],
        "my_limit_minutes": limit, "my_minutes_used": call_center.minutes_used(db, user.id),
        "dispositions": list(call_center.DISPOSITIONS),
    }


@router.get("/summary")
def summary(start: Optional[str] = None, end: Optional[str] = None, user_id: str = "",
            db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    """KPIs + day / hour series for the dashboard."""
    _t0, _t1, d0, d1 = call_center.period(start, end)
    rows = _filtered(db, user, start, end, user_id).options(joinedload(models.CallRecord.user)).all()
    now = models.bd_now()
    by_day: dict[str, dict[str, Any]] = {}
    day = d0
    while day <= d1:
        by_day[day.isoformat()] = {"day": day.isoformat(), "answered": 0, "missed": 0, "failed": 0, "minutes": 0.0, "cost": 0.0}
        day += timedelta(days=1)
    by_hour = [{"hour": h, "calls": 0, "answered": 0} for h in range(24)]
    people: dict[str, dict[str, Any]] = {}
    dispositions: dict[str, int] = defaultdict(int)
    totals = {"calls": 0, "answered": 0, "missed": 0, "failed": 0, "live": 0, "talk_seconds": 0, "cost": 0.0,
              "recordings": 0, "guests": 0, "longest_seconds": 0}
    guests = set()
    for row in rows:
        status = call_center.status_of(row, now)
        totals["calls"] += 1
        if status in ("calling", "talking"):
            totals["live"] += 1
        elif status in totals:
            totals[status] += 1
        seconds = row.duration_seconds or 0
        totals["talk_seconds"] += seconds
        totals["longest_seconds"] = max(totals["longest_seconds"], seconds)
        totals["cost"] += row.cost or 0
        totals["recordings"] += 1 if row.recording_file else 0
        guests.add(row.customer_id or row.phone)
        if row.disposition:
            dispositions[row.disposition] += 1
        key = row.started_at.date().isoformat() if row.started_at else None
        if key in by_day:
            bucket = by_day[key]
            if status in ("answered", "missed", "failed"):
                bucket[status] += 1
            bucket["minutes"] = round(bucket["minutes"] + seconds / 60.0, 1)
            bucket["cost"] = _money(bucket["cost"] + (row.cost or 0))
        if row.started_at:
            by_hour[row.started_at.hour]["calls"] += 1
            by_hour[row.started_at.hour]["answered"] += 1 if status == "answered" else 0
        person = people.setdefault(row.user_id or "", {"user_id": row.user_id, "name": row.user.name if row.user else "—",
                                                       "calls": 0, "answered": 0, "talk_seconds": 0, "cost": 0.0})
        person["calls"] += 1
        person["answered"] += 1 if status == "answered" else 0
        person["talk_seconds"] += seconds
        person["cost"] = _money(person["cost"] + (row.cost or 0))
    totals["guests"] = len(guests)
    totals["cost"] = _money(totals["cost"])
    finished = totals["answered"] + totals["missed"] + totals["failed"]
    totals["answer_rate"] = round(100.0 * totals["answered"] / finished, 1) if finished else 0.0
    totals["avg_talk_seconds"] = int(totals["talk_seconds"] / totals["answered"]) if totals["answered"] else 0
    top = sorted(people.values(), key=lambda p: (-p["talk_seconds"], -p["calls"]))[:8]
    return {"start": d0.isoformat(), "end": d1.isoformat(), "totals": totals, "by_day": list(by_day.values()),
            "by_hour": by_hour, "top_people": top,
            "dispositions": [{"key": k, "count": v} for k, v in sorted(dispositions.items(), key=lambda kv: -kv[1])],
            "currency": call_center.load_rates(db)["currency"]}


@router.get("/records")
def records(start: Optional[str] = None, end: Optional[str] = None, user_id: str = "", status: str = "", q: str = "",
            recording: str = "", disposition: str = "", direction: str = "", page: int = 1, size: int = 50,
            db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    query = _filtered(db, user, start, end, user_id, status, q, recording, disposition, direction)
    total = query.count()
    size = max(10, min(size, 200))
    page = max(1, page)
    rows = (query.options(joinedload(models.CallRecord.user), joinedload(models.CallRecord.customer))
            .order_by(models.CallRecord.started_at.desc(), models.CallRecord.id.desc())
            .offset((page - 1) * size).limit(size).all())
    now = models.bd_now()
    return {"total": total, "page": page, "size": size, "items": [_row_out(r, now) for r in rows]}


@router.get("/records/export.csv")
def export_records(start: Optional[str] = None, end: Optional[str] = None, user_id: str = "", status: str = "",
                   q: str = "", recording: str = "", disposition: str = "", direction: str = "",
                   db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    rows = (_filtered(db, user, start, end, user_id, status, q, recording, disposition, direction)
            .options(joinedload(models.CallRecord.user), joinedload(models.CallRecord.customer))
            .order_by(models.CallRecord.started_at.desc()).limit(50000).all())
    now = models.bd_now()
    buf = io.StringIO()
    buf.write("﻿")  # Excel opens Bangla correctly
    writer = csv.writer(buf)
    writer.writerow(["ID", "সময়", "কর্মী", "SIP নম্বর", "অতিথি", "ফোন", "অবস্থা", "কথা (সেকেন্ড)", "বিল (সেকেন্ড)",
                     "রেট", "রেট/মিনিট", "খরচ", "ফলাফল", "নোট", "কারণ", "দিক"])
    for row in rows:
        out = _row_out(row, now)
        writer.writerow([out["id"], out["started_at"].strftime("%Y-%m-%d %H:%M:%S") if out["started_at"] else "",
                         _cell(out["user_name"]), _cell(out["sip_number"]), _cell(out["customer_name"]), _cell(out["phone"]),
                         STATUS_LABELS.get(out["status"], out["status"]), out["duration_seconds"], out["billable_seconds"],
                         out["rate_name"], out["rate_per_min"] if out["rate_per_min"] is not None else "", out["cost"],
                         _cell(out["disposition"]), _cell(out["note"]), _cell(out["end_cause"]),
                         "ইনকামিং" if out["direction"] == "in" else "আউটগোয়িং"])
    name = f"calls-{call_center.period(start, end)[2]}-{call_center.period(start, end)[3]}.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _visible_record(db: Session, user: models.User, record_id: int) -> models.CallRecord:
    row = call_center.scope_query(db.query(models.CallRecord), db, user).filter(models.CallRecord.id == record_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="কল রেকর্ড পাওয়া যায়নি")
    return row


@router.get("/records/{record_id}")
def record_detail(record_id: int, db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    row = _visible_record(db, user, record_id)
    now = models.bd_now()
    out = _row_out(row, now)
    out["can_listen"] = call_center.may_hear(db, user, row) and bool(row.recording_file)
    out["recording_size"] = row.recording_size or 0
    out["can_edit"] = row.user_id == user.id or call_center.sees_team(db, user)
    task = db.get(models.Task, row.task_id) if row.task_id else None
    out["task_title"] = task.title if task is not None else ""
    out["customer"] = None
    if row.customer is not None and permissions.customer_visible(db, user, row.customer_id):
        c = row.customer
        out["customer"] = {"id": c.id, "name": c.full_name, "phone": c.mobile or ""}
    # other calls with the same number (that this person may see)
    local = call_providers.phone_formats(row.phone or "")["local"]
    history = []
    if local:
        same = models.CallRecord.phone == local if call_providers.is_internal(local) else models.CallRecord.phone.ilike(f"%{local[-10:]}%")
        others = (call_center.scope_query(db.query(models.CallRecord), db, user)
                  .options(joinedload(models.CallRecord.user))
                  .filter(models.CallRecord.id != row.id, same)
                  .order_by(models.CallRecord.started_at.desc()).limit(20).all())
        history = [{"id": o.id, "started_at": o.started_at, "status": call_center.status_of(o, now),
                    "duration_seconds": o.duration_seconds or 0, "user_name": o.user.name if o.user else "",
                    "disposition": o.disposition or ""} for o in others]
    out["history"] = history
    # AI সারাংশ (call_summary): the people who may hear the recording, and the caller themself (they were on the call)
    may_read = call_center.sees_team(db, user) or row.user_id == user.id
    out["ai_summary"] = call_summary.state_of(row) if may_read and row.ai_summary else None
    out["ai_summary_on"] = call_summary.enabled(db)
    out["can_summarize"] = may_read and bool(row.recording_file) and out["ai_summary_on"]
    out["can_followup"] = bool(out["customer"]) and permissions.has_perm(db, user, "guests.manage")
    out["timeline"] = [e for e in (
        {"at": row.started_at, "label": "কল শুরু"},
        {"at": row.answered_at, "label": "অতিথি রিসিভ করেছেন"} if row.answered_at else None,
        {"at": row.ended_at, "label": "কল শেষ" + (f" — {row.end_cause}" if row.end_cause else "")} if row.ended_at else None,
    ) if e]
    return out


class RecordEditIn(BaseModel):
    note: Optional[str] = Field(default=None, max_length=4000)
    disposition: Optional[str] = Field(default=None, max_length=40)


@router.patch("/records/{record_id}")
def edit_record(record_id: int, payload: RecordEditIn, db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    row = _visible_record(db, user, record_id)
    if row.user_id != user.id and not call_center.sees_team(db, user):
        raise HTTPException(status_code=403, detail="এই কলের তথ্য বদলানোর অনুমতি নেই")
    if payload.disposition is not None:
        if payload.disposition and payload.disposition not in call_center.DISPOSITIONS:
            raise HTTPException(status_code=400, detail="ফলাফল সঠিক নয়")
        row.disposition = payload.disposition or None
    if payload.note is not None:
        row.note = payload.note.strip() or None
    db.commit()
    return record_detail(record_id, db, user)


UPLOAD_EXTS = {"m4a", "mp3", "amr", "ogg", "oga", "opus", "wav", "aac", "3gp", "3gpp", "webm", "mp4", "flac"}
UPLOAD_MAX = 100 * 1024 * 1024


@router.post("/records/upload")
async def upload_recording(background: BackgroundTasks, file: UploadFile = File(...), phone: str = Form(..., max_length=40),
                           direction: str = Form("out"), started_at: str = Form(""), note: str = Form("", max_length=4000),
                           db: Session = Depends(get_db), user: models.User = Depends(permissions.require_perm("calls.make"))):
    """A call made with the mobile SIM / another app (WhatsApp, IMO …): the staff member uploads the phone's recording.
    It becomes the caller's own call record (no price, not in the SIP minute limit) and, when the setting is on, gets
    the AI summary like a softphone call."""
    from .call_logs import incoming_match

    name = os.path.basename(file.filename or "")
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in UPLOAD_EXTS:
        raise HTTPException(status_code=400, detail="অডিও ফাইল দিন (m4a, mp3, amr, ogg, wav, aac, 3gp, webm, mp4)")
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) < 6:
        raise HTTPException(status_code=400, detail="অতিথির সঠিক ফোন নম্বর দিন")
    if direction not in ("out", "in"):
        raise HTTPException(status_code=400, detail="কলের দিক সঠিক নয়")
    now = models.bd_now()
    when = now
    if started_at.strip():
        try:
            when = datetime.fromisoformat(started_at.strip())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="কলের সঠিক সময় দিন") from exc
        if when.tzinfo is not None:
            when = when.astimezone(models.BD_TZ).replace(tzinfo=None)
        if when > now + timedelta(minutes=5):
            raise HTTPException(status_code=400, detail="ভবিষ্যতের সময়ের কল আপলোড করা যায় না")
    data = await file.read(UPLOAD_MAX + 1)
    if not data:
        raise HTTPException(status_code=400, detail="ফাইলটি খালি")
    if len(data) > UPLOAD_MAX:
        raise HTTPException(status_code=413, detail="রেকর্ডিং সর্বোচ্চ 100 MB")
    match = incoming_match(db, user, phone)  # the guest with this number — only one this person may see
    row = models.CallRecord(user_id=user.id, customer_id=match["customer_id"], task_id=match["task_id"], phone=phone.strip(),
                            provider=call_center.UPLOAD_PROVIDER, sip_number="", direction=direction, status="answered",
                            started_at=when, answered_at=when, record_requested=True, note=note.strip() or None)
    db.add(row)
    db.flush()
    os.makedirs(settings.call_recordings_dir, exist_ok=True)
    stored = f"{row.id}-{uuid.uuid4().hex}.{ext}"
    path = os.path.join(settings.call_recordings_dir, stored)
    with open(path, "wb") as fh:
        fh.write(data)
    from .. import ai_audio

    seconds = await asyncio.to_thread(ai_audio.duration_of, path)
    row.duration_seconds = seconds
    row.ended_at = when + timedelta(seconds=seconds)
    row.recording_file, row.recording_size = stored, len(data)
    row.recording_mime = ai_audio.mime_of(name, file.content_type or "")
    call_center.apply_price(db, row)
    db.commit()
    if call_summary.enabled(db) and call_summary.mark_working(db, row):
        background.add_task(_summary_job, row.id)
    return record_detail(row.id, db, user)


@router.post("/records/{record_id}/summary")
async def make_summary(record_id: int, background: BackgroundTasks, db: Session = Depends(get_db),
                       user: models.User = Depends(section_user)):
    """(Re)make the AI summary of this call's recording — in the background; the panel asks again until it is done."""
    row = _visible_record(db, user, record_id)
    if not (call_center.sees_team(db, user) or row.user_id == user.id):
        raise HTTPException(status_code=403, detail="এই কলের সারাংশ করার অনুমতি নেই")
    if not call_summary.enabled(db):
        raise HTTPException(status_code=400, detail="সেটিংসে “রেকর্ডিং থেকে AI সারাংশ” বন্ধ আছে")
    if not row.recording_file:
        raise HTTPException(status_code=400, detail="এই কলের রেকর্ডিং নেই")
    if call_summary.mark_working(db, row):
        background.add_task(_summary_job, record_id)
    return record_detail(record_id, db, user)


async def _summary_job(record_id: int) -> None:
    from ..database import SessionLocal

    job_db = SessionLocal()
    try:
        await call_summary.make(job_db, record_id)
    except Exception:  # noqa: BLE001 - the row shows "failed" after STALE_MINUTES
        job_db.rollback()
    finally:
        job_db.close()


class SummaryApplyIn(BaseModel):
    note: bool = False
    disposition: bool = False
    followup: bool = False
    followup_at: Optional[datetime] = None
    followup_note: str = Field(default="", max_length=1000)


@router.post("/records/{record_id}/summary/apply")
def apply_summary(record_id: int, payload: SummaryApplyIn, db: Session = Depends(get_db),
                  user: models.User = Depends(section_user)):
    """A person accepts the AI's suggestion: into the note / result, and / or a follow-up for the guest."""
    row = _visible_record(db, user, record_id)
    if row.user_id != user.id and not call_center.sees_team(db, user):
        raise HTTPException(status_code=403, detail="এই কলের তথ্য বদলানোর অনুমতি নেই")
    data = call_summary.state_of(row)
    if data.get("status") != "done":
        raise HTTPException(status_code=400, detail="AI সারাংশ এখনও তৈরি হয়নি")
    applied = list(data.get("applied") or [])
    if payload.followup:
        from .. import schemas, staff_skills
        from . import guests as guests_router

        if not row.customer_id:
            raise HTTPException(status_code=400, detail="এই কলের সঙ্গে কোনো অতিথি যুক্ত নেই — ফলোআপ দেওয়া যাবে না")
        if not permissions.has_perm(db, user, "guests.manage"):
            raise HTTPException(status_code=403, detail="অতিথির প্রোফাইল পরিবর্তনের অনুমতি আপনার নেই")
        when = payload.followup_at
        if when is None and data.get("followup_at"):
            when = datetime.fromisoformat(data["followup_at"])
        if when is None:
            raise HTTPException(status_code=400, detail="ফলোআপের সময় দিন")
        if when.tzinfo is not None:
            when = when.astimezone(models.BD_TZ)
        when = when.replace(tzinfo=None)
        if when < models.bd_now() - timedelta(minutes=5):
            raise HTTPException(status_code=400, detail="ফলোআপের সময় পেরিয়ে গেছে — সামনের একটা সময় দিন")
        customer = guests_router._get_or_404(db, row.customer_id, user)
        note = (payload.followup_note or data.get("next_step") or data.get("summary") or "").strip()[:1000]
        guests_router.create_customer_followup(customer.id, schemas.CustomerFollowUpCreate(
            scheduled_at=when, note=note, result="", stage=staff_skills._stage_for(db, customer), assigned_to=user.id),
            db=db, current_user=user)
        row = _visible_record(db, user, record_id)
        applied.append("followup")
    if payload.note:
        text = call_summary.note_text(data)
        if text and text not in (row.note or ""):
            row.note = (f"{row.note.strip()}\n\n{text}" if (row.note or "").strip() else text)[:4000]
        applied.append("note")
    if payload.disposition and data.get("disposition"):
        row.disposition = data["disposition"]
        applied.append("disposition")
    row.ai_summary = {**data, "applied": sorted(set(applied))}
    db.commit()
    return record_detail(record_id, db, user)


@router.get("/records/{record_id}/audio")
def record_audio(record_id: int, db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    row = _visible_record(db, user, record_id)
    if not call_center.may_hear(db, user, row):
        raise HTTPException(status_code=403, detail="কল রেকর্ড শোনার অনুমতি নেই")
    path = os.path.join(settings.call_recordings_dir, row.recording_file or "")
    if not row.recording_file or not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="রেকর্ডিং পাওয়া যায়নি")
    return FileResponse(path, media_type=row.recording_mime or "audio/webm", filename=f"call-{record_id}{os.path.splitext(path)[1]}")


@router.get("/live")
def live_calls(db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    """Calls running right now: who talks with whom and since when, who waits for whom and since when."""
    now = models.bd_now()
    rows = (db.query(models.CallRecord)
            .options(joinedload(models.CallRecord.user), joinedload(models.CallRecord.customer))
            .filter(models.CallRecord.status.in_(("calling", "talking")), models.CallRecord.ended_at.is_(None),
                    models.CallRecord.started_at >= now - call_center.STALE_AFTER)
            .order_by(models.CallRecord.started_at.desc()).all())
    visible = {i for (i,) in call_center.scope_query(db.query(models.CallRecord.id), db, user)
               .filter(models.CallRecord.id.in_([r.id for r in rows])).all()}
    accounts = (call_providers.trunk(db) or {}).get("accounts") or {}
    owner = {acc.get("username"): uid for uid, acc in accounts.items() if acc.get("username")}  # extension → staff member
    names = dict(db.query(models.User.id, models.User.name).filter(models.User.id.in_(
        {owner[r.phone] for r in rows if r.phone in owner})).all())

    items, twins, ringing = [], set(), {}
    # the caller's row first: a colleague call has two rows (caller + receiver), shown once
    for row in sorted(rows, key=lambda r: r.direction == "in"):
        if row.id in twins:
            continue
        peer = owner.get(row.phone)
        twin = next((t for t in rows if peer and t.user_id == peer and owner.get(t.phone) == row.user_id
                     and t.id not in twins and (t.direction or "out") != (row.direction or "out")), None)
        if twin:
            twins.add(twin.id)
        shown = next((r for r in (row, twin) if r and r.id in visible), None)
        if shown is None:
            continue
        out = _row_out(shown, now)
        me = out["user_name"]
        other = out["customer_name"] or names.get(owner.get(shown.phone), "") or shown.phone
        talking = "talking" in (row.status, twin.status if twin else "")
        incoming = twin or (row if row.direction == "in" else None)  # the receiver's side
        busy = incoming is not None and any(r.user_id == incoming.user_id and r.status == "talking" for r in rows)
        held = next((r for r in (row, twin) if r and r.held_at), None)
        since = shown.answered_at or shown.started_at
        waiter = holder = ""
        if talking and held:
            since = held.held_at
            waiter, holder = (other, me) if held is shown else (me, other)
        elif not talking and busy:
            since = shown.started_at
            waiter, holder = (other, me) if incoming is shown else (me, other)
        out.update(state="waiting" if waiter else "talking" if talking else "ringing", other_name=other,
                   waiter=waiter, holders=[holder] if holder else [], on_hold=bool(talking and held),
                   elapsed_seconds=max(0, int((now - since).total_seconds())) if since else 0)
        # one guest ringing at several people at once (the incoming group) = one line
        if not talking and not twin and shown.direction == "in":
            first = ringing.setdefault(shown.phone, out)
            if first is not out:
                if out["state"] == first["state"] == "waiting":
                    first["holders"] += out["holders"]
                elif out["state"] == "ringing":  # someone free is being rung: not waiting any more
                    first.update(state="ringing", waiter="", holders=[], user_name=out["user_name"] if first["state"] == "waiting"
                                 else f'{first["user_name"]}, {out["user_name"]}')
                continue
        items.append(out)
    items.sort(key=lambda i: -i["elapsed_seconds"])
    return {"now": now, "items": items}


def _team_users(db: Session, user: models.User) -> list[models.User]:
    query = db.query(models.User).filter(models.User.is_active.is_(True), models.User.deleted_at.is_(None))
    if not call_center.sees_team(db, user):
        return query.filter(models.User.id == user.id).all()
    ids = call_center.team_user_ids(db, user)
    if ids is not None:
        query = query.filter(models.User.id.in_(ids))
    return query.order_by(models.User.name).all()


@router.get("/employees")
def employees(start: Optional[str] = None, end: Optional[str] = None,
              db: Session = Depends(get_db), user: models.User = Depends(permissions.require_perm("calls.recordings"))):
    """Employee tracking: every team member with a SIP number or a call in the period."""
    _t0, _t1, d0, d1 = call_center.period(start, end)
    now = models.bd_now()
    rows = _filtered(db, user, start, end).all()
    accounts = ((call_providers.trunk(db) or {}).get("accounts") or {})
    limits = call_center.load_limits(db)
    stats: dict[str, dict[str, Any]] = {}

    def blank(u: models.User) -> dict[str, Any]:
        acc = accounts.get(u.id) or {}
        return {"user_id": u.id, "name": u.name, "designation": u.designation or "", "image": u.profile_image_url or "",
                "sip_number": acc.get("username", ""), "sip_enabled": acc.get("enabled", True) is not False if acc else False,
                "calls": 0, "answered": 0, "missed": 0, "failed": 0, "talk_seconds": 0, "longest_seconds": 0,
                "cost": 0.0, "guests": set(), "days": set(), "first_call": None, "last_call": None, "on_call": None,
                "limit_minutes": (limits.get(u.id) or {}).get("monthly_minutes") or 0}

    team = {u.id: u for u in _team_users(db, user)}
    for uid, u in team.items():
        if (accounts.get(uid) or {}).get("username"):
            stats[uid] = blank(u)
    for row in rows:
        # rows are already scoped; a member made inactive later keeps their calls in the list (totals stay equal)
        u = team.get(row.user_id or "") or row.user
        if u is None:
            continue
        s = stats.setdefault(u.id, blank(u))
        status = call_center.status_of(row, now)
        s["calls"] += 1
        if status in ("answered", "missed", "failed"):
            s[status] += 1
        seconds = row.duration_seconds or 0
        s["talk_seconds"] += seconds
        s["longest_seconds"] = max(s["longest_seconds"], seconds)
        s["cost"] += row.cost or 0
        s["guests"].add(row.customer_id or row.phone)
        if row.started_at:
            s["days"].add(row.started_at.date())
            s["first_call"] = min(filter(None, [s["first_call"], row.started_at]))
            s["last_call"] = max(filter(None, [s["last_call"], row.started_at]))
        if status in ("calling", "talking"):
            s["on_call"] = {"id": row.id, "phone": row.phone, "status": status, "since": row.answered_at or row.started_at}
    out = []
    for uid, s in stats.items():
        finished = s["answered"] + s["missed"] + s["failed"]
        s["answer_rate"] = round(100.0 * s["answered"] / finished, 1) if finished else 0.0
        s["avg_talk_seconds"] = int(s["talk_seconds"] / s["answered"]) if s["answered"] else 0
        s["guests"] = len(s["guests"])
        s["active_days"] = len(s.pop("days"))
        s["cost"] = _money(s["cost"])
        s["month_minutes"] = call_center.minutes_used(db, uid) if s["limit_minutes"] else None
        out.append(s)
    out.sort(key=lambda s: (-s["talk_seconds"], -s["calls"], s["name"]))
    return {"start": d0.isoformat(), "end": d1.isoformat(), "items": out, "currency": call_center.load_rates(db)["currency"]}


@router.get("/employees/{user_id}")
def employee_detail(user_id: str, start: Optional[str] = None, end: Optional[str] = None,
                    db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    """One person's calls day by day (a communicator: only themself)."""
    if not call_center.may_see_user(db, user, user_id):
        raise HTTPException(status_code=403, detail="এই কর্মীর কল দেখার অনুমতি নেই")
    person = db.get(models.User, user_id)
    if person is None:
        raise HTTPException(status_code=404, detail="ইউজার পাওয়া যায়নি")
    data = summary(start, end, user_id, db, user)
    data["user"] = {"id": person.id, "name": person.name, "designation": person.designation or "",
                    "image": person.profile_image_url or ""}
    acc = ((call_providers.trunk(db) or {}).get("accounts") or {}).get(user_id) or {}
    data["sip_number"] = acc.get("username", "")
    data["limit_minutes"] = (call_center.load_limits(db).get(user_id) or {}).get("monthly_minutes") or 0
    data["month_minutes"] = call_center.minutes_used(db, user_id)
    return data


# ── monthly bill ─────────────────────────────────────────────────────────

def _bill(db: Session, user: models.User, month: Optional[str]) -> dict[str, Any]:
    t0, t1, label = call_center.month_range(month)
    rates = call_center.load_rates(db)
    rows = (call_center.scope_query(db.query(models.CallRecord), db, user).options(joinedload(models.CallRecord.user))
            .filter(models.CallRecord.started_at >= t0, models.CallRecord.started_at < t1).all())
    people: dict[str, dict[str, Any]] = {}
    by_rule: dict[str, dict[str, Any]] = {}
    days: dict[str, dict[str, Any]] = {}
    total = {"calls": 0, "answered": 0, "talk_seconds": 0, "billable_seconds": 0, "usage": 0.0, "unpriced": 0}
    for row in rows:
        answered = row.status == "answered"
        total["calls"] += 1
        total["answered"] += 1 if answered else 0
        total["talk_seconds"] += row.duration_seconds or 0
        total["billable_seconds"] += row.billable_seconds or 0
        total["usage"] += row.cost or 0
        if answered and row.cost is None:
            total["unpriced"] += 1
        p = people.setdefault(row.user_id or "", {"user_id": row.user_id, "name": row.user.name if row.user else "—",
                                                  "calls": 0, "answered": 0, "talk_seconds": 0, "billable_seconds": 0, "cost": 0.0})
        p["calls"] += 1
        p["answered"] += 1 if answered else 0
        p["talk_seconds"] += row.duration_seconds or 0
        p["billable_seconds"] += row.billable_seconds or 0
        p["cost"] += row.cost or 0
        if answered:
            name = row.rate_name or "দাম হিসাব হয়নি"
            r = by_rule.setdefault(name, {"name": name, "rate": row.rate_per_min, "calls": 0, "billable_seconds": 0, "cost": 0.0})
            r["calls"] += 1
            r["billable_seconds"] += row.billable_seconds or 0
            r["cost"] += row.cost or 0
        if row.started_at:
            d = days.setdefault(row.started_at.date().isoformat(), {"day": row.started_at.date().isoformat(), "cost": 0.0, "minutes": 0.0})
            d["cost"] += row.cost or 0
            d["minutes"] += (row.billable_seconds or 0) / 60.0
    usage = _money(total["usage"])
    whole_org = call_center.team_user_ids(db, user) is None and call_center.sees_team(db, user)
    fixed = rates["monthly_fixed"] if whole_org else 0.0
    vat = _money((usage + fixed) * rates["vat_percent"] / 100.0)
    grand = _money(usage + fixed + vat)
    today = models.bd_now()
    elapsed_days = max(1, min((today - t0).days + 1, (t1 - t0).days)) if today >= t0 else 1
    month_days = (t1 - t0).days
    projected = _money(usage / elapsed_days * month_days) if today < t1 else usage
    for p in people.values():
        p["cost"] = _money(p["cost"])
    for r in by_rule.values():
        r["cost"] = _money(r["cost"])
    return {
        "month": label, "currency": rates["currency"], "whole_org": whole_org,
        "totals": {**{k: v for k, v in total.items() if k != "usage"}, "usage": usage, "fixed": fixed, "vat": vat,
                   "vat_percent": rates["vat_percent"], "grand_total": grand, "projected_usage": projected,
                   "budget": rates["monthly_budget"] if whole_org else 0.0},
        "people": sorted(people.values(), key=lambda p: -p["cost"]),
        "by_rate": sorted(by_rule.values(), key=lambda r: -r["cost"]),
        "by_day": [{**d, "cost": _money(d["cost"]), "minutes": round(d["minutes"], 1)} for d in sorted(days.values(), key=lambda d: d["day"])],
    }


@router.get("/billing")
def billing(month: Optional[str] = None, db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    data = _bill(db, user, month)
    # last 6 months, for the trend
    t0, _t1, _ = call_center.month_range(month)
    trend = []
    first = t0.date()
    for back in range(5, -1, -1):
        y, m = first.year, first.month - back
        while m <= 0:
            y, m = y - 1, m + 12
        key = f"{y:04d}-{m:02d}"
        b = data if back == 0 else _bill(db, user, key)
        trend.append({"month": key, "cost": b["totals"]["usage"], "minutes": round(b["totals"]["billable_seconds"] / 60.0, 1),
                      "calls": b["totals"]["calls"]})
    data["trend"] = trend
    return data


@router.get("/billing/export.csv")
def billing_export(month: Optional[str] = None, db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    data = _bill(db, user, month)
    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf)
    cur = data["currency"]
    w.writerow([f"মাসিক কল বিল — {data['month']}"])
    w.writerow([])
    w.writerow(["কর্মী", "মোট কল", "রিসিভ", "কথা (মিনিট)", "বিল (মিনিট)", f"খরচ ({cur})"])
    for p in data["people"]:
        w.writerow([_cell(p["name"]), p["calls"], p["answered"], round(p["talk_seconds"] / 60, 1), round(p["billable_seconds"] / 60, 1), p["cost"]])
    t = data["totals"]
    w.writerow([])
    w.writerow(["কলের খরচ", t["usage"]])
    w.writerow(["মাসিক স্থায়ী চার্জ", t["fixed"]])
    w.writerow([f"ভ্যাট ({t['vat_percent']}%)", t["vat"]])
    w.writerow(["সর্বমোট", t["grand_total"]])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="call-bill-{data["month"]}.csv"'})


# ── rates & limits (calls.billing) ───────────────────────────────────────

@router.get("/rates")
def get_rates(db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    if permissions.has_perm(db, user, "calls.billing"):
        return call_center.load_rates(db)
    if not call_center.sees_team(db, user):
        raise HTTPException(status_code=403, detail="কলের সেটিংস দেখার অনুমতি নেই")
    # a group admin reads the rates; the whole office's fixed fee and budget stay with the billing holders
    return {**call_center.load_rates(db), "monthly_fixed": 0, "monthly_budget": 0}


@router.put("/rates")
def put_rates(payload: dict[str, Any], db: Session = Depends(get_db),
              _user: models.User = Depends(permissions.require_perm("calls.billing"))):
    return call_center.save_rates(db, payload)


class RecalcIn(BaseModel):
    month: str = Field(default="", max_length=7)


@router.post("/rates/recalculate")
def recalculate(payload: RecalcIn, db: Session = Depends(get_db),
                _user: models.User = Depends(permissions.require_perm("calls.billing"))):
    """Price every finished call of one month again with today's rates (on purpose only)."""
    t0, t1, label = call_center.month_range(payload.month)
    rates = call_center.load_rates(db)
    # only the calls this person may see (a group's billing holder never re-prices another group's calls)
    rows = call_center.scope_query(db.query(models.CallRecord), db, _user).filter(
        models.CallRecord.started_at >= t0, models.CallRecord.started_at < t1,
        models.CallRecord.status.in_(("answered", "missed"))).all()
    for row in rows:
        call_center.apply_price(db, row, rates)
    db.commit()
    return {"ok": True, "month": label, "updated": len(rows)}


@router.get("/limits")
def get_limits(db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    """The monthly limits of the people whose calls this person sees (a group admin reads their own group's)."""
    if not (permissions.has_perm(db, user, "calls.billing") or call_center.sees_team(db, user)):
        raise HTTPException(status_code=403, detail="কলের সীমা দেখার অনুমতি নেই")
    limits = call_center.load_limits(db)
    accounts = ((call_providers.trunk(db) or {}).get("accounts") or {})
    rows = []
    for u in _team_users(db, user):
        if not (accounts.get(u.id) or {}).get("username") and u.id not in limits:
            continue
        rows.append({"user_id": u.id, "name": u.name, "sip_number": (accounts.get(u.id) or {}).get("username", ""),
                     "limit_minutes": (limits.get(u.id) or {}).get("monthly_minutes") or 0,
                     "month_minutes": call_center.minutes_used(db, u.id)})
    return {"items": rows}


class LimitIn(BaseModel):
    monthly_minutes: int = Field(default=0, ge=0, le=100000)


@router.put("/limits/{user_id}")
def put_limit(user_id: str, payload: LimitIn, db: Session = Depends(get_db),
              user: models.User = Depends(permissions.require_perm("calls.billing"))):
    if not call_center.may_see_user(db, user, user_id) and not user.is_super_admin:
        raise HTTPException(status_code=403, detail="এই কর্মীর সীমা বদলানোর অনুমতি নেই")
    if user_id == user.id and not user.is_super_admin:
        raise HTTPException(status_code=403, detail="নিজের কলের সীমা নিজে বদলানো যায় না — সুপার এডমিনকে বলুন")
    if db.get(models.User, user_id) is None:
        raise HTTPException(status_code=404, detail="ইউজার পাওয়া যায়নি")
    call_center.set_limit(db, user_id, payload.monthly_minutes)
    return get_limits(db, user)
