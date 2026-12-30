"""Live numbers next to the side-menu sections: how much is new in each
section since this person last opened it (only what they are allowed to see).

GET  /api/nav/badges         → {"tasks": 3, "followups": 1, "customers": 0, …}
POST /api/nav/seen {section} → that section's number goes back to 0

The first time a section is counted for someone, "now" is the starting point
(no huge number on day one).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import false, func, or_
from sqlalchemy.orm import Session

from .. import models, permissions
from ..auth import get_current_user
from ..database import get_db
from ..models import bd_now

router = APIRouter(prefix="/api/nav", tags=["nav"])

SECTIONS = ("tasks", "followups", "customers", "reports", "events", "sheets", "groups")


def _seen_map(db: Session, user: models.User) -> dict[str, object]:
    rows = {r.section: r for r in db.query(models.NavSeen).filter(models.NavSeen.user_id == user.id).all()}
    now = bd_now()
    missing = [s for s in SECTIONS if s not in rows]
    for section in missing:
        row = models.NavSeen(user_id=user.id, section=section, seen_at=now)
        db.add(row)
        rows[section] = row
    if missing:
        db.commit()
    return {s: rows[s].seen_at for s in SECTIONS}


def _count(query) -> int:
    return int(query.order_by(None).limit(1000).count())


def _badges(db: Session, user: models.User) -> dict[str, int]:
    from .tasks import _today_bounds, _visible_tasks_query

    perms = permissions.get_effective_permissions(db, user)
    can = (lambda p: user.is_super_admin or p in perms)
    seen = _seen_map(db, user)
    out = {s: 0 for s in SECTIONS}
    T = models.Task

    if can("tasks.view") or can("tasks.manual_entry"):
        # new leads / tasks for me: created (or handed to me) since I last looked
        out["tasks"] = _count(_visible_tasks_query(db, user).filter(
            T.followup_id.is_(None), T.status == "pending",
            func.coalesce(T.assigned_at, T.created_at) > seen["tasks"],
        ))
    if can("followups.view"):
        _start, today_end = _today_bounds()
        out["followups"] = _count(_visible_tasks_query(db, user).filter(
            T.followup_id.is_not(None), T.status == "pending",
            T.due_date > seen["followups"], T.due_date < today_end,
        ))
    if can("guests.view"):
        q = db.query(models.Customer.id).filter(models.Customer.created_at > seen["customers"])
        scope = permissions.customer_scope_clause(db, user)
        if scope is not None:
            q = q.filter(scope)
        out["customers"] = _count(q)
    if can("reports.view") or can("reports.feedback"):
        R = models.DailyReport
        if user.is_super_admin:
            q = db.query(R.id).filter(R.created_at > seen["reports"])
        else:
            groups = permissions.managed_group_ids(db, user, "reports.feedback") or set()
            q = db.query(R.id).filter(or_(
                # reviewers: new reports of their groups
                (R.group_id.in_(groups) & (R.created_at > seen["reports"]) & (R.executive_id != user.id)) if groups else false(),
                # writers: feedback on their own reports
                (R.executive_id == user.id) & (R.feedback_at > seen["reports"]),
            ))
        out["reports"] = _count(q)
    if can("events.view") or can("events.create") or can("sheets.view"):
        projects = permissions.scope_projects(db.query(models.Project.id), db, user)
        regs = db.query(models.Registration.id).filter(models.Registration.project_id.in_(projects.subquery()))
        if can("events.view") or can("events.create"):
            out["events"] = _count(regs.filter(models.Registration.created_at > seen["events"]))
        if can("sheets.view"):
            out["sheets"] = _count(regs.filter(models.Registration.created_at > seen["sheets"]))
    managed = permissions.managed_group_ids(db, user, "group.approve_requests")
    if managed is None or managed:
        q = db.query(models.JoinRequest.id).filter(models.JoinRequest.status == "pending")
        if managed is not None:
            q = q.filter(models.JoinRequest.group_id.in_(managed))
        out["groups"] = _count(q)  # waiting requests, not time based
    return out


@router.get("/badges")
def nav_badges(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    return _badges(db, current_user)


@router.post("/seen")
def nav_seen(payload: dict, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    section = str((payload or {}).get("section") or "")
    if section not in SECTIONS:
        raise HTTPException(status_code=400, detail="unknown section")
    row = db.get(models.NavSeen, (current_user.id, section))
    if row is None:
        db.add(models.NavSeen(user_id=current_user.id, section=section, seen_at=bd_now()))
    else:
        row.seen_at = bd_now()
    db.commit()
    return {"ok": True}
