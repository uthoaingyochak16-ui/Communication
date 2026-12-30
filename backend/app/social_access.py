"""Social Inbox: who may see / do what, and who is told about new messages and comments.

Access (role permissions, see permissions.PERMISSIONS → "সোশ্যাল ইনবক্স"):
* social.view       – the Social Inbox page at all
* social.view_all   – every conversation; without it only the guests assigned to this person and the guests nobody
                      has been assigned to yet
* social.reply / social.pin / social.comments / social.leads / social.assign / social.export_chats /
  social.export_all / social.notify – the single actions

Notifications (bell + popup + Web Push, one per conversation that is refreshed while it stays unread — like chat):
* a guest's new message → the staff member the guest is assigned to; a guest nobody is assigned to → everyone with
  `social.notify`
* a new post comment → everyone with `social.notify` (and `social.comments`)
"""
from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from . import models
from .models import bd_now
from .permissions import has_perm, users_with_perm

logger = logging.getLogger(__name__)


# ── access ───────────────────────────────────────────────────────────────


def can(db: Session, me: Optional[models.User], perm: str) -> bool:
    return bool(me) and has_perm(db, me, perm)


def require(db: Session, me: models.User, perm: str, message: str = "এই কাজের অনুমতি আপনার নেই") -> None:
    if not can(db, me, perm):
        raise HTTPException(status_code=403, detail=message)


def _full_groups(db: Session, me: models.User) -> Optional[set[str]]:
    """Groups in which this person sees every guest ("social.view_all" from their role IN that group).
    None = everything (Super Admin, built-in admin, temporary whole-database access)."""
    from .permissions import active_grants, is_legacy_admin, managed_group_ids

    if me.is_super_admin or is_legacy_admin(me):
        return None
    if not has_perm(db, me, "social.view_all"):
        return set()
    groups = set(managed_group_ids(db, me, "social.view_all") or set())
    for grant in active_grants(db, me.id):
        if grant.group_id is None:
            return None
        groups.add(grant.group_id)
    return groups


def sees_all(db: Session, me: Optional[models.User]) -> bool:
    """Every guest of every group: Super Admin only (and the built-in admin / a whole-database grant)."""
    return bool(me) and _full_groups(db, me) is None


def allowed_assignees(db: Session, me: models.User) -> Optional[set[str]]:
    """Whose guests this person may see besides the unassigned (global) ones: themself, plus — for a group
    admin — every member of the group(s) they are admin in. None = everyone's."""
    groups = _full_groups(db, me)
    if groups is None:
        return None
    ids = {me.id}
    if groups:
        ids |= {uid for (uid,) in db.query(models.GroupMember.user_id)
                .filter(models.GroupMember.group_id.in_(sorted(groups))).all()}
    return ids


def only_assigned(me: Optional[models.User]) -> bool:
    """Meta's App Review account: only the guests assigned to it — never a global or unassigned one."""
    from .auth import is_reviewer

    return me is not None and is_reviewer(me)


def guest_visible_clause(db: Session, me: models.User):
    """A filter on SocialGuest: the guests this person may work with (None = all).
    A guest with the "Global" switch on (SocialGuest.is_global) is everyone's; any other guest only the assignee's,
    their group admin's and the Super Admin's — never another group's."""
    if only_assigned(me):
        return models.SocialGuest.assigned_to == me.id
    ids = allowed_assignees(db, me)
    if ids is None:
        return None
    return or_(models.SocialGuest.is_global.is_(True), models.SocialGuest.assigned_to.in_(sorted(ids)))


def is_any_group_admin(db: Session, me: Optional[models.User]) -> bool:
    """User's rule: the admin of ANY group may OPEN every social guest profile — read only (no edit, no chat /
    leads / AI notes). "Admin" = sees all guests of at least one of their groups (social.view_all there)."""
    if me is None:
        return False
    groups = _full_groups(db, me)
    return groups is None or bool(groups)


def guest_profile_clause(db: Session, me: models.User):
    """The guest PROFILE list (অতিথি প্রোফাইল): every guest for a group admin (another group's read only),
    else guest_visible_clause. None = no filter."""
    if is_any_group_admin(db, me):
        return None
    return guest_visible_clause(db, me)


def guest_access(db: Session, me: models.User, guest: models.SocialGuest) -> Optional[str]:
    """"full" (may edit, see chats / leads), "view" (another group's admin: read only) or None."""
    if _guest_ok(db, me, guest):
        return "full"
    return "view" if is_any_group_admin(db, me) else None


def visible_clause(db: Session, me: models.User):
    """A filter on SocialContact: the conversations this person may open (None = all)."""
    guests = guest_visible_clause(db, me)
    if guests is None:
        return None
    visible = db.query(models.SocialGuest.id).filter(guests)
    if only_assigned(me):
        return models.SocialContact.guest_id.in_(visible)
    return or_(models.SocialContact.guest_id.is_(None), models.SocialContact.guest_id.in_(visible))


