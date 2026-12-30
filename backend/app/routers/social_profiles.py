"""Social Inbox → অতিথি লিড → অতিথি প্রোফাইল: one profile per guest across Messenger, Instagram and WhatsApp
(see social_guests.py) with all their messages, details and leads; duplicates can be merged. Also the live counts
shown on the Social Inbox tabs."""
from __future__ import annotations

from datetime import datetime, time as dtime
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, selectinload

from .. import lead_routing, models, social_access, social_bot, social_channels, social_guests, social_labels
from ..database import get_db
from ..models import bd_now
from ..permissions import require_perm, require_super_admin
from .social_leads import InfoIn, PROFILE_FIELDS, _clean_extra, _lead_out, apply_guest_info, platform_row
from .. import social_lead_rules as rules

router = APIRouter(prefix="/api/social", tags=["social-guests"])


def _guest(db: Session, guest_id: int, me: Optional[models.User] = None) -> models.SocialGuest:
    """The profile; with `me`, only when this person may open it (social.view_all, or unassigned / assigned to me)."""
    guest = (db.query(models.SocialGuest).options(selectinload(models.SocialGuest.contacts))
             .filter(models.SocialGuest.id == guest_id).first())
    if guest is None:
        raise HTTPException(status_code=404, detail="অতিথির প্রোফাইল পাওয়া যায়নি")
    return social_access.check_guest(db, me, guest)


def _contacts(guest: models.SocialGuest) -> list[models.SocialContact]:
    return sorted((c for c in guest.contacts if not c.external_id.startswith("aitest-")),
                  key=lambda c: c.last_message_at or datetime.min, reverse=True)


def guest_labels(guest: models.SocialGuest, by_contact: dict) -> list[dict[str, Any]]:
    """The profile's labels: every label any of its conversations carries (a label put on a chat in the inbox shows
    here at once — the labels live on the conversations)."""
    seen: dict[int, dict[str, Any]] = {}
    for c in _contacts(guest):
        for label in by_contact.get(c.id, []):
            seen.setdefault(label["id"], label)
    return sorted(seen.values(), key=lambda lb: lb["name"].lower())


def _summary(guest: models.SocialGuest, counts: dict, leads: dict, dupes: dict,
             labels: Optional[dict] = None) -> dict[str, Any]:
    contacts = _contacts(guest)
    pic = next((c.profile_pic for c in contacts if c.profile_pic), "")
    return {
        "id": guest.id, "name": guest.name or next((c.profile_name for c in contacts if c.profile_name), "") or "",
        "phone": guest.phone or "", "email": guest.email or "", "profile_pic": pic,
        "platforms": [platform_row(c) for c in contacts],
        "messages": sum(counts.get(c.id, 0) for c in contacts), "leads": leads.get(guest.id, 0),
        "last_message_at": contacts[0].last_message_at if contacts else None,
        "created_at": guest.created_at, "duplicates": dupes.get(guest.id, []),
        "labels": guest_labels(guest, labels or {}),
    }


@router.get("/guests")
def list_guests(
    q: Optional[str] = None, duplicates: bool = False, channel: Optional[str] = None,
    label_id: Optional[int] = None,
    limit: int = Query(200, ge=1, le=1000), offset: int = Query(0, ge=0),
    db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view")),
):
    dupes = social_guests.duplicate_ids(db)
    query = db.query(models.SocialGuest).options(
        selectinload(models.SocialGuest.contacts).selectinload(models.SocialContact.social_channel))
    # a group admin lists every guest (another group's read only); a communicator the global ones and their own
    visible = social_access.guest_profile_clause(db, _me)
    if visible is not None:
        query = query.filter(visible)
    if duplicates:
        query = query.filter(models.SocialGuest.id.in_(list(dupes) or [0]))
    if channel in social_channels.INBOX_CHANNELS:
        query = query.filter(models.SocialGuest.id.in_(
            db.query(models.SocialContact.guest_id).filter(models.SocialContact.channel == channel)))
    if label_id:
        query = query.filter(models.SocialGuest.id.in_(
            db.query(models.SocialContact.guest_id)
            .join(models.SocialContactLabel, models.SocialContactLabel.contact_id == models.SocialContact.id)
            .filter(models.SocialContactLabel.label_id == label_id)))
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(or_(
            models.SocialGuest.name.ilike(like), models.SocialGuest.phone.ilike(like), models.SocialGuest.email.ilike(like),
            models.SocialGuest.id.in_(db.query(models.SocialContact.guest_id).filter(models.SocialContact.profile_name.ilike(like))),
        ))
    guests = query.order_by(models.SocialGuest.updated_at.desc(), models.SocialGuest.id.desc()).offset(offset).limit(limit).all()
    contact_ids = [c.id for g in guests for c in g.contacts]
    counts = dict(db.query(models.SocialMessage.contact_id, func.count(models.SocialMessage.id))
                  .filter(models.SocialMessage.contact_id.in_(contact_ids or [0])).group_by(models.SocialMessage.contact_id).all())
    leads = dict(db.query(models.SocialLead.guest_id, func.count(models.SocialLead.id))
                 .filter(models.SocialLead.guest_id.in_([g.id for g in guests] or [0])).group_by(models.SocialLead.guest_id).all())
    labels = social_labels.labels_for(db, contact_ids)
    rows = [_summary(g, counts, leads, dupes, labels) for g in guests]
    return [r for r in rows if r["platforms"]]  # profiles without a conversation (only test chats) are not listed


