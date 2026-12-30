from datetime import datetime

import os
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import get_current_user, verify_password
from ..database import get_db
from ..permissions import (
    NON_ASSIGNABLE_ROLE_KEYS,
    SUPER_ONLY_PERMISSIONS,
    SUPER_GRANTABLE_EXTRAS,
    ALL_PERMISSION_KEYS,
    has_group_perm,
    managed_group_ids,
    require_perm,
    require_super_admin,
    role_permission_set,
    sync_legacy_role,
)
from ..config import settings
from ..image_utils import remove_old_upload, save_image_pair, validate_image_upload
from .notifications import notify
from ..models import bd_now

router = APIRouter(prefix="/api/groups", tags=["groups"])

MANAGE = "group.manage_members"
APPROVE = "group.approve_requests"


# ── helpers ───────────────────────────────────────────────────────────────


def _get_group(db: Session, group_id: str) -> models.Group:
    group = db.query(models.Group).filter(models.Group.id == group_id).first()
    if group is None:
        raise HTTPException(status_code=404, detail="গ্রুপ পাওয়া যায়নি")
    return group


def _get_role(db: Session, role_id: str) -> models.Role:
    role = db.query(models.Role).filter(models.Role.id == role_id).first()
    if role is None:
        raise HTTPException(status_code=400, detail="রোল পাওয়া যায়নি")
    return role


def _require_group_perm(db: Session, actor: models.User, group_id: str, perm: str) -> None:
    if not has_group_perm(db, actor, group_id, perm):
        raise HTTPException(status_code=403, detail="এই গ্রুপে এই কাজের অনুমতি আপনার নেই")


def _check_assignable(db: Session, actor: models.User, role: models.Role) -> None:
    """Group admins may hand out ordinary roles. Only the Super Admin may appoint
    another group admin, or use a role carrying system-wide permissions."""
    if role.key in NON_ASSIGNABLE_ROLE_KEYS:
        raise HTTPException(status_code=400, detail="এই রোল গ্রুপে দেওয়া যায় না")
    if actor.is_super_admin:
        return
    perms = role_permission_set(db, role.id)
    if role.key == "super_admin" or perms & SUPER_ONLY_PERMISSIONS or MANAGE in perms:
        raise HTTPException(status_code=403, detail="এই রোল (এডমিন) শুধু সুপার এডমিন দিতে পারবেন")


def _managers_of(db: Session, group_id: str, perm: str) -> list[str]:
    ids: list[str] = []
    for member in db.query(models.GroupMember).filter(models.GroupMember.group_id == group_id).all():
        if perm in role_permission_set(db, member.role_id):
            ids.append(member.user_id)
    return ids


def _super_admin_ids(db: Session) -> list[str]:
    return [u.id for u in db.query(models.User).filter(models.User.is_super_admin.is_(True), models.User.is_active.is_(True)).all()]


def _creator_name(db: Session, group: models.Group) -> str:
    if not group.created_by:
        return ""
    creator = db.query(models.User).filter(models.User.id == group.created_by).first()
    return creator.name if creator else ""


def _prefetch_groups(db: Session, groups: list, viewer: models.User) -> dict:
    """Everything the group cards need, for ALL groups in a handful of queries
    (the list used to run ~5 queries per group)."""
    from sqlalchemy.orm import joinedload

    ids = [g.id for g in groups]
    if not ids:
        return {"members": {}, "mine": {}, "pending": {}, "creators": {}, "role_perms": {}}
    members: dict = {}
    for m in (db.query(models.GroupMember).options(joinedload(models.GroupMember.user), joinedload(models.GroupMember.role))
              .filter(models.GroupMember.group_id.in_(ids)).all()):
        members.setdefault(m.group_id, []).append(m)
    mine: dict = {}
    for r in (db.query(models.JoinRequest).filter(models.JoinRequest.group_id.in_(ids), models.JoinRequest.user_id == viewer.id)
              .order_by(models.JoinRequest.created_at.asc()).all()):
        mine[r.group_id] = r  # the latest wins
    pending = dict(
        db.query(models.JoinRequest.group_id, func.count(models.JoinRequest.id))
        .filter(models.JoinRequest.group_id.in_(ids), models.JoinRequest.status == "pending")
        .group_by(models.JoinRequest.group_id).all()
    )
    creator_ids = {g.created_by for g in groups if g.created_by}
    creators = {u.id: u.name for u in db.query(models.User).filter(models.User.id.in_(creator_ids)).all()} if creator_ids else {}
    return {"members": members, "mine": mine, "pending": pending, "creators": creators, "role_perms": {}}


