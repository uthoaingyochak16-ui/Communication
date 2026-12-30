import re
# from datetime import datetime
from datetime import datetime, timedelta, date as date_type
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import String, and_, case, cast, false, func, or_, select
from sqlalchemy.orm import Session, selectinload
from .notifications import notify, task_url


from .. import permissions
from .. import lead_routing, models, schemas, stages
from ..auth import get_current_user, require_admin
from ..database import get_db, name_sort
from ..paging import capped_count, keyset_page, set_total
from .. import stats_cache
from ..config import settings
from ..permissions import require_admin_or_perm
from ..models import BD_TZ # Import BD_TZ
from ..models import bd_now

router = APIRouter(prefix="/api/tasks", tags=["tasks"])

# Fields an assignee (non-admin) may fill in themselves — the lead follow-up
# form, plus toggling status. Title/description/assignment/due date stay
# admin-only.
ASSIGNEE_EDITABLE_FIELDS = {
    "status",
    "full_name_update",
    "location",
    "profession",
    "age",
    "customer_problem",
    "executive_remarks",
    "stage",
    "first_following_date",
    "next_following_date",
    "followup_reason",
    "drop_reason",
    "followup_extra_data",
    "call_received",
    "call_seconds",
}


def _lead_entered_by(t: models.Task) -> Optional[str]:
    """Who entered the lead this task belongs to (may edit its form): a program registration's staff
    (share link; none when the guest registered themself), else the manual / social lead's creator."""
    if t.registration_id:
        return t.registration.entered_by if t.registration is not None else None
    if t.root_task_id and t.root_task_id != t.id:
        return t.root_task.created_by if t.root_task is not None else None
    return t.created_by if t.manual_lead_data else None


def _to_out(t: models.Task, include_registration_data: bool = True) -> schemas.TaskOut:
    registration_data = dict(t.manual_lead_data or {})
    if t.registration:
        raw_registration_data = t.registration.data or {}
        # Labels are also needed for the compact list response.  Previously they
        # were only loaded for detail/update responses, so labelled form values
        # (for example "Remarks / মন্তব্য") appeared only after another action
        # such as starring the task refreshed the row with the full payload.
        field_labels = {
            field.key: field.label
            for field in (t.registration.project.form_fields if t.registration.project else [])
        }
        if include_registration_data:
            registration_data.update(raw_registration_data)
            if t.registration.project:
                registration_data["manual_field_labels"] = field_labels
            payments = sorted(
                t.registration.payments or [],
                key=lambda payment: payment.updated_at or payment.created_at,
                reverse=True,
            )
            if payments:
                payment = payments[0]
                registration_data.update({
                    "Payment Amount": f"{payment.amount} {payment.currency or 'BDT'}",
                    "Payment Method": payment.card_type or payment.bank_tran_id or "—",
                    "Payment Status": payment.status or "—",
                    "Payment Time": (payment.updated_at or payment.created_at).isoformat()
                    if payment.updated_at or payment.created_at else "",
                })
        else:
            summary_fields = {
                "fullname", "name", "mobile", "phone", "phonenumber", "email", "age",
                "dateofbirth", "dob", "birthdate", "profession", "occupation", "location",
                "remark", "remarks", "comment", "comments", "consultantremarks",
                "executiveremarks", "customerproblem", "problem",
            }
            summary_tokens = ("remark", "comment", "problem", "মন্তব্য", "সমস্যা")
            summary_labels = {}
            for key, value in raw_registration_data.items():
                if key == "manual_field_labels":
                    continue
                normalized_key = re.sub(r"[^\w]", "", str(key).lower())
                normalized_label = re.sub(r"[^\w]", "", str(field_labels.get(key, "")).lower())
                raw_key = str(key).lower()
                raw_label = str(field_labels.get(key, "")).lower()
                is_summary = (
                    normalized_key in summary_fields
                    or normalized_label in summary_fields
                    or any(token in raw_key or token in raw_label for token in summary_tokens)
                )
                if is_summary:
                    registration_data[key] = value
                    if key in field_labels:
                        summary_labels[key] = field_labels[key]
            if summary_labels:
                registration_data["manual_field_labels"] = summary_labels
    if t.customer:
        # Only stable personal information is shared between contexts.
        customer_data = {
            "full_name": t.customer.full_name or "",
            "mobile": t.customer.mobile or "",
            "email": t.customer.email or "",
            "location": t.customer.location or "",
            "profession": t.customer.profession or "",
            "age": t.customer.age,
            **(t.customer.extra_data or {}),
        }
        registration_data = {**customer_data, **registration_data}
    if not t.project_id and not t.registration_id:
        source_task = t
        if t.followup_id and t.root_task_id and t.root_task_id != t.id:
            source_task = t.root_task or source_task
        elif t.root_task_id and t.root_task_id != t.id:
            source_task = t.root_task or source_task
        sheet_name = str((source_task.manual_lead_data or {}).get("imported_sheet_name") or "").strip()
    else:
        sheet_name = ""

    return schemas.TaskOut(
        manual_entry_data=dict(t.manual_lead_data or {}) if not t.project_id and not t.registration_id and not t.followup_id else {},
        lead_entered_by=_lead_entered_by(t),
        id=t.id,
        title=t.title,
        description=t.description or "",
        assigned_to=t.assigned_to,
        assignee_name=t.assignee.name if t.assignee else None,
        assignee_image_url=t.assignee.profile_image_url if t.assignee else "",
        created_by=t.created_by,
        creator_name=t.creator.name if t.creator else None,
        creator_image_url=t.creator.profile_image_url if t.creator else "",
        project_id=t.project_id,
        project_name=t.project.name if t.project else (sheet_name or ("Manual Lead" if t.manual_lead_data else None)),
        registration_id=t.registration_id,
        customer_id=t.customer_id,
        customer_name=t.customer.full_name if t.customer else None,
        customer_image_url=t.customer.profile_image_url if t.customer else "",
        status=t.status,
        due_date=t.due_date,
        assigned_at=t.assigned_at,
        created_at=t.created_at,
        completed_at=t.completed_at,
        full_name_update=t.full_name_update or "",
        location=t.location or "",
        profession=t.profession or "",
        age=t.age,
        customer_problem=t.customer_problem or "",
        executive_remarks=t.executive_remarks or "",
        stage=t.stage or "",
        first_following_date=t.first_following_date,
        next_following_date=t.next_following_date,
        followup_reason=t.followup_reason or "",
        drop_reason=t.drop_reason or "",
        followup_extra_data=t.followup_extra_data or {},
        followup_id=t.followup_id,
        auto_assigned=bool(t.auto_assigned),
        task_kind="FOLLOWUP" if t.followup_id else ("LEAD" if t.customer_id else "TASK"),
        followup_of=_followup_of(t),
        auto_assign_source=t.auto_assign_source or "",
        registration_data=registration_data,
        lead_note=_lead_note(t),
        is_most_important=bool(t.is_most_important),
    )


def _lead_note(t: models.Task) -> str:
    from .guests import _submitted_note

    return _submitted_note(None, t)


def _followup_of(t: models.Task) -> str:
    """For a follow-up: the lead it follows ("Manual lead — Rahim", "Orientation")."""
    if not t.followup_id:
        return ""
    root = t.root_task if t.root_task_id and t.root_task_id != t.id else None
    if root is not None:
        if root.project is not None:
            return f"{root.project.name} registration"
        sheet_name = str((root.manual_lead_data or {}).get("imported_sheet_name") or "").strip()
        if sheet_name:
            return sheet_name
        return root.title or ""
    return t.project.name if t.project else ""


def _history_entry(task: models.Task) -> schemas.TaskHistoryEntry:
    return schemas.TaskHistoryEntry(
        id=task.id,
        context_id=task.root_task_id or task.id,
        kind="Follow-up" if task.followup_id else "Initial Lead Task",
        project_name=task.project.name if task.project else ("Manual Lead" if task.manual_lead_data else ""),
        status=task.status,
        consultant=task.assignee.name if task.assignee else "",
        created_by_name=task.creator.name if task.creator else ("System" if task.registration_id else ""),
        stage=task.stage or "",
        customer_problem=task.customer_problem or "",
        executive_remarks=task.executive_remarks or "",
        followup_reason=task.followup_reason or "",
        extra_data=task.followup_extra_data or {},
        lead_data=task.manual_lead_data or {},
        due_date=task.due_date,
        next_following_date=task.next_following_date,
        created_at=task.created_at,
        completed_at=task.completed_at,
    )


