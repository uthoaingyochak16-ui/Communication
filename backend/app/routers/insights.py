"""সেটিংস → বিশ্লেষণ API — every answer is the asking person's own scope (app/insights.py).

Page: insights.view. Extra checks per action:
  * settings (SLA minutes, alerts, weekly summary): Super Admin only — they apply to everyone
  * duplicate "these are different people": guests.manage
  * segment CSV: guests.export; segment → bulk follow-ups: guests.manage (+ tasks.assign to give them to someone else)
  * feedback links for a program: events.edit
  * next action card on a guest profile: guests.view (or insights.view)
Public (no login): /api/public/feedback/<token> — the guest's feedback form.
"""
from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import insights, models, permissions
from ..database import get_db
from ..permissions import require_any_perm, require_perm, require_super_admin
from ..rate_limit import rate_limiter

router = APIRouter(prefix="/api/insights", tags=["insights"])
public_router = APIRouter(prefix="/api/public/feedback", tags=["insights-public"])
VIEW = require_perm("insights.view")


def _period(start: Optional[str], end: Optional[str], days: int = 30):
    try:
        return insights.period(start, end, days)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc) if "দিন" in str(exc) or "তারিখ" in str(exc)
                            else "তারিখ এভাবে দিন: YYYY-MM-DD")


def _need(db: Session, me: models.User, perm: str) -> None:
    if not permissions.has_perm(db, me, perm):
        raise HTTPException(status_code=403, detail="এই কাজের অনুমতি আপনার নেই")


@router.get("/overview")
def get_overview(start: Optional[str] = None, end: Optional[str] = None, db: Session = Depends(get_db),
                 me: models.User = Depends(VIEW)):
    s, e = _period(start, end, 7)
    out = insights.overview(db, me, s, e)
    out["dashboard"] = next((v for v in insights.views(db, me) if v["is_dashboard"]), None)
    out["all_cards"] = insights.OVERVIEW_CARDS
    out["can_settings"] = bool(me.is_super_admin)
    return out


