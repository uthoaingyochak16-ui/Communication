from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import String, case, cast, exists, false, func, or_, true
from sqlalchemy.orm import Session, selectinload

from .. import models
from ..auth import get_current_user
from ..permissions import customer_scope_clause, has_perm, is_legacy_admin, sees_all_tasks
from ..database import get_db, name_sort
from ..paging import keyset_page, set_total

router = APIRouter(prefix="/api/followups", tags=["followups"])


def _today_start() -> datetime:
    """Midnight today, Bangladesh time (follow-up dates are stored in BD time)."""
    from ..models import bd_now

    return bd_now().replace(hour=0, minute=0, second=0, microsecond=0)


def _normalize_profile_key(key: object) -> str:
    return "".join(character for character in str(key).lower() if character.isalnum())


def _profile_value(profile: dict, *aliases: str):
    normalized = {
        _normalize_profile_key(key): value
        for key, value in profile.items()
        if value not in (None, "")
    }
    for alias in aliases:
        value = normalized.get(_normalize_profile_key(alias))
        if value not in (None, ""):
            return value
    return ""


def _profile_age(profile: dict):
    value = _profile_value(profile, "age", "client_age", "বয়স", "বয়স")
    if value in (None, ""):
        return None
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return str(value)


# words that mean a status / an exact date in the search box
_PENDING_WORDS = {"বাকি", "pending", "অসম্পন্ন"}
_DONE_WORDS = {"সম্পন্ন", "completed", "done", "complete"}


def _date_of(token: str):
    """A date written as 2026-10-12, 12/10/2026 or 12-10-2026 (else None)."""
    from ..search_text import BN_DIGITS

    text = token.translate(BN_DIGITS)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _followup_search(db: Session, q: str):
    """The search box covers every column of the list. Several words narrow
    the list: each word must match somewhere ("Rahim Dhaka Interested"),
    a quoted "two words" stays one phrase. A word can be a name, phone (any
    format), e-mail, place, profession, age, stage, communicator, remark /
    note / result, program name, registration ID, any form answer (Bangla
    too), a status (বাকি / সম্পন্ন) or a date (12/10/2026)."""
    import re

    from sqlalchemy import and_

    from .. import contact_keys
    from ..search_text import BN_DIGITS, ilike, json_text_match, normalize_term, phone_digits

    raw = q.strip()
    tokens = [a or b for a, b in re.findall(r'"([^"]+)"|(\S+)', raw)]
    # a whole phone number typed with spaces / dashes is one token
    if phone_digits(raw) and len(re.sub(r"\D", "", raw.translate(BN_DIGITS))) >= 6:
        tokens = [raw]
    conds = []
    for token in tokens[:8]:
        term = normalize_term(token)
        lower = term.lower()
        if lower in _PENDING_WORDS:
            conds.append(models.CustomerFollowUp.completed.is_not(True))
            continue
        if lower in _DONE_WORDS:
            conds.append(models.CustomerFollowUp.completed.is_(True))
            continue
        day = _date_of(term)
        if day is not None:
            start = datetime.combine(day, datetime.min.time())
            conds.append(and_(models.CustomerFollowUp.scheduled_at >= start,
                              models.CustomerFollowUp.scheduled_at < start + timedelta(days=1)))
            continue
        if term.isdigit() and len(term) <= 3:
            # a short number is an age (not part of every phone number)
            n = int(term)
            conds.append(or_(
                models.Customer.age == n,
                exists().where(models.Task.customer_id == models.Customer.id, models.Task.age == n),
            ))
            continue
        digits = phone_digits(term)
        phone_key = contact_keys.phone_key(digits) if digits and len(digits) >= 4 else ""
        options = [
            models.Customer.full_name.ilike(f"%{term}%"),
            ilike(models.Customer.email, term),
            ilike(models.Customer.location, term),
            ilike(models.Customer.profession, term),
            ilike(models.Customer.stage, term),
            ilike(models.Customer.customer_problem, term),
            ilike(models.Customer.executive_remarks, term),
            ilike(models.Customer.father_name, term),
            ilike(models.Customer.mother_name, term),
            json_text_match(models.Customer.extra_data, token),
            ilike(models.CustomerFollowUp.note, term),
            ilike(models.CustomerFollowUp.result, term),
            ilike(models.CustomerFollowUp.stage, term),
            models.CustomerFollowUp.assigned_to.in_(db.query(models.User.id).filter(ilike(models.User.name, term))),
            # the guest's registrations: Reg ID, program name, any form answer
            exists().where(
                models.Registration.customer_id == models.Customer.id,
                or_(ilike(models.Registration.reg_id, term), json_text_match(models.Registration.data, token),
                    models.Registration.project_id.in_(db.query(models.Project.id).filter(ilike(models.Project.name, term)))),
            ),
            # the guest's leads / contacts: remarks, problem, manual-entry answers
            exists().where(
                models.Task.customer_id == models.Customer.id,
                or_(ilike(models.Task.customer_problem, term), ilike(models.Task.executive_remarks, term),
                    ilike(models.Task.followup_reason, term), json_text_match(models.Task.manual_lead_data, token)),
            ),
        ]
        if phone_key:
            options.append(models.Customer.mobile_key.like(f"%{phone_key}%"))
            options.append(models.Customer.mobile.like(f"%{digits}%"))
        conds.append(or_(*options))
    return and_(*conds) if conds else true()


