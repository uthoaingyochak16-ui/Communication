"""Where a brand-new lead goes: straight back to the member who already
handled this guest in an earlier lead or was assigned the guest in Social Inbox.

Shared by every lead source — public registration form, Manual Lead Entry,
Social inbox and the Partner API — so all follow exactly the same rule:

* phone OR e-mail matches an earlier guest (registration / lead of any event)
  or a Social Inbox profile was assigned → auto-assign to the most recently
  assigned member (the new task still belongs to the new event), provided that
  member is still active and in the lead's group — even when their daily task
  limit is already full;
* otherwise (never assigned, completely new guest, or that member can't
  take it) → leave unassigned, i.e. the New Leads list.

Assigning (or reassigning) ANY one lead of a guest makes that member the
guest's owner: every other open lead of the guest - event registration, manual
entry, social or partner lead - moves with it (propagate_guest_assignment), and
from then on every new lead of the guest goes to them.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from . import contact_keys, models, stages
from .models import BD_TZ

def matching_customer_ids(db: Session, customer: Optional[models.Customer], mobile: object, email: object) -> list[str]:
    """Every guest record with this phone or e-mail (normalized), plus `customer`."""
    phone = contact_keys.phone_key(mobile)
    mail = contact_keys.email_key(email)
    conditions = []
    if phone:
        conditions.append(models.Customer.mobile_key == phone)
    if mail:
        conditions.append(models.Customer.email_key == mail)
    ids = {row[0] for row in db.query(models.Customer.id).filter(or_(*conditions)).all()} if conditions else set()
    if customer is not None:
        ids.add(customer.id)
    return list(ids)


def find_guest(db: Session, mobile: object = "", email: object = "") -> Optional[models.Customer]:
    """The one guest record for this phone (normalized) — or, failing that,
    this e-mail. Phone wins: a shared family e-mail never merges two people
    who gave different numbers."""
    # main number / e-mail first, then the guest's extra ones (customer_contacts)
    from . import guest_contacts

    if contact_keys.phone_key(mobile):
        found = guest_contacts.owner_of(db, "phone", str(mobile))
        if found is not None:
            return found
    if contact_keys.email_key(email):
        return guest_contacts.owner_of(db, "email", str(email))
    return None


def start_new_cycle(customer: Optional[models.Customer]) -> None:
    """A new registration / lead of this guest. A dropped guest starts over
    (no stage yet, follow-ups on again — the old history stays); an active
    guest keeps their stage."""
    if customer is None:
        return
    if customer.followup_active is False or customer.stage == stages.DROP_STAGE:
        customer.stage = stages.NEW_STAGE
        customer.followup_active = True
        customer.next_following_date = None
    elif not customer.stage:
        customer.stage = stages.NEW_STAGE


def _can_take(db: Session, user_id: str, group_id: Optional[str]) -> bool:
    """Still active and eligible for this lead's scope.

    Group-scoped leads can stay with any active group member. Unscoped legacy
    leads retain the existing executive-only rule. The daily task limit is
    deliberately not checked for a returning guest.
    """
    user = db.get(models.User, user_id)
    if user is None or not user.is_active or user.deleted_at is not None:
        return False
    if not group_id:
        return user.role == "executive"
    return db.query(models.GroupMember.id).filter(
        models.GroupMember.group_id == group_id,
        models.GroupMember.user_id == user_id,
    ).first() is not None


def find_previous_assignment(
    db: Session,
    *,
    customer: Optional[models.Customer],
    mobile: object = "",
    email: object = "",
    exclude_task_id: Optional[int] = None,
) -> Optional[models.Task]:
    """The most recently assigned earlier lead of this guest, or None.

    Lead assignments decide (that is where an admin chooses the guest's communicator);
    follow-up tasks only count when the guest has no assigned lead at all - an old
    communicator finishing a follow-up after a reassignment must not pull the guest back."""
    customer_ids = matching_customer_ids(db, customer, mobile, email)
    if not customer_ids:
        return None
    query = db.query(models.Task).filter(
        models.Task.customer_id.in_(customer_ids),
        models.Task.assigned_to.is_not(None),
        models.Task.assigned_to != "",
    )
    if exclude_task_id is not None:
        query = query.filter(models.Task.id != exclude_task_id)
    order = (
        models.Task.assigned_at.is_(None),  # never-stamped legacy rows last
        models.Task.assigned_at.desc(),
        models.Task.created_at.desc(),
        models.Task.id.desc(),
    )
    lead = query.filter(_is_lead()).order_by(*order).first()
    return lead if lead is not None else query.order_by(*order).first()


def _is_lead():
    """A lead task (registration / manual / social / partner), not a follow-up of one."""
    return (models.Task.followup_id.is_(None)) & (models.Task.is_next_followup.is_(False))


def _source_label(task: models.Task) -> str:
    if task.project is not None:
        return task.project.name or ""
    return "Manual Lead" if task.manual_lead_data else (task.title or "")


def _social_phone_variants(mobile: object) -> set[str]:
    key = contact_keys.phone_key(mobile)
    if not key:
        return set()
    variants = {
        key, "0" + key, "880" + key, "+880" + key, "00880" + key,
        "+" + key, "00" + key,
    }
    bengali_digits = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
    return variants | {value.translate(bengali_digits) for value in variants}


def _find_social_assignment(
    db: Session,
    *,
    customer_ids: list[str],
    mobile: object,
    email: object,
    social_guest_id: Optional[int],
) -> Optional[models.SocialGuest]:
    conditions = []
    if social_guest_id:
        conditions.append(models.SocialGuest.id == social_guest_id)
    if email_key := contact_keys.email_key(email):
        conditions.append(func.lower(func.trim(models.SocialGuest.email)) == email_key)
    phone_variants = _social_phone_variants(mobile)
    if phone_variants:
        normalized_phone = models.SocialGuest.phone
        for separator in (" ", "-", "(", ")", "+", "/", ".", "\t", "\r", "\n"):
            normalized_phone = func.replace(normalized_phone, separator, "")
        conditions.append(normalized_phone.in_(phone_variants))
    if customer_ids:
        linked_guest_ids = db.query(models.SocialContact.guest_id).filter(
            models.SocialContact.customer_id.in_(customer_ids),
            models.SocialContact.guest_id.is_not(None),
        )
        conditions.append(models.SocialGuest.id.in_(linked_guest_ids))
    if not conditions:
        return None
    return (
        db.query(models.SocialGuest)
        .filter(
            models.SocialGuest.assigned_to.is_not(None),
            models.SocialGuest.assigned_to != "",
            or_(*conditions),
        )
        .order_by(
            models.SocialGuest.assigned_at.is_(None),
            models.SocialGuest.assigned_at.desc(),
            models.SocialGuest.id.desc(),
        )
        .first()
    )


def _time_key(value: Optional[datetime]) -> datetime:
    if value is None:
        return datetime.min
    return value.replace(tzinfo=None) if value.tzinfo is not None else value


def route_new_lead(
    db: Session,
    task: models.Task,
    *,
    customer: Optional[models.Customer],
    mobile: object = "",
    email: object = "",
    group_id: Optional[str] = None,
    social_guest_id: Optional[int] = None,
) -> Optional[models.User]:
    """Auto-assign a new lead to the guest's latest eligible owner.

    Both prior Task assignments and Social Inbox guest assignments are
    considered. Returns the assignee (to notify) or None when the lead stays
    in New Leads. The caller commits.
    """
    start_new_cycle(customer)  # every new lead passes here, from any source
    if task.assigned_to:
        return None  # explicitly assigned by whoever entered it
    picked = _pick_owner(db, customer=customer, mobile=mobile, email=email, group_id=group_id,
                         social_guest_id=social_guest_id, exclude_task_id=task.id)
    if picked is None:
        return None
    owner_id, source_task_id, source_label, use_social_owner = picked
    task.assigned_to = owner_id
    task.assigned_at = datetime.now(BD_TZ)
    task.auto_assigned = True
    task.auto_assigned_from_task_id = source_task_id
    task.auto_assign_source = source_label
    if use_social_owner:
        propagate_guest_assignment(db, task, owner_id)
    return db.get(models.User, owner_id)


def preview_owner(db: Session, *, mobile: object = "", email: object = "",
                  group_id: Optional[str] = None) -> Optional[tuple[models.User, str]]:
    """Who a NEW lead with this phone / e-mail would be auto-assigned to (same rule as route_new_lead), and from
    which earlier assignment — read only, nothing is written (the AI's lead card says it before confirming)."""
    customer = find_guest(db, mobile, email)
    picked = _pick_owner(db, customer=customer, mobile=mobile, email=email, group_id=group_id)
    if picked is None:
        return None
    user = db.get(models.User, picked[0])
    return (user, picked[2]) if user is not None else None


def _pick_owner(db: Session, *, customer: Optional[models.Customer], mobile: object, email: object,
                group_id: Optional[str], social_guest_id: Optional[int] = None,
                exclude_task_id: Optional[int] = None) -> Optional[tuple[str, Optional[int], str, bool]]:
    source = find_previous_assignment(db, customer=customer, mobile=mobile, email=email, exclude_task_id=exclude_task_id)
    customer_ids = matching_customer_ids(db, customer, mobile, email)
    social_source = _find_social_assignment(
        db,
        customer_ids=customer_ids,
        mobile=mobile,
        email=email,
        social_guest_id=social_guest_id,
    )
    task_time = _time_key((source.assigned_at or source.created_at) if source else None)
    social_time = _time_key(social_source.assigned_at if social_source else None)
    use_social_owner = social_source is not None and (source is None or social_time > task_time)
    if use_social_owner:
        if social_source is None:
            return None
        owner_id = social_source.assigned_to
        source_task_id = None
        source_label = "সোশ্যাল ইনবক্সের এসাইন"
    else:
        if source is None:
            return None
        owner_id = source.assigned_to
        source_task_id = source.id
        source_label = _source_label(source)
    # The latest owner left or is outside this lead's group → New Leads; do
    # not fall back to an older owner from either assignment source.
    if owner_id is None or not _can_take(db, owner_id, group_id):
        return None
    return owner_id, source_task_id, source_label, use_social_owner


def propagate_guest_assignment(db: Session, source_task: models.Task, assignee_id: str) -> list[models.Task]:
    """Move this guest's other open leads to the newly selected owner.

    A manual assignment/reassignment is the authoritative guest-level routing
    decision. Every pending lead of the guest moves - event registrations,
    manual entries, social and partner leads - whether it was unassigned or
    with another communicator. Completed history and scheduled follow-up tasks
    stay untouched. Leads in a group the assignee does not belong to are also
    left untouched for access safety.
    """
    if not assignee_id or source_task.customer_id is None:
        return []
    customer = source_task.customer or db.get(models.Customer, source_task.customer_id)
    mobile = customer.mobile if customer else ""
    email = customer.email if customer else ""
    customer_ids = matching_customer_ids(db, customer, mobile, email)
    if not customer_ids:
        return []
    candidates = db.query(models.Task).filter(
        models.Task.customer_id.in_(customer_ids),
        models.Task.id != source_task.id,
        models.Task.status == "pending",
        _is_lead(),
    ).all()
    changed: list[models.Task] = []
    assigned_at = datetime.now(BD_TZ)
    for task in candidates:
        group_id = task.project.group_id if task.project is not None else task.group_id
        if task.assigned_to == assignee_id or not _can_take(db, assignee_id, group_id):
            continue
        task.assigned_to = assignee_id
        task.assigned_at = assigned_at
        task.auto_assigned = True
        task.auto_assigned_from_task_id = source_task.id
        task.auto_assign_source = _source_label(source_task)
        task.is_next_followup = False
        changed.append(task)
    return changed