@router.get("/guests/{guest_id}")
def guest_detail(guest_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    """Everything about the guest: profile, every platform, all messages in one timeline, leads.
    Another group's admin ("view"): the profile only, read only — no messages, leads or AI notes (user's rule)."""
    guest = _guest(db, guest_id)
    access = social_access.guest_access(db, _me, guest)
    if access is None:
        raise HTTPException(status_code=404, detail="অতিথির প্রোফাইল পাওয়া যায়নি")
    if access != "full":
        profile = guest.profile or {}
        return {
            **_summary(guest, {}, {}, {}, social_labels.labels_for(db, [c.id for c in guest.contacts])), "messages": 0, "leads": 0, "duplicates": [],
            "details": guest.details or "", "profile": {k: str(profile.get(k) or "") for k in PROFILE_FIELDS},
            "extra": _clean_extra(guest.extra), "updated_at": guest.updated_at,
            "ai": {"note": "", "memory": []}, "timeline": [], "lead_list": [],
            "access": "view", "is_global": guest.is_global is not False, "can_set_global": bool(_me.is_super_admin),
        }
    contacts = _contacts(guest)
    by_id = {c.id: c for c in contacts}
    messages = (db.query(models.SocialMessage).filter(models.SocialMessage.contact_id.in_(list(by_id) or [0]))
                .order_by(models.SocialMessage.created_at.asc(), models.SocialMessage.id.asc()).limit(2000).all())
    staff = {u.id: (u.name or u.username or "") for u in db.query(models.User).filter(
        models.User.id.in_({m.sender_user_id for m in messages if m.sender_user_id} or {""})).all()}
    lead_q = (db.query(models.SocialLead).options(selectinload(models.SocialLead.contact), selectinload(models.SocialLead.creator),
                                                   selectinload(models.SocialLead.updater))
              .filter(models.SocialLead.guest_id == guest.id))
    lead_clause = social_access.lead_visible_clause(db, _me)  # a communicator: only their assigned guests' leads
    if lead_clause is not None:
        lead_q = lead_q.filter(lead_clause)
    leads = lead_q.order_by(models.SocialLead.lead_date.desc()).all()
    req = rules.load(db)
    counts = {c.id: 0 for c in contacts}
    for m in messages:
        counts[m.contact_id] = counts.get(m.contact_id, 0) + 1
    profile = guest.profile or {}
    return {
        **_summary(guest, counts, {guest.id: len(leads)}, social_guests.duplicate_ids(db),
                   social_labels.labels_for(db, list(by_id))),
        "details": guest.details or "", "profile": {k: str(profile.get(k) or "") for k in PROFILE_FIELDS},
        "extra": _clean_extra(guest.extra), "updated_at": guest.updated_at,
        # what the AI agent keeps about this guest: the team's own note for it, and the running notes the agent writes
        # itself in each conversation (who the guest is, what they want, what is still open)
        "ai": {"note": str(profile.get("ai_note") or ""),
               "memory": [{"contact_id": c.id, "channel": c.channel, "text": str((c.bot_state or {}).get("memory") or ""),
                           "intent": str((c.bot_state or {}).get("last_intent") or "")}
                          for c in contacts if str((c.bot_state or {}).get("memory") or "").strip()]},
        "timeline": [{
            "id": m.id, "contact_id": m.contact_id, "channel": by_id[m.contact_id].channel,
            "channel_name": by_id[m.contact_id].social_channel.display_name if by_id[m.contact_id].social_channel else "",
            "direction": m.direction, "sent_by": m.sent_by, "body": m.body, "attachments": m.attachments or [],
            "edited_at": m.edited_at,
            "source": m.source, "created_at": m.created_at,
            # who wrote it: the guest, a staff member (by name), or the automatic reply / AI
            "sender_label": ("অতিথি" if m.direction == "in" else
                             "AI / অটো-উত্তর" if m.sent_by == "ai" else staff.get(m.sender_user_id or "", "") or "স্টাফ"),
        } for m in messages],
        "lead_list": [_lead_out(l, req) for l in leads],
        "access": "full", "is_global": guest.is_global is not False, "can_set_global": bool(_me.is_super_admin),
    }


class GlobalIn(BaseModel):
    is_global: bool


@router.put("/guests/{guest_id}/global")
def set_guest_global(guest_id: int, payload: GlobalIn, db: Session = Depends(get_db),
                     _me: models.User = Depends(require_super_admin)):
    """Super Admin: the guest's "সব গ্রুপ (Global)" switch — on = every group's staff see and work with the guest;
    off = only the person it is assigned to and their group's admin (other groups' admins: profile read only)."""
    guest = _guest(db, guest_id)
    guest.is_global = bool(payload.is_global)
    db.commit()
    social_bot._publish(0)
    return {"ok": True, "is_global": guest.is_global}


@router.put("/guests/{guest_id}")
def update_guest(guest_id: int, payload: InfoIn, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    guest = _guest(db, guest_id, _me)
    apply_guest_info(db, guest, payload)
    for contact in guest.contacts:  # every conversation shows the profile's name / number
        contact.name, contact.phone = guest.name or contact.name, guest.phone or contact.phone
    db.commit()
    social_bot._publish(0)
    return guest_detail(guest_id, db, _me)


class GuestLabelsIn(BaseModel):
    label_ids: list[int] = []


@router.put("/guests/{guest_id}/labels")
def set_guest_labels(guest_id: int, payload: GuestLabelsIn, db: Session = Depends(get_db),
                     _me: models.User = Depends(require_perm("social.view"))):
    """The profile's labels: the same labels go on every conversation of the guest (Messenger / Instagram /
    WhatsApp), so the inbox shows them too. Only whoever may work with the guest (another group's admin: no)."""
    guest = _guest(db, guest_id, _me)
    contacts = _contacts(guest)
    if not contacts:
        raise HTTPException(status_code=400, detail="এই প্রোফাইলে কোনো কথোপকথন নেই")
    for contact in contacts:
        social_labels.set_for_contact(db, contact, payload.label_ids, _me.id)
    db.commit()
    social_bot._publish(0)
    return {"labels": guest_labels(guest, social_labels.labels_for(db, [c.id for c in contacts]))}


class AiNoteIn(BaseModel):
    note: str = ""


@router.put("/guests/{guest_id}/ai-note")
def save_ai_note(guest_id: int, payload: AiNoteIn, db: Session = Depends(get_db),
                 _me: models.User = Depends(require_perm("social.view"))):
    """What the team wants the AI agent to know about THIS guest ("গ্র্যাজুয়েট", "শুধু ইংরেজিতে উত্তর দিন", "ফোন না করে
    মেসেজ দিন"). The agent reads it before every reply to this guest."""
    guest = _guest(db, guest_id, _me)
    profile = dict(guest.profile or {})
    note = payload.note.strip()[:1500]
    if note:
        profile["ai_note"] = note
    else:
        profile.pop("ai_note", None)
    guest.profile = profile
    db.commit()
    return guest_detail(guest_id, db, _me)


@router.delete("/guests/{guest_id}/ai-memory")
def clear_ai_memory(guest_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    """Forget the running notes the agent wrote about this guest (it starts them again from the next message)."""
    guest = _guest(db, guest_id, _me)
    for contact in guest.contacts:
        state = dict(contact.bot_state or {})
        if state.pop("memory", None) is not None:
            state.pop("last_intent", None)
            contact.bot_state = state
    db.commit()
    return guest_detail(guest_id, db, _me)


class MergeIn(BaseModel):
    source_id: int


@router.post("/guests/{guest_id}/merge")
def merge_guests(guest_id: int, payload: MergeIn, db: Session = Depends(get_db),
                 _me: models.User = Depends(require_perm("social.view"))):
    """Fold another profile of the same guest into this one: conversations, messages and leads move over, empty
    details are filled in; the other profile disappears."""
    if guest_id == payload.source_id:
        raise HTTPException(status_code=400, detail="একই প্রোফাইল নিজের সঙ্গে মার্জ করা যায় না")
    # both profiles must be ones this person may open: otherwise someone else's guest (and all their messages)
    # could be pulled into a profile they can see
    target, source = _guest(db, guest_id, _me), _guest(db, payload.source_id, _me)
    social_guests.merge(db, target, source)
    target = _guest(db, guest_id)
    for contact in target.contacts:
        contact.name, contact.phone = target.name or contact.name, target.phone or contact.phone
    db.commit()
    social_bot._publish(0)
    return guest_detail(guest_id, db, _me)


@router.get("/counts")
def tab_counts(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    """The numbers on the Social Inbox tabs: what is new (only what this person may see)."""
    from .. import social_access

    start = datetime.combine(bd_now().date(), dtime.min)
    unread_q = (db.query(func.count(models.SocialMessage.id))
                .join(models.SocialContact, models.SocialContact.id == models.SocialMessage.contact_id)
                .filter(models.SocialMessage.direction == "in", models.SocialMessage.read_at.is_(None),
                        models.SocialContact.blocked_at.is_(None), ~models.SocialContact.external_id.like("aitest-%")))
    visible = social_access.visible_clause(db, _me)
    if visible is not None:
        unread_q = unread_q.filter(visible)
    unread = unread_q.scalar() or 0
    comments = (db.query(func.count(models.SocialPostComment.id)).filter(models.SocialPostComment.status == "new").scalar() or 0
                ) if social_access.can(db, _me, "social.comments") else 0
    # পোস্ট tab: how many posts have comments waiting for an answer
    posts = (db.query(func.count(func.distinct(models.SocialPostComment.post_id)))
             .filter(models.SocialPostComment.status == "new").scalar() or 0) if comments else 0
    leads = (db.query(func.count(models.SocialLead.id)).filter(models.SocialLead.lead_date == rules.today()).scalar() or 0
             ) if social_access.can(db, _me, "social.leads") else 0
    guests = db.query(func.count(models.SocialGuest.id)).filter(models.SocialGuest.created_at >= start).scalar() or 0
    # জানানোর তালিকা: guests still waiting to be told (only those this person may see)
    notify_q = (db.query(func.count(models.NotifyRequest.id))
                .join(models.SocialContact, models.SocialContact.id == models.NotifyRequest.contact_id)
                .filter(models.NotifyRequest.status == "waiting"))
    if visible is not None:
        notify_q = notify_q.filter(visible)
    notify = notify_q.scalar() or 0
    blocked_q = db.query(func.count(models.SocialContact.id)).filter(models.SocialContact.blocked_at.isnot(None))
    if visible is not None:
        blocked_q = blocked_q.filter(visible)
    return {"blocked": blocked_q.scalar() or 0, "inbox": unread, "comments": comments, "posts": posts, "leads": leads, "guests_today": guests, "notify": notify,
            "duplicates": len(social_guests.duplicate_ids(db))}


# ── assignment: who looks after this guest ───────────────────────────────

ROLE_LABELS = {"admin": "এডমিন", "communicator": "কমিউনিকেটর", "executive": "এক্সিকিউটিভ", "user": "ইউজার", "users": "ইউজার"}


def _role_label(user: models.User) -> str:
    if user.is_super_admin:
        return "সুপার এডমিন"
    return ROLE_LABELS.get((user.role or "").lower(), user.role or "ইউজার")


def _contact(db: Session, contact_id: int, me: Optional[models.User] = None) -> models.SocialContact:
    contact = db.query(models.SocialContact).filter(models.SocialContact.id == contact_id).first()
    if contact is None:
        raise HTTPException(status_code=404, detail="কন্টাক্ট পাওয়া যায়নি")
    return social_access.check_contact(db, me, contact)


def _assignment(db: Session, contact: models.SocialContact) -> dict[str, Any]:
    guest = social_guests.ensure_guest(db, contact)
    # the same person in the Task section (found by mobile number / e-mail): who has their task, and their stage
    phone, email = guest.phone or contact.phone or "", guest.email or ""
    customer = lead_routing.find_guest(db, phone, email) if (phone or email) else None
    task_info = None
    if customer is not None:
        task = (db.query(models.Task).filter(models.Task.customer_id == customer.id)
                .order_by(models.Task.created_at.desc(), models.Task.id.desc()).first())
        assignee = db.get(models.User, task.assigned_to) if task and task.assigned_to else None
        task_info = {
            "customer_id": customer.id, "customer_name": customer.full_name or "", "stage": customer.stage or "",
            "task_id": task.id if task else None, "task_title": task.title if task else "",
            "task_status": task.status if task else "", "task_created_at": task.created_at if task else None,
            "assigned_to": assignee.id if assignee else None, "assigned_name": (assignee.name or assignee.username) if assignee else "",
            "assigned_role": _role_label(assignee) if assignee else "",
        }
    return {
        "guest_id": guest.id,
        "inbox": {
            "assigned_to": guest.assigned_to, "assigned_name": (guest.assignee.name or guest.assignee.username) if guest.assignee else "",
            "assigned_role": _role_label(guest.assignee) if guest.assignee else "",
            "assigned_by": (guest.assigner.name or guest.assigner.username) if guest.assigner else "", "assigned_at": guest.assigned_at,
        },
        "task": task_info,
    }


@router.get("/contacts/{contact_id}/assignment")
def get_assignment(contact_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    """Who looks after this guest: the staff member an admin assigned in the inbox, and — if the guest is already in
    the Task section — who has their task and the guest's last stage there."""
    contact = _contact(db, contact_id, _me)
    out = _assignment(db, contact)
    filled = social_guests.fill_from_chat(db, contact)  # opening the chat puts a missing number / name in place
    db.commit()
    if filled:
        social_bot._publish(contact.id)
    return out


@router.get("/assignable-users")
def assignable_users(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.assign"))):
    """Everyone an admin can assign a guest to: Super Admins, admins, communicators and users."""
    users = (db.query(models.User).filter(models.User.is_active.is_(True), models.User.deleted_at.is_(None))
             .order_by(models.User.name).all())
    return [{"id": u.id, "name": u.name or u.username or "", "username": u.username or "", "role": _role_label(u)} for u in users]


class AssignIn(BaseModel):
    user_id: Optional[str] = None  # None = no one


@router.put("/contacts/{contact_id}/assign")
def assign_guest(contact_id: int, payload: AssignIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.assign"))):
    """Whoever has `social.assign` (admins by default): give this guest (all their platforms) to a staff member,
    who is notified. From then on the guest's leads go straight to them as a task (see create_lead_task)."""
    from .notifications import notify

    contact = _contact(db, contact_id, me)  # never another group's guest
    guest = social_guests.ensure_guest(db, contact)
    if payload.user_id:
        user = db.query(models.User).filter(models.User.id == payload.user_id, models.User.is_active.is_(True),
                                            models.User.deleted_at.is_(None)).first()
        if user is None:
            raise HTTPException(status_code=404, detail="এই ব্যবহারকারী পাওয়া যায়নি বা নিষ্ক্রিয়")
        guest.assigned_to, guest.assigned_by, guest.assigned_at = user.id, me.id, bd_now()
        guest.is_global = False  # assigned: only the assignee and their group's admin (Super Admin can switch it on)
        if user.id != me.id:
            notify(db, user.id, f'সোশ্যাল ইনবক্সের অতিথি "{guest.name or contact.profile_name or contact.phone}" আপনাকে দেওয়া হয়েছে',
                   "social_assigned", f"/admin/social?tab=inbox&c={contact.id}")
    else:
        guest.assigned_to = guest.assigned_by = guest.assigned_at = None
        guest.is_global = True  # nobody looks after them: open to every group again (as before)
    db.commit()
    social_bot._publish(contact.id)
    return _assignment(db, contact)