# a guest without a name sorts as "" (a NULL would end the keyset paging early)
_FOLLOWUP_NAME = func.coalesce(models.Customer.full_name, "")
# সাজান (list sort): key -> (keyset columns, descending); the trailing id keeps every cursor exact
FOLLOWUP_SORTS = {
    "date:desc": ((models.CustomerFollowUp.scheduled_at, models.CustomerFollowUp.id), True),
    "date:asc": ((models.CustomerFollowUp.scheduled_at, models.CustomerFollowUp.id), False),
    "name:asc": ((name_sort(_FOLLOWUP_NAME), models.CustomerFollowUp.id), False),
    "name:desc": ((name_sort(_FOLLOWUP_NAME), models.CustomerFollowUp.id), True),
}


@router.get("")
def list_all_followups(
    response: Response,
    q: str = "",
    stage: str = "",
    profession: str = "",
    location: str = "",
    age: Optional[int] = None,
    date_of_birth: str = "",
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    assigned_to: str = "",
    completed: Optional[bool] = None,
    overdue: Optional[bool] = None,
    sort: str = "date:desc",
    limit: int = Query(30, ge=1, le=500),
    cursor: Optional[str] = None,
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if not (is_legacy_admin(current_user) or has_perm(db, current_user, "followups.view")):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="ফলোআপ দেখার অনুমতি আপনার নেই")

    query = db.query(models.CustomerFollowUp).join(models.Customer)
    _scope = customer_scope_clause(db, current_user)
    if _scope is not None:  # follow-ups of other groups' guests stay hidden
        query = query.filter(_scope)
    if not sees_all_tasks(db, current_user):  # communicators: only their own follow-ups
        query = query.filter(models.CustomerFollowUp.assigned_to == current_user.id)
    elif assigned_to:
        query = query.filter(models.CustomerFollowUp.assigned_to == assigned_to)
    if stage:
        query = query.filter(models.CustomerFollowUp.stage == stage)
    if profession:
        query = query.filter(models.Customer.profession.ilike(f"%{profession.strip()}%"))
    if location:
        query = query.filter(models.Customer.location.ilike(f"%{location.strip()}%"))
    if age is not None:
        query = query.filter(models.Customer.age == age)
    if completed is not None:
        query = query.filter(models.CustomerFollowUp.completed == completed)
    today = _today_start()
    late = (models.CustomerFollowUp.completed.is_not(True)) & (models.CustomerFollowUp.scheduled_at < today)
    if overdue is True:  # the date has passed and it is still not done
        query = query.filter(late)
    elif overdue is False:
        query = query.filter(~late)
    if date_from:
        query = query.filter(models.CustomerFollowUp.scheduled_at >= date_from)
    if date_to:
        query = query.filter(models.CustomerFollowUp.scheduled_at < datetime.combine(date_to, datetime.min.time()) + timedelta(days=1))
    if date_of_birth:
        dob_like = f"%{date_of_birth.strip()}%"
        query = query.filter(or_(
            cast(models.Customer.extra_data, String).ilike(dob_like),
            exists().where(
                models.Registration.customer_id == models.Customer.id,
                cast(models.Registration.data, String).ilike(dob_like),
            ),
            exists().where(
                models.ArchivedLead.customer_id == models.Customer.id,
                cast(models.ArchivedLead.data, String).ilike(dob_like),
            ),
        ))
    if q.strip():
        query = query.filter(_followup_search(db, q))

    if not cursor:  # total only with page 1
        set_total(response, query, capped=True)
    # keyset page (default: latest schedule first) — no OFFSET scans, any table size
    columns, desc = FOLLOWUP_SORTS.get(sort, FOLLOWUP_SORTS["date:desc"])
    rows = keyset_page(
        query.options(selectinload(models.CustomerFollowUp.customer)),
        response,
        columns,
        desc=desc, limit=limit, cursor=cursor, offset=offset,
        row_key=(lambda f: [(f.customer.full_name if f.customer is not None else None) or "", f.id]) if sort.startswith("name:") else None,
    )
    # Batch everything the rows need (was 2–4 queries per row).
    fids = [item.id for item in rows]
    linked: dict = {}
    if fids:
        for t in (db.query(models.Task).filter(models.Task.followup_id.in_(fids))
                  .order_by(models.Task.created_at.asc()).all()):
            linked[t.followup_id] = t  # latest created wins
    reg_ids = {t.registration_id for t in linked.values() if t.registration_id}
    regs = {r.id: r for r in db.query(models.Registration).filter(models.Registration.id.in_(reg_ids)).all()} if reg_ids else {}
    root_ids = {t.root_task_id for t in linked.values() if t.root_task_id}
    roots = {t.id: t for t in db.query(models.Task).filter(models.Task.id.in_(root_ids)).all()} if root_ids else {}
    assignee_ids = {item.assigned_to for item in rows if item.assigned_to}
    assignees = {u.id: u for u in db.query(models.User).filter(models.User.id.in_(assignee_ids)).all()} if assignee_ids else {}
    # a follow-up booked straight on a guest has no link to the lead it came
    # from, so the guest's own (earliest) lead supplies the original remark
    guest_leads: dict = {}
    customer_ids = {item.customer_id for item in rows}
    if customer_ids:
        for t in (db.query(models.Task)
                  .filter(models.Task.customer_id.in_(customer_ids), models.Task.followup_id.is_(None))
                  .order_by(models.Task.created_at.desc()).all()):
            guest_leads[t.customer_id] = t  # earliest created wins
    from .guests import _may_edit_followup

    output = []
    for item in rows:
        customer = item.customer
        linked_task = linked.get(item.id)
        source_data = {}
        root_task = None
        registration = regs.get(linked_task.registration_id) if linked_task and linked_task.registration_id else None
        if registration is not None:
            source_data = dict(registration.data or {})
        elif linked_task and linked_task.root_task_id:
            root_task = roots.get(linked_task.root_task_id)
            source_data = dict((root_task.manual_lead_data if root_task else None) or {})
        merged_profile = {**(customer.extra_data or {}), **source_data}
        date_of_birth = _profile_value(
            merged_profile, "date_of_birth", "dob", "birth_date", "জন্ম তারিখ"
        )
        profession = customer.profession or _profile_value(
            merged_profile, "profession", "occupation", "পেশা"
        )
        customer_problem = (
            (linked_task.customer_problem if linked_task else "")
            or (root_task.customer_problem if root_task else "")
            or ""
        )
        executive_remarks = (
            (linked_task.executive_remarks if linked_task else "")
            or item.result
            or ""
        )
        # the follow-up's own note leads; if it has none, fall back to the
        # communicator remark, then what came in with the lead
        from .guests import _submitted_note

        lead_note = _submitted_note(None, linked_task) if linked_task is not None else ""
        if not lead_note and item.customer_id in guest_leads:
            lead_note = _submitted_note(None, guest_leads[item.customer_id])
        remark = (
            (item.note or "").strip()
            or str(executive_remarks or "").strip()
            or str(customer_problem or "").strip()
            or lead_note
            or (customer.customer_problem or "").strip()
        )
        output.append({
            "id": item.id,
            "remark": remark,
            "customer_id": customer.id,
            "name": customer.full_name or "",
            "mobile": customer.mobile or "",
            "email": customer.email or "",
            "profile_image_url": customer.profile_image_url or "",
            "profession": str(profession or ""),
            "location": customer.location or "",
            "age": customer.age if customer.age is not None else _profile_age(merged_profile),
            "date_of_birth": str(date_of_birth or ""),
            "customer_problem": str(customer_problem or ""),
            "executive_remarks": str(executive_remarks or ""),
            "stage": item.stage or customer.stage or "",
            "scheduled_at": item.scheduled_at,
            "note": item.note or "",
            "result": item.result or "",
            "completed": bool(item.completed),
            "completed_at": item.completed_at,
            # the date has passed and it is still not done: shown in red, a new date can be given
            "overdue": bool(not item.completed and item.scheduled_at is not None and item.scheduled_at < today),
            "task_id": linked_task.id if linked_task is not None and linked_task.status != "completed" else None,
            "can_reschedule": bool(linked_task is not None and linked_task.status != "completed" and not item.completed
                                   and _may_edit_followup(db, current_user, linked_task)),
            "assigned_to": item.assigned_to,
            "consultant": assignees[item.assigned_to].name if item.assigned_to in assignees else "",
            "consultant_image_url": (assignees[item.assigned_to].profile_image_url or "") if item.assigned_to in assignees else "",
            "profile_data": merged_profile,
            "created_at": item.created_at,
        })

    return output
