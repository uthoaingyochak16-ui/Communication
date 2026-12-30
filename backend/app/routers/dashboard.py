from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from .. import counters, permissions, stats_cache
from sqlalchemy import and_, case, false, func, or_
from sqlalchemy.orm import Session
from typing import Optional

from .. import models, schemas
from ..auth import get_current_user, require_admin
from ..permissions import managed_group_ids, require_any_perm
from ..config import settings
from ..database import get_db
from ..models import BD_TZ 
from ..reporting import task_stage_summary
router = APIRouter(prefix="/api/dashboard", tags=["dashboard"], dependencies=[Depends(require_any_perm("dashboard.view"))])


def _day_bounds(dt: datetime):
    # start = datetime(dt.year, dt.month, dt.day)
    start = dt.replace(hour=0, minute=0, second=0, microsecond=0) 
    return start, start + timedelta(days=1)


def _registration_counts_by_project(db: Session, start=None, end=None) -> dict:
    q = db.query(models.Registration.project_id, func.count(models.Registration.id))
    if start is not None:
        q = q.filter(models.Registration.created_at >= start, models.Registration.created_at < end)
    return dict(q.group_by(models.Registration.project_id).all())


def _daily_lead_breakdown(
    db: Session,
    start: datetime,
    end: datetime,
    visible_project_ids: set[str] | None = None,
    group_ids: set[str] | None = None,
    user_id: str | None = None,
) -> schemas.DailyLeadBreakdown:
    source_counts: dict[str, int] = {}
    stage_counts: dict[str, int] = {}

    def add(source: str, stage: str) -> None:
        source_name = source.strip() or "Unknown Source"
        stage_name = stage.strip() or "স্টেজ দেওয়া হয়নি"
        source_counts[source_name] = source_counts.get(source_name, 0) + 1
        stage_counts[stage_name] = stage_counts.get(stage_name, 0) + 1

    registrations = (
        db.query(models.Registration.id, models.Registration.data, models.Project.name)
        .outerjoin(models.Project, models.Project.id == models.Registration.project_id)
        .filter(models.Registration.created_at >= start, models.Registration.created_at < end)
    )
    if visible_project_ids is not None:
        registrations = registrations.filter(models.Registration.project_id.in_(visible_project_ids)) if visible_project_ids else registrations.filter(false())
    regs = registrations.all()
    latest_stage: dict[int, tuple] = {}
    reg_ids = [r[0] for r in regs]
    for i in range(0, len(reg_ids), 5000):
        for reg_id, stage, created in (
            db.query(models.Task.registration_id, models.Task.stage, models.Task.created_at)
            .filter(models.Task.registration_id.in_(reg_ids[i:i + 5000]), models.Task.stage != "")
            .all()
        ):
            if reg_id not in latest_stage or (created and latest_stage[reg_id][1] and created > latest_stage[reg_id][1]):
                latest_stage[reg_id] = (stage, created)
    for reg_id, data, project_name in regs:
        stage = latest_stage[reg_id][0] if reg_id in latest_stage else str((data or {}).get("stage") or "")
        add(project_name or "Event", stage)

    archived_query = db.query(models.ArchivedLead).filter(
        models.ArchivedLead.registered_at >= start,
        models.ArchivedLead.registered_at < end,
    )
    if visible_project_ids is not None:
        archived_query = archived_query.filter(models.ArchivedLead.event_id.in_(visible_project_ids))
    archived = archived_query.all()
    for lead in archived:
        add(lead.event_name or "Deleted Event", str((lead.data or {}).get("stage") or ""))

    # leads entered by hand / Social / partner: root lead tasks only (a follow-up
    # task is not a new lead), in the viewer's Tasks scope — same as the lead-source table
    from .tasks import _is_manual_entry, _visible_tasks_query
    viewer = db.get(models.User, user_id) if user_id else None
    manual_query = (_visible_tasks_query(db, viewer) if viewer is not None else db.query(models.Task)).filter(
        models.Task.created_at >= start,
        models.Task.created_at < end,
        models.Task.followup_id.is_(None),
        _is_manual_entry(),
    )
    for task in manual_query.all():
        add("হাতে এন্ট্রি", task.stage or str((task.manual_lead_data or {}).get("stage") or ""))

    return schemas.DailyLeadBreakdown(
        date=start.date().isoformat(),
        total=sum(source_counts.values()),
        sources=[schemas.LeadBreakdownItem(name=name, count=count) for name, count in sorted(source_counts.items(), key=lambda item: (-item[1], item[0]))],
        stages=[schemas.LeadBreakdownItem(name=name, count=count) for name, count in sorted(stage_counts.items(), key=lambda item: (-item[1], item[0]))],
    )


