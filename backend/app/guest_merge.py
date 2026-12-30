"""Merge two guest profiles that are really the same person.

`merge(db, target, other, user)` moves everything of `other` onto `target`
and deletes `other`:

* every registration, lead / task, follow-up, call, communication, program
  entry, social contact, archived lead and group link;
* its phone numbers / e-mails become the target's extra ones;
* empty profile fields of the target are filled from the other profile, the
  extra information is combined (the target's own values win), remarks are
  joined;
* communicator: when the two guests were with different communicators, the
  one who got this person LAST (latest assignment) takes over — every open
  task and follow-up of the merged guest is assigned to them.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from . import guest_contacts, models
from .models import BD_TZ

# tables whose customer_id simply moves to the target
_MOVE = (
    models.Registration, models.Task, models.CustomerFollowUp, models.CallLog, models.CommunicationLog,
    models.CustomerCommunication, models.GuestProgramEntry, models.ArchivedLead, models.SocialContact,
    models.ExecutiveActivityLog, models.WorkflowRunRecipient,
)


def latest_communicator(db: Session, customer_ids: list[str]) -> Optional[str]:
    """The communicator who was given one of these guests most recently."""
    task = (
        db.query(models.Task.assigned_to)
        .filter(models.Task.customer_id.in_(customer_ids), models.Task.assigned_to.is_not(None),
                models.Task.assigned_to != "", models.Task.assigned_at.is_not(None))
        .order_by(models.Task.assigned_at.desc())
        .first()
    )
    if task is not None:
        return task[0]
    followup = (
        db.query(models.CustomerFollowUp.assigned_to)
        .filter(models.CustomerFollowUp.customer_id.in_(customer_ids), models.CustomerFollowUp.assigned_to.is_not(None))
        .order_by(models.CustomerFollowUp.created_at.desc())
        .first()
    )
    return followup[0] if followup else None


def _join_text(a: str, b: str) -> str:
    a, b = (a or "").strip(), (b or "").strip()
    if not b or b in a:
        return a
    return f"{a}\n{b}".strip() if a else b


def merge(db: Session, target: models.Customer, other: models.Customer, user: Optional[models.User] = None) -> dict:
    if target.id == other.id:
        raise HTTPException(status_code=400, detail="একই প্রোফাইল নিজের সাথে মার্জ করা যায় না")
    ids = [target.id, other.id]
    communicator = latest_communicator(db, ids)
    previous = {
        row[0] for row in db.query(models.Task.assigned_to).filter(
            models.Task.customer_id.in_(ids), models.Task.assigned_to.is_not(None), models.Task.assigned_to != "").distinct()
    }

    # 0. family links move to the kept profile
    from . import guest_family
    guest_family.move_links(db, other.id, target.id)

    # 1. contacts: the other guest's numbers / e-mails become the target's extra ones
    other_phones, other_emails = guest_contacts.all_values(db, other)
    db.query(models.CustomerContact).filter(models.CustomerContact.customer_id == other.id).delete(synchronize_session=False)
    other.mobile, other.email = "", ""
    db.flush()
    phones, emails = guest_contacts.all_values(db, target)
    guest_contacts.set_all(db, target, "phone", phones + other_phones, user.id if user else None)
    guest_contacts.set_all(db, target, "email", emails + other_emails, user.id if user else None)

    # 2. profile fields: fill what is empty, combine extra information
    for col in ("full_name", "location", "profession", "stage", "father_name", "mother_name",
                "profile_image_url", "profile_image_original_url"):
        if not getattr(target, col, "") and getattr(other, col, ""):
            setattr(target, col, getattr(other, col))
    if target.age is None and other.age is not None:
        target.age = other.age
    for col in ("first_following_date", "next_following_date"):
        if getattr(target, col) is None and getattr(other, col) is not None:
            setattr(target, col, getattr(other, col))
    target.customer_problem = _join_text(target.customer_problem, other.customer_problem)
    target.executive_remarks = _join_text(target.executive_remarks, other.executive_remarks)
    extra = dict(other.extra_data or {})
    extra.update({k: v for k, v in (target.extra_data or {}).items() if v not in (None, "")})
    target.extra_data = extra
    if other.followup_active is not False:
        target.followup_active = True
    if other.email_opt_out:
        target.email_opt_out = True

    # 3. move everything that belongs to the other profile
    moved = {}
    for model in _MOVE:
        n = db.query(model).filter(model.customer_id == other.id).update({"customer_id": target.id}, synchronize_session=False)
        if n:
            moved[model.__tablename__] = n
    for link in db.query(models.CustomerGroup).filter(models.CustomerGroup.customer_id == other.id).all():
        if db.get(models.CustomerGroup, (target.id, link.group_id)) is None:
            db.add(models.CustomerGroup(customer_id=target.id, group_id=link.group_id))
        db.delete(link)
    db.flush()

    # 4. one communicator for the person: the latest one takes the open work
    reassigned = 0
    if communicator and len(previous | {communicator}) > 1:
        now = datetime.now(BD_TZ)
        for task in db.query(models.Task).filter(models.Task.customer_id == target.id, models.Task.status != "completed",
                                                 models.Task.assigned_to.is_not(None), models.Task.assigned_to != communicator).all():
            task.assigned_to = communicator
            task.assigned_at = now
            reassigned += 1
        db.query(models.CustomerFollowUp).filter(
            models.CustomerFollowUp.customer_id == target.id, models.CustomerFollowUp.completed.is_not(True),
            models.CustomerFollowUp.assigned_to.is_not(None), models.CustomerFollowUp.assigned_to != communicator,
        ).update({"assigned_to": communicator}, synchronize_session=False)

    db.flush()
    db.expire(other)  # its collections must be re-read (now empty) before the delete
    db.delete(other)
    db.flush()
    if communicator and reassigned:
        from .routers.notifications import notify
        notify(db, communicator, f'দুটি প্রোফাইল একসাথে করা হয়েছে — "{target.full_name or target.mobile}"-এর {reassigned}টি করণীয় আপনাকে দেওয়া হয়েছে',
               "task_assigned", f"/admin/customers/{target.id}")
    return {"customer_id": target.id, "moved": moved, "communicator_id": communicator, "reassigned": reassigned}