def _serialize_group(db: Session, group: models.Group, viewer: models.User, managed: set | None,
                     pre: dict | None = None) -> schemas.GroupOut:
    pre = pre if pre is not None else _prefetch_groups(db, [group], viewer)
    members = pre["members"].get(group.id, [])
    admin_names, admin_people, my_role_key = [], [], None
    for m in members:
        role = m.role
        if role is not None and role.id not in pre["role_perms"]:
            pre["role_perms"][role.id] = role_permission_set(db, role.id)
        if role and MANAGE in pre["role_perms"][role.id] and m.user:
            admin_names.append(m.user.name)
            admin_people.append({"id": m.user.id, "name": m.user.name, "profile_image_url": m.user.profile_image_url or ""})
        if m.user_id == viewer.id and role:
            my_role_key = role.key
    my_request = pre["mine"].get(group.id)
    can_manage = managed is None or group.id in managed
    pending = int(pre["pending"].get(group.id, 0) or 0) if can_manage else 0
    return schemas.GroupOut(
        id=group.id,
        name=group.name,
        description=group.description or "",
        image_url=group.image_url or "",
        image_original_url=group.image_original_url or "",
        is_active=bool(group.is_active),
        member_count=len(members),
        admins=admin_names,
        admin_people=admin_people,
        created_by_name=pre["creators"].get(group.created_by, "") if group.created_by else "",
        extra_fields=[f for f in (group.extra_fields or []) if isinstance(f, dict) and f.get("label")],
        my_role_key=my_role_key,
        my_request_status=my_request.status if my_request else None,
        can_manage=can_manage,
        pending_requests=pending,
        created_at=group.created_at,
    )


def _serialize_request(req: models.JoinRequest) -> schemas.JoinRequestOut:
    return schemas.JoinRequestOut(
        id=req.id,
        group_id=req.group_id,
        group_name=req.group.name if req.group else "",
        user_id=req.user_id,
        user_name=req.user.name if req.user else "",
        user_username=req.user.username if req.user else "",
        user_designation=req.user.designation if req.user else "",
        profile_image_url=(req.user.profile_image_url if req.user else "") or "",
        message=req.message or "",
        status=req.status,
        created_at=req.created_at,
        decided_at=req.decided_at,
    )


def _serialize_member(m: models.GroupMember) -> schemas.GroupMemberOut:
    return schemas.GroupMemberOut(
        user_id=m.user_id,
        name=m.user.name if m.user else "",
        username=m.user.username if m.user else "",
        designation=(m.user.designation if m.user else "") or "",
        profile_image_url=(m.user.profile_image_url if m.user else "") or "",
        role_id=m.role_id,
        role_key=m.role.key if m.role else "",
        role_name=m.role.name if m.role else "",
        extra_permissions=sorted(row.permission for row in m.extra_permissions),
        joined_at=m.created_at,
    )


def _add_membership(db: Session, group: models.Group, user: models.User, role: models.Role, actor: models.User) -> models.GroupMember:
    membership = models.GroupMember(group_id=group.id, user_id=user.id, role_id=role.id, added_by=actor.id)
    db.add(membership)
    db.flush()  # session has autoflush off; sync_legacy_role must see this row
    sync_legacy_role(db, user)
    notify(
        db,
        user.id,
        f"আপনাকে “{group.name}” গ্রুপে {role.name} হিসেবে যুক্ত করা হয়েছে। নতুন সুবিধাগুলো চালু হয়েছে।",
        "group_joined",
        "/admin",
    )
    return membership