def _day_bounds() -> tuple[datetime, datetime]:
    start = datetime.now(BD_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def _validate_assignment_capacity(
    db: Session,
    user_id: Optional[str],
    additional: int = 1,
    excluding_task_ids: Optional[list[int]] = None,
    group_ids: Optional[set[str]] = None,
) -> models.User:
    user = db.query(models.User).filter(
        models.User.id == user_id,
        models.User.is_active.is_(True),
    ).first()
    if user is None:
        raise HTTPException(status_code=404, detail="বাণীবাহক / এডমিন পাওয়া যায়নি")
    if user.role not in ("executive", "admin") and not (
        group_ids and db.query(models.GroupMember.id).filter(
            models.GroupMember.user_id == user.id,
            models.GroupMember.group_id.in_(group_ids),
        ).first()
    ):
        raise HTTPException(status_code=404, detail="বাণীবাহক / এডমিন পাওয়া যায়নি")
    if user.daily_task_limit is None:
        return user
    start, end = _day_bounds()
    query = db.query(models.Task).filter(
        models.Task.assigned_to == user.id,
        models.Task.assigned_at >= start,
        models.Task.assigned_at < end,
        models.Task.is_next_followup.is_(False),  # their own next follow-ups are not new work
    )
    if excluding_task_ids:
        query = query.filter(~models.Task.id.in_(excluding_task_ids))
    if query.count() + additional > user.daily_task_limit:
        raise HTTPException(
            status_code=400,
            detail=f"{user.name}-এর আজকের করণীয় এসাইনের সীমা ({user.daily_task_limit}) পূর্ণ হয়েছে",
        )
    return user


def _validate_assignee_group(db: Session, user_id: str, group_id: Optional[str]) -> None:
    if group_id:
        if not db.query(models.GroupMember.id).filter(
            models.GroupMember.group_id == group_id,
            models.GroupMember.user_id == user_id,
        ).first():
            raise HTTPException(status_code=403, detail="এই বাণীবাহক এই করণীয়ের গ্রুপের সদস্য নন")
        return
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if user and user.role not in ("executive", "admin"):
        raise HTTPException(status_code=403, detail="এই বাণীবাহক এই করণীয়ের গ্রুপের সদস্য নন")


def _task_group_id(db: Session, task: models.Task) -> Optional[str]:
    if task.project_id:
        return db.query(models.Project.group_id).filter(models.Project.id == task.project_id).scalar()
    if task.group_id:
        return task.group_id
    if (
        task.registration_id is not None
        or task.followup_id is not None
        or not task.manual_lead_data
        or not task.created_by
    ):
        return None

    creator_groups = {m.group_id for m in permissions.get_memberships(db, task.created_by)}
    customer_groups = {
        row[0] for row in db.query(models.CustomerGroup.group_id).filter(
            models.CustomerGroup.customer_id == task.customer_id,
            models.CustomerGroup.group_id != permissions.GLOBAL_SCOPE,
        ).all()
    } if task.customer_id else set()
    if len(creator_groups) == 1:
        return next(iter(creator_groups))
    if len(creator_groups) > 1:
        matching_groups = creator_groups & customer_groups
        if len(matching_groups) == 1:
            return next(iter(matching_groups))
    elif not creator_groups and len(customer_groups) == 1:
        return next(iter(customer_groups))
    return None


def _can_manage_task(db: Session, user: models.User, task: models.Task, permission: str) -> bool:
    if permissions.is_legacy_admin(user):
        return True
    group_id = _task_group_id(db, task)
    return bool(group_id and permissions.has_group_perm(db, user, group_id, permission))


def _claimable_lead_group(
    db: Session,
    user: models.User,
    task: models.Task,
    assignee_id: Optional[str],
) -> Optional[str]:
    if (
        not assignee_id
        or task.assigned_to is not None
        or task.followup_id is not None
        or _task_group_id(db, task) is not None
    ):
        return None
    if task.project_id:
        task_project = db.get(models.Project, task.project_id)
        if task_project is None or task_project.group_id is not None or task.registration_id is None:
            return None
    elif not task.manual_lead_data:
        return None
    group_ids = permissions.managed_group_ids(db, user, "tasks.assign")
    if group_ids is None:
        return None
    if not group_ids:
        group_ids = permissions.managed_group_ids(db, user, "group.manage_members") or set()
    assignee_groups = {m.group_id for m in permissions.get_memberships(db, assignee_id)}
    candidates = group_ids & assignee_groups
    if len(candidates) != 1:
        return None
    group_id = next(iter(candidates))
    return group_id if permissions.has_group_perm(db, user, group_id, "tasks.assign") else None


def _validate_followup_capacity(db: Session, user: models.User) -> None:
    if user.daily_followup_limit is None:
        return
    start, end = _day_bounds()
    completed = db.query(models.Task).filter(
        models.Task.assigned_to == user.id,
        models.Task.customer_id.is_not(None),
        models.Task.completed_at >= start,
        models.Task.completed_at < end,
    ).count()
    if completed >= user.daily_followup_limit:
        raise HTTPException(
            status_code=400,
            detail=f"আজকের ফলোআপের সীমা ({user.daily_followup_limit}) পূর্ণ হয়েছে",
        )


def _sync_task_to_customer(db: Session, task: models.Task) -> None:
    """Copy only stable personal information to the shared profile."""
    if not task.customer_id:
        return
    customer = db.query(models.Customer).filter(models.Customer.id == task.customer_id).first()
    if customer is None:
        return

    if task.full_name_update:
        customer.full_name = task.full_name_update
    if task.location:
        customer.location = task.location
    if task.profession:
        customer.profession = task.profession
    if task.age:
        customer.age = task.age
    if task.stage:
        customer.stage = task.stage


def _validate_followup_outcome(task: models.Task, data: dict) -> None:
    """A completed contact always says what happens next: a next follow-up
    date AND remarks — unless the stage is Dropped, which needs a reason and
    ends the cycle (no next date)."""
    stage = str(data.get("stage", task.stage) or "").strip()
    if not stage:
        raise HTTPException(status_code=400, detail="করণীয় সম্পন্ন করতে স্টেজ পূরণ করুন")
    if stage == stages.DROP_STAGE:
        if not str(data.get("drop_reason", task.drop_reason) or "").strip():
            raise HTTPException(status_code=400, detail="বাদ দেওয়ার কারণ (Drop reason) লিখুন")
        data["next_following_date"] = None  # the cycle ends here
        data["followup_reason"] = ""
        return
    next_date = data.get("next_following_date", task.next_following_date)
    remarks = str(data.get("followup_reason", task.followup_reason) or "").strip()
    if not next_date or not remarks:
        raise HTTPException(
            status_code=400,
            detail="পরবর্তী ফলোআপের তারিখ ও পরবর্তী ফলোআপের মন্তব্য দুটোই দিন (স্টেজ = Dropped হলে লাগবে না)",
        )
    data["drop_reason"] = ""


def _apply_followup_cycle(db: Session, task: models.Task) -> None:
    """After a completed contact: the guest's next follow-up date follows the
    task; Dropped ends the cycle — off every due list, open reminders closed
    (history is kept)."""
    customer = db.get(models.Customer, task.customer_id)
    if customer is None:
        return
    if task.stage == stages.DROP_STAGE:
        customer.followup_active = False
        customer.next_following_date = None
        pending = db.query(models.Task).filter(
            models.Task.customer_id == customer.id,
            models.Task.followup_id.is_not(None),
            models.Task.status == "pending",
            models.Task.id != task.id,
        ).all()
        for reminder in pending:
            followup = db.get(models.CustomerFollowUp, reminder.followup_id)
            if followup is not None and not followup.completed:
                followup.completed = True
                followup.completed_at = datetime.now(BD_TZ)
                followup.result = "Cancelled — guest dropped"
            db.delete(reminder)  # a reminder that will never happen, not a contact
        return
    customer.followup_active = True
    customer.next_following_date = task.next_following_date


MAX_PAGE = 500


def _full_view_groups(db: Session, user: models.User) -> Optional[set[str]]:
    """Groups in which this user sees EVERY task (None = every group).

    "সবার করণীয় দেখা" counts only in the group whose role gives it: someone who is an
    admin in group A and a communicator in group B sees all of A's tasks, but only
    their own in B. (The global permission set is the union of every group's role,
    which used to show B's whole task list too.)"""
    if permissions.is_legacy_admin(user):
        return None
    effective = permissions.get_effective_permissions(db, user)
    if "tasks.view_all" not in effective and "tasks.assign" not in effective:
        return set()
    groups = set(permissions.managed_group_ids(db, user, "tasks.view_all") or set())
    groups |= set(permissions.managed_group_ids(db, user, "tasks.assign") or set())
    for grant in permissions.active_grants(db, user.id):
        if grant.group_id is None:
            return None  # temporary access to the whole database
        groups.add(grant.group_id)
    return groups


def _task_in_groups(group_ids: set[str]):
    """The task belongs to one of these groups (through its event, or its own group)."""
    ids = sorted(group_ids)
    return or_(
        and_(models.Task.project_id.is_not(None),
             models.Task.project_id.in_(select(models.Project.id).where(models.Project.group_id.in_(ids)))),
        and_(models.Task.project_id.is_(None), models.Task.group_id.in_(ids)),
    )


def _global_task():
    """A task of no group (a global event, or a legacy lead without a group)."""
    return or_(
        and_(models.Task.project_id.is_not(None),
             models.Task.project_id.in_(select(models.Project.id).where(models.Project.group_id.is_(None)))),
        and_(models.Task.project_id.is_(None), models.Task.group_id.is_(None)),
    )


def _visible_tasks_query(db: Session, current_user: models.User):
    """Tasks this user may see (role + event-group scope), no paging.

    Super Admin: everything. Group admin: every task of the group(s) they are admin
    in, plus global ones. Communicator: only the tasks assigned to them."""
    q = db.query(models.Task)
    full_groups = _full_view_groups(db, current_user)
    if full_groups is None:
        pass  # Super Admin / built-in admin: every task
    elif full_groups:
        own = models.Task.assigned_to == current_user.id
        if permissions.has_perm(db, current_user, "tasks.manual_entry"):
            own = or_(own, and_(models.Task.created_by == current_user.id, models.Task.project_id.is_(None),
                                models.Task.registration_id.is_(None), models.Task.followup_id.is_(None),
                                _is_manual_entry()))
        q = q.filter(or_(own, _task_in_groups(full_groups), _global_task()))
    elif current_user.role == "user":
        # Matching on project_id/registration_id (rather than the task title)
        # also covers leads pushed in from other sources (e.g. Social Inbox),
        # not just the "Manual lead —" title the manual-entry form uses.
        q = q.filter(
            models.Task.created_by == current_user.id,
            models.Task.project_id.is_(None),
            models.Task.registration_id.is_(None),
        )
    elif current_user.role != "admin":
        own_entry = and_(models.Task.created_by == current_user.id, models.Task.project_id.is_(None),
                         models.Task.registration_id.is_(None), models.Task.followup_id.is_(None), _is_manual_entry())
        q = q.filter(or_(models.Task.assigned_to == current_user.id, own_entry)
                     if permissions.has_perm(db, current_user, "tasks.manual_entry") else models.Task.assigned_to == current_user.id)
    hidden = permissions.hidden_project_ids_subquery(db, current_user)
    if hidden is not None:
        ids = sorted(permissions.event_group_ids(db, current_user) or [])
        q = q.filter(or_(
            # tasks of other groups' events stay invisible
            and_(models.Task.project_id.is_not(None), models.Task.project_id.not_in(hidden)),
            # tasks without an event: the owner group's, global ones (no group),
            # plus your own. A task owned by another group stays hidden even when
            # its assignee is also a member of one of your groups (data isolation).
            and_(models.Task.project_id.is_(None), or_(
                models.Task.group_id.in_(ids) if ids else false(),
                models.Task.group_id.is_(None),
                models.Task.assigned_to == current_user.id,
                models.Task.created_by == current_user.id,
            )),
        ))
    return q


def _apply_task_scope(query, db: Session, current_user: models.User, scope: str, tab: str = ""):
    if scope != "own":
        return query
    if tab == "data_entries":
        # "নিজের এন্ট্রি": the leads this person entered themself (whoever works on them now)
        return query.filter(models.Task.created_by == current_user.id)
    # "নিজের": only the tasks assigned to this person (by themself or by anyone else) — not the entries they made
    # and handed to another member, which are that member's work
    return query.filter(models.Task.assigned_to == current_user.id)


def _get_visible_task(db: Session, current_user: models.User, task_id: int) -> models.Task:
    """A task by id, unless it belongs to an event of a group this user is not in."""
    task = db.query(models.Task).filter(models.Task.id == task_id).first()
    if task is None:
        raise HTTPException(status_code=404, detail="করণীয় পাওয়া যায়নি")
    if task.project_id is not None:
        hidden = permissions.hidden_project_ids_subquery(db, current_user)
        if hidden is not None and db.query(models.Project.id).filter(
            models.Project.id == task.project_id, models.Project.id.in_(hidden)
        ).first():
            raise HTTPException(status_code=404, detail="করণীয় পাওয়া যায়নি")
    else:
        ids = permissions.event_group_ids(db, current_user)
        if (ids is not None and task.group_id is not None and task.group_id not in ids
                and current_user.id not in (task.assigned_to, task.created_by)):
            raise HTTPException(status_code=404, detail="করণীয় পাওয়া যায়নি")
    return task


def _unassigned():
    return or_(models.Task.assigned_to.is_(None), models.Task.assigned_to == "")


def _today_bounds():
    now = datetime.now(BD_TZ).replace(tzinfo=None)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def _not_waiting_followup():
    """A follow-up only joins the task lists once it is done (until then it
    lives in the Follow-ups tab on its date)."""
    return or_(models.Task.followup_id.is_(None), models.Task.status == "completed")


def _is_manual_entry():
    # JSON None is stored as the JSON literal 'null', and registrations carry '{}' — neither is an entry
    has_data = and_(
        models.Task.manual_lead_data.is_not(None),
        cast(models.Task.manual_lead_data, String).not_in(["null", "{}"]),
    )
    return or_(models.Task.title.like("Manual lead —%"), has_data)


def _tab_filter(tab: str):
    """Same meaning as the Tasks page tabs used to compute in the browser."""
    if tab in ("", "all"):
        return _not_waiting_followup()
    if tab == "unassigned":
        return and_(_unassigned(), models.Task.status != "completed", _not_waiting_followup())
    if tab == "pending":
        return and_(
            ~_unassigned(),
            models.Task.followup_id.is_(None),
            models.Task.status == "pending",
        )
    if tab == "completed":
        return models.Task.status == "completed"
    if tab == "followups":
        # only TODAY's follow-ups; a missed one (date gone, still pending) is shown in red in the Follow-ups section,
        # where a new date is given
        start, end = _today_bounds()
        return and_(models.Task.followup_id.is_not(None), models.Task.status == "pending",
                    models.Task.due_date >= start, models.Task.due_date < end)
    if tab == "data_entries":
        # manual entries + the completed follow-ups of those entries
        from sqlalchemy.orm import aliased
        root = aliased(models.Task)
        manual_roots = select(root.id).where(or_(
            root.title.like("Manual lead —%"),
            and_(root.manual_lead_data.is_not(None), cast(root.manual_lead_data, String).not_in(["null", "{}"])),
        ))
        return or_(
            and_(models.Task.followup_id.is_(None), _is_manual_entry()),
            and_(models.Task.followup_id.is_not(None), models.Task.status == "completed",
                 models.Task.root_task_id.in_(manual_roots)),
        )
    return None


def _date_column(tab: str):
    """Which date the list's date range filters on, per tab."""
    if tab == "followups":
        return models.Task.due_date
    if tab == "completed":
        return models.Task.completed_at
    return models.Task.created_at


def _task_search_condition(db: Session, term: str):
    """One search box for every Tasks tab. A task matches on its guest (name,
    phone in any format, e-mail, registration ID — through the guest indexes),
    its own title, the manual-entry form answers (Bangla too), the program
    name or the communicator's name. The old version sent any term with a
    digit (e.g. "Rahim 2") down the phone-only path and missed title /
    manual-entry matches entirely."""
    from .guests import customer_search_filter
    from ..search_text import ilike, json_text_match, normalize_term

    clean = normalize_term(term)
    conds = [
        models.Task.customer_id.in_(db.query(models.Customer.id).filter(customer_search_filter(db, term))),
        ilike(models.Task.title, clean),
        json_text_match(models.Task.manual_lead_data, term.strip()),
    ]
    if len(clean) >= 2 and not clean.isdigit():
        conds.append(models.Task.project_id.in_(db.query(models.Project.id).filter(ilike(models.Project.name, clean))))
        conds.append(models.Task.assigned_to.in_(db.query(models.User.id).filter(ilike(models.User.name, clean))))
    return or_(*conds)


# A to Z on tasks: the guest's name, or the task title when it has no guest
TASK_NAME = func.coalesce(
    select(func.nullif(models.Customer.full_name, "")).where(models.Customer.id == models.Task.customer_id).scalar_subquery(),
    models.Task.title,
)


def _task_name(task) -> str:
    return (task.customer.full_name if task.customer is not None and task.customer.full_name else None) or task.title


SORTS = {
    # (keyset columns, descending); the trailing id makes every cursor exact
    "date:desc": ((models.Task.is_most_important, models.Task.created_at, models.Task.id), True),
    "date:asc": ((models.Task.created_at, models.Task.id), False),
    "customer:asc": ((name_sort(TASK_NAME), models.Task.id), False),
    "customer:desc": ((name_sort(TASK_NAME), models.Task.id), True),
    "program:asc": ((models.Task.project_id, models.Task.id), False),
    "program:desc": ((models.Task.project_id, models.Task.id), True),
}


@router.get("", response_model=list[schemas.TaskOut])
def list_tasks(
    response: Response,
    project_id: Optional[str] = None,
    status: Optional[str] = None,
    tab: Optional[str] = None,
    scope: Literal["all", "own"] = "all",
    q: str = "",
    date_from: Optional[date_type] = None,
    date_to: Optional[date_type] = None,
    created_by: Optional[str] = None,
    stage: Optional[str] = None,
    important: bool = False,  # only the starred ones
    sort: str = "date:desc",
    limit: int = Query(30, ge=1, le=MAX_PAGE),
    cursor: Optional[str] = None,
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """One task page; cursor availability is returned without a blocking count scan."""
    if not (permissions.is_legacy_admin(current_user)
            or permissions.get_effective_permissions(db, current_user) & {"tasks.view", "tasks.manual_entry"}):
        raise HTTPException(status_code=403, detail="করণীয় দেখার অনুমতি আপনার নেই")
    base = _apply_task_scope(_visible_tasks_query(db, current_user), db, current_user, scope, tab or "")
    if project_id:
        base = base.filter(models.Task.project_id == project_id)
    if status:
        base = base.filter(models.Task.status == status)
    # the date range means the date that tab is about: ফলোআপ → the follow-up's date (any day, not only today, once a
    # range is chosen), সম্পন্ন → when it was done, the rest → when the task came in
    if tab == "followups" and (date_from or date_to):
        cond = and_(models.Task.followup_id.is_not(None), models.Task.status == "pending")
    else:
        cond = _tab_filter(tab or "")
    if cond is not None:
        base = base.filter(cond)
    date_col = _date_column(tab or "")
    if date_from:
        base = base.filter(date_col >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        base = base.filter(date_col < datetime.combine(date_to, datetime.min.time()) + timedelta(days=1))
    if created_by:
        base = base.filter(models.Task.created_by == created_by)
    if stage:
        # "__none__" = no stage set yet
        base = base.filter(or_(models.Task.stage.is_(None), models.Task.stage == "") if stage == "__none__"
                           else models.Task.stage == stage)
    if important:
        base = base.filter(models.Task.is_most_important.is_(True))
    term = q.strip()
    if term:
        base = base.filter(_task_search_condition(db, term))
    # a filtered list sends how many tasks match (the tab badge shows it);
    # unfiltered tabs already have their numbers from /counts
    if not cursor and (scope == "own" or project_id or status or date_from or date_to or created_by or stage or important or term):
        set_total(response, base, capped=True)
    columns, desc = SORTS.get(sort, SORTS["date:desc"])
    page = keyset_page(
        base.options(
            selectinload(models.Task.assignee),
            selectinload(models.Task.creator),
            selectinload(models.Task.project),
            selectinload(models.Task.registration),
            selectinload(models.Task.customer),
            selectinload(models.Task.root_task).selectinload(models.Task.project),
        ),
        response, columns, desc=desc, limit=limit, cursor=cursor, offset=offset,
        row_key=(lambda t: [_task_name(t), t.id]) if sort.startswith("customer:") else None,
    )
    return [_to_out(t, include_registration_data=False) for t in page]


@router.get("/counts")
def task_counts(
    project_id: Optional[str] = None,
    scope: Literal["all", "own"] = "all",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Badge numbers for every Tasks tab (capped at 10 000 each). Admin-wide
    numbers are cached for 20 s — they cover the whole table."""
    # This endpoint calculates six filtered counts.  It is requested whenever
    # the Tasks screen refreshes, so computing them on every page visit makes
    # the list feel slow even though its actual page query is small.  Keep a
    # short, per-viewer cached snapshot; task/customer changes already
    # invalidate every ``tasks:`` aggregate through stats_cache.
    viewer_id = current_user.id
    cache_scope = f"{project_id or 'all'}:{scope}"
    return stats_cache.cached(
        f"tasks:counts:{viewer_id}:{cache_scope}",
        lambda cached_db: _task_counts(cached_db, cached_db.get(models.User, viewer_id), project_id, scope),
        max_age=min(20, settings.stats_cache_seconds),
    )


def _task_counts(db: Session, current_user: models.User, project_id: Optional[str], scope: str = "all"):
    visible = _visible_tasks_query(db, current_user)
    if project_id:
        visible = visible.filter(models.Task.project_id == project_id)
    out: dict[str, int] = {}
    capped: list[str] = []
    for key in ("all", "unassigned", "pending", "completed", "followups", "data_entries"):
        base = _apply_task_scope(visible, db, current_user, scope, key)  # নিজের এন্ট্রি = entered by me
        cond = _tab_filter(key)
        n, is_capped = capped_count(base.filter(cond) if cond is not None else base)
        out[key] = n
        if is_capped:
            capped.append(key)
    # the phone's "সময় পার" chip: follow-ups whose day is gone (the ফলোআপ tab itself holds today's)
    n, is_capped = capped_count(_apply_task_scope(visible, db, current_user, scope).filter(
        models.Task.followup_id.is_not(None), models.Task.status == "pending", models.Task.due_date < _today_bounds()[0]))
    out["followups_overdue"] = n
    if is_capped:
        capped.append("followups_overdue")
    n, is_capped = capped_count(progress_query(db, current_user.id, project_id))
    out["progress"] = n  # প্রগ্রেস: always the viewer's own, whatever the scope
    if is_capped:
        capped.append("progress")
    out["capped"] = capped  # these tabs show "10,000+"
    return out


# ── প্রগ্রেস: registrations from the program-form links THIS person sent ──
# A guest who submits a form through a staff member's "individual" share link (no new
# lead task: Registration.suppress_lead_task) is stored with entered_by = that staff
# member (routers/public.py). Only the sender sees their own list; the same number
# goes into their daily report (routers/reports._report_activity → progress_registrations).

def progress_query(db: Session, user_id: str, project_id: Optional[str] = None):
    query = db.query(models.Registration).filter(
        models.Registration.entered_by == user_id,
        models.Registration.suppress_lead_task.is_(True),
        or_(models.Registration.status.is_(None), models.Registration.status != "cancelled"),
    )
    if project_id:
        query = query.filter(models.Registration.project_id == project_id)
    return query


@router.get("/progress")
def list_progress(
    response: Response,
    q: str = "",
    date_from: Optional[date_type] = None,
    date_to: Optional[date_type] = None,
    project_id: Optional[str] = None,
    limit: int = Query(30, ge=1, le=MAX_PAGE),
    cursor: Optional[str] = None,
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """The viewer's own প্রগ্রেস list: guests who registered through a form link they sent."""
    if not (permissions.is_legacy_admin(current_user)
            or permissions.get_effective_permissions(db, current_user) & {"tasks.view", "tasks.manual_entry"}):
        raise HTTPException(status_code=403, detail="করণীয় দেখার অনুমতি আপনার নেই")
    base = progress_query(db, current_user.id, project_id)
    if date_from:
        base = base.filter(models.Registration.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        base = base.filter(models.Registration.created_at < datetime.combine(date_to, datetime.min.time()) + timedelta(days=1))
    term = q.strip()
    if term:
        from ..search_text import registration_search
        base = base.filter(registration_search(models.Registration, term))
    if not cursor:
        set_total(response, base, capped=True)
    page = keyset_page(base, response, (models.Registration.created_at, models.Registration.id), desc=True,
                       limit=limit, cursor=cursor, offset=offset)
    project_names = {
        p.id: p.name for p in db.query(models.Project.id, models.Project.name)
        .filter(models.Project.id.in_({r.project_id for r in page})).all()
    } if page else {}
    out = []
    for r in page:
        data = r.data or {}
        out.append({
            "id": r.id,
            "reg_id": r.reg_id,
            "project_id": r.project_id,
            "project_name": project_names.get(r.project_id, ""),
            "guest_name": str(data.get("full_name") or data.get("name") or ""),
            "mobile": str(data.get("mobile") or ""),
            "customer_id": r.customer_id,
            "complete": bool(r.complete),
            "created_at": r.created_at,
        })
    return out


# backend/app/routers/tasks.py — এই endpoint যোগ করুন (list_tasks-এর পরে)

@router.get("/my-todos", response_model=list[schemas.TaskOut])
def my_todos(
    target_date: Optional[date_type] = None,
    date_to: Optional[date_type] = None,
    user_id: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Executive-এর আজকের To-do list:
    1. Assigned pending tasks (general + lead)
    2. Customers যাদের next_following_date আজ বা আগে
       — এবং সেই customer-এর কোনো open (pending) lead task
         এই executive-এর কাছে আছে
    """
    today_bd = models.bd_now().date()  # Dhaka day (the server clock runs in UTC)
    selected_date = target_date or today_bd
    target_user_id = current_user.id
    if user_id and current_user.role == "admin":
        target = db.query(models.User).filter(
            models.User.id == user_id,
            models.User.role == "executive",
        ).first()
        if target is None:
            raise HTTPException(status_code=404, detail="বাণীবাহক পাওয়া যায়নি")
        target_user_id = target.id
    effective_date = case(
        (
            models.Task.status == "completed",
            func.date(func.coalesce(models.Task.completed_at, models.Task.created_at)),
        ),
        else_=func.date(func.coalesce(
            models.Task.next_following_date,
            models.Task.due_date,
            models.Task.created_at,
        )),
    )
    q = db.query(models.Task).filter(
        models.Task.assigned_to == target_user_id,
        models.Task.customer_id.is_(None),
        models.Task.registration_id.is_(None),
        models.Task.followup_id.is_(None),
    )

    if date_to and date_to < selected_date:
        raise HTTPException(status_code=400, detail="শেষের তারিখ শুরুর তারিখের আগে হতে পারে না")
    if date_to and date_to != selected_date:
        q = q.filter(effective_date.between(selected_date, date_to))
    elif selected_date == today_bd:
        q = q.filter(
            or_(
                effective_date == selected_date,
                and_(effective_date < selected_date, models.Task.status == "pending"),
            )
        )
    else:
        q = q.filter(effective_date == selected_date)

    tasks = q.order_by(
        case((models.Task.status == "completed", 1), else_=0).asc(),
        func.coalesce(models.Task.next_following_date, models.Task.due_date, models.Task.created_at).asc(),
    ).all()
    return [_to_out(task) for task in tasks]


@router.get("/{task_id}/history", response_model=schemas.TaskHistoryDetail)
def task_history(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    task = _get_visible_task(db, current_user, task_id)
    can_view_own_entry = current_user.role == "user" and task.created_by == current_user.id
    # group admins / assigners see every task in their list, so its history too
    in_my_list = _visible_tasks_query(db, current_user).filter(models.Task.id == task.id).first() is not None
    if (current_user.role != "admin" and task.assigned_to != current_user.id and not can_view_own_entry
            and not (permissions.sees_all_tasks(db, current_user) and in_my_list)):
        raise HTTPException(status_code=403, detail="এই করণীয়ের ইতিহাস দেখার অনুমতি নেই")

    if task.registration_id:
        related = db.query(models.Task).filter(
            models.Task.registration_id == task.registration_id,
            or_(models.Task.status == "completed", models.Task.followup_id.is_not(None)),
        ).order_by(models.Task.created_at.asc()).all()
    elif task.customer_id:
        context_task_id = task.root_task_id or task.id
        related = db.query(models.Task).filter(
            or_(
                models.Task.root_task_id == context_task_id,
                models.Task.id == context_task_id,
            ),
        ).order_by(models.Task.created_at.asc()).all()
    else:
        related = [task]

    return schemas.TaskHistoryDetail(
        task_id=task.id,
        registration_data=_to_out(task).registration_data,
        history=[_history_entry(item) for item in related],
    )


@router.post("", response_model=schemas.TaskOut)
def create_task(
    payload: schemas.TaskCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    assigned_to = payload.assigned_to
    perms = permissions.get_effective_permissions(db, current_user)
    legacy_admin = permissions.is_legacy_admin(current_user)
    if not legacy_admin and "tasks.view" not in perms:
        raise HTTPException(status_code=403, detail="করণীয় তৈরির অনুমতি আপনার নেই")
    if not legacy_admin and "tasks.assign" not in perms:
        if assigned_to and assigned_to != current_user.id:
            raise HTTPException(status_code=403, detail="আপনি শুধু নিজের জন্য করণীয় তৈরি করতে পারবেন")
        assigned_to = current_user.id  # executives always self-assign their own to-dos

    project = None
    if payload.project_id and db.query(models.Project).filter(models.Project.id == payload.project_id).first() is None:
        raise HTTPException(status_code=404, detail="প্রোগ্রাম পাওয়া যায়নি")

    if payload.registration_id and db.query(models.Registration).filter(models.Registration.id == payload.registration_id).first() is None:
        raise HTTPException(status_code=404, detail="রেজিস্ট্রেশন পাওয়া যায়নি")

    if payload.customer_id and (
        db.query(models.Customer).filter(models.Customer.id == payload.customer_id).first() is None
        or not permissions.customer_visible(db, current_user, payload.customer_id)
    ):
        raise HTTPException(status_code=404, detail="অতিথি পাওয়া যায়নি")
    if payload.project_id:
        project = db.get(models.Project, payload.project_id)
        if not permissions.project_visible(db, current_user, project):
            raise HTTPException(status_code=404, detail="প্রোগ্রাম পাওয়া যায়নি")

    task_group_id = project.group_id if project else permissions.actor_group_id(db, current_user, payload.group_id)
    if task_group_id and not permissions.is_legacy_admin(current_user) and not permissions.has_group_perm(db, current_user, task_group_id, "tasks.view"):
        raise HTTPException(status_code=403, detail="এই গ্রুপে করণীয় তৈরির অনুমতি নেই")
    if assigned_to:
        if assigned_to != current_user.id and task_group_id and not permissions.is_legacy_admin(current_user) and not permissions.has_group_perm(db, current_user, task_group_id, "tasks.assign"):
            raise HTTPException(status_code=403, detail="এই গ্রুপে করণীয় এসাইন করার অনুমতি নেই")
        _validate_assignment_capacity(
            db, assigned_to, group_ids={task_group_id} if task_group_id else None,
        )
        _validate_assignee_group(db, assigned_to, task_group_id)

    task = models.Task(
        group_id=task_group_id,
        title=payload.title,
        description=payload.description,
        assigned_to=assigned_to,
        created_by=current_user.id,
        project_id=payload.project_id,
        registration_id=payload.registration_id,
        customer_id=payload.customer_id,
        due_date=payload.due_date,
        assigned_at=datetime.now(BD_TZ) if assigned_to else None,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    if assigned_to:
        notify(db, assigned_to, f'নতুন করণীয় এসাইন হয়েছে: "{task.title}"', "task_assigned", task_url(task))
        db.commit()

    return _to_out(task)


def _duplicate_lead_matches(db: Session, current_user: models.User, mobile: str = "", email: str = "") -> list[dict]:
    """Guests that already have this phone (any format) or e-mail. A guest the
    user may see comes with name and lead history; one that belongs only to
    another group is reported without personal details (group isolation)."""
    from .. import contact_keys

    phone = contact_keys.phone_key(mobile) if mobile and contact_keys.valid_phone(mobile) else ""
    mail = contact_keys.email_key(email) if email and contact_keys.valid_email(email) else ""
    if not phone and not mail:
        return []
    conds = []
    if phone:
        conds.append(models.Customer.mobile_key == phone)
    if mail:
        conds.append(models.Customer.email_key == mail)
    # the guest's extra numbers / e-mails count too
    extra_conds = []
    if phone:
        extra_conds.append(and_(models.CustomerContact.kind == "phone", models.CustomerContact.key == phone))
    if mail:
        extra_conds.append(and_(models.CustomerContact.kind == "email", models.CustomerContact.key == mail))
    conds.append(models.Customer.id.in_(db.query(models.CustomerContact.customer_id).filter(or_(*extra_conds))))
    customers = db.query(models.Customer).filter(or_(*conds)).order_by(models.Customer.created_at).limit(5).all()
    out = []
    for customer in customers:
        matched_on = [k for k, ok in (("mobile", phone and customer.mobile_key == phone), ("email", mail and customer.email_key == mail)) if ok] or ["mobile" if phone else "email"]
        if not permissions.customer_visible(db, current_user, customer.id):
            out.append({"customer_id": None, "visible": False, "matched_on": matched_on,
                        "full_name": "", "mobile": "", "email": "", "leads": 0,
                        "last_entry_at": None, "last_entered_by": "", "open_task": False})
            continue
        tasks_q = _visible_tasks_query(db, current_user).filter(models.Task.customer_id == customer.id)
        last = tasks_q.order_by(models.Task.created_at.desc()).first()
        out.append({
            "customer_id": customer.id,
            "visible": True,
            "matched_on": matched_on,
            "full_name": customer.full_name or "",
            "mobile": customer.mobile or "",
            "email": customer.email or "",
            "leads": tasks_q.filter(models.Task.followup_id.is_(None)).count(),
            "last_entry_at": last.created_at.isoformat() if last and last.created_at else None,
            "last_entered_by": (last.creator.name if last and last.creator else ""),
            "open_task": tasks_q.filter(models.Task.status == "pending").first() is not None,
        })
    return out


@router.get("/manual-lead/check")
def check_manual_lead_duplicate(
    mobile: str = "",
    email: str = "",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Live duplicate check for the manual-lead form (phone / e-mail)."""
    if not permissions.has_perm(db, current_user, "tasks.manual_entry"):
        raise HTTPException(status_code=403, detail="ম্যানুয়াল লিড এন্ট্রির অনুমতি নেই")
    matches = _duplicate_lead_matches(db, current_user, mobile.strip(), email.strip())
    return {"duplicate": bool(matches), "matches": matches}


@router.get("/manual-entries/summary")
def manual_entry_summary(
    date_from: Optional[date_type] = None,
    date_to: Optional[date_type] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Who entered how many leads by hand (the "ইউজার এন্ট্রি" tab and the
    Overview), within the tasks this user may see."""
    perms = permissions.get_effective_permissions(db, current_user)
    if not (permissions.is_legacy_admin(current_user) or perms & {"tasks.view", "tasks.manual_entry", "dashboard.view"}):
        raise HTTPException(status_code=403, detail="করণীয় দেখার অনুমতি আপনার নেই")
    q = _visible_tasks_query(db, current_user).filter(models.Task.followup_id.is_(None), _is_manual_entry())
    if date_from:
        q = q.filter(models.Task.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        q = q.filter(models.Task.created_at < datetime.combine(date_to, datetime.min.time()) + timedelta(days=1))
    # Keep the existing filtered total for the Data Entry tab, but also return
    # a useful at-a-glance breakdown for the task-tab dropdown: today and the
    # current calendar month's entries, split by Social Inbox source.
    entries = q.with_entities(
        models.Task.created_by, models.Task.created_at, models.Task.manual_lead_data,
    ).all()
    now = datetime.now(BD_TZ).replace(tzinfo=None)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    grouped = {}
    source_totals = {
        "messenger": {"today_count": 0, "monthly_count": 0},
        "whatsapp": {"today_count": 0, "monthly_count": 0},
        "instagram": {"today_count": 0, "monthly_count": 0},
    }
    for uid, created_at, raw_data in entries:
        item = grouped.setdefault(uid, {
            "count": 0, "today_count": 0, "monthly_count": 0, "last_at": None,
            "sources": {"messenger": 0, "whatsapp": 0, "instagram": 0},
        })
        item["count"] += 1
        if created_at and created_at >= today_start:
            item["today_count"] += 1
        source = str((raw_data or {}).get("source") or "").strip().lower()
        if source in source_totals and created_at and created_at >= today_start:
            source_totals[source]["today_count"] += 1
        if created_at and created_at >= month_start:
            item["monthly_count"] += 1
            if source in item["sources"]:
                item["sources"][source] += 1
            if source in source_totals:
                source_totals[source]["monthly_count"] += 1
        if created_at and (item["last_at"] is None or created_at > item["last_at"]):
            item["last_at"] = created_at
    names = {
        u.id: (u.name, u.profile_image_url or "")
        for u in db.query(models.User).filter(models.User.id.in_([uid for uid in grouped if uid])).all()
    } if grouped else {}
    users = sorted(
        (
            {
                "user_id": uid,
                "name": names.get(uid, ("অজানা ইউজার", ""))[0] if uid else "অজানা ইউজার",
                "image_url": names.get(uid, ("", ""))[1] if uid else "",
                "count": int(item["count"]),
                "today_count": int(item["today_count"]),
                "monthly_count": int(item["monthly_count"]),
                "sources": item["sources"],
                "last_at": item["last_at"].isoformat() if item["last_at"] else None,
            }
            for uid, item in grouped.items()
        ),
        key=lambda item: (-item["monthly_count"], -item["count"], item["name"]),
    )
    return {
        "total": sum(item["count"] for item in users),
        "users": users,
        "sources": [
            {"key": key, "today_count": values["today_count"], "monthly_count": values["monthly_count"]}
            for key, values in source_totals.items()
        ],
    }


@router.post("/manual-lead", response_model=schemas.TaskOut)
def create_manual_lead(
    payload: schemas.ManualLeadCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    task, assigned_to, auto_assignee = _create_manual_lead_record(db, current_user, payload, block_recent=True)
    db.commit()
    db.refresh(task)
    if assigned_to:
        notify(db, assigned_to, f'নতুন করণীয় এসাইন হয়েছে: "{task.title}"', "task_assigned", task_url(task))
        db.commit()
    elif auto_assignee is not None:
        notify(db, auto_assignee.id, f'নতুন করণীয় স্বয়ংক্রিয়ভাবে এসাইন হয়েছে: "{task.title}"', "task_assigned", task_url(task))
        db.commit()
    return _to_out(task)


def _recent_manual_lead(db: Session, mobile: str = "", email: str = "", days: int = 7) -> Optional[models.Task]:
    """The most recent manual-lead task for the same guest (phone / e-mail) within `days` days, or None."""
    from .. import contact_keys

    phone = contact_keys.phone_key(mobile) if mobile and contact_keys.valid_phone(mobile) else ""
    mail = contact_keys.email_key(email) if email and contact_keys.valid_email(email) else ""
    if not phone and not mail:
        return None
    conds = []
    if phone:
        conds.append(models.Customer.mobile_key == phone)
    if mail:
        conds.append(models.Customer.email_key == mail)
    extra = []
    if phone:
        extra.append(and_(models.CustomerContact.kind == "phone", models.CustomerContact.key == phone))
    if mail:
        extra.append(and_(models.CustomerContact.kind == "email", models.CustomerContact.key == mail))
    conds.append(models.Customer.id.in_(db.query(models.CustomerContact.customer_id).filter(or_(*extra))))
    cust_ids = [c.id for c in db.query(models.Customer.id).filter(or_(*conds)).all()]
    if not cust_ids:
        return None
    since = datetime.now(BD_TZ) - timedelta(days=days)
    return (db.query(models.Task)
            .filter(models.Task.customer_id.in_(cust_ids), _is_manual_entry(),
                    models.Task.project_id.is_(None), models.Task.registration_id.is_(None),
                    models.Task.followup_id.is_(None), models.Task.created_at >= since)
            .order_by(models.Task.created_at.desc()).first())


def _manual_lead_card(task: models.Task) -> dict:
    """The existing lead shown when a repeat entry is blocked: its data, who / when entered, edit log, status."""
    md = dict(task.manual_lead_data or {})
    return {
        "id": task.id,
        "data": {k: v for k, v in md.items() if not str(k).startswith("_")},
        "entered_by": task.creator.name if task.creator else "",
        "entered_at": task.created_at.isoformat() if task.created_at else None,
        "edits": md.get("_edits") or [],
        "status": task.status,
        "completed": task.status == "completed",
    }


def _create_manual_lead_record(
    db: Session,
    current_user: models.User,
    payload: schemas.ManualLeadCreate,
    *,
    require_mobile: bool = True,
    block_recent: bool = False,
) -> tuple[models.Task, Optional[str], Optional[models.User]]:
    from ..permissions import has_perm

    if not has_perm(db, current_user, "tasks.manual_entry"):
        raise HTTPException(status_code=403, detail="ম্যানুয়াল লিড এন্ট্রির অনুমতি নেই")

    assigned_to = payload.assigned_to
    owner_group = permissions.actor_group_id(db, current_user, payload.group_id)
    if owner_group and not permissions.is_legacy_admin(current_user) and not permissions.has_group_perm(db, current_user, owner_group, "tasks.manual_entry"):
        raise HTTPException(status_code=403, detail="এই গ্রুপে ম্যানুয়াল লিড তৈরি করার অনুমতি নেই")
    if assigned_to:
        can_assign_here = permissions.is_legacy_admin(current_user) or bool(
            owner_group and permissions.has_group_perm(db, current_user, owner_group, "tasks.manual_entry")
        )
        if not can_assign_here and assigned_to != current_user.id:
            raise HTTPException(status_code=403, detail="আপনি নিজের গ্রুপের সদস্যকে এসাইন করতে পারবেন")
        _validate_assignment_capacity(
            db, assigned_to, group_ids={owner_group} if owner_group else None,
        )
        _validate_assignee_group(db, assigned_to, owner_group)

    cleaned = {
        str(key).strip(): value
        for key, value in payload.data.items()
        if str(key).strip()
    }
    full_name = str(cleaned.get("full_name") or "").strip()
    if not full_name:
        raise HTTPException(status_code=400, detail='"নাম" ফিল্ডটি আবশ্যক')
    mobile = str(cleaned.get("mobile") or "").strip()
    email = str(cleaned.get("email") or "").strip()
    if require_mobile and not mobile:
        raise HTTPException(status_code=400, detail='"মোবাইল নম্বর" ফিল্ডটি আবশ্যক')
    from .. import contact_keys
    if mobile and not contact_keys.valid_phone(mobile):
        raise HTTPException(status_code=400, detail="সঠিক মোবাইল নম্বর দিন (যেমন 01XXXXXXXXX)")
    if email and not contact_keys.valid_email(email):
        raise HTTPException(status_code=400, detail="সঠিক ইমেইল ঠিকানা দিন (যেমন name@example.com)")
    if not mobile and not email:
        raise HTTPException(status_code=400, detail="মোবাইল নম্বর অথবা ইমেইল আবশ্যক")

    if block_recent:
        # same guest entered within the last 7 days: a hard block (allow_duplicate does not override it),
        # the existing lead is returned so the form can show it and let the person edit it instead.
        recent = _recent_manual_lead(db, mobile, email)
        if recent is not None:
            visible = _visible_tasks_query(db, current_user).filter(models.Task.id == recent.id).first() is not None
            raise HTTPException(status_code=409, detail={
                "code": "recent_lead",
                "message": "এই অতিথির জন্য গত ৭ দিনে একটি লিড এন্ট্রি হয়েছে — আবার এন্ট্রি দেওয়া যাবে না। আগের এন্ট্রিটি দেখুন / সম্পাদনা করুন।",
                "lead": _manual_lead_card(recent) if visible else None,
            })

    if not payload.allow_duplicate:
        matches = _duplicate_lead_matches(db, current_user, mobile, email)
        if matches:
            # the form shows these and asks once more ("তবুও এন্ট্রি দিন")
            raise HTTPException(status_code=409, detail={
                "code": "duplicate_lead",
                "message": "এই মোবাইল নম্বর / ইমেইল দিয়ে আগেই এন্ট্রি আছে",
                "matches": matches,
            })

    from .public import _find_or_create_customer

    customer = _find_or_create_customer(db, cleaned)
    if customer is None:
        customer = models.Customer(full_name=full_name)
        db.add(customer)
        db.flush()
    if cleaned.get("location"):
        customer.location = str(cleaned["location"])
    if assigned_to:
        _validate_assignee_group(db, assigned_to, owner_group)
    permissions.link_customer(db, customer.id, owner_group)
    if payload.family_member_id and payload.family_member_id != customer.id:
        # "পরিবারের সদস্য": link the new lead to an existing guest's family
        from .. import guest_family

        if not permissions.customer_visible(db, current_user, payload.family_member_id):
            raise HTTPException(status_code=403, detail="এই পরিবারের প্রোফাইল দেখার অনুমতি নেই")
        guest_family.link(db, customer.id, payload.family_member_id, payload.family_relation,
                          reverse=payload.family_reverse_relation, by=current_user.id)
        cleaned["family_member_id"] = payload.family_member_id
        cleaned["family_relation"] = (payload.family_relation or "").strip() or guest_family.DEFAULT
        cleaned["family_reverse_relation"] = (payload.family_reverse_relation or "").strip() or guest_family.inverse(payload.family_relation)

    lead_name = full_name
    task = models.Task(
        group_id=owner_group,
        title=f"Manual lead — {lead_name}",
        description="Manually entered lead",
        assigned_to=assigned_to,
        created_by=current_user.id,
        project_id=None,
        registration_id=None,
        customer_id=customer.id,
        manual_lead_data=cleaned,
        status="pending",
        assigned_at=datetime.now(BD_TZ) if assigned_to else None,
    )
    db.add(task)
    db.flush()
    task.root_task_id = task.id
    auto_assignee = lead_routing.route_new_lead(
        db, task, customer=customer, mobile=mobile, email=cleaned.get("email"), group_id=owner_group,
    )
    return task, assigned_to, auto_assignee


@router.patch("/manual-lead/{task_id}", response_model=schemas.TaskOut)
def edit_manual_lead(task_id: int, payload: schemas.ManualLeadUpdate, db: Session = Depends(get_db),
                     current_user: models.User = Depends(get_current_user)):
    task = _get_visible_task(db, current_user, task_id)
    if task.project_id or task.registration_id or task.followup_id or not task.manual_lead_data:
        raise HTTPException(status_code=400, detail="এটি মূল ম্যানুয়াল লিড এন্ট্রি নয়")
    if task.status == "completed":
        raise HTTPException(status_code=403, detail="সম্পন্ন লিড আর সম্পাদনা করা যাবে না")
    before = {k: v for k, v in (task.manual_lead_data or {}).items() if not str(k).startswith("_")}
    task = _update_manual_lead_record(db, task, payload.data, current_user)
    after = {k: v for k, v in (task.manual_lead_data or {}).items() if not str(k).startswith("_")}
    if after != before:  # keep a who / when edit log (last 20) on the lead itself
        md = dict(task.manual_lead_data or {})
        edits = list(md.get("_edits") or [])
        edits.append({"by": current_user.id, "name": current_user.name or "", "at": datetime.now(BD_TZ).isoformat()})
        md["_edits"] = edits[-20:]
        task.manual_lead_data = md
    db.commit()
    db.refresh(task)
    return _to_out(task)


def _update_manual_lead_record(
    db: Session,
    task: models.Task,
    data: dict,
    current_user: models.User,
    *,
    require_mobile: bool = True,
) -> models.Task:
    if task.project_id or task.registration_id or task.followup_id or not task.manual_lead_data:
        raise HTTPException(status_code=400, detail="এটি মূল ম্যানুয়াল লিড এন্ট্রি নয়")
    from .. import lead_tools

    if not lead_tools.can_edit_lead(db, current_user, "task", task):
        raise HTTPException(status_code=403, detail="এই লিড সম্পাদনা করতে পারেন শুধু যিনি এন্ট্রি দিয়েছেন, সুপার এডমিন বা এডমিন")
    task = db.query(models.Task).filter(models.Task.id == task.id).with_for_update().one()
    old = dict(task.manual_lead_data or {})
    cleaned = {str(key).strip(): value for key, value in data.items() if str(key).strip()}
    # Editing answers never changes the source, family links, scope or assignment.
    protected = {"family_member_id", "family_relation", "family_reverse_relation", "source", "lead_source", "source_platform",
                 "imported_sheet_name"}
    for key in set(cleaned) | set(old):
        if key.startswith("_") or key in protected:
            if key in old: cleaned[key] = old[key]
            else: cleaned.pop(key, None)
    from .. import contact_keys, guest_contacts
    for key in ("full_name", "mobile", "email", "location", "profession", "remarks"):
        cleaned[key] = str(cleaned.get(key) or "").strip()
    cleaned["email"] = cleaned["email"].lower()
    if not cleaned["full_name"] or (require_mobile and not cleaned["mobile"]) or (not cleaned["mobile"] and not cleaned["email"]):
        detail = "নাম ও মোবাইল নম্বর দিন" if require_mobile else "নাম এবং মোবাইল অথবা ইমেইল দিন"
        raise HTTPException(status_code=400, detail=detail)
    if error := contact_keys.contact_error(phone=cleaned["mobile"], email=cleaned["email"]):
        raise HTTPException(status_code=400, detail=error)
    age = None
    if cleaned.get("age") not in (None, ""):
        try: age = int(str(cleaned["age"]).translate(contact_keys.BN_DIGITS))
        except (ValueError, TypeError): raise HTTPException(status_code=400, detail="বয়স পূর্ণ সংখ্যা হতে হবে")
        if not 0 <= age <= 130:
            raise HTTPException(status_code=400, detail="বয়স ০ থেকে ১৩০ এর মধ্যে দিন")
        cleaned["age"] = age
    for kind, key in (("phone", "mobile"), ("email", "email")):
        owner = guest_contacts.owner_of(db, kind, cleaned[key]) if cleaned[key] else None
        if owner and owner.id != task.customer_id:
            raise HTTPException(status_code=409, detail="এই মোবাইল নম্বর বা ইমেইল অন্য অতিথির প্রোফাইলে আছে; আলাদা প্রোফাইলের তথ্য মেলানো যাবে না")
    customer = db.query(models.Customer).filter(models.Customer.id == task.customer_id).with_for_update().first() if task.customer_id else None
    new_customer = customer is None
    if new_customer:
        customer = models.Customer(full_name=cleaned["full_name"])
        db.add(customer); db.flush()
        task.customer_id = customer.id
        permissions.link_customer(db, customer.id, task.group_id)
    changed = {key for key in set(old) | set(cleaned) if old.get(key) != cleaned.get(key)}
    try: old_age = int(str(old["age"]).translate(contact_keys.BN_DIGITS)) if old.get("age") not in (None, "") else None
    except (ValueError, TypeError): old_age = None
    if age == old_age: changed.discard("age")
    stable = {"full_name", "mobile", "email", "location", "profession", "age"}
    for key in stable:
        if new_customer or key in changed:
            if key in ("mobile", "email") and cleaned[key]:
                kind = "phone" if key == "mobile" else "email"
                duplicate_extra = db.query(models.CustomerContact).filter(
                    models.CustomerContact.customer_id == customer.id, models.CustomerContact.kind == kind,
                    models.CustomerContact.key == guest_contacts.key_for(kind, cleaned[key]),
                ).first()
                if duplicate_extra: db.delete(duplicate_extra)
            setattr(customer, key, age if key == "age" else cleaned[key])
    extra = dict(customer.extra_data or {})
    for key in changed - stable - protected - {"manual_field_labels"}:
        if key.startswith("_"): continue
        if key in cleaned: extra[key] = cleaned[key]
        elif extra.get(key) == old.get(key): extra.pop(key, None)
    labels = dict(extra.get("manual_field_labels") or {})
    for key in old.get("manual_field_labels", {}): labels.pop(key, None)
    labels.update(cleaned.get("manual_field_labels") or {})
    if labels: extra["manual_field_labels"] = labels
    else: extra.pop("manual_field_labels", None)
    customer.extra_data = extra
    task.manual_lead_data = cleaned
    task.title = f"Manual lead — {cleaned['full_name']}"
    # Pending work uses corrected personal information; completed outcomes,
    # schedules and call history are never reset or repeated.
    pending = db.query(models.Task).filter(
        or_(models.Task.id == task.id, models.Task.root_task_id == (task.root_task_id or task.id)),
        models.Task.status == "pending",
    ).all()
    for item in pending:
        for key, field in (("full_name", "full_name_update"), ("location", "location"), ("profession", "profession"), ("age", "age")):
            if key in changed: setattr(item, field, age if key == "age" else cleaned[key])
        if item.followup_id and "full_name" in changed: item.title = f"Follow-up — {cleaned['full_name']}"
        if item.id != task.id and item.manual_lead_data:
            item.manual_lead_data = {**item.manual_lead_data, **{key: cleaned.get(key, "") for key in changed if key != "manual_field_labels"}}
    return task


@router.get("/executive-workload", dependencies=[Depends(require_admin_or_perm("tasks.assign"))])
def executive_workload(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    viewer = current_user if isinstance(current_user, models.User) else None
    group_ids = None if viewer is None or permissions.is_legacy_admin(viewer) else (
        permissions.managed_group_ids(db, viewer, "tasks.assign") or set()
    )
    scope_key = "*" if group_ids is None else ",".join(sorted(group_ids))
    user_id = viewer.id if viewer is not None else None
    return stats_cache.cached(
        f"tasks:workload:{scope_key}",
        lambda db2: _executive_workload(db2, db2.get(models.User, user_id) if user_id else None),
        max_age=min(30, settings.stats_cache_seconds),
    )


def _executive_workload(db: Session, current_user: Optional[models.User] = None):
    from datetime import timedelta
    executives_query = db.query(models.User).filter(
        models.User.is_active == True,
        models.User.is_super_admin.isnot(True),
    )
    assignable_members = db.query(models.GroupMember.user_id, models.GroupMember.group_id).join(
        models.Role, models.Role.id == models.GroupMember.role_id
    ).filter(~models.Role.key.in_(permissions.NON_ASSIGNABLE_ROLE_KEYS))
    admin_ids = {
        row[0] for row in db.query(models.GroupMember.user_id).join(
            models.Role, models.Role.id == models.GroupMember.role_id
        ).filter(models.Role.key == "admin").all()
    }
    # each person's group role name(s), shown next to the name in the assign picker
    role_names: dict[str, list[str]] = {}
    for uid, rname in db.query(models.GroupMember.user_id, models.Role.name).join(
        models.Role, models.Role.id == models.GroupMember.role_id
    ).filter(~models.Role.key.in_(permissions.NON_ASSIGNABLE_ROLE_KEYS)).all():
        if rname and rname not in role_names.setdefault(uid, []):
            role_names[uid].append(rname)
    executives_query = executives_query.filter(models.User.id.in_(assignable_members.with_entities(models.GroupMember.user_id)))
    task_query = db.query(models.Task)
    if current_user is not None:
        group_ids = None if permissions.is_legacy_admin(current_user) else (
            permissions.managed_group_ids(db, current_user, "tasks.assign")
            or permissions.managed_group_ids(db, current_user, "group.manage_members")
            or set()
        )
        if group_ids is not None:
            if group_ids:
                scoped_member_ids = assignable_members.filter(models.GroupMember.group_id.in_(group_ids))
                executives_query = executives_query.filter(models.User.id.in_(scoped_member_ids.with_entities(models.GroupMember.user_id)))
            else:
                executives_query = executives_query.filter(false())
        visible_task_ids = _visible_tasks_query(db, current_user).with_entities(models.Task.id).subquery()
        task_query = task_query.filter(models.Task.id.in_(visible_task_ids))
    assignable_group_ids: dict[str, set[str]] = {}
    # a data-entry member (role "users") is never on the assign list — their Social Inbox access (user,
    # 14 Dec 2026) does not make them a task holder
    data_entry_role_ids = {rid for (rid,) in db.query(models.Role.id).filter(models.Role.key == "users").all()}
    for member_id, member_group_id, member_role_id in assignable_members.with_entities(
        models.GroupMember.user_id, models.GroupMember.group_id, models.GroupMember.role_id,
    ).all():
        if member_role_id in data_entry_role_ids:
            continue
        assignable_group_ids.setdefault(member_id, set()).add(member_group_id)

    executives = [
        member for member in executives_query.all()
        if any(
            permissions.has_group_perm(db, member, group_id, "tasks.view")
            and (
                permissions.has_group_perm(db, member, group_id, "calls.make")
                or permissions.has_group_perm(db, member, group_id, "social.reply")
            )
            for group_id in assignable_group_ids.get(member.id, set())
        )
    ]
    now = bd_now()
    thirty_days_ago = now - timedelta(days=30)
    _start, today_end = _today_bounds()
    aggregate_rows = task_query.with_entities(
        models.Task.assigned_to,
        # same meaning as the Tasks tabs: "pending" = open (non-follow-up) tasks,
        # "pending_followups" = follow-ups due today / overdue (a later one is not work yet)
        func.sum(case((and_(models.Task.status == "pending", models.Task.followup_id.is_(None)), 1), else_=0)).label("pending"),
        func.sum(case((and_(models.Task.status == "pending", models.Task.followup_id.is_not(None),
                            models.Task.due_date < today_end), 1), else_=0)).label("pending_followups"),
        func.sum(case((and_(models.Task.status == "completed", models.Task.completed_at >= thirty_days_ago), 1), else_=0)).label("completed_last_30"),
    ).filter(
        models.Task.assigned_to.is_not(None),
        or_(models.Task.status == "pending", models.Task.completed_at >= thirty_days_ago),
    ).group_by(models.Task.assigned_to).all()
    aggregates = {row.assigned_to: row for row in aggregate_rows}
    result = []
    for e in sorted(executives, key=lambda u: (u.id in admin_ids or u.role == "admin", (u.name or "").lower())):
        stats = aggregates.get(e.id)
        result.append({
            "user_id": e.id,
            "name": e.name,
            "is_admin": e.id in admin_ids or e.role == "admin",
            "role_name": " / ".join(role_names.get(e.id, [])) or ("এডমিন" if e.role == "admin" else ""),
            "completed_last_30_days": int(stats.completed_last_30 or 0) if stats else 0,
            "pending": int(stats.pending or 0) if stats else 0,
            "pending_followups": int(stats.pending_followups or 0) if stats else 0,
            "daily_task_limit": e.daily_task_limit,
            "daily_followup_limit": e.daily_followup_limit,
        })
    return result

@router.patch("/bulk-assign", response_model=list[schemas.TaskOut], dependencies=[Depends(require_admin_or_perm("tasks.assign"))])
def bulk_assign_tasks(payload: schemas.BulkAssignRequest, db: Session = Depends(get_db),
                      current_user: models.User = Depends(get_current_user)):
    if not payload.task_ids:
        raise HTTPException(status_code=400, detail="অন্তত একটি করণীয় নির্বাচন করুন")

    # only tasks this user can see (other groups' events stay out of reach)
    tasks = _visible_tasks_query(db, current_user).filter(models.Task.id.in_(payload.task_ids)).all()
    if len(tasks) != len(set(payload.task_ids)):
        raise HTTPException(status_code=404, detail="কিছু করণীয় পাওয়া যায়নি")
    newly_assigned = [task for task in tasks if task.assigned_to != payload.assigned_to]
    task_groups: dict[int, Optional[str]] = {}
    for task in tasks:
        group_id = _task_group_id(db, task)
        if not _can_manage_task(db, current_user, task, "tasks.assign"):
            group_id = _claimable_lead_group(db, current_user, task, payload.assigned_to)
            if group_id is None:
                raise HTTPException(status_code=403, detail="এই গ্রুপের করণীয় এসাইন করার অনুমতি নেই")
        task_groups[task.id] = group_id
        if payload.assigned_to:
            _validate_assignee_group(db, payload.assigned_to, group_id)
    _validate_assignment_capacity(
        db,
        payload.assigned_to,
        len(newly_assigned),
        [task.id for task in tasks],
        {group_id for group_id in task_groups.values() if group_id},
    )

    for task in tasks:
        if task.group_id is None and task.project_id is None and task_groups[task.id]:
            task.group_id = task_groups[task.id]
        if task.assigned_to != payload.assigned_to:
            task.assigned_at = datetime.now(BD_TZ)
            task.is_next_followup = False
        task.assigned_to = payload.assigned_to
        if payload.assigned_to:
            notify(db, payload.assigned_to, f'নতুন করণীয় এসাইন হয়েছে: "{task.title}"', "task_assigned", task_url(task))
            propagated = lead_routing.propagate_guest_assignment(db, task, payload.assigned_to)
            if propagated:
                notify(db, payload.assigned_to, f'একই অতিথির আরও {len(propagated)}টি নতুন লিড স্বয়ংক্রিয়ভাবে এসাইন হয়েছে', "task_assigned", "/admin/tasks")
    db.commit()
    for task in tasks:
        db.refresh(task)
    return [_to_out(t) for t in tasks]


@router.post("/bulk-delete", dependencies=[Depends(require_admin_or_perm("tasks.delete"))])
def bulk_delete_tasks(payload: schemas.BulkDeleteTasksRequest, db: Session = Depends(get_db),
                      current_user: models.User = Depends(get_current_user)):
    task_ids = list(set(payload.task_ids))
    if not task_ids:
        raise HTTPException(status_code=400, detail="অন্তত একটি করণীয় নির্বাচন করুন")
    tasks = _visible_tasks_query(db, current_user).filter(models.Task.id.in_(task_ids)).all()
    if len(tasks) != len(task_ids):
        raise HTTPException(status_code=404, detail="কিছু করণীয় পাওয়া যায়নি")
    if any(not _can_manage_task(db, current_user, task, "tasks.delete") for task in tasks):
        raise HTTPException(status_code=403, detail="এই গ্রুপের করণীয় মুছতে অনুমতি নেই")
    for task in tasks:
        _close_followup_of(db, task)
        db.delete(task)
    db.commit()
    return {"ok": True, "deleted_count": len(tasks)}

@router.get("/{task_id}/lead-form")
def get_lead_form(task_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """The lead form of any lead (program registration, manual, social, partner) this task belongs to."""
    from .. import lead_tools

    task = _get_visible_task(db, current_user, task_id)
    kind, lead = lead_tools.lead_of_task(db, task)
    return {**lead_tools.lead_form(db, kind, lead), "can_edit": lead_tools.can_edit_lead(db, current_user, kind, lead)}


@router.put("/{task_id}/lead-form", response_model=schemas.TaskOut)
def save_lead_form(task_id: int, payload: schemas.ManualLeadUpdate, db: Session = Depends(get_db),
                   current_user: models.User = Depends(get_current_user)):
    """Edit a lead's form: the person who entered it, a Super Admin or the group's admin."""
    from .. import lead_tools

    task = _get_visible_task(db, current_user, task_id)
    kind, lead = lead_tools.lead_of_task(db, task)
    if not lead_tools.can_edit_lead(db, current_user, kind, lead):
        raise HTTPException(status_code=403, detail="এই লিড সম্পাদনা করতে পারেন শুধু যিনি এন্ট্রি দিয়েছেন, সুপার এডমিন বা এডমিন")
    if kind == "task":
        data = dict(payload.data)
        labels = (lead.manual_lead_data or {}).get("manual_field_labels")
        if labels and "manual_field_labels" not in data:
            data["manual_field_labels"] = labels
        edit_manual_lead(lead.id, schemas.ManualLeadUpdate(data=data), db, current_user)
    else:
        lead_tools.save_registration_form(db, lead, payload.data)
        db.commit()
    db.refresh(task)
    return _to_out(task)


@router.patch("/{task_id}/followup-form")
def edit_followup_form(task_id: int, payload: schemas.FollowupFormEdit, db: Session = Depends(get_db),
                       current_user: models.User = Depends(get_current_user)):
    """Change a filled (completed) follow-up form — only the person who filled it."""
    from .. import lead_tools

    task = _get_visible_task(db, current_user, task_id)
    lead_tools.edit_followup_form(db, current_user, task, payload.model_dump(exclude_unset=True))
    db.flush()
    from .reports import _refresh_daily_task_activity

    day = task.completed_at.date() if task.completed_at else None
    for user_id in dict.fromkeys([current_user.id, task.assigned_to]):  # once per person (filler is usually the assignee)
        _refresh_daily_task_activity(db, user_id, day)
    db.commit()
    return {"ok": True, "task_id": task.id}


@router.patch("/{task_id}", response_model=schemas.TaskOut)
def update_task(
    task_id: int,
    payload: schemas.TaskUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    task = _get_visible_task(db, current_user, task_id)
    db.refresh(task, with_for_update=True)  # two "completed" at once (double tap): the second sees the first one's result
    old_activity_user = task.completed_by or task.assigned_to
    old_activity_day = task.completed_at.date() if task.status == "completed" and task.completed_at else None

    is_owner = task.assigned_to == current_user.id
    data = payload.model_dump(exclude_unset=True)
    can_assign = _can_manage_task(db, current_user, task, "tasks.assign")
    claim_group_id = None
    if not can_assign and data.get("assigned_to"):
        claim_group_id = _claimable_lead_group(db, current_user, task, data["assigned_to"])
        can_assign = claim_group_id is not None
    if not can_assign and not is_owner:
        raise HTTPException(status_code=403, detail="এই করণীয় পরিবর্তন করার অনুমতি আপনার নেই")

    if not can_assign:
        # the ★ flag is the "tasks.mark_important" permission's own (in the task's group) — the assignee
        # who holds it may star their own task; the button showed for them but the flag was dropped
        keep_star = "is_most_important" in data and (
            _can_manage_task(db, current_user, task, "tasks.mark_important")
            or (not _task_group_id(db, task) and permissions.has_perm(db, current_user, "tasks.mark_important")))
        data = {k: v for k, v in data.items() if k in ASSIGNEE_EDITABLE_FIELDS or (keep_star and k == "is_most_important")}
    # the "Most Important" flag has its own permission (Roles page)
    if "is_most_important" in data and not permissions.has_perm(db, current_user, "tasks.mark_important"):
        data.pop("is_most_important")

    assignment_changed = False
    if "assigned_to" in data:
        new_assignee = data["assigned_to"]
        if new_assignee and new_assignee != task.assigned_to:
            assignment_changed = True
            task_group_id = _task_group_id(db, task) or claim_group_id
            _validate_assignment_capacity(
                db, new_assignee, group_ids={task_group_id} if task_group_id else None,
            )
            _validate_assignee_group(db, new_assignee, task_group_id)
            if task.group_id is None and task.project_id is None and task_group_id:
                task.group_id = task_group_id
            task.assigned_at = datetime.now(BD_TZ)
            task.is_next_followup = False
        elif not new_assignee:
            task.assigned_at = None
        if new_assignee and new_assignee != task.assigned_to:
            notify(db, new_assignee, f'নতুন করণীয় এসাইন হয়েছে: "{task.title}"', "task_assigned", task_url(task))
        data["assigned_to"] = new_assignee


    if "stage" in data and data["stage"] and not stages.is_valid(db, data["stage"]):
        raise HTTPException(status_code=400, detail="স্টেজ অবশ্যই তালিকাভুক্ত মানগুলোর একটি হতে হবে")

    call_received = data.pop("call_received", None)
    call_seconds = data.pop("call_seconds", None)

    if task.customer_id and data.get("status") == "completed" and task.status != "completed":
        _validate_followup_outcome(task, data)

    became_completed = False
    if "status" in data:
        if data["status"] not in ("pending", "completed"):
            raise HTTPException(status_code=400, detail="status অবশ্যই pending (বাকি) অথবা completed (সম্পন্ন) হতে হবে")
        became_completed = data["status"] == "completed" and task.status != "completed"
        if became_completed and not permissions.has_perm(db, current_user, "tasks.bypass_limits"):
            _validate_followup_capacity(db, current_user)
        task.status = data["status"] # This line was already present
        if became_completed:
            task.completed_by = current_user.id  # only they may edit the filled form later
        elif data["status"] == "pending":
            task.completed_by = None
        task.completed_at = datetime.now(BD_TZ) if data["status"] == "completed" else None # Changed from bd_now()
        if became_completed and task.customer_id:
            # a contacted lead stays with the group that owns the task — it is no
            # longer shared with every group (group data isolation)
            permissions.link_customer(db, task.customer_id, _task_group_id(db, task))
        data.pop("status")

    for field, value in data.items():
        setattr(task, field, value)

    if assignment_changed and task.assigned_to:
        propagated = lead_routing.propagate_guest_assignment(db, task, task.assigned_to)
        if propagated:
            notify(db, task.assigned_to, f'একই অতিথির আরও {len(propagated)}টি নতুন লিড স্বয়ংক্রিয়ভাবে এসাইন হয়েছে', "task_assigned", "/admin/tasks")

    if became_completed:
        _sync_task_to_customer(db, task)
        if task.customer_id:
            _apply_followup_cycle(db, task)
        if call_received is not None:
            phone_number = task.customer.mobile if task.customer else ""
            db.add(models.CallLog(
                task_id=task.id,
                customer_id=task.customer_id,
                executive_id=current_user.id,
                phone_number=phone_number or "",
                received=call_received,
                duration_seconds=int(call_seconds or 0) if call_received else 0,
                notes=task.executive_remarks or "",
            ))
        if task.followup_id:
            followup = db.query(models.CustomerFollowUp).filter(
                models.CustomerFollowUp.id == task.followup_id
            ).first()
            if followup:
                followup.completed = True
                followup.completed_at = task.completed_at
                followup.result = task.executive_remarks or followup.result
                followup.stage = task.stage or followup.stage
        if task.customer_id and task.next_following_date:
            next_followup = models.CustomerFollowUp(
                customer_id=task.customer_id,
                assigned_to=task.assigned_to,
                created_by=current_user.id,
                scheduled_at=task.next_following_date,
                note=task.followup_reason or task.customer_problem or task.executive_remarks or "Next follow-up",
                stage=task.stage or "",
            )
            db.add(next_followup)
            db.flush()
            db.add(models.Task(
                title=f"Follow-up — {task.customer.full_name if task.customer else 'Client'}",
                description=next_followup.note,
                assigned_to=task.assigned_to,
                assigned_at=datetime.now(BD_TZ),
                created_by=current_user.id,
                project_id=task.project_id,
                registration_id=task.registration_id,
                customer_id=task.customer_id,
                followup_id=next_followup.id,
                group_id=task.group_id,
                root_task_id=task.root_task_id or task.id,
                due_date=next_followup.scheduled_at,
                stage=next_followup.stage,
                status="pending",
                is_next_followup=True,
            ))

    if old_activity_day or task.status == "completed":
        db.flush()
        from .reports import _refresh_daily_task_activity

        _refresh_daily_task_activity(db, old_activity_user, old_activity_day)
        _refresh_daily_task_activity(
            db, task.completed_by or task.assigned_to,
            task.completed_at.date() if task.status == "completed" and task.completed_at else None
        )
    db.commit()
    db.refresh(task)
    return _to_out(task)


@router.delete("/{task_id}")
def delete_task(
    task_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    task = _get_visible_task(db, current_user, task_id)
    can_delete = _can_manage_task(db, current_user, task, "tasks.delete")
    if not can_delete and not permissions.has_perm(db, current_user, "tasks.delete_own"):
        raise HTTPException(status_code=403, detail="ম্যানুয়াল এন্ট্রি মুছে ফেলার অনুমতি নেই")
    if not can_delete and task.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="এই করণীয় মুছে ফেলার অনুমতি আপনার নেই")
    activity_user = task.completed_by or task.assigned_to
    activity_day = task.completed_at.date() if task.status == "completed" and task.completed_at else None
    _close_followup_of(db, task)
    db.delete(task)
    if activity_day:
        db.flush()
        from .reports import _refresh_daily_task_activity

        _refresh_daily_task_activity(db, activity_user, activity_day)
    db.commit()
    return {"ok": True}


def _close_followup_of(db: Session, task: models.Task) -> None:
    """A deleted follow-up task takes its open CustomerFollowUp with it — otherwise
    the Follow-ups page keeps showing a follow-up no task list has any more."""
    if task.followup_id and task.status != "completed":
        fu = db.get(models.CustomerFollowUp, task.followup_id)
        if fu is not None and not fu.completed:
            fu.completed = True
            fu.completed_at = bd_now()
            fu.result = (fu.result or "") or "করণীয় মুছে ফেলা হয়েছে"
