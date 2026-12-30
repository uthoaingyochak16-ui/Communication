"""(Not guest_progress.py: that is বিশ্লেষণ → অগ্রগতি.) Guest profile → অগ্রগতি tab: EVERY lead of the guest and its whole contact / follow-up flow, for a tree.

User, 19 Dec 2026: "guest profile e arakte tab add koro progress. ekhane protite new lead, followup flow tree akare
show korbe" — and then "progress tab e sob lead, followup asteche na": the first version reused the profile payload,
which leaves out follow-ups scheduled after today (they open on their date), leads that started as a plain task
without a lead form, and the profile-level follow-ups (`customer_followups` without a task). This module reads them all.

Same scope as the profile: only the registrations / tasks the viewer may see (`guests._visible_history`), only for
"full" access (another group's admin opening the profile read only gets nothing — no follow-ups for them).
Read only: nothing here changes data.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import case, func
from sqlalchemy.orm import Session, selectinload

from . import call_center, lead_tools, models

KIND_EVENT, KIND_MANUAL, KIND_SOCIAL, KIND_PARTNER, KIND_TASK = "EVENT", "MANUAL", "SOCIAL", "PARTNER", "TASK"
KIND_FOLLOWUP = "FOLLOWUP"


def _naive(value):
    if value is None:
        return None
    return value.replace(tzinfo=None) if getattr(value, "tzinfo", None) else value


def _iso(value) -> str | None:
    value = _naive(value)
    return value.isoformat() if value else None


def _lead_kind(task: models.Task) -> tuple[str, str]:
    """(kind, source name) of a lead that started as a task."""
    if task.followup_id:
        return KIND_FOLLOWUP, "নতুন ফলোআপ"
    data = dict(task.manual_lead_data or {})
    source = str(data.get("source") or "")
    sheet = str(data.get("imported_sheet_name") or "").strip()
    if (task.title or "").startswith("Partner lead"):
        return KIND_PARTNER, sheet or "Partner API"
    if source in ("Messenger", "WhatsApp", "Instagram", "Telegram"):
        return KIND_SOCIAL, sheet or source
    if task.manual_lead_data:
        return KIND_MANUAL, sheet or source or "ম্যানুয়াল এন্ট্রি"
    return KIND_TASK, (task.title or "করণীয়")


def build(db: Session, customer_id: str, user: models.User) -> dict[str, Any]:
    from .routers import guests  # the profile's own scope + lead ids (one rule for both)

    regs_q, tasks_q = guests._visible_history(db, user, customer_id)
    regs = regs_q.all()
    tasks = (tasks_q.options(selectinload(models.Task.project), selectinload(models.Task.assignee),
                             selectinload(models.Task.creator))
             .filter(models.Task.customer_id == customer_id).all())
    merged = lead_tools.merged_sources(db, customer_id)

    def home(lead_id: str) -> str:
        # a lead merged into another one: its steps belong to the lead it went into (chains followed)
        seen = set()
        while lead_id in merged and lead_id not in seen:
            seen.add(lead_id)
            lead_id = merged[lead_id].target_lead
        return lead_id

    calls: dict[int, tuple[int, bool]] = {}
    ids = [t.id for t in tasks]
    if ids:
        for task_id, seconds, answered in (
            db.query(models.CallLog.task_id, func.coalesce(func.sum(models.CallLog.duration_seconds), 0),
                     func.max(case((models.CallLog.received.is_(True), 1), else_=0)))
            .filter(models.CallLog.task_id.in_(ids)).group_by(models.CallLog.task_id).all()
        ):
            calls[task_id] = (int(seconds or 0), bool(answered))

    leads: dict[str, dict[str, Any]] = {}
    names = {}
    entry_ids = {r.entered_by for r in regs if r.entered_by}
    if entry_ids:
        names = dict(db.query(models.User.id, models.User.name).filter(models.User.id.in_(entry_ids)).all())
    for r in regs:
        lid = f"reg-{r.id}"
        if lid in merged:
            continue
        leads[lid] = {"id": lid, "kind": KIND_EVENT, "source": r.project.name if r.project else "প্রোগ্রাম",
                      "date": _iso(r.created_at), "reg_id": r.reg_id or "", "entered_by": names.get(r.entered_by, "") or "",
                      "complete": r.complete is not False, "steps": []}
    for t in tasks:
        # a follow-up that started by itself ("নতুন ফলোআপ") is a lead too; the next ones of a lead are its steps
        if t.registration_id or (t.root_task_id != t.id if t.followup_id else t.root_task_id and t.root_task_id != t.id):
            continue
        lid = f"task-{t.id}"
        if lid in merged:
            continue
        kind, source = _lead_kind(t)
        leads[lid] = {"id": lid, "kind": kind, "source": source, "date": _iso(t.created_at), "reg_id": "",
                      "entered_by": t.creator.name if t.creator else "", "complete": True, "steps": []}

    from .routers.tasks import _today_bounds
    _start, end_of_today = _today_bounds()
    other: list[dict[str, Any]] = []
    for t in tasks:
        done = t.status == "completed"
        due = _naive(t.due_date)
        if done:
            status = "done"
        elif t.followup_id and due and due >= _naive(end_of_today):
            status = "scheduled"  # opens on its date (not yet in the task list)
        elif due and due < _naive(_start):
            status = "late"
        else:
            status = "open"
        seconds, answered = calls.get(t.id, (0, None))
        step = {
            "task_id": t.id,
            "type": "FOLLOWUP" if t.followup_id else "INITIAL_CONTACT",
            "status": status,
            "date": _iso(t.completed_at if done and t.completed_at else (t.due_date or t.created_at)),
            "created_at": _iso(t.created_at),
            "program": guests._task_program(t),
            "assignee": t.assignee.name if t.assignee else "",
            "stage": t.stage or "",
            "notes": t.customer_problem or "",
            "remarks": t.executive_remarks or "",
            "drop_reason": t.drop_reason or "",
            "next_date": _iso(t.next_following_date) if done else None,
            "next_note": (t.followup_reason or "") if done else "",
            "plan": (t.description or "") if (t.followup_id and not done) else "",
            "call_seconds": seconds,
            "call_received": answered if t.id in calls else None,
        }
        lid = home(guests._lead_id(t))
        (leads[lid]["steps"] if lid in leads else other).append(step)

    # profile-level follow-ups that never became a task (older entries): the guest's own, shown under "অন্যান্য"
    linked = {t.followup_id for t in tasks if t.followup_id}
    any_task = {fid for (fid,) in db.query(models.Task.followup_id)
                .filter(models.Task.customer_id == customer_id, models.Task.followup_id.is_not(None)).all()}
    for fu in (db.query(models.CustomerFollowUp).options(selectinload(models.CustomerFollowUp.assignee))
               .filter(models.CustomerFollowUp.customer_id == customer_id).all()):
        if fu.id in linked or fu.id in any_task:
            continue  # shown through its task (or the task is another group's: stays hidden)
        when = _naive(fu.completed_at if fu.completed else fu.scheduled_at)
        status = "done" if fu.completed else ("scheduled" if when and when >= _naive(end_of_today)
                                              else "late" if when and when < _naive(_start) else "open")
        other.append({
            "task_id": None, "type": "FOLLOWUP", "status": status, "date": _iso(when), "created_at": _iso(fu.created_at),
            "program": "", "assignee": fu.assignee.name if fu.assignee else "", "stage": fu.stage or "",
            "notes": fu.note or "", "remarks": fu.result or "", "drop_reason": "", "next_date": None, "next_note": "",
            "plan": "", "call_seconds": 0, "call_received": None,
        })

    # Programs tab data in the flow (user, 19 Dec 2026: "kon followup er por guest kon program e apply koreche, kontate
    # attend koreche"): every program the viewer may see (online registration + added by hand) becomes a PROGRAM step,
    # placed by WHEN it was applied (the form filled / the entry made) right after the last finished contact /
    # follow-up before it — in that step's lead. No contact before it: a registration stays under its own lead,
    # a hand-added program goes under "অন্যান্য".
    finished = []  # (date, lead id or "") of every done step
    for lid, lead in leads.items():
        finished += [(s["date"], lid) for s in lead["steps"] if s["status"] == "done" and s["date"]]
    finished += [(s["date"], "") for s in other if s["status"] == "done" and s["date"]]
    finished.sort()
    programs = [(guests._registration_program(r), f"reg-{r.id}") for r in regs]
    programs += [(guests._manual_program(e), "") for e in guests._visible_program_entries(db, user, customer_id)
                 .options(selectinload(models.GuestProgramEntry.project), selectinload(models.GuestProgramEntry.creator)).all()]
    for prog, own_lead in programs:
        applied = _iso(prog.added_at or prog.applied_at)
        before = [lid for when, lid in finished if when <= (applied or "")]
        target = before[-1] if before else (home(own_lead) if own_lead else "")
        if prog.complete is False:
            status = "incomplete"
        elif prog.attended:
            status = "attended"
        else:
            status = "not_attended"
        step = {
            "task_id": None, "type": "PROGRAM", "status": status, "date": applied, "created_at": applied,
            "program": prog.project_name or "—", "program_date": _iso(prog.applied_at), "program_type": prog.program_type or "",
            "session_no": prog.session_no, "fee": prog.fee, "attend_count": prog.attend_count or 0,
            "reg_id": prog.reg_id or "", "source": prog.source, "added_by": prog.added_by or "", "note": prog.note or "",
            "assignee": "", "stage": "", "notes": "", "remarks": "", "drop_reason": "", "next_date": None, "next_note": "",
            "plan": "", "call_seconds": 0, "call_received": None,
        }
        (leads[target]["steps"] if target in leads else other).append(step)

    order = {"done": 0, "attended": 0, "not_attended": 0, "incomplete": 0, "late": 1, "open": 2, "scheduled": 3}

    def sort_steps(steps):
        steps.sort(key=lambda s: (order[s["status"]] > 0, s["date"] or "", s["type"] == "PROGRAM", s["task_id"] or 0))
        n = 0
        last = None  # the contact / follow-up a program came after
        for s in steps:
            if s["type"] == "FOLLOWUP":
                n += 1
                s["number"] = n
            else:
                s["number"] = 0
            if s["type"] == "PROGRAM":
                s["after"] = last
            elif s["status"] == "done":
                last = {"type": s["type"], "number": s["number"]}
        return steps

    out = sorted(leads.values(), key=lambda lead: lead["date"] or "")
    for lead in out:
        sort_steps(lead["steps"])
    # every softphone / uploaded call with the guest (user, 22 Dec 2026: "progress tab e call details taw add koro") —
    # the call section's own scope: a communicator only their own calls
    now = models.bd_now()
    records = [{
        "id": c.id, "date": _iso(c.started_at), "ended_at": _iso(c.ended_at), "direction": c.direction or "out",
        "status": call_center.status_of(c, now), "seconds": c.duration_seconds or 0, "phone": c.phone or "",
        "user": c.user.name if c.user else "", "disposition": c.disposition or "", "note": c.note or "",
    } for c in call_center.guest_calls(db, user, customer_id)]
    return {"leads": out, "other": sort_steps(other), "calls": records, "built_at": datetime.now().isoformat(timespec="seconds")}