# ── group CRUD (Super Admin) ──────────────────────────────────────────────


@router.get("", response_model=list[schemas.GroupOut])
def list_groups(
    db: Session = Depends(get_db),
    user: models.User = Depends(require_perm("groups.view")),
):
    query = db.query(models.Group)
    if not user.is_super_admin:
        query = query.filter(models.Group.is_active.is_(True))
    managed = managed_group_ids(db, user, MANAGE)
    groups = query.order_by(models.Group.name).all()
    pre = _prefetch_groups(db, groups, user)
    return [_serialize_group(db, g, user, managed, pre) for g in groups]


@router.post("", response_model=schemas.GroupOut)
def create_group(payload: schemas.GroupIn, db: Session = Depends(get_db), su: models.User = Depends(require_super_admin)):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="গ্রুপের নাম দিন")
    if db.query(models.Group).filter(func.lower(models.Group.name) == name.lower()).first():
        raise HTTPException(status_code=400, detail="এই নামে গ্রুপ আগে থেকেই আছে")
    group = models.Group(name=name, description=payload.description.strip(), created_by=su.id)
    db.add(group)
    db.commit()
    db.refresh(group)
    return _serialize_group(db, group, su, None)


@router.patch("/{group_id}", response_model=schemas.GroupOut)
def update_group(
    group_id: str,
    payload: schemas.GroupUpdate,
    db: Session = Depends(get_db),
    su: models.User = Depends(require_super_admin),
):
    group = _get_group(db, group_id)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data:
        name = (data["name"] or "").strip()
        if not name:
            raise HTTPException(status_code=400, detail="গ্রুপের নাম দিন")
        clash = db.query(models.Group).filter(func.lower(models.Group.name) == name.lower(), models.Group.id != group_id).first()
        if clash:
            raise HTTPException(status_code=400, detail="এই নামে গ্রুপ আগে থেকেই আছে")
        group.name = name
    if "description" in data:
        group.description = (data["description"] or "").strip()
    if "is_active" in data:
        group.is_active = bool(data["is_active"])
    db.commit()
    db.refresh(group)
    return _serialize_group(db, group, su, None)


@router.post("/{group_id}/image", response_model=schemas.GroupOut)
async def upload_group_image(
    group_id: str,
    file: UploadFile = File(...),
    original: UploadFile | None = File(None),
    db: Session = Depends(get_db),
    actor: models.User = Depends(get_current_user),
):
    group = _get_group(db, group_id)
    _require_group_perm(db, actor, group_id, MANAGE)
    prefix = f"group_{group.id}"
    url, original_url = await save_image_pair(file, original, prefix, settings.upload_dir)
    old = [group.image_url, group.image_original_url]
    group.image_url = url
    group.image_original_url = original_url
    db.commit()
    db.refresh(group)
    keep = {os.path.join(settings.upload_dir, os.path.basename(x)) for x in (url, original_url) if x}
    for item in old:
        remove_old_upload(settings.upload_dir, item, prefix + "_", keep)
    return _serialize_group(db, group, actor, managed_group_ids(db, actor, MANAGE))


class GroupDeleteConfirm(BaseModel):
    password: str = Field(min_length=1, max_length=200)


@router.post("/{group_id}/delete")
def delete_group(
    group_id: str,
    payload: GroupDeleteConfirm,
    db: Session = Depends(get_db),
    su: models.User = Depends(require_super_admin),
):
    """Permanently delete a group (memberships, join requests, group chat).
    The Super Admin must re-enter their own account password."""
    if not su.password_hash or not verify_password(payload.password, su.password_hash):
        raise HTTPException(status_code=403, detail="পাসওয়ার্ড সঠিক নয় — গ্রুপ মুছে ফেলা হয়নি")
    group = _get_group(db, group_id)
    member_ids = [m.user_id for m in group.members]
    db.delete(group)
    db.flush()
    for user in db.query(models.User).filter(models.User.id.in_(member_ids)).all() if member_ids else []:
        sync_legacy_role(db, user)
    db.commit()
    return {"ok": True}