@router.get("/funnel")
def get_funnel(start: Optional[str] = None, end: Optional[str] = None, project_id: Optional[str] = None,
               db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    s, e = _period(start, end)
    return insights.funnel(db, me, s, e, project_id or None)


@router.get("/sources")
def get_sources(start: Optional[str] = None, end: Optional[str] = None, db: Session = Depends(get_db),
                me: models.User = Depends(VIEW)):
    s, e = _period(start, end)
    return insights.sources(db, me, s, e)


@router.get("/cohorts")
def get_cohorts(months: int = Query(6, ge=2, le=12), db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    return insights.cohorts(db, me, months)


@router.get("/lead-scores")
def get_lead_scores(limit: int = Query(50, ge=1, le=300), assigned_to: Optional[str] = None,
                    db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    return insights.lead_scores(db, me, limit, assigned_to or None)


@router.get("/next-action/{customer_id}")
def get_next_action(customer_id: str, db: Session = Depends(get_db),
                    me: models.User = Depends(require_any_perm("insights.view", "guests.view"))):
    out = insights.next_action(db, me, customer_id)
    if out is None:
        raise HTTPException(status_code=404, detail="অতিথির প্রোফাইল পাওয়া যায়নি")
    return out


@router.get("/team")
def get_team(start: Optional[str] = None, end: Optional[str] = None, db: Session = Depends(get_db),
             me: models.User = Depends(VIEW)):
    s, e = _period(start, end)
    return insights.team(db, me, s, e)


@router.get("/progress")
def get_progress(start: Optional[str] = None, end: Optional[str] = None, assigned_to: Optional[str] = None,
                 db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    """অগ্রগতি: the communicators' পরামর্শ (Suggestion) → joined that program → attended → paid (app/guest_progress.py)."""
    from .. import guest_progress

    s, e = _period(start, end)
    out = guest_progress.progress(db, me, s, e, assigned_to or None)
    guest_progress.attach_targets(db, me, out)
    out["can"] = {
        "export": permissions.has_perm(db, me, "guests.export"),
        "followups": permissions.has_perm(db, me, "guests.manage"),
        "assign_others": bool(me.is_super_admin) or permissions.sees_all_tasks(db, me),
        "targets": permissions.has_perm(db, me, "performance.manage"),
        "settings": bool(me.is_super_admin),
    }
    return out


class ProgressSettingsIn(BaseModel):
    wait_days: Optional[int] = Field(None, ge=1, le=90)
    reminders: Optional[bool] = None
    remind_hour: Optional[int] = Field(None, ge=0, le=23)
    session_types: Optional[list[str]] = None
    session_gap_days: Optional[int] = Field(None, ge=1, le=90)
    nps_reminder: Optional[bool] = None


@router.get("/progress/settings")
def get_progress_settings(db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    from .. import followup_options, guest_progress

    return {**guest_progress.get_settings(db), "can_edit": bool(me.is_super_admin),
            "types": followup_options.get(db)["suggestion"]}


@router.put("/progress/settings")
def put_progress_settings(payload: ProgressSettingsIn, db: Session = Depends(get_db),
                          me: models.User = Depends(require_super_admin)):
    from .. import guest_progress

    try:
        return guest_progress.save_settings(db, payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


class TargetIn(BaseModel):
    user_id: Optional[str] = None  # empty = the default for everyone (Super Admin)
    joined: int = Field(0, ge=0, le=10_000)
    paid: int = Field(0, ge=0, le=10_000)


@router.put("/progress/targets")
def put_progress_target(payload: TargetIn, db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    from .. import guest_progress

    _need(db, me, "performance.manage")
    try:
        return guest_progress.save_target(db, me, payload.user_id or None, payload.joined, payload.paid)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


class ProgressFollowupItem(BaseModel):
    customer_id: str = Field(..., max_length=64)
    assigned_to: Optional[str] = Field(None, max_length=64)


class ProgressFollowupsIn(BaseModel):
    items: list[ProgressFollowupItem] = Field(default_factory=list, max_length=200)
    scheduled_at: datetime
    note: str = Field("", max_length=500)


@router.post("/progress/followups")
def post_progress_followups(payload: ProgressFollowupsIn, db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    """One click: follow-ups for the guests who did not join the suggested program (nothing sent to guests)."""
    from .. import guest_progress

    _need(db, me, "guests.manage")
    try:
        return guest_progress.create_followups(db, me, [i.model_dump() for i in payload.items], payload.scheduled_at,
                                               payload.note)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/progress/hint")
def get_progress_hint(problem: str = Query("", max_length=200), db: Session = Depends(get_db),
                      me: models.User = Depends(require_any_perm("insights.view", "guests.view"))):
    """The follow-up form: which program guests with this সমস্যা joined most (counts only)."""
    from .. import guest_progress

    return guest_progress.hint(db, me, problem)


# ── ধাপ ও স্কোর (app/guest_growth.py — user, 14 Dec 2026): step counts, step-ups, cooling guests ──


@router.get("/growth")
def get_growth(start: Optional[str] = None, end: Optional[str] = None, db: Session = Depends(get_db),
               me: models.User = Depends(VIEW)):
    """The guests this person may see: how many on each step, step-ups in the period (the page's own period),
    the cooling guests (as of now)."""
    from .. import guest_growth

    s, e = _period(start, end)
    return {**guest_growth.group_report(db, me, start=s, end=e), "can_edit": bool(me.is_super_admin)}


class GrowthSettingsIn(BaseModel):
    weights: dict[str, int] = Field(default_factory=dict)
    cold_days: Optional[int] = None
    drop_points: Optional[int] = None


@router.put("/growth/settings")
def put_growth_settings(payload: GrowthSettingsIn, db: Session = Depends(get_db),
                        me: models.User = Depends(require_super_admin)):
    from .. import guest_growth

    current = guest_growth.settings(db)
    data = {**current, **{k: v for k, v in payload.model_dump().items() if v not in (None, {})}}
    if payload.weights:
        data["weights"] = {**current["weights"], **payload.weights}
    return guest_growth.save_settings(db, data)


@router.get("/journey/{customer_id}")
def get_journey(customer_id: str, db: Session = Depends(get_db),
                me: models.User = Depends(require_any_perm("insights.view", "guests.view"))):
    """Guest profile: সমস্যা → পরামর্শ → যোগ → উপস্থিত → ফি → পরের সেশন."""
    from .. import guest_progress

    out = guest_progress.journey(db, me, customer_id)
    if out is None:
        raise HTTPException(status_code=404, detail="অতিথির প্রোফাইল পাওয়া যায়নি")
    return out


@router.get("/forecast")
def get_forecast(db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    return insights.forecast(db, me)


@router.get("/districts")
def get_districts(start: Optional[str] = None, end: Optional[str] = None, db: Session = Depends(get_db),
                  me: models.User = Depends(VIEW)):
    s, e = _period(start, end)
    return insights.districts(db, me, s, e)


@router.get("/topics")
def get_topics(start: Optional[str] = None, end: Optional[str] = None, db: Session = Depends(get_db),
               me: models.User = Depends(VIEW)):
    s, e = _period(start, end)
    return insights.topics(db, me, s, e)


@router.get("/needs")
def get_needs(start: Optional[str] = None, end: Optional[str] = None, db: Session = Depends(get_db),
              me: models.User = Depends(VIEW)):
    """Guest needs report: topics asked, problems they want advice for, problems by age / gender / district."""
    from .. import guest_needs

    s, e = _period(start, end)
    return guest_needs.report(db, me, s, e)


@router.get("/duplicates")
def get_duplicates(db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    out = insights.duplicates(db, me)
    out["can_dismiss"] = permissions.has_perm(db, me, "guests.manage")
    return out


class DismissIn(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=10)


@router.post("/duplicates/dismiss")
def dismiss_duplicate(payload: DismissIn, db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    _need(db, me, "guests.manage")
    try:
        insights.dismiss_duplicate(db, me, payload.ids)
    except PermissionError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True}


@router.get("/sla")
def get_sla(db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    return insights.sla(db, me)


@router.get("/weekly")
def get_weekly(db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    return insights.weekly_insight(db, me)


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    return {**insights.get_settings(db), "can_change": bool(me.is_super_admin)}


class SettingsIn(BaseModel):
    sla_minutes: Optional[int] = None
    sla_alerts: Optional[bool] = None
    weekly_insight: Optional[bool] = None
    weekly_day: Optional[int] = None
    weekly_hour: Optional[int] = None


@router.put("/settings")
def put_settings(payload: SettingsIn, db: Session = Depends(get_db), me: models.User = Depends(require_super_admin)):
    try:
        return insights.save_settings(db, payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ── segments ───────────────────────────────────────────────────────────────────────────────────────────────────
class SegmentFilters(BaseModel):
    district: str = Field("", max_length=60)
    stage: str = Field("", max_length=80)
    attended_project: str = Field("", max_length=60)
    registered_project: str = Field("", max_length=60)
    not_registered_project: str = Field("", max_length=60)
    inactive_days: int = Field(0, ge=0, le=3650)
    min_registrations: int = Field(0, ge=0, le=100)
    has_mobile: bool = False


class SegmentIn(BaseModel):
    filters: SegmentFilters = Field(default_factory=SegmentFilters)
    limit: int = Field(200, ge=1, le=1000)


@router.post("/segment")
def post_segment(payload: SegmentIn, db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    _need(db, me, "guests.view")
    return insights.segment(db, me, payload.filters.model_dump(), payload.limit)


@router.post("/segment/csv")
def post_segment_csv(payload: SegmentIn, db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    _need(db, me, "guests.view")
    _need(db, me, "guests.export")
    rows = insights.segment(db, me, payload.filters.model_dump(), 5000)["results"]
    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf)
    w.writerow(["নাম", "মোবাইল", "ইমেইল", "এলাকা", "স্টেজ", "রেজিস্ট্রেশন", "যোগ হয়েছে"])
    for r in rows:
        w.writerow([r["name"] or "", r["mobile"] or "", r["email"] or "", r["location"] or "", r["stage"] or "",
                    r["registrations"], (r["created_at"] or "")[:10]])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": 'attachment; filename="segment.csv"'})


class SegmentFollowupsIn(BaseModel):
    filters: SegmentFilters = Field(default_factory=SegmentFilters)
    assigned_to: str
    scheduled_at: datetime
    note: str = Field("", max_length=500)


@router.post("/segment/followups")
def post_segment_followups(payload: SegmentFollowupsIn, db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    _need(db, me, "guests.manage")
    try:
        return insights.segment_followups(db, me, payload.filters.model_dump(), payload.assigned_to,
                                          payload.scheduled_at.replace(tzinfo=None), payload.note)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/team-members")
def get_team_members(db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    """Who this person may hand segment follow-ups to: their team (when they assign tasks), else only themself."""
    if not permissions.sees_all_tasks(db, me):
        return {"results": [{"id": me.id, "name": me.name or me.username}]}
    ids = insights.team_ids(db, me)
    q = db.query(models.User).filter(models.User.is_active.is_(True), models.User.role.in_(("executive", "admin")))
    if ids is not None:
        q = q.filter(models.User.id.in_(sorted(ids)))
    return {"results": [{"id": u.id, "name": u.name or u.username} for u in q.order_by(models.User.name).limit(500)]}


@router.get("/programs")
def get_programs(db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    rows = insights.projects_q(db, me).order_by(models.Project.created_at.desc()).limit(300).all()
    return {"results": [{"id": p.id, "name": p.name, "event_date": p.event_date.isoformat() if p.event_date else None}
                        for p in rows]}


# ── program feedback (NPS) ─────────────────────────────────────────────────────────────────────────────────────
class LinksIn(BaseModel):
    project_id: str
    attended_only: bool = True


@router.post("/feedback/links")
def post_feedback_links(payload: LinksIn, db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    _need(db, me, "events.edit")
    try:
        return insights.feedback_links(db, me, payload.project_id, payload.attended_only)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/feedback")
def get_feedback(project_id: Optional[str] = None, db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    out = insights.feedback_report(db, me, project_id or None)
    out["can_make_links"] = permissions.has_perm(db, me, "events.edit")
    return out


class FeedbackIn(BaseModel):
    score: int = Field(..., ge=0, le=10)
    comment: str = Field("", max_length=2000)


@public_router.get("/{token}")
def public_feedback(token: str, request: Request, db: Session = Depends(get_db)):
    rate_limiter.check(request, scope="public-feedback", limit=120, window_seconds=600)
    out = insights.feedback_public(db, token[:60])
    if out is None:
        raise HTTPException(status_code=404, detail="লিংকটি সঠিক নয়")
    return out


@public_router.post("/{token}")
def public_feedback_submit(token: str, payload: FeedbackIn, request: Request, db: Session = Depends(get_db)):
    rate_limiter.check(request, scope="public-feedback-submit", limit=30, window_seconds=600)
    try:
        saved = insights.feedback_submit(db, token[:60], payload.score, payload.comment)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not saved:
        raise HTTPException(status_code=409, detail="এই লিংক থেকে মতামত আগেই জমা হয়েছে — ধন্যবাদ")
    return {"ok": True}


# ── saved views / overview cards ───────────────────────────────────────────────────────────────────────────────
class ViewIn(BaseModel):
    name: str = Field("", max_length=80)
    config: dict[str, Any] = Field(default_factory=dict)
    is_dashboard: bool = False


@router.get("/views")
def get_views(db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    return {"results": insights.views(db, me)}


@router.post("/views")
def post_view(payload: ViewIn, db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    try:
        return insights.save_view(db, me, payload.name, payload.config, payload.is_dashboard)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/views/{view_id}")
def delete_view(view_id: int, db: Session = Depends(get_db), me: models.User = Depends(VIEW)):
    if not insights.delete_view(db, me, view_id):
        raise HTTPException(status_code=404, detail="পাওয়া যায়নি")
    return {"ok": True}