def _assignee_ok(db: Session, me: models.User, assigned: Optional[str], is_global: bool = False) -> bool:
    if only_assigned(me):
        return assigned == me.id
    if is_global:
        return True
    ids = allowed_assignees(db, me)
    return ids is None or (bool(assigned) and assigned in ids)


def _guest_ok(db: Session, me: models.User, guest: models.SocialGuest) -> bool:
    return _assignee_ok(db, me, guest.assigned_to, guest.is_global is not False)


def check_contact(db: Session, me: Optional[models.User], contact: models.SocialContact) -> models.SocialContact:
    """404 (not 403: the conversation's existence is not revealed) when it belongs to someone else."""
    if me is None or (not contact.guest_id and not only_assigned(me)):
        return contact
    row = db.query(models.SocialGuest.assigned_to, models.SocialGuest.is_global).filter(
        models.SocialGuest.id == contact.guest_id).first()
    if (row is None and only_assigned(me)) or (
            row is not None and not _assignee_ok(db, me, row[0], row[1] is not False)):
        raise HTTPException(status_code=404, detail="কন্টাক্ট পাওয়া যায়নি")
    return contact


def check_guest(db: Session, me: Optional[models.User], guest: models.SocialGuest) -> models.SocialGuest:
    """404 when the guest profile is looked after by someone else (same rule as check_contact)."""
    if me is None or _guest_ok(db, me, guest):
        return guest
    raise HTTPException(status_code=404, detail="অতিথির প্রোফাইল পাওয়া যায়নি")


# ── leads (the "অতিথি লিড" list) ──────────────────────────────────────────


def lead_visible_clause(db: Session, me: models.User):
    """A filter on SocialLead (None = all).
    * Super Admin: every lead
    * group admin: leads of their own guests, of their group members' guests, and global ones (guest not assigned)
    * communicator: ONLY the leads of the guests assigned to them — not the global ones, not anyone else's"""
    groups = _full_groups(db, me)
    if groups is None:
        return None
    if not groups:
        mine = db.query(models.SocialGuest.id).filter(models.SocialGuest.assigned_to == me.id)
        return models.SocialLead.guest_id.in_(mine)
    visible = db.query(models.SocialGuest.id).filter(guest_visible_clause(db, me))
    return or_(models.SocialLead.guest_id.is_(None), models.SocialLead.guest_id.in_(visible))


def lead_list_clause(db: Session, me: models.User):
    """The Social Inbox lead LIST (অতিথি লিড): the same rule as everywhere (lead_visible_clause) — communicator: ONLY
    the leads of the guests assigned to them; group admin: their group's + global; Super Admin: all — plus every lead
    the person entered themself (so they can open, edit and send it). None = no filter."""
    visible = lead_visible_clause(db, me)
    if visible is None:
        return None
    return or_(visible, models.SocialLead.created_by == me.id)


def check_lead_listed(db: Session, me: Optional[models.User], lead: models.SocialLead) -> models.SocialLead:
    """404 when the lead is not in this person's lead list (lead_list_clause)."""
    if me is None:
        return lead
    clause = lead_list_clause(db, me)
    if clause is not None and not db.query(models.SocialLead.id).filter(
            models.SocialLead.id == lead.id, clause).first():
        raise HTTPException(status_code=404, detail="লিড পাওয়া যায়নি")
    return lead


def may_change_lead(db: Session, me: models.User, lead: models.SocialLead) -> bool:
    """Edit a lead / send it to the task list: the person who entered it, a Super Admin or an admin (social.manage)."""
    from .permissions import is_legacy_admin

    if me.is_super_admin or is_legacy_admin(me) or lead.created_by == me.id:
        return True
    if not has_perm(db, me, "social.manage"):
        return False
    # an admin: only the leads of the group(s) they manage (+ global) — the old per-group admin rule
    clause = lead_visible_clause(db, me)
    return clause is None or db.query(models.SocialLead.id).filter(models.SocialLead.id == lead.id, clause).first() is not None


def check_lead(db: Session, me: Optional[models.User], lead: models.SocialLead) -> models.SocialLead:
    """404 when the lead is not in this person's lead list (same rule as lead_visible_clause)."""
    if me is None:
        return lead
    clause = lead_visible_clause(db, me)
    if clause is not None and not db.query(models.SocialLead.id).filter(
            models.SocialLead.id == lead.id, clause).first():
        raise HTTPException(status_code=404, detail="লিড পাওয়া যায়নি")
    return lead


# ── notifications ────────────────────────────────────────────────────────

_PERM_CACHE: dict[str, tuple[float, list[str]]] = {}
_PERM_TTL = 60.0  # seconds: role changes reach notifications within a minute


def _ids_with(db: Session, perm: str) -> list[str]:
    hit = _PERM_CACHE.get(perm)
    if hit and time.monotonic() - hit[0] < _PERM_TTL:
        return hit[1]
    ids = [u.id for u in users_with_perm(db, perm)]
    _PERM_CACHE[perm] = (time.monotonic(), ids)
    return ids


