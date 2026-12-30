# backend/app/routers/performance.py — new file
import json
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session

from .. import models, stats_cache
from ..config import settings
from .. import schemas
from ..auth import get_current_user, require_admin
from ..permissions import get_effective_permissions, is_legacy_admin, managed_group_ids, require_any_perm


def _sees_team(db, user) -> bool:
    """Team performance (everyone's numbers): admins and holders of performance.view."""
    return is_legacy_admin(user) or "performance.view" in get_effective_permissions(db, user)


def _team_group_ids(db, user) -> set[str] | None:
    if user.is_super_admin:
        return None
    return managed_group_ids(db, user, "performance.view") or set()


def _team_users(db, viewer=None):
    query = db.query(models.User).filter(
        models.User.role == "executive", models.User.is_active.is_(True)
    )
    member_ids = db.query(models.GroupMember.user_id).join(
        models.Role, models.Role.id == models.GroupMember.role_id
    ).filter(models.Role.key == "communicator")
    if viewer is not None:
        group_ids = _team_group_ids(db, viewer)
        if group_ids is not None:
            if not group_ids:
                member_ids = None
            else:
                member_ids = member_ids.filter(models.GroupMember.group_id.in_(group_ids))
        # the viewer (admin / Super Admin) is listed like any other member — no separate "my performance" block
        if member_ids is None:
            return db.query(models.User).filter(models.User.id == viewer.id, models.User.is_active.is_(True))
        return db.query(models.User).filter(models.User.is_active.is_(True), or_(
            models.User.id == viewer.id,
            and_(models.User.role == "executive", models.User.id.in_(member_ids)),
        ))
    return query.filter(models.User.id.in_(member_ids))


def _can_view_user(db, viewer, target_id: str) -> bool:
    if viewer.is_super_admin:
        return True
    if viewer.id == target_id:
        return True
    if not _sees_team(db, viewer):
        return False
    group_ids = _team_group_ids(db, viewer)
    if not group_ids:
        return False
    return db.query(models.GroupMember.id).filter(
        models.GroupMember.user_id == target_id,
        models.GroupMember.group_id.in_(group_ids),
    ).first() is not None

from ..database import get_db
from ..models import bd_now

router = APIRouter(prefix="/api/performance", tags=["performance"])

DEFAULT_POINT_RULES = {
    "comm_success": 2, "interested": 3, "wants_to_join": 5, "joined": 10,
    "graduated": 20, "followup_on_time": 3, "profile_update": 1,
    "missed_followup": -2,
}


def _idle_timeout_minutes(db: Session) -> int:
    return 10


def _point_rules(db: Session) -> dict:
    rows = db.query(models.AppSetting).filter(models.AppSetting.category == "performance_points").all()
    rules = dict(DEFAULT_POINT_RULES)
    for r in rows:
        if r.key not in rules:
            continue
        try:
            rules[r.key] = float(r.value)
        except (ValueError, TypeError):
            pass
    return rules


def _period_bounds(period: str, start: Optional[datetime], end: Optional[datetime]):
    now = bd_now()
    if period == "custom" and start and end:
        return start, end
    if period == "daily":
        s = datetime(now.year, now.month, now.day)
        return s, s + timedelta(days=1)
    if period == "weekly":
        s = now - timedelta(days=now.weekday())
        s = datetime(s.year, s.month, s.day)
        return s, s + timedelta(days=7)
    if period == "yearly":
        return datetime(now.year, 1, 1), datetime(now.year + 1, 1, 1)
    s = datetime(now.year, now.month, 1)
    nxt_month = now.month + 1 if now.month < 12 else 1
    nxt_year = now.year if now.month < 12 else now.year + 1
    return s, datetime(nxt_year, nxt_month, 1)


def _safe_div(n, d):
    return round((n / d) * 100, 1) if d else 0.0


# ── Session tracking ──