def _range_bounds(date_from: Optional[str], date_to: Optional[str]):
    """[start, end) of a chosen date range (Dhaka days, end day included), or None."""
    if not date_from and not date_to:
        return None
    try:
        start = datetime.strptime(date_from or date_to, "%Y-%m-%d")
        last = datetime.strptime(date_to or date_from, "%Y-%m-%d")
    except ValueError:
        return None
    if last < start:
        start, last = last, start
    return start, last + timedelta(days=1)


@router.get("/overview", response_model=schemas.DashboardOverview)
def overview(report_date: Optional[str] = None, date_from: Optional[str] = None, date_to: Optional[str] = None,
             db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """Admin dashboard — served from a 60 s stale-while-revalidate cache per
    viewer scope, so opening it never waits on day-wide aggregates."""
    scope = None if current_user.is_super_admin else (managed_group_ids(db, current_user, "dashboard.view") or set())
    uid = current_user.id
    key = f"dashboard:overview:{'*' if scope is None else uid}:{report_date or ''}:{date_from or ''}:{date_to or ''}"

    def build(db2):
        user = db2.get(models.User, uid)
        return _overview(report_date, db2, user, _range_bounds(date_from, date_to))

    return stats_cache.cached(key, build, max_age=min(60, settings.stats_cache_seconds))


def _overview(report_date: Optional[str], db: Session, current_user: models.User, chosen=None):
    now = datetime.now(BD_TZ).replace(tzinfo=None)
    today_start, today_end = _day_bounds(now)
    yesterday_start, yesterday_end = _day_bounds(now - timedelta(days=1))
    # "today" numbers follow the date range chosen on top of Overview (default: today)
    range_start, range_end = chosen or (today_start, today_end)

    yesterday_counts = _registration_counts_by_project(db, yesterday_start, yesterday_end)
    today_counts = _registration_counts_by_project(db, range_start, range_end)
    total_counts = counters.totals(db)

    group_ids = None if current_user.is_super_admin else (
        managed_group_ids(db, current_user, "dashboard.view") or set()
    )
    projects_query = permissions.scope_projects(db.query(models.Project), db, current_user)
    if group_ids is not None:
        projects_query = projects_query.filter(
            or_(models.Project.group_id.is_(None), models.Project.group_id.in_(group_ids))
        ) if group_ids else projects_query.filter(models.Project.group_id.is_(None))
    projects = projects_query.order_by(models.Project.created_at.desc()).all()
    visible = {p.id for p in projects}
    yesterday_counts = {k: v for k, v in yesterday_counts.items() if k in visible}
    today_counts = {k: v for k, v in today_counts.items() if k in visible}
    total_counts = {k: v for k, v in total_counts.items() if k in visible}
    project_stats = [
        schemas.ProjectRegistrationStat(
            project_id=p.id,
            project_name=p.name,
            registrations_yesterday=yesterday_counts.get(p.id, 0),
            registrations_today=today_counts.get(p.id, 0),
            registrations_total=total_counts.get(p.id, 0),
        )
        for p in projects
    ]

    def heavy(db2):
        # whole-table aggregates → refreshed in the background (stats_cache)
        executives_query = db2.query(models.User).filter(models.User.role == "executive", models.User.is_active.is_(True))
        if group_ids is not None:
            if group_ids:
                # DISTINCT on a full User row fails on PostgreSQL because User
                # contains a JSON column, which has no equality operator.
                # Deduplicate the scalar IDs instead and then load users.
                communicator_ids = db2.query(models.GroupMember.user_id).join(
                    models.Role, models.Role.id == models.GroupMember.role_id
                ).filter(
                    models.GroupMember.group_id.in_(group_ids), models.Role.key == "communicator"
                ).distinct()
                executives_query = executives_query.filter(models.User.id.in_(communicator_ids))
            else:
                executives_query = executives_query.filter(false())
        executives = executives_query.order_by(models.User.name).all()
        # the same tasks the viewer's Tasks page shows (group scope, global tasks too)
        from .tasks import _unassigned, _visible_tasks_query
        visible_tasks = _visible_tasks_query(db2, current_user)
        # "বাকি" = what the communicator's own Tasks page shows: open tasks
        # (Pending tab) + follow-ups that are due today / overdue (Follow-ups
        # tab). A follow-up scheduled for a later day is not work yet.
        open_now = and_(models.Task.status == "pending", or_(
            models.Task.followup_id.is_(None),
            models.Task.due_date < today_end,
        ))
        agg = dict(
            (row[0], row[1:])
            for row in visible_tasks.with_entities(
                models.Task.assigned_to,
                func.count(case((open_now, 1))),
                func.count(case((models.Task.status == "completed", 1))),
                func.count(case((and_(models.Task.status == "completed",
                                      models.Task.completed_at >= range_start,
                                      models.Task.completed_at < range_end), 1))),
                func.count(case((and_(models.Task.status == "completed",
                                      models.Task.completed_at >= yesterday_start,
                                      models.Task.completed_at < yesterday_end), 1))),
            )
            .filter(models.Task.assigned_to.in_([e.id for e in executives]))
            .group_by(models.Task.assigned_to)
            .all()
        ) if executives else {}
        stats = [
            schemas.ExecutiveStat(
                user_id=e.id,
                name=e.name,
                tasks_completed_today=int(agg.get(e.id, (0, 0, 0, 0))[2]),
                tasks_completed_yesterday=int(agg.get(e.id, (0, 0, 0, 0))[3]),
                tasks_completed_total=int(agg.get(e.id, (0, 0, 0))[1]),
                tasks_pending=int(agg.get(e.id, (0, 0, 0))[0]),
            )
            for e in executives
        ]
        # KPI "এখন বাকি": assigned open work (unassigned leads have their own tab)
        pending = visible_tasks.filter(open_now, ~_unassigned()).count()
        completed = visible_tasks.filter(models.Task.status == "completed",
                                         models.Task.completed_at >= range_start, models.Task.completed_at < range_end).count()
        return stats, pending, completed

    executive_stats, tasks_pending, tasks_completed = heavy(db)  # whole overview is cached by the caller
    totals = schemas.DashboardTotals(
        registrations_yesterday=sum(yesterday_counts.values()),
        registrations_today=sum(today_counts.values()),
        tasks_pending=tasks_pending,
        tasks_completed=tasks_completed,
    )
    stage_start, stage_end = range_start, range_end
    if report_date and chosen is None:
        try:
            stage_start = datetime.strptime(report_date, "%Y-%m-%d")
            stage_end = stage_start + timedelta(days=1)
        except ValueError:
            pass
    today_stage_summary, today_stage_conversions = task_stage_summary(
        db, stage_start, stage_end, group_ids=group_ids
    )

    return schemas.DashboardOverview(
        yesterday_date=yesterday_start.date().isoformat(),
        today_date=range_start.date().isoformat(),
        projects=project_stats,
        executives=executive_stats,
        totals=totals,
        today_leads=_daily_lead_breakdown(db, range_start, range_end, None if group_ids is None else visible, group_ids, current_user.id),
        yesterday_leads=_daily_lead_breakdown(db, yesterday_start, yesterday_end, None if group_ids is None else visible, group_ids, current_user.id),
        today_stage_summary=today_stage_summary,
        today_stage_conversions=today_stage_conversions,
        stage_report_date=stage_start.date().isoformat(),
    )


@router.get("/feed-overview")
def feed_overview(
    project_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    task_q = db.query(models.Task)
    reg_q = db.query(models.Registration)
    if project_id:
        task_q = task_q.filter(models.Task.project_id == project_id)
        reg_q = reg_q.filter(models.Registration.project_id == project_id)

    return {
        "tasks": {
            "total": task_q.count(),
            "unassigned": task_q.filter(models.Task.assigned_to_id.is_(None)).count(),
            "completed": task_q.filter(models.Task.status == "completed").count(),
        },
        "registrations_today": reg_q.filter(
            func.date(models.Registration.created_at) == func.current_date()
        ).count(),
        "customers_total": db.query(func.count(models.Customer.id)).scalar(),
        
    }


# ── Activity (Overview → time filter) ────────────────────────────────────

ACTIVITY_PERIODS = ("today", "yesterday", "week", "month", "year")
GUESTS_PER_COMMUNICATOR = 200


def _period_bounds(period: str) -> tuple[datetime, datetime]:
    """[start, end) of an Overview period in Dhaka time: today ("এখন"), the
    previous day, the last 7 days, this calendar month, this calendar year."""
    now = datetime.now(BD_TZ).replace(tzinfo=None)
    today_start, today_end = _day_bounds(now)
    if period == "yesterday":
        return today_start - timedelta(days=1), today_start
    if period == "week":
        return today_start - timedelta(days=6), today_end
    if period == "month":
        return today_start.replace(day=1), today_end
    if period == "year":
        return today_start.replace(month=1, day=1), today_end
    return today_start, today_end


@router.get("/activity")
def activity(
    period: str = "today",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Overview lists for one period: registrations per program, leads entered
    by hand per person, and who talked to how many guests (and to whom)."""
    if period not in ACTIVITY_PERIODS:
        period = "today"
    chosen = _range_bounds(date_from, date_to)
    if chosen is not None:
        period = "custom"
    uid = current_user.id

    def build(db2):
        user = db2.get(models.User, uid)
        return _activity(db2, user, period, chosen)

    return stats_cache.cached(f"dashboard:activity:{uid}:{period}:{date_from or ''}:{date_to or ''}", build,
                              max_age=min(60, settings.stats_cache_seconds))


def _activity(db: Session, current_user: models.User, period: str, chosen=None) -> dict:
    from .tasks import _is_manual_entry, _visible_tasks_query

    start, end = chosen or _period_bounds(period)
    visible_tasks = _visible_tasks_query(db, current_user)

    # 1. program-based: registrations (and programs added to profiles by hand) in the period
    projects_query = permissions.scope_projects(db.query(models.Project), db, current_user)
    if not current_user.is_super_admin:
        group_ids = managed_group_ids(db, current_user, "dashboard.view") or set()
        projects_query = projects_query.filter(
            or_(models.Project.group_id.is_(None), models.Project.group_id.in_(group_ids))
            if group_ids else models.Project.group_id.is_(None)
        )
    projects = {p.id: p for p in projects_query.all()}
    reg_counts = dict(
        db.query(models.Registration.project_id, func.count(models.Registration.id))
        .filter(models.Registration.created_at >= start, models.Registration.created_at < end,
                models.Registration.project_id.in_(list(projects)) if projects else false())
        .group_by(models.Registration.project_id)
        .all()
    ) if projects else {}
    by_staff = dict(
        db.query(models.Registration.project_id, func.count(models.Registration.id))
        .filter(models.Registration.created_at >= start, models.Registration.created_at < end,
                models.Registration.entered_by.is_not(None),
                models.Registration.project_id.in_(list(projects)) if projects else false())
        .group_by(models.Registration.project_id)
        .all()
    ) if projects else {}
    program_rows = sorted(
        (
            {
                "project_id": pid,
                "name": p.name,
                "registrations": int(reg_counts.get(pid, 0)),
                "via_staff": int(by_staff.get(pid, 0)),
                "published": bool(p.published),
            }
            for pid, p in projects.items()
            if reg_counts.get(pid) or p.published
        ),
        key=lambda row: (-row["registrations"], row["name"].lower()),
    )

    # 2. Every non-registration lead is a root manual-lead task. Keep the
    # per-person table, but also group it by its actual source so Overview can
    # show registrations, manual entry, Social Inbox and partner leads together.
    manual_tasks_query = visible_tasks.filter(
        models.Task.followup_id.is_(None), _is_manual_entry(),
        models.Task.created_at >= start, models.Task.created_at < end,
    )
    manual_rows = (
        manual_tasks_query
        .with_entities(models.Task.created_by, func.count(models.Task.id), func.max(models.Task.created_at))
        .group_by(models.Task.created_by)
        .all()
    )
    manual_tasks = manual_tasks_query.with_entities(
        models.Task.title, models.Task.manual_lead_data
    ).all()
    all_registration_counts = dict(
        db.query(models.Registration.project_id, func.count(models.Registration.id))
        .filter(models.Registration.project_id.in_(list(projects)) if projects else false())
        .group_by(models.Registration.project_id)
        .all()
    ) if projects else {}
    all_manual_tasks = visible_tasks.filter(
        models.Task.followup_id.is_(None), _is_manual_entry()
    ).with_entities(models.Task.title, models.Task.manual_lead_data).all()

    def lead_source_name(title, data):
        payload = data or {}
        source = str(payload.get("source") or "").strip()
        if source:
            return f"Social / external — {source}"
        if str(title or "").lower().startswith("partner lead"):
            return "Partner API"
        return "Manual lead entry"

    lead_source_counts = {row["name"]: row["registrations"] for row in program_rows if row["registrations"]}
    lead_source_totals = {
        p.name: int(all_registration_counts.get(pid, 0))
        for pid, p in projects.items()
        if all_registration_counts.get(pid)
    }
    for title, data in manual_tasks:
        source_name = lead_source_name(title, data)
        lead_source_counts[source_name] = lead_source_counts.get(source_name, 0) + 1
    for title, data in all_manual_tasks:
        source_name = lead_source_name(title, data)
        lead_source_totals[source_name] = lead_source_totals.get(source_name, 0) + 1
    lead_sources = [
        {"name": name, "count": count, "total": int(lead_source_totals.get(name, 0))}
        for name, count in sorted(lead_source_counts.items(), key=lambda item: (-item[1], item[0].lower()))
    ]

    # 3. communication: completed contacts with a guest, per communicator
    contacts = (
        visible_tasks.filter(models.Task.status == "completed", models.Task.customer_id.is_not(None),
                             models.Task.assigned_to.is_not(None),
                             models.Task.completed_at >= start, models.Task.completed_at < end)
        .with_entities(models.Task.assigned_to, models.Task.customer_id, models.Task.stage, models.Task.completed_at)
        .order_by(models.Task.completed_at.desc())
        .limit(50_000)
        .all()
    )
    per_user: dict[str, dict] = {}
    for user_id, customer_id, stage, when in contacts:
        row = per_user.setdefault(user_id, {"contacts": 0, "guests": {}})
        row["contacts"] += 1
        if customer_id not in row["guests"]:
            row["guests"][customer_id] = {"stage": stage or "", "at": when}
    user_ids = {r[0] for r in manual_rows if r[0]} | set(per_user)
    users = {u.id: u for u in db.query(models.User).filter(models.User.id.in_(user_ids)).all()} if user_ids else {}
    guest_ids = {cid for row in per_user.values() for cid in list(row["guests"])[:GUESTS_PER_COMMUNICATOR]}
    guests = {
        c.id: c for c in db.query(models.Customer.id, models.Customer.full_name, models.Customer.mobile)
        .filter(models.Customer.id.in_(guest_ids)).all()
    } if guest_ids else {}

    def user_name(user_id):
        u = users.get(user_id)
        return u.name if u else "অজানা ইউজার"

    communication = sorted(
        (
            {
                "user_id": user_id,
                "name": user_name(user_id),
                "image_url": (users[user_id].profile_image_url or "") if user_id in users else "",
                "contacts": row["contacts"],
                "guests_count": len(row["guests"]),
                "guests": [
                    {
                        "customer_id": cid,
                        "name": guests[cid].full_name if cid in guests else "",
                        "mobile": guests[cid].mobile if cid in guests else "",
                        "stage": info["stage"],
                        "at": info["at"].isoformat() if info["at"] else None,
                    }
                    for cid, info in list(row["guests"].items())[:GUESTS_PER_COMMUNICATOR]
                ],
            }
            for user_id, row in per_user.items()
        ),
        key=lambda item: (-item["guests_count"], item["name"]),
    )

    return {
        "period": period,
        "from": start.date().isoformat(),
        "to": (end - timedelta(days=1)).date().isoformat(),
        "programs": program_rows,
        "registrations_total": sum(row["registrations"] for row in program_rows),
        "lead_sources": lead_sources,
        "leads_total": sum(row["count"] for row in lead_sources),
        "leads_total_all": sum(lead_source_totals.values()),
        "manual_entries": sorted(
            (
                {"user_id": user_id, "name": user_name(user_id) if user_id else "অজানা ইউজার", "count": int(count),
                 "last_at": last.isoformat() if last else None}
                for user_id, count, last in manual_rows
            ),
            key=lambda item: (-item["count"], item["name"]),
        ),
        "manual_total": sum(int(r[1]) for r in manual_rows),
        "communication": communication,
        "contacts_total": sum(item["contacts"] for item in communication),
        "guests_total": len({g for row in per_user.values() for g in row["guests"]}),
    }


@router.get("/suggestions")
def suggestions(date_from: Optional[str] = None, date_to: Optional[str] = None,
                db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """Overview card "যোগাযোগে পরামর্শ" (user, 19 Dec 2026): the পরামর্শ (Suggestion) given in the follow-ups completed in
    the chosen days — how many guests got which suggestion, per communicator, and how many DID it (joined that
    program type afterwards). Same count + scope as বিশ্লেষণ → অগ্রগতি (app/guest_progress.py): Super Admin all,
    group admin own group + global, a communicator only their own follow-ups."""
    from .. import guest_progress

    chosen = _range_bounds(date_from, date_to)
    if chosen is None:
        today = datetime.now(BD_TZ).replace(tzinfo=None)
        chosen = _day_bounds(today)
    start, end = chosen
    start = start.replace(tzinfo=None) if start.tzinfo else start
    end = end.replace(tzinfo=None) if end.tzinfo else end
    start = max(start, end - timedelta(days=366))  # at most a year at once (the count reads every follow-up)
    uid = current_user.id

    def build(db2):
        me = db2.get(models.User, uid)
        full = guest_progress.progress(db2, me, start, end)
        keep = ("suggested", "joined", "attended", "paid", "dropped", "waiting", "conversion")

        def short(row):
            return {"suggestion": row.get("suggestion", ""), **{k: row.get(k) for k in keep}}

        return {
            "total": {k: full["total"].get(k) for k in keep},
            "by_suggestion": [short(r) for r in full["by_suggestion"]],
            "people": [{"user_id": p["user_id"], "name": p["name"], **{k: p.get(k) for k in keep},
                        "by_suggestion": [short(r) for r in p["by_suggestion"]]} for p in full["people"]],
            "scope": full["scope"],
        }

    return stats_cache.cached(f"dashboard:suggestions:{uid}:{start:%Y%m%d}:{end:%Y%m%d}", build,
                              max_age=min(60, settings.stats_cache_seconds))


def my_overview(db: Session, me: models.User, date_from: Optional[str] = None, date_to: Optional[str] = None) -> dict:
    """A communicator's OWN overview (user, 19 Dec 2026 — replaces the "কাজের সময়" chart on আমার পারফরম্যান্স):
    the পরামর্শ the person gave in the follow-ups they completed in the chosen days, the sources of the leads that are
    theirs (assigned to them or entered by them), and their own করণীয় numbers. Only the person's own rows — never a
    team's, whatever other rights the account has. Served by GET /api/performance/my-overview (performance.own)."""
    from .. import guest_progress
    from .tasks import _is_manual_entry

    now = datetime.now(BD_TZ).replace(tzinfo=None)
    today_start, today_end = _day_bounds(now)
    start, end = _range_bounds(date_from, date_to) or (today_start, today_end)
    start = start.replace(tzinfo=None) if start.tzinfo else start
    end = end.replace(tzinfo=None) if end.tzinfo else end
    start = max(start, end - timedelta(days=366))

    # 1. যোগাযোগে পরামর্শ — the same count as the overview card, only this person's follow-ups
    keep = ("suggested", "joined", "attended", "paid", "dropped", "waiting", "conversion")
    full = guest_progress.progress(db, me, start, end, assigned_to=me.id)  # only follow-ups this person did
    suggestions = {
        "total": {k: full["total"].get(k) or 0 for k in keep},
        "by_suggestion": [{"suggestion": r.get("suggestion", ""), **{k: r.get(k) for k in keep}}
                          for r in full["by_suggestion"]],
    }

    # 2. লিড সোর্স — the person's own leads (first task of a lead: assigned to them or entered by them)
    own_leads = db.query(models.Task).filter(
        models.Task.followup_id.is_(None),
        or_(models.Task.assigned_to == me.id, models.Task.created_by == me.id),
        or_(models.Task.registration_id.is_not(None), _is_manual_entry()),
    )
    project_names = dict(db.query(models.Project.id, models.Project.name).all())

    def source_of(title, data, project_id, registration_id):
        if registration_id is not None:
            return project_names.get(project_id) or "প্রোগ্রাম রেজিস্ট্রেশন"
        source = str((data or {}).get("source") or "").strip()
        if source:
            return f"Social / external — {source}"
        if str(title or "").lower().startswith("partner lead"):
            return "Partner API"
        return "Manual lead entry"

    counts: dict[str, int] = {}
    totals: dict[str, int] = {}
    for title, data, project_id, registration_id, created_at in own_leads.with_entities(
            models.Task.title, models.Task.manual_lead_data, models.Task.project_id, models.Task.registration_id,
            models.Task.created_at).limit(200_000):
        name = source_of(title, data, project_id, registration_id)
        totals[name] = totals.get(name, 0) + 1
        at = created_at.replace(tzinfo=None) if created_at and created_at.tzinfo else created_at
        if at and start <= at < end:
            counts[name] = counts.get(name, 0) + 1
    lead_sources = [
        {"name": name, "count": counts.get(name, 0), "total": total_n}
        for name, total_n in sorted(totals.items(), key=lambda item: (-counts.get(item[0], 0), -item[1], item[0].lower()))
    ]

    # 3. করণীয় — the person's own row of ইউজার-ভিত্তিক করণীয়
    open_now = and_(models.Task.status == "pending", or_(models.Task.followup_id.is_(None), models.Task.due_date < today_end))
    pending, completed_total, completed = db.query(models.Task).filter(models.Task.assigned_to == me.id).with_entities(
        func.count(case((open_now, 1))),
        func.count(case((models.Task.status == "completed", 1))),
        func.count(case((and_(models.Task.status == "completed", models.Task.completed_at >= start,
                              models.Task.completed_at < end), 1))),
    ).one()

    return {
        "from": start.date().isoformat(),
        "to": (end - timedelta(days=1)).date().isoformat(),
        "suggestions": suggestions,
        "lead_sources": lead_sources,
        "leads_total": sum(counts.values()),
        "leads_total_all": sum(totals.values()),
        "tasks": {"name": me.name, "completed": int(completed or 0), "pending": int(pending or 0),
                  "completed_total": int(completed_total or 0)},
    }
