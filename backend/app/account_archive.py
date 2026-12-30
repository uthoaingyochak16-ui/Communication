"""Deleting an account archives it instead of erasing it.

The row stays, so every task, call, report, chat … stays linked to it with its
original creator and time. The contact details are moved aside (so the email /
username are free again) and the group roles are remembered. When an admin adds
a user with the same phone or email, that archived account is brought back
(never by a public signup, which proves nothing about who is asking): same id, so all the old data is theirs again, and the old group roles return.
Every step is written to the account's log (who did it, when).
"""
import uuid
from typing import Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from . import contact_keys, models
from .models import bd_now
from .permissions import NON_ASSIGNABLE_ROLE_KEYS, sync_legacy_role


def log(db: Session, user_id: str, action: str, actor: Optional[models.User], details: Optional[dict] = None) -> None:
    db.add(models.UserAccountLog(
        user_id=user_id, action=action,
        actor_id=actor.id if actor else None,
        actor_name=actor.name if actor else "",
        details=details or {},
    ))


def archive_user(db: Session, user: models.User, actor: models.User) -> dict:
    """Close the account but keep its data. Returns what was done (also logged)."""
    memberships = db.query(models.GroupMember).filter(models.GroupMember.user_id == user.id).all()
    groups = {g.id: g.name for g in db.query(models.Group).filter(
        models.Group.id.in_([m.group_id for m in memberships] or [""])).all()}
    roles = {r.id: r for r in db.query(models.Role).filter(
        models.Role.id.in_([m.role_id for m in memberships] or [""])).all()}
    saved_memberships = []
    for m in memberships:
        saved_memberships.append({
            "group_id": m.group_id, "group_name": groups.get(m.group_id, ""),
            "role_id": m.role_id, "role_key": roles[m.role_id].key if m.role_id in roles else "",
            "role_name": roles[m.role_id].name if m.role_id in roles else "",
            "added_by": m.added_by,
            "permissions": [p.permission for p in db.query(models.GroupMemberPermission).filter_by(
                group_id=m.group_id, user_id=user.id).all()],
            "project_permissions": [{"project_id": p.project_id, "permission": p.permission}
                                    for p in db.query(models.ProjectMemberPermission).filter_by(
                                        group_id=m.group_id, user_id=user.id).all()],
        })

    # unfinished work goes back to the pool so nobody's lead waits for a closed account;
    # finished work keeps its owner
    unassigned = db.query(models.Task).filter(
        models.Task.assigned_to == user.id, models.Task.status != "completed",
    ).update({models.Task.assigned_to: None}, synchronize_session=False)

    # leave the groups (the extras go with the membership)
    for m in memberships:
        db.query(models.ProjectMemberPermission).filter_by(group_id=m.group_id, user_id=user.id).delete(synchronize_session=False)
        db.delete(m)
    db.query(models.JoinRequest).filter(models.JoinRequest.user_id == user.id,
                                        models.JoinRequest.status == "pending").update(
        {models.JoinRequest.status: "cancelled"}, synchronize_session=False)
    db.query(models.PushSubscription).filter(models.PushSubscription.user_id == user.id).delete(synchronize_session=False)

    tag = uuid.uuid4().hex[:8]
    user.archive = {
        "name": user.name, "username": user.username, "email": user.email, "phone": user.phone,
        "role": user.role, "memberships": saved_memberships,
    }
    user.archived_phone_key = contact_keys.phone_key(user.phone) or None
    user.archived_email_key = contact_keys.email_key(user.email) or None
    # free the email / username for a new signup (they are unique)
    user.email = f"deleted-{tag}-{user.id}@deleted.invalid"
    user.username = f"deleted-{tag}-{user.id}"
    user.phone = ""
    user.is_active = False
    user.deleted_at = bd_now()
    user.deleted_by = actor.id
    summary = {
        "name": user.archive["name"], "email": user.archive["email"], "phone": user.archive["phone"],
        "groups": [{"group": m["group_name"], "role": m["role_name"]} for m in saved_memberships],
        "pending_tasks_unassigned": unassigned,
    }
    log(db, user.id, "deleted", actor, summary)
    return summary


def find_archived(db: Session, phone: str, email: str) -> Optional[models.User]:
    """The archived account a new signup belongs to: same phone or same email.
    One matching both wins; otherwise the most recently deleted one."""
    pk, ek = contact_keys.phone_key(phone), contact_keys.email_key(email)
    conds = ([models.User.archived_phone_key == pk] if pk else []) + ([models.User.archived_email_key == ek] if ek else [])
    if not conds:
        return None
    candidates = (db.query(models.User).filter(models.User.deleted_at.isnot(None), or_(*conds))
                  .order_by(models.User.deleted_at.desc()).all())
    if not candidates:
        return None
    both = [u for u in candidates if pk and ek and u.archived_phone_key == pk and u.archived_email_key == ek]
    return (both or candidates)[0]


def restore_user(db: Session, user: models.User, *, name: str, username: str, email: str, phone: str,
                 designation: str, center: str, password_hash: str, actor: Optional[models.User]) -> dict:
    """Bring an archived account back with the new signup's details and its old roles."""
    archive = user.archive or {}
    pk, ek = contact_keys.phone_key(phone), contact_keys.email_key(email)
    matched_by = [label for label, ok in (("phone", pk and pk == user.archived_phone_key),
                                          ("email", ek and ek == user.archived_email_key)) if ok]
    deleted_at = user.deleted_at
    user.name, user.username, user.email, user.phone = name, username, email, phone
    user.designation, user.center = designation, center
    user.password_hash = password_hash
    user.is_active = True
    user.deleted_at = user.deleted_by = None
    user.archived_phone_key = user.archived_email_key = None
    user.archive = None

    restored, skipped = [], []
    for m in archive.get("memberships", []):
        group = db.query(models.Group).filter(models.Group.id == m["group_id"], models.Group.is_active.is_(True)).first()
        role = db.query(models.Role).filter(models.Role.id == m["role_id"]).first()
        if group is None or role is None or role.key in NON_ASSIGNABLE_ROLE_KEYS:
            skipped.append({"group": m.get("group_name", ""), "role": m.get("role_name", ""),
                            "reason": "গ্রুপ নেই" if group is None else "রোল নেই"})
            continue
        if not db.query(models.GroupMember).filter_by(group_id=group.id, user_id=user.id).first():
            db.add(models.GroupMember(group_id=group.id, user_id=user.id, role_id=role.id, added_by=m.get("added_by")))
            db.flush()
            for permission in m.get("permissions", []):
                db.add(models.GroupMemberPermission(group_id=group.id, user_id=user.id, permission=permission))
            for item in m.get("project_permissions", []):
                if db.query(models.Project.id).filter(models.Project.id == item["project_id"]).first():
                    db.add(models.ProjectMemberPermission(group_id=group.id, user_id=user.id,
                                                          project_id=item["project_id"], permission=item["permission"]))
        restored.append({"group": group.name, "role": role.name})
    db.flush()
    sync_legacy_role(db, user)

    summary = {
        "matched_by": matched_by, "deleted_at": deleted_at.isoformat() if deleted_at else None,
        "previous": {"name": archive.get("name", ""), "email": archive.get("email", ""), "phone": archive.get("phone", "")},
        "groups_restored": restored, "groups_skipped": skipped,
        "via": "signup" if actor is None else "admin",
    }
    log(db, user.id, "restored", actor, summary)
    return summary