@router.post("/session/start", response_model=schemas.SessionStartOut)
def start_session(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    if current_user.role != "executive":
        raise HTTPException(403, "পারফরম্যান্স সেশন শুধু বাণীবাহকের অ্যাকাউন্টের জন্য")

    now = bd_now()
    idle_timeout = _idle_timeout_minutes(db)
    open_session = (
        db.query(models.ExecutiveSession)
        .filter(
            models.ExecutiveSession.user_id == current_user.id,
            models.ExecutiveSession.logout_at.is_(None),
        )
        .order_by(models.ExecutiveSession.id.desc())
        .first()
    )
    if open_session is not None:
        last_seen = open_session.last_heartbeat_at or open_session.login_at
        if now - last_seen <= timedelta(minutes=idle_timeout):
            open_session.last_heartbeat_at = now
            db.commit()
            return schemas.SessionStartOut(session_id=open_session.id, status="online")
        open_session.logout_at = last_seen

    session = models.ExecutiveSession(user_id=current_user.id)
    db.add(session)
    db.commit()
    db.refresh(session)
    return schemas.SessionStartOut(session_id=session.id, status="online")


@router.post("/session/{session_id}/heartbeat")
def heartbeat(session_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    s = db.query(models.ExecutiveSession).filter(
        models.ExecutiveSession.id == session_id,
        models.ExecutiveSession.user_id == current_user.id,
        models.ExecutiveSession.logout_at.is_(None),
    ).first()
    if s is None:
        raise HTTPException(404, "সেশন পাওয়া যায়নি")
    now = bd_now()
    last_seen = s.last_heartbeat_at or s.login_at
    interaction_gap = max(0.0, (now - last_seen).total_seconds() / 60)
    if interaction_gap <= _idle_timeout_minutes(db):
        s.proper_work_minutes = float(s.proper_work_minutes or 0) + interaction_gap
    s.last_heartbeat_at = now
    db.commit()
    return {"ok": True, "session_id": s.id, "status": "online"}


@router.post("/session/{session_id}/end")
def end_session(session_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    s = db.query(models.ExecutiveSession).filter(
        models.ExecutiveSession.id == session_id,
        models.ExecutiveSession.user_id == current_user.id,
        models.ExecutiveSession.logout_at.is_(None),
    ).first()
    if s is None:
        raise HTTPException(404, "সেশন পাওয়া যায়নি")
    s.logout_at = bd_now()
    db.commit()
    return {"ok": True}


# ── Activity logging ──

@router.post("/activity")
def log_activity(
    payload: schemas.ActivityLogCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    last_session = (
        db.query(models.ExecutiveSession)
        .filter(models.ExecutiveSession.user_id == current_user.id)
        .order_by(models.ExecutiveSession.id.desc())
        .first()
    )
    log = models.ExecutiveActivityLog(
        user_id=current_user.id,
        session_id=last_session.id if last_session else None,
        activity_type=payload.activity_type,
        customer_id=payload.customer_id,
        project_id=payload.project_id,
        details=payload.details,
        ip_address=request.client.host if request.client else "",
    )
    db.add(log)
    if last_session:
        last_session.last_heartbeat_at = bd_now()
    db.commit()
    return {"ok": True}


# ── Communications ──

@router.post("/communications", response_model=schemas.CommunicationOut)
def create_communication(
    payload: schemas.CommunicationCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if db.query(models.Customer).filter(models.Customer.id == payload.customer_id).first() is None:
        raise HTTPException(404, "অতিথি পাওয়া যায়নি")

    comm_at = payload.communication_at or bd_now()
    dup = (
        db.query(models.CustomerCommunication)
        .filter(
            models.CustomerCommunication.executive_id == current_user.id,
            models.CustomerCommunication.customer_id == payload.customer_id,
            models.CustomerCommunication.communication_at == comm_at,
        )
        .first()
    )
    if dup:
        raise HTTPException(400, "একই সময়ে একই অতিথির জন্য ইতিমধ্যে এন্ট্রি আছে (ডুপ্লিকেট)")

    record = models.CustomerCommunication(executive_id=current_user.id, **{**payload.model_dump(), "communication_at": comm_at})
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


@router.get("/communications", response_model=list[schemas.CommunicationOut])
def list_communications(
    customer_id: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    q = db.query(models.CustomerCommunication)
    if current_user.role != "admin":
        q = q.filter(models.CustomerCommunication.executive_id == current_user.id)
    if customer_id:
        q = q.filter(models.CustomerCommunication.customer_id == customer_id)
    return q.order_by(models.CustomerCommunication.communication_at.desc()).limit(200).all()


# ── Summary / score computation ──

def _prefetch(db: Session, users: list, start: datetime, end: datetime) -> dict:
    """Everything `_compute_summary` needs for MANY users in 4 queries (instead of
    5 queries per user: 200 communicators took 13 s on a 4.9 M-task database)."""
    ids = [u.id for u in users]
    out = {"idle": _idle_timeout_minutes(db), "rules": _point_rules(db),
           "sessions": {}, "latest": {}, "comms": {}, "completed": {}, "stages": {}, "calls": {}}
    if not ids:
        return out
    for row in db.query(models.ExecutiveSession).filter(
        models.ExecutiveSession.user_id.in_(ids),
        models.ExecutiveSession.login_at < end,
        or_(models.ExecutiveSession.logout_at.is_(None), models.ExecutiveSession.logout_at >= start),
    ).all():
        out["sessions"].setdefault(row.user_id, []).append(row)
    latest_ids = db.query(func.max(models.ExecutiveSession.id)).filter(
        models.ExecutiveSession.user_id.in_(ids)).group_by(models.ExecutiveSession.user_id)
    for row in db.query(models.ExecutiveSession).filter(models.ExecutiveSession.id.in_(latest_ids)).all():
        out["latest"][row.user_id] = row
    for row in db.query(models.CustomerCommunication).filter(
        models.CustomerCommunication.executive_id.in_(ids),
        models.CustomerCommunication.communication_at >= start,
        models.CustomerCommunication.communication_at < end,
    ).all():
        out["comms"].setdefault(row.executive_id, []).append(row)
    # Contacts made through the task form: every task with a guest that the
    # communicator completed in the period counts as one contact (the same
    # "যোগাযোগ" number Overview shows). Nothing writes CustomerCommunication
    # any more, so without this every contact / interest number stayed 0.
    _task_contacts(db, ids, start, end, out["comms"])
    # Communication time = the call duration the communicator wrote in the task
    # form when completing a task ("কলের সময়"), for the tasks completed in this
    # period — the same day boundaries as "সম্পন্ন". Those logs are the form's
    # own (no started_at); the softphone also logs the same call (with
    # started_at), so it is left out to never count one call twice.
    for uid, seconds, total, received in db.query(
        models.CallLog.executive_id,
        func.coalesce(func.sum(models.CallLog.duration_seconds), 0),
        func.count(models.CallLog.id),
        func.coalesce(func.sum(case((models.CallLog.received.is_(True), 1), else_=0)), 0),
    ).join(models.Task, models.Task.id == models.CallLog.task_id).filter(
        models.CallLog.executive_id.in_(ids),
        models.CallLog.started_at.is_(None),
        models.Task.status == "completed",
        models.Task.completed_at >= start, models.Task.completed_at < end,
    ).group_by(models.CallLog.executive_id).all():
        out["calls"][uid] = (int(seconds or 0), int(total or 0), int(received or 0))
    out["completed"] = dict(
        db.query(models.Task.assigned_to, func.count(models.Task.id)).filter(
            models.Task.assigned_to.in_(ids), models.Task.status == "completed",
            models.Task.completed_at >= start, models.Task.completed_at < end,
        ).group_by(models.Task.assigned_to).all()
    )
    # tasks completed in the period, by the stage the communicator set
    for uid, stage, n in db.query(models.Task.assigned_to, models.Task.stage, func.count(models.Task.id)).filter(
        models.Task.assigned_to.in_(ids), models.Task.status == "completed",
        models.Task.completed_at >= start, models.Task.completed_at < end,
    ).group_by(models.Task.assigned_to, models.Task.stage).all():
        if stage:
            out["stages"].setdefault(uid, {})[stage] = int(n)
    return out


def _task_contacts(db: Session, ids: list, start: datetime, end: datetime, comms: dict) -> None:
    """Completed guest tasks (+ follow-ups that were due and missed) as contact
    records shaped like CustomerCommunication rows (outcome from the stage)."""
    from types import SimpleNamespace

    from .. import stages as stage_rules

    rows = db.query(
        models.Task.id, models.Task.assigned_to, models.Task.customer_id, models.Task.stage,
        models.Task.followup_id, models.Task.due_date,
    ).filter(
        models.Task.assigned_to.in_(ids), models.Task.customer_id.is_not(None), models.Task.status == "completed",
        models.Task.completed_at >= start, models.Task.completed_at < end,
    ).all()
    task_ids = [r.id for r in rows]
    answered: dict[int, bool] = {}
    for i in range(0, len(task_ids), 5000):
        for task_id, received in db.query(models.CallLog.task_id, models.CallLog.received).filter(
            models.CallLog.task_id.in_(task_ids[i:i + 5000]), models.CallLog.started_at.is_(None),
        ).all():
            answered[task_id] = answered.get(task_id, False) or bool(received)

    def outcome(stage: str, task_id: int) -> str:
        name = (stage or "").strip().lower()
        if task_id in answered and not answered[task_id]:
            return "no_response"
        if name == stage_rules.DROP_STAGE.lower() or "not interested" in name:
            return "not_interested"
        if "join" in name or "regist" in name or "enrol" in name:
            return "wants_to_join"
        if "interest" in name:
            return "interested"
        return "other"

    for r in rows:
        comms.setdefault(r.assigned_to, []).append(SimpleNamespace(
            customer_id=r.customer_id, outcome=outcome(r.stage, r.id), duration_minutes=0,
            joined_program=False, graduated=False,
            follow_up_date=r.due_date if r.followup_id else None, followup_completed=True,
        ))
    # follow-ups due in the period that are still not done (missed)
    now = bd_now()
    for uid, customer_id, due in db.query(models.Task.assigned_to, models.Task.customer_id, models.Task.due_date).filter(
        models.Task.assigned_to.in_(ids), models.Task.followup_id.is_not(None), models.Task.status == "pending",
        models.Task.due_date >= start, models.Task.due_date < min(end, now),
    ).all():
        comms.setdefault(uid, []).append(SimpleNamespace(
            customer_id=customer_id, outcome="missed", duration_minutes=0, joined_program=False, graduated=False,
            follow_up_date=due, followup_completed=False,
        ))


def _compute_summaries(db: Session, users: list, start: datetime, end: datetime) -> list:
    pre = _prefetch(db, users, start, end)
    return [_compute_summary(db, u, start, end, pre) for u in users]


def _compute_summary(db: Session, user: models.User, start: datetime, end: datetime, pre: dict | None = None) -> schemas.PerformanceSummary:
    if pre is None:
        pre = _prefetch(db, [user], start, end)
    idle_timeout = pre["idle"]
    rules = pre["rules"]

    sessions = pre["sessions"].get(user.id, [])

    now = bd_now()
    proper_work_minutes = 0.0
    idle_minutes = 0.0
    last_active = None
    # Real active time: a session counts from login to logout — or, when it was
    # never closed (tab closed, phone locked), only up to its last heartbeat
    # (it used to count up to "now" and grew by the hour). A session still
    # alive (heartbeat within the idle timeout) counts up to now. Overlapping
    # sessions (two tabs / devices) are merged, never counted twice.
    intervals = []
    for s in sessions:
        seen = s.last_heartbeat_at or s.login_at
        alive = s.logout_at is None and (now - seen).total_seconds() / 60 <= idle_timeout
        stop = s.logout_at or (now if alive else seen)
        begin, finish = max(s.login_at, start), min(stop, end)
        if finish > begin:
            intervals.append((begin, finish))
        proper_work_minutes += float(s.proper_work_minutes or 0)
        session_last_active = s.logout_at or s.last_heartbeat_at or s.login_at
        if not last_active or session_last_active > last_active:
            last_active = session_last_active
    active_seconds = 0
    current = None
    for begin, finish in sorted(intervals):
        if current and begin <= current[1]:
            current = (current[0], max(current[1], finish))
        else:
            if current:
                active_seconds += (current[1] - current[0]).total_seconds()
            current = (begin, finish)
    if current:
        active_seconds += (current[1] - current[0]).total_seconds()
    active_seconds = int(active_seconds)
    active_minutes = active_seconds / 60

    latest_session = pre["latest"].get(user.id)
    if latest_session and latest_session.logout_at is None:
        gap = (now - (latest_session.last_heartbeat_at or latest_session.login_at)).total_seconds() / 60
        if gap <= idle_timeout:
            status = "online"
        elif gap <= idle_timeout * 2:
            status = "idle"
        else:
            status = "offline"
    else:
        status = "offline"
    if latest_session:
        latest_seen = latest_session.logout_at or latest_session.last_heartbeat_at or latest_session.login_at
        if not last_active or latest_seen > last_active:
            last_active = latest_seen

    all_comms = pre["comms"].get(user.id, [])
    # "missed" = a follow-up that was due and not done: counts for the
    # follow-up rate, not as a contact
    comms = [c for c in all_comms if c.outcome != "missed"]

    total_attempts = len(comms)
    unique_contacted = len(set(c.customer_id for c in comms))
    outcome_counts = {}
    total_duration = 0
    for c in comms:
        outcome_counts[c.outcome] = outcome_counts.get(c.outcome, 0) + 1
        total_duration += c.duration_minutes or 0

    interested = outcome_counts.get("interested", 0)
    not_interested = outcome_counts.get("not_interested", 0)
    wants_to_join = outcome_counts.get("wants_to_join", 0)
    no_response = outcome_counts.get("no_response", 0)
    followup_required = outcome_counts.get("followup_required", 0)
    joined = sum(1 for c in comms if c.joined_program)
    graduated = sum(1 for c in comms if c.graduated)
    followups_due = [c for c in all_comms if c.follow_up_date]
    followups_done = sum(1 for c in followups_due if c.followup_completed)

    completed_tasks = int(pre["completed"].get(user.id, 0))
    call_seconds, calls_total, calls_received = pre.get("calls", {}).get(user.id, (0, 0, 0))
    # real contact time: the logged call durations; contacts recorded by hand
    # (no call log) add their own minutes only when there are no calls at all
    contact_seconds = call_seconds if call_seconds else int(round(total_duration * 60))

    points = (
        (total_attempts - no_response) * rules["comm_success"]
        + interested * rules["interested"]
        + wants_to_join * rules["wants_to_join"]
        + joined * rules["joined"]
        + graduated * rules["graduated"]
        + followups_done * rules["followup_on_time"]
    )
    missed_followups = sum(1 for c in followups_due if not c.followup_completed and c.follow_up_date < now)
    points += missed_followups * rules["missed_followup"]

    active_hours = round(active_minutes / 60, 2)
    productive_hours = round(proper_work_minutes / 60, 2)
    followup_rate = _safe_div(followups_done, len(followups_due))
    interest_rate = _safe_div(interested, total_attempts)
    join_rate = _safe_div(joined, interested) if interested else 0.0
    grad_rate = _safe_div(graduated, joined) if joined else 0.0
    response_rate = _safe_div(total_attempts - no_response, total_attempts)

    score = (
        min(active_hours / 8, 1) * 15
        + min(total_attempts / 20, 1) * 15
        + (interest_rate / 100) * 20
        + (join_rate / 100) * 20
        + (followup_rate / 100) * 20
        + min(completed_tasks / 10, 1) * 10
    )
    score = max(0.0, min(100.0, round(score, 1)))
    category = (
        "Excellent" if score >= 90 else "Very Good" if score >= 75 else
        "Good" if score >= 60 else "Needs Improvement" if score >= 40 else "Poor"
    )

    return schemas.PerformanceSummary(
        user_id=user.id, name=user.name, username=user.username or "", status=status, last_active=last_active,
        active_hours=active_hours, productive_hours=productive_hours,
        active_seconds=active_seconds, contact_seconds=contact_seconds,
        calls_total=calls_total, calls_received=calls_received,
        idle_hours=round(idle_minutes / 60, 2),
        total_contacted=total_attempts, unique_contacted=unique_contacted,
        interested=interested, not_interested=not_interested, wants_to_join=wants_to_join,
        no_response=no_response, followup_required=followup_required, joined=joined, graduated=graduated,
        total_attempts=total_attempts,
        avg_duration_minutes=(round(call_seconds / 60 / calls_received, 1) if calls_received else
                              round(total_duration / total_attempts, 1) if total_attempts else 0.0),
        total_contact_minutes=round(contact_seconds / 60, 1),
        followup_completion_rate=followup_rate, interest_conversion_rate=interest_rate,
        join_conversion_rate=join_rate, graduation_conversion_rate=grad_rate, response_rate=response_rate,
        total_points=round(points, 1), performance_score=score, performance_category=category,
        completed_tasks=completed_tasks, stage_counts=pre.get("stages", {}).get(user.id, {}),
    )


@router.get("/my-overview", dependencies=[Depends(require_any_perm("performance.own"))])
def my_overview(date_from: Optional[str] = None, date_to: Optional[str] = None,
                db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """আমার পারফরম্যান্স: the person's own যোগাযোগে পরামর্শ, লিড সোর্স and করণীয় (user, 19 Dec 2026)."""
    from .dashboard import my_overview as build
    uid = current_user.id

    def run(db2):
        return build(db2, db2.get(models.User, uid), date_from, date_to)

    return stats_cache.cached(f"performance:my-overview:{uid}:{date_from or ''}:{date_to or ''}", run,
                              max_age=min(60, settings.stats_cache_seconds))


@router.get("/summary", response_model=schemas.PerformanceSummary, dependencies=[Depends(require_any_perm("performance.own", "performance.view"))])
def get_summary(
    period: str = "monthly",
    user_id: Optional[str] = None,
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    target_id = user_id if (user_id and _sees_team(db, current_user)) else current_user.id
    if not _can_view_user(db, current_user, target_id):
        raise HTTPException(403, "এই বাণীবাহকের পারফরম্যান্স দেখার অনুমতি নেই")
    user = db.query(models.User).filter(models.User.id == target_id).first()
    if user is None:
        raise HTTPException(404, "ইউজার পাওয়া যায়নি")
    s, e = _period_bounds(period, start, end)
    return _compute_summary(db, user, s, e)


@router.get("/trend", dependencies=[Depends(require_any_perm("performance.own", "performance.view"))])
def get_performance_trend(
    days: int = 7,
    user_id: Optional[str] = None,
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    target_id = user_id if (user_id and _sees_team(db, current_user)) else current_user.id
    if not _can_view_user(db, current_user, target_id):
        raise HTTPException(403, "এই বাণীবাহকের পারফরম্যান্স দেখার অনুমতি নেই")
    user = db.query(models.User).filter(models.User.id == target_id).first()
    if user is None:
        raise HTTPException(404, "ইউজার পাওয়া যায়নি")

    if start and end:
        first_day = start.replace(hour=0, minute=0, second=0, microsecond=0)
        requested_days = max(1, (end.date() - first_day.date()).days)
        days = min(requested_days, 366)
    else:
        days = max(1, min(days, 31))
        first_day = bd_now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    trend = []
    for offset in range(days):
        day_start = first_day + timedelta(days=offset)
        if end and day_start >= end:
            break
        day_end = min(day_start + timedelta(days=1), end) if end else day_start + timedelta(days=1)
        summary = _compute_summary(db, user, day_start, day_end)
        trend.append({
            "date": day_start.date().isoformat(),
            "day_label": day_start.strftime("%a"),
            "active_hours": summary.active_hours,
            "productive_hours": summary.productive_hours,
            "score": summary.performance_score,
            "points": summary.total_points,
            "communications": summary.total_contacted,
            "completed_tasks": summary.completed_tasks,
        })
    return trend


@router.get("/leaderboard", response_model=list[schemas.PerformanceSummary], dependencies=[Depends(require_any_perm("performance.view"))])
def leaderboard(
    period: str = "monthly",
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    s, e = _period_bounds(period, start, end)
    viewer = current_user if isinstance(current_user, models.User) else None
    group_ids = _team_group_ids(db, viewer) if viewer is not None else None
    user_id = viewer.id if viewer is not None else None
    # the viewer is in their own list, so the cache is per viewer
    scope_key = ("*" if group_ids is None else ",".join(sorted(group_ids))) + f"|{user_id or ''}"

    def compute(db2):
        cached_viewer = db2.get(models.User, user_id) if user_id else None
        execs = _team_users(db2, cached_viewer).all()
        return _compute_summaries(db2, execs, s, e)

    # 200 communicators × several aggregates → served from a 2-minute cache
    # key by period + dates (not the exact 'now'), so the cache is actually hit
    return stats_cache.cached(f"leaderboard:{scope_key}:{period}:{s.date()}:{e.date() if (start or end) else ''}", compute,
                              max_age=min(120, settings.stats_cache_seconds))


@router.get("/points", dependencies=[Depends(require_any_perm("performance.own", "performance.view"))])
def points_summary(
    period: str = "daily",
    user_id: Optional[str] = None,
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Points earned vs. points possible for the selected period (target-based)."""
    if period not in {"daily", "weekly", "monthly", "yearly", "custom"}:
        raise HTTPException(400, "সঠিক সময়সীমা নির্বাচন করুন")
    team = _sees_team(db, current_user)
    target_id = user_id if team and user_id else (
        None if team else current_user.id
    )
    if target_id and not _can_view_user(db, current_user, target_id):
        raise HTTPException(403, "এই বাণীবাহকের পয়েন্ট দেখার অনুমতি নেই")
    s, e = _period_bounds(period, start, end)
    target_period = period
    if period == "custom":
        span_days = max(1, (e.date() - s.date()).days)
        target_period = "daily" if span_days == 1 else "weekly" if span_days <= 7 else "monthly" if span_days <= 31 else "yearly"
    users = (
        db.query(models.User).filter(models.User.id == target_id).all()
        if target_id else
        _team_users(db, current_user).all()
    )
    if target_id:
        points_earned = sum(x.total_points for x in _compute_summaries(db, users, s, e))
    else:  # the whole team: same short cache as the leaderboard
        def team_points(db2):
            execs = _team_users(db2, db2.get(models.User, current_user.id)).all()
            return sum(x.total_points for x in _compute_summaries(db2, execs, s, e))

        point_scope = _team_group_ids(db, current_user)
        point_scope_key = ("*" if point_scope is None else ",".join(sorted(point_scope))) + f"|{current_user.id}"
        points_earned = stats_cache.cached(
            f"points:{point_scope_key}:{period}:{s.isoformat()}:{e.isoformat() if (start or end) else ''}", team_points,
            max_age=min(120, settings.stats_cache_seconds))
    point_targets = db.query(models.ExecutiveTarget).filter(
        models.ExecutiveTarget.user_id.in_([user.id for user in users]),
        models.ExecutiveTarget.period == target_period,
    ).all() if users else []
    points_possible = sum(target.point_target for target in point_targets if target.point_target > 0)
    if points_possible <= 0:
        points_possible = 100 * max(1, len(users))
    return {
        "period": target_period,
        "consultant_count": len(users),
        "points_earned": round(points_earned, 1),
        "points_possible": points_possible,
    }


# ── Point rules (reuses AppSetting) ──

@router.get("/point-rules")
def get_point_rules(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    rules = _point_rules(db)
    return [{"key": k, "points": v} for k, v in rules.items()]


@router.put("/point-rules", dependencies=[Depends(require_any_perm("performance.manage"))])
def set_point_rules(payload: list[dict], db: Session = Depends(get_db)):
    for item in payload:
        if item.get("key") not in DEFAULT_POINT_RULES:
            continue
        row = db.query(models.AppSetting).filter(models.AppSetting.key == item["key"]).first()
        if row is None:
            row = models.AppSetting(key=item["key"], label=item["key"], category="performance_points", value=str(item["points"]))
            db.add(row)
        else:
            row.value = str(item["points"])
    db.commit()
    return {"ok": True}


# ── Team performance table: each person's own column choice ──
# Kept per user in AppSetting (key below, category "ui_pref"): one person's choice
# never changes anyone else's, and it follows them to every browser / phone.

COLUMN_PREF_PREFIX = "ui_pref:performance_columns:"


# hidden until the person turns them on (user, 15 Dec 2026: the other columns show by default)
DEFAULT_HIDDEN_COLUMNS = ["active_seconds", "contact_seconds", "total_points", "performance_score"]  # heatmap design (20 Dec 2026): stages + total


def _column_pref_key(user_id) -> str:
    return f"{COLUMN_PREF_PREFIX}{user_id}"


@router.get("/columns", dependencies=[Depends(require_any_perm("performance.view"))])
def get_my_columns(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    row = db.query(models.AppSetting).filter(models.AppSetting.key == _column_pref_key(current_user.id)).first()
    hidden: list[str] = list(DEFAULT_HIDDEN_COLUMNS)  # no saved choice yet
    if row and row.value:
        try:
            data = json.loads(row.value)
            if isinstance(data, list):
                hidden = [str(k) for k in data if isinstance(k, str)]
        except ValueError:
            hidden = []
    return {"hidden": hidden}


@router.put("/columns", dependencies=[Depends(require_any_perm("performance.view"))])
def set_my_columns(
    payload: dict,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    raw = payload.get("hidden") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise HTTPException(status_code=422, detail="hidden must be a list")
    hidden: list[str] = []
    for k in raw:
        if isinstance(k, str) and k.strip() and len(k) <= 120 and k not in hidden:
            hidden.append(k)
    hidden = hidden[:200]
    key = _column_pref_key(current_user.id)
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    if row is None:
        row = models.AppSetting(key=key, label="পারফরম্যান্স কলাম বাছাই", category="ui_pref", is_secret=False)
        db.add(row)
    row.value = json.dumps(hidden, ensure_ascii=False)
    db.commit()
    return {"hidden": hidden}


# ── Targets ──

@router.put("/targets/{user_id}", response_model=schemas.TargetOut, dependencies=[Depends(require_any_perm("performance.manage"))])
def set_target(
    user_id: str,
    payload: schemas.TargetIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if not _can_view_user(db, current_user, user_id) or not _sees_team(db, current_user):
        raise HTTPException(403, "এই বাণীবাহকের টার্গেট পরিবর্তনের অনুমতি নেই")
    row = db.query(models.ExecutiveTarget).filter(
        models.ExecutiveTarget.user_id == user_id, models.ExecutiveTarget.period == payload.period
    ).first()
    if row is None:
        row = models.ExecutiveTarget(user_id=user_id, **payload.model_dump())
        db.add(row)
    else:
        for f, v in payload.model_dump().items():
            setattr(row, f, v)
    db.commit()
    db.refresh(row)
    return row


@router.get("/targets/{user_id}", response_model=list[schemas.TargetOut])
def get_targets(user_id: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    if not _can_view_user(db, current_user, user_id):
        raise HTTPException(403, "অনুমতি নেই")
    return db.query(models.ExecutiveTarget).filter(models.ExecutiveTarget.user_id == user_id).all()


# ── Admin feedback ──

@router.post("/feedback/{user_id}", response_model=schemas.FeedbackOut, dependencies=[Depends(require_any_perm("performance.manage"))])
def give_feedback(user_id: str, payload: schemas.FeedbackIn, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    if not _can_view_user(db, current_user, user_id) or not _sees_team(db, current_user):
        raise HTTPException(403, "এই বাণীবাহককে মতামত দেওয়ার অনুমতি নেই")
    row = models.AdminPerformanceFeedback(executive_id=user_id, admin_id=current_user.id, feedback=payload.feedback)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.get("/feedback/{user_id}", response_model=list[schemas.FeedbackOut])
def list_feedback(user_id: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    if not _can_view_user(db, current_user, user_id):
        raise HTTPException(403, "অনুমতি নেই")
    return db.query(models.AdminPerformanceFeedback).filter(models.AdminPerformanceFeedback.executive_id == user_id).order_by(
        models.AdminPerformanceFeedback.created_at.desc()
    ).all()