def _upsert(db: Session, user_id: str, kind: str, url: str, text: str) -> None:
    """One unread notification per place: a new message refreshes it (its new time makes it pop up again)."""
    from . import web_push

    existing = (db.query(models.Notification)
                .filter(models.Notification.user_id == user_id, models.Notification.type == kind,
                        models.Notification.target_url == url, models.Notification.is_read.is_(False))
                .first())
    if existing is not None:
        existing.message = text
        existing.created_at = bd_now()
    else:
        db.add(models.Notification(user_id=user_id, message=text, type=kind, target_url=url))
    web_push.queue(db, user_id, text, url, kind)


def _preview(text: str, limit: int = 70) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


NOTIFY_SOCIAL = False  # the team decided: no bell / push for Social Inbox messages and comments


def notify_inbound(db: Session, contact: models.SocialContact, message: models.SocialMessage) -> None:
    """A guest wrote: tell whoever looks after them. The caller commits. (Off: NOTIFY_SOCIAL.)"""
    if not NOTIFY_SOCIAL:
        return
    try:
        from . import social_channels

        guest = db.get(models.SocialGuest, contact.guest_id) if contact.guest_id else None
        if guest is not None and guest.assigned_to:
            recipients = [guest.assigned_to]
        else:
            recipients = _ids_with(db, "social.notify")
        if not recipients:
            return
        name = (guest.name if guest else "") or contact.name or (contact.profile_name or "").lstrip("@") or contact.phone or "অতিথি"
        url = f"/admin/social?tab=inbox&c={contact.id}"
        unread = (db.query(models.SocialMessage.id)
                  .filter(models.SocialMessage.contact_id == contact.id, models.SocialMessage.direction == "in",
                          models.SocialMessage.read_at.is_(None)).count())
        platform = social_channels.label_for(contact.channel)
        body = _preview(message.body or "") or "📎 ফাইল"
        text = (f"{name} ({platform}): {body}" if unread <= 1
                else f"{name} ({platform}): {unread}টি নতুন মেসেজ — শেষটি: {body}")
        for user_id in dict.fromkeys(recipients):
            _upsert(db, user_id, "social_message", url, text)
    except Exception:  # noqa: BLE001 - a notification must never lose the guest's message
        logger.exception("social message notification failed for contact %s", contact.id)


def mark_seen(db: Session, contact_id: int) -> None:
    """The conversation was read: its message notifications are done for everyone."""
    db.query(models.Notification).filter(
        models.Notification.type == "social_message",
        models.Notification.target_url == f"/admin/social?tab=inbox&c={contact_id}",
        models.Notification.is_read.is_(False),
    ).update({"is_read": True}, synchronize_session=False)


def notify_comment(db: Session, comment: models.SocialPostComment) -> None:
    """A new comment on a post: tell the people who look after comments. The caller commits. (Off: NOTIFY_SOCIAL.)"""
    if not NOTIFY_SOCIAL:
        return
    try:
        recipients = [uid for uid in _ids_with(db, "social.notify") if uid in set(_ids_with(db, "social.comments"))]
        if not recipients:
            return
        new = db.query(models.SocialPostComment.id).filter(models.SocialPostComment.status == "new").count()
        who = comment.from_name or "কেউ"
        platform = "Instagram" if comment.platform == "instagram" else "Facebook"
        body = _preview(comment.message or "")
        text = (f"{who} ({platform} কমেন্ট): {body}" if new <= 1
                else f"{who} ({platform} কমেন্ট): {body} — মোট {new}টি নতুন কমেন্ট")
        for user_id in recipients:
            _upsert(db, user_id, "social_comment", "/admin/social?tab=comments", text)
    except Exception:  # noqa: BLE001
        logger.exception("social comment notification failed for comment %s", comment.id)



AI_ERROR = "AI কাজ করছে না"


def notify_staff_call(db: Session, contact: models.SocialContact, question: str, why: str) -> None:
    """A complaint, an emergency or an AI error: tell everyone with social.notify (the caller commits). At most once an
    hour for the same reason and guest; an AI error is one for all guests, since it hits every chat at once."""
    who = contact.name or contact.profile_name or "একজন অতিথি"
    url = "/admin/social?tab=inbox" if why == AI_ERROR else f"/admin/social?c={contact.id}"
    for user_id in _ids_with(db, "social.notify"):
        recent = db.query(models.Notification.id).filter(
            models.Notification.user_id == user_id, models.Notification.type == "social_staff_call",
            models.Notification.target_url == url, models.Notification.message.startswith(why),
            models.Notification.created_at >= bd_now() - timedelta(hours=1)).first()
        if recent is None:
            _upsert(db, user_id, "social_staff_call", url, f"{why}: {who} — {_preview(question or '')}")