# ── join requests (declared before /{group_id}/... routes) ────────────────


@router.get("/join-requests/mine", response_model=list[schemas.JoinRequestOut])
def my_join_requests(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    rows = (
        db.query(models.JoinRequest)
        .filter(models.JoinRequest.user_id == user.id)
        .order_by(models.JoinRequest.created_at.desc())
        .all()
    )
    return [_serialize_request(r) for r in rows]


@router.get("/join-requests/pending", response_model=list[schemas.JoinRequestOut])
def pending_join_requests(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Inbox: pending requests for every group the caller may approve."""
    managed = managed_group_ids(db, user, APPROVE)
    query = db.query(models.JoinRequest).filter(models.JoinRequest.status == "pending")
    if managed is not None:
        if not managed:
            return []
        query = query.filter(models.JoinRequest.group_id.in_(managed))
    return [_serialize_request(r) for r in query.order_by(models.JoinRequest.created_at).all()]


def _get_request(db: Session, req_id: int) -> models.JoinRequest:
    req = db.query(models.JoinRequest).filter(models.JoinRequest.id == req_id).first()
    if req is None:
        raise HTTPException(status_code=404, detail="অনুরোধ পাওয়া যায়নি")
    return req


@router.post("/join-requests/{req_id}/approve", response_model=schemas.JoinRequestOut)
def approve_join_request(
    req_id: int,
    payload: schemas.JoinRequestApprove,
    db: Session = Depends(get_db),
    actor: models.User = Depends(get_current_user),
):
    req = _get_request(db, req_id)
    _require_group_perm(db, actor, req.group_id, APPROVE)
    if req.status != "pending":
        raise HTTPException(status_code=400, detail="এই অনুরোধ আগেই নিষ্পত্তি হয়েছে")
    role = _get_role(db, payload.role_id)
    _check_assignable(db, actor, role)
    group = _get_group(db, req.group_id)
    user = db.query(models.User).filter(models.User.id == req.user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="ইউজার পাওয়া যায়নি")
    already = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == group.id, models.GroupMember.user_id == user.id
    ).first()
    if not already:
        _add_membership(db, group, user, role, actor)
    req.status = "approved"
    req.decided_by = actor.id
    req.decided_at = bd_now()
    db.commit()
    db.refresh(req)
    return _serialize_request(req)


@router.post("/join-requests/{req_id}/reject", response_model=schemas.JoinRequestOut)
def reject_join_request(req_id: int, db: Session = Depends(get_db), actor: models.User = Depends(get_current_user)):
    req = _get_request(db, req_id)
    _require_group_perm(db, actor, req.group_id, APPROVE)
    if req.status != "pending":
        raise HTTPException(status_code=400, detail="এই অনুরোধ আগেই নিষ্পত্তি হয়েছে")
    req.status = "rejected"
    req.decided_by = actor.id
    req.decided_at = bd_now()
    notify(db, req.user_id, f"“{req.group.name}” গ্রুপে যোগদানের অনুরোধ গ্রহণ করা হয়নি।", "join_rejected", "/admin/directory")
    db.commit()
    db.refresh(req)
    return _serialize_request(req)


@router.post("/join-requests/{req_id}/cancel", response_model=schemas.JoinRequestOut)
def cancel_join_request(req_id: int, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    req = _get_request(db, req_id)
    if req.user_id != user.id:
        raise HTTPException(status_code=403, detail="এটি আপনার অনুরোধ নয়")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail="এই অনুরোধ আর বাতিল করা যাবে না")
    req.status = "cancelled"
    req.decided_at = bd_now()
    db.commit()
    db.refresh(req)
    return _serialize_request(req)


# ── members ───────────────────────────────────────────────────────────────


@router.get("/{group_id}/members", response_model=list[schemas.GroupMemberOut])
def list_members(group_id: str, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    _get_group(db, group_id)
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == group_id, models.GroupMember.user_id == user.id
    ).first()
    if not user.is_super_admin and not is_member:
        raise HTTPException(status_code=403, detail="শুধু গ্রুপের সদস্যরা সদস্য তালিকা দেখতে পারবেন")
    rows = db.query(models.GroupMember).filter(models.GroupMember.group_id == group_id).all()
    rows.sort(key=lambda m: ((m.user.name if m.user else "").lower()))
    return [_serialize_member(m) for m in rows]


@router.post("/{group_id}/members", response_model=schemas.GroupMemberOut)
def add_member(
    group_id: str,
    payload: schemas.MemberAdd,
    db: Session = Depends(get_db),
    actor: models.User = Depends(get_current_user),
):
    group = _get_group(db, group_id)
    _require_group_perm(db, actor, group_id, MANAGE)
    if not group.is_active:
        raise HTTPException(status_code=400, detail="নিষ্ক্রিয় গ্রুপে সদস্য যোগ করা যাবে না")
    user = db.query(models.User).filter(models.User.id == payload.user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="ইউজার পাওয়া যায়নি")
    if not user.is_active:
        raise HTTPException(status_code=400, detail="নিষ্ক্রিয় ইউজারকে গ্রুপে যোগ করা যাবে না। আগে অ্যাকাউন্ট সক্রিয় করুন।")
    role = _get_role(db, payload.role_id)
    _check_assignable(db, actor, role)
    if db.query(models.GroupMember).filter(
        models.GroupMember.group_id == group_id, models.GroupMember.user_id == user.id
    ).first():
        raise HTTPException(status_code=409, detail="ইউজার আগে থেকেই এই গ্রুপের সদস্য। রোল বদলাতে সম্পাদনা করুন।")
    membership = _add_membership(db, group, user, role, actor)
    for req in db.query(models.JoinRequest).filter(
        models.JoinRequest.group_id == group_id,
        models.JoinRequest.user_id == user.id,
        models.JoinRequest.status == "pending",
    ).all():
        req.status = "approved"
        req.decided_by = actor.id
        req.decided_at = bd_now()
    db.commit()
    db.refresh(membership)
    return _serialize_member(membership)


def _get_membership(db: Session, group_id: str, user_id: str) -> models.GroupMember:
    membership = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == group_id, models.GroupMember.user_id == user_id
    ).first()
    if membership is None:
        raise HTTPException(status_code=404, detail="এই ইউজার গ্রুপের সদস্য নন")
    return membership


def _guard_admin_target(db: Session, actor: models.User, membership: models.GroupMember) -> None:
    """A group admin cannot demote/remove another admin; only the Super Admin can."""
    if actor.is_super_admin:
        return
    if MANAGE in role_permission_set(db, membership.role_id):
        raise HTTPException(status_code=403, detail="শুধু সুপার এডমিন কোনো এডমিনকে পরিবর্তন বা অপসারণ করতে পারবেন")


@router.patch("/{group_id}/members/{user_id}", response_model=schemas.GroupMemberOut)
def change_member_role(
    group_id: str,
    user_id: str,
    payload: schemas.MemberRoleUpdate,
    db: Session = Depends(get_db),
    actor: models.User = Depends(get_current_user),
):
    _get_group(db, group_id)
    _require_group_perm(db, actor, group_id, MANAGE)
    membership = _get_membership(db, group_id, user_id)
    _guard_admin_target(db, actor, membership)
    role = _get_role(db, payload.role_id)
    _check_assignable(db, actor, role)
    membership.role_id = role.id
    db.flush()
    target = db.query(models.User).filter(models.User.id == user_id).first()
    if target:
        sync_legacy_role(db, target)
        notify(db, user_id, f"আপনার রোল এখন {role.name}।", "role_changed", "/admin")
    db.commit()
    db.refresh(membership)
    return _serialize_member(membership)


@router.put("/{group_id}/members/{user_id}/permissions", response_model=schemas.GroupMemberOut)
def update_member_permissions(
    group_id: str,
    user_id: str,
    payload: schemas.MemberPermissionsUpdate,
    db: Session = Depends(get_db),
    actor: models.User = Depends(get_current_user),
):
    _get_group(db, group_id)
    _require_group_perm(db, actor, group_id, MANAGE)
    membership = _get_membership(db, group_id, user_id)
    _guard_admin_target(db, actor, membership)
    permissions = set(payload.permissions)
    unknown = permissions - ALL_PERMISSION_KEYS
    forbidden = permissions & SUPER_ONLY_PERMISSIONS
    if actor.is_super_admin:
        forbidden -= SUPER_GRANTABLE_EXTRAS
    if unknown:
        raise HTTPException(status_code=400, detail=f"অজানা অনুমতি: {', '.join(sorted(unknown))}")
    if forbidden:
        raise HTTPException(status_code=403, detail="এই সিস্টেম অনুমতি শুধু সুপার এডমিন দিতে পারবেন")
    if not actor.is_super_admin:
        current = {row.permission for row in db.query(models.GroupMemberPermission.permission).filter(
            models.GroupMemberPermission.group_id == group_id, models.GroupMemberPermission.user_id == user_id).all()}
        changed = permissions ^ current
        # appointing a group admin is the Super Admin's (same as _check_assignable for roles)
        if MANAGE in changed:
            raise HTTPException(status_code=403, detail="গ্রুপ এডমিন বানানোর অনুমতি শুধু সুপার এডমিন দিতে পারবেন")
        # a group admin hands out only what they hold in THIS group themselves (as with per-program extras)
        if any(not has_group_perm(db, actor, group_id, p) for p in changed):
            raise HTTPException(status_code=403, detail="নিজের যে অনুমতি নেই তা অন্যকে দেওয়া বা সরানো যাবে না")
    db.query(models.GroupMemberPermission).filter(
        models.GroupMemberPermission.group_id == group_id,
        models.GroupMemberPermission.user_id == user_id,
    ).delete(synchronize_session=False)
    for permission in sorted(permissions):
        db.add(models.GroupMemberPermission(
            group_id=group_id,
            user_id=user_id,
            permission=permission,
            granted_by=actor.id,
        ))
    db.commit()
    db.refresh(membership)
    db.info.pop("qf_perm_memo", None)
    return _serialize_member(membership)


class ProjectPermissionsUpdate(BaseModel):
    permissions: list[str] = []


def _project_permission_view(db: Session, actor: models.User, group_id: str, user_id: str) -> dict:
    from ..permission_docs import doc_for
    from ..permissions import PERMISSIONS, PROJECT_PERMISSIONS

    labels = {k: label for k, label, _cat in PERMISSIONS}
    grants: dict[str, list[str]] = {}
    for row in db.query(models.ProjectMemberPermission).filter(
        models.ProjectMemberPermission.group_id == group_id,
        models.ProjectMemberPermission.user_id == user_id,
    ).all():
        grants.setdefault(row.project_id, []).append(row.permission)
    projects = db.query(models.Project).filter(models.Project.group_id == group_id).order_by(models.Project.created_at.desc()).all()
    return {
        "permissions": [
            {"key": k, "label": labels.get(k, k), "can_grant": actor.is_super_admin or has_group_perm(db, actor, group_id, k), **doc_for(k)}
            for k in PROJECT_PERMISSIONS
        ],
        "projects": [
            {"id": p.id, "name": p.name, "published": bool(p.published), "permissions": sorted(grants.get(p.id, []))}
            for p in projects
        ],
    }


@router.get("/{group_id}/members/{user_id}/project-permissions")
def get_member_project_permissions(group_id: str, user_id: str, db: Session = Depends(get_db),
                                   actor: models.User = Depends(get_current_user)):
    """This member's extra permissions per program of the group."""
    _get_group(db, group_id)
    _require_group_perm(db, actor, group_id, MANAGE)
    _get_membership(db, group_id, user_id)
    return _project_permission_view(db, actor, group_id, user_id)


@router.put("/{group_id}/members/{user_id}/project-permissions/{project_id}")
def set_member_project_permissions(group_id: str, user_id: str, project_id: str, payload: ProjectPermissionsUpdate,
                                   db: Session = Depends(get_db), actor: models.User = Depends(get_current_user)):
    """Replace the member's extra permissions for ONE program of this group.
    A group admin can only hand out what they hold in this group themselves."""
    from ..permissions import PROJECT_PERMISSION_KEYS

    _get_group(db, group_id)
    _require_group_perm(db, actor, group_id, MANAGE)
    membership = _get_membership(db, group_id, user_id)
    _guard_admin_target(db, actor, membership)
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if project is None or project.group_id != group_id:
        raise HTTPException(status_code=404, detail="এই গ্রুপে প্রোগ্রামটি পাওয়া যায়নি")
    wanted = set(payload.permissions)
    unknown = wanted - PROJECT_PERMISSION_KEYS
    if unknown:
        raise HTTPException(status_code=400, detail=f"প্রোগ্রাম-ভিত্তিক নয় এমন অনুমতি: {', '.join(sorted(unknown))}")
    current = {
        row.permission for row in db.query(models.ProjectMemberPermission).filter_by(project_id=project_id, user_id=user_id).all()
    }
    if not actor.is_super_admin:
        beyond = {p for p in wanted ^ current if not has_group_perm(db, actor, group_id, p)}
        if beyond:
            raise HTTPException(status_code=403, detail="নিজের যে অনুমতি নেই তা অন্যকে দেওয়া বা সরানো যাবে না")
    db.query(models.ProjectMemberPermission).filter_by(project_id=project_id, user_id=user_id).delete(synchronize_session=False)
    for perm in sorted(wanted):
        db.add(models.ProjectMemberPermission(group_id=group_id, user_id=user_id, project_id=project_id,
                                              permission=perm, granted_by=actor.id))
    if wanted - current and user_id != actor.id:
        notify(db, user_id, f"“{project.name}” প্রোগ্রামে আপনাকে নতুন অনুমতি দেওয়া হয়েছে।", "role_changed", f"/admin/projects/{project.id}")
    db.commit()
    db.info.pop("qf_perm_memo", None)
    return _project_permission_view(db, actor, group_id, user_id)


@router.delete("/{group_id}/members/{user_id}")
def remove_member(group_id: str, user_id: str, db: Session = Depends(get_db), actor: models.User = Depends(get_current_user)):
    _get_group(db, group_id)
    membership = _get_membership(db, group_id, user_id)
    if user_id != actor.id:  # leaving on your own never needs a permission
        _require_group_perm(db, actor, group_id, MANAGE)
        _guard_admin_target(db, actor, membership)
    # per-program and member extras belong to the membership: re-adding the person later starts clean
    db.query(models.ProjectMemberPermission).filter_by(group_id=group_id, user_id=user_id).delete(synchronize_session=False)
    db.query(models.GroupMemberPermission).filter_by(group_id=group_id, user_id=user_id).delete(synchronize_session=False)
    db.delete(membership)
    db.flush()
    target = db.query(models.User).filter(models.User.id == user_id).first()
    if target:
        sync_legacy_role(db, target)
    db.commit()
    return {"ok": True}


# ── join request creation / group inbox ───────────────────────────────────


@router.post("/{group_id}/join-requests", response_model=schemas.JoinRequestOut)
def create_join_request(
    group_id: str,
    payload: schemas.JoinRequestCreate,
    db: Session = Depends(get_db),
    user: models.User = Depends(require_perm("groups.view")),
):
    group = _get_group(db, group_id)
    if not group.is_active:
        raise HTTPException(status_code=400, detail="এই গ্রুপ বর্তমানে সক্রিয় নয়")
    if db.query(models.GroupMember).filter(
        models.GroupMember.group_id == group_id, models.GroupMember.user_id == user.id
    ).first():
        raise HTTPException(status_code=400, detail="আপনি আগে থেকেই এই গ্রুপের সদস্য")
    if db.query(models.JoinRequest).filter(
        models.JoinRequest.group_id == group_id,
        models.JoinRequest.user_id == user.id,
        models.JoinRequest.status == "pending",
    ).first():
        raise HTTPException(status_code=409, detail="আপনার অনুরোধ ইতিমধ্যে অপেক্ষমাণ আছে")
    req = models.JoinRequest(group_id=group_id, user_id=user.id, message=payload.message.strip()[:500])
    db.add(req)
    recipients = set(_managers_of(db, group_id, APPROVE)) or set(_super_admin_ids(db))
    for uid in recipients:
        notify(db, uid, f"{user.name} “{group.name}” গ্রুপে যোগ দিতে চান।", "join_request", f"/admin/groups/{group_id}")
    db.commit()
    db.refresh(req)
    return _serialize_request(req)


@router.get("/{group_id}/join-requests", response_model=list[schemas.JoinRequestOut])
def list_group_join_requests(
    group_id: str,
    status: str = "pending",
    db: Session = Depends(get_db),
    actor: models.User = Depends(get_current_user),
):
    _get_group(db, group_id)
    _require_group_perm(db, actor, group_id, APPROVE)
    query = db.query(models.JoinRequest).filter(models.JoinRequest.group_id == group_id)
    if status != "all":
        query = query.filter(models.JoinRequest.status == status)
    return [_serialize_request(r) for r in query.order_by(models.JoinRequest.created_at.desc()).all()]


# ── group details page ────────────────────────────────────────────────────


@router.get("/{group_id}", response_model=schemas.GroupDetailOut)
def group_detail(
    group_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(require_perm("groups.view")),
):
    group = _get_group(db, group_id)
    if not group.is_active and not user.is_super_admin:
        raise HTTPException(status_code=404, detail="গ্রুপ পাওয়া যায়নি")
    managed = managed_group_ids(db, user, MANAGE)
    base = _serialize_group(db, group, user, managed)
    is_member = db.query(models.GroupMember).filter(
        models.GroupMember.group_id == group_id, models.GroupMember.user_id == user.id
    ).first() is not None
    can_see = bool(user.is_super_admin or is_member)
    members = []
    if can_see:
        rows = db.query(models.GroupMember).filter(models.GroupMember.group_id == group_id).all()
        rows.sort(key=lambda m: ((m.user.name if m.user else "").lower()))
        members = [_serialize_member(m) for m in rows]
    return schemas.GroupDetailOut(
        **base.model_dump(),
        members=members,
        can_see_members=can_see,
        can_edit_details=bool(user.is_super_admin or base.can_manage),
    )


@router.put("/{group_id}/details", response_model=schemas.GroupDetailOut)
def update_group_details(
    group_id: str,
    payload: schemas.GroupDetailsUpdate,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    """Description + custom extra fields. Super Admin or an admin of this group."""
    group = _get_group(db, group_id)
    _require_group_perm(db, user, group_id, MANAGE)
    if payload.description is not None:
        group.description = payload.description.strip()
    if payload.extra_fields is not None:
        seen, cleaned = set(), []
        for field in payload.extra_fields:
            label = field.label.strip()
            if not label:
                continue
            if label.lower() in seen:
                raise HTTPException(status_code=400, detail=f'"{label}" ফিল্ড দুইবার দেওয়া হয়েছে')
            seen.add(label.lower())
            cleaned.append({"label": label, "value": field.value.strip()})
        group.extra_fields = cleaned
    db.commit()
    db.refresh(group)
    return group_detail(group_id, db, user)
