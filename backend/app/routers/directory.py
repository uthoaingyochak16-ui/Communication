import unicodedata
from collections import defaultdict
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import case, or_
from sqlalchemy.orm import Session

from .. import contact_keys, models, schemas
from ..auth import get_current_user
from ..database import get_db, name_sort
from ..permissions import get_effective_permissions, managed_group_ids, require_perm, visible_group_ids
from ..paging import keyset_page, set_total
from ..realtime import manager

router = APIRouter(prefix="/api/directory", tags=["directory"])


def own_group_ids(db: Session, viewer: models.User) -> set[str]:
    """Active groups the viewer is a member of."""
    return {
        gid for (gid,) in db.query(models.GroupMember.group_id)
        .join(models.Group, models.Group.id == models.GroupMember.group_id)
        .filter(models.GroupMember.user_id == viewer.id, models.Group.is_active.is_(True))
        .all()
    }


def same_group_user_ids(db: Session, viewer: models.User):
    """Sub-query: everyone who shares at least one active group with the viewer.
    Except for Super Admin, people only see the profiles of their own group's
    members (a group admin included) — not every account of the software."""
    return db.query(models.GroupMember.user_id).filter(models.GroupMember.group_id.in_(list(own_group_ids(db, viewer)) or [""]))


def _memberships(
    db: Session,
    user_ids: set[str] | None = None,
    visible_groups: set[str] | None = None,
):
    """user_id -> [DirectoryGroup], user_id -> {group ids}"""
    by_user: dict[str, list[schemas.DirectoryGroup]] = defaultdict(list)
    group_ids: dict[str, set[str]] = defaultdict(set)
    query = (
        db.query(models.GroupMember)
        .join(models.Group, models.Group.id == models.GroupMember.group_id)
        .filter(models.Group.is_active.is_(True))
    )
    if user_ids is not None:
        query = query.filter(models.GroupMember.user_id.in_(user_ids)) if user_ids else query.filter(False)
    if visible_groups is not None:
        query = query.filter(models.GroupMember.group_id.in_(visible_groups)) if visible_groups else query.filter(False)
    rows = query.all()
    for m in rows:
        by_user[m.user_id].append(
            schemas.DirectoryGroup(
                group_id=m.group_id,
                group_name=m.group.name,
                role_name=m.role.name if m.role else "",
                role_id=m.role_id,
            )
        )
        group_ids[m.user_id].add(m.group_id)
    return by_user, group_ids


def pending_request_group_ids(db: Session, viewer: models.User, target_id: str) -> set[str]:
    """Groups where `target_id` has a PENDING join request that the viewer may approve.
    Lets a group admin read the requester's profile before deciding (the requester
    asked to join, so the admin needs to know who they are)."""
    if viewer.id == target_id:
        return set()
    requested = {
        gid for (gid,) in db.query(models.JoinRequest.group_id)
        .filter(models.JoinRequest.user_id == target_id, models.JoinRequest.status == "pending")
        .all()
    }
    if not requested:
        return set()
    managed = managed_group_ids(db, viewer, "group.approve_requests")
    return requested if managed is None else requested & managed


def _can_see_private(db: Session, viewer: models.User, target_id: str, target_groups: set[str], cache: dict) -> bool:
    """Contact details / personal info: yourself, Super Admin, holders of users.view_contacts,
    admins of a group the person belongs to, and approvers of the person's pending join request."""
    if viewer.is_super_admin or viewer.id == target_id:
        return True
    if cache.get("requester"):
        return True
    if "global" not in cache:
        cache["global"] = "users.view_contacts" in get_effective_permissions(db, viewer)
        cache["managed"] = managed_group_ids(db, viewer, "group.manage_members")
    if cache["global"]:
        return True
    managed = cache["managed"]
    return bool(managed is not None and managed & target_groups)


def _to_out(u: models.User, groups, show_private: bool, online: set[str]) -> schemas.DirectoryUser:
    return schemas.DirectoryUser(
        id=u.id,
        name=u.name,
        username=u.username or "",
        designation=u.designation or "",
        center=u.center or "",
        profile_image_url=u.profile_image_url or "",
        profile_image_original_url=u.profile_image_original_url or "",
        is_super_admin=bool(u.is_super_admin),
        is_active=bool(u.is_active),
        is_online=u.id in online,
        email=u.email if show_private else None,
        phone=u.phone if show_private else None,
        groups=groups,
        in_any_group=bool(groups),
    )


@router.get("", response_model=list[schemas.DirectoryUser])
def list_directory(
    response: Response,
    q: str = "",
    group_id: Optional[str] = None,
    ungrouped: bool = False,
    limit: int = Query(30, ge=1, le=100),
    cursor: str | None = None,
    db: Session = Depends(get_db),
    viewer: models.User = Depends(require_perm("user_list.view")),
):
    """Users Profile list — visible to everybody who has the Users Profile section."""
    # deactivated accounts stay in the list (marked inactive); deleted (archived) accounts are gone
    query = db.query(models.User).filter(models.User.deleted_at.is_(None))
    # Super Admin sees every account. Everybody else (group admins too) sees only
    # the members of their own groups, and only those groups on each card.
    group_scope = None
    if not viewer.is_super_admin:
        if ungrouped:
            raise HTTPException(status_code=403, detail="গ্রুপবিহীন অ্যাকাউন্ট শুধু সুপার এডমিন দেখতে পারবেন")
        group_scope = own_group_ids(db, viewer)
        if group_id and group_id not in group_scope:
            raise HTTPException(status_code=403, detail="এই গ্রুপের সদস্যদের দেখার অনুমতি নেই")
        query = query.filter(or_(models.User.id == viewer.id, models.User.id.in_(same_group_user_ids(db, viewer))))
    if group_id:
        member_ids = db.query(models.GroupMember.user_id).filter(models.GroupMember.group_id == group_id)
        query = query.filter(models.User.id.in_(member_ids))
    if ungrouped:
        grouped_ids = db.query(models.GroupMember.user_id)
        query = query.filter(~models.User.id.in_(grouped_ids), models.User.is_super_admin.is_(False))
    term = q.strip()
    if term:
        like = f"%{term}%"
        conds = [models.User.name.ilike(like), models.User.username.ilike(like),
                 models.User.designation.ilike(like), models.User.center.ilike(like)]
        if viewer.is_super_admin or "users.view_contacts" in get_effective_permissions(db, viewer):
            # e-mail / phone only for viewers allowed to see them
            conds += [models.User.email.ilike(like), models.User.phone.ilike(like)]
        query = query.filter(or_(*conds))
    set_total(response, query, capped=True)
    # New accounts / people in no active group come FIRST (they wait for a group), then A to Z.
    in_group = (
        db.query(models.GroupMember.id)
        .join(models.Group, models.Group.id == models.GroupMember.group_id)
        .filter(models.GroupMember.user_id == models.User.id, models.Group.is_active.is_(True))
        .exists()
    )
    # a Super Admin needs no group: not counted as "waiting"
    has_group = case((or_(in_group, models.User.is_super_admin.is_(True)), 1), else_=0)
    rows = keyset_page(
        query.add_columns(has_group.label("has_group")), response,
        (has_group, name_sort(models.User.name), models.User.id), desc=False, limit=limit, cursor=cursor,
        row_key=lambda r: [int(r.has_group), r[0].name, r[0].id],
    )
    users = [r[0] for r in rows]
    by_user, target_group_ids = _memberships(db, {user.id for user in users}, group_scope)
    online = manager.online_user_ids_sync()
    cache: dict = {}
    out = []
    for u in users:
        groups = by_user.get(u.id, [])
        private = _can_see_private(db, viewer, u.id, target_group_ids.get(u.id, set()), cache)
        out.append(_to_out(u, groups, private, online))
    return out


def _detail(db: Session, viewer: models.User, u: models.User, requester: bool = False) -> schemas.DirectoryUserDetail:
    by_user, group_ids = _memberships(
        db, user_ids={u.id}, visible_groups=None if viewer.is_super_admin else own_group_ids(db, viewer),
    )
    groups = by_user.get(u.id, [])
    cache: dict = {"requester": requester}
    private = _can_see_private(db, viewer, u.id, group_ids.get(u.id, set()), cache)
    base = _to_out(u, groups, private, manager.online_user_ids_sync())
    return schemas.DirectoryUserDetail(
        **base.model_dump(),
        age=u.age if private else None,
        gender=(u.gender or "") if private else None,
        address=(u.address or "") if private else None,
        joined_at=u.created_at,
        # Only the person themself may edit their profile — not even a Super Admin.
        can_edit=bool(viewer.id == u.id),
        can_see_private=private,
        extra_data=(u.extra_data or {}) if (private or viewer.id == u.id) else {},
    )


@router.get("/{user_id}", response_model=schemas.DirectoryUserDetail)
def get_profile(
    user_id: str,
    db: Session = Depends(get_db),
    viewer: models.User = Depends(get_current_user),
):
    # Everybody may open their OWN profile (new users have no User List);
    # other people's profiles need the User List permission — or a pending join
    # request from that person to a group the viewer may approve.
    requester = bool(not viewer.is_super_admin and pending_request_group_ids(db, viewer, user_id))
    if requester:
        user = db.query(models.User).filter(models.User.id == user_id).first()
        if user is None or user.deleted_at is not None:
            raise HTTPException(status_code=404, detail="ইউজার পাওয়া যায়নি")
        return _detail(db, viewer, user, requester=True)
    if user_id != viewer.id and "user_list.view" not in get_effective_permissions(db, viewer):
        raise HTTPException(status_code=403, detail="এই কাজের অনুমতি আপনার নেই")
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if user is None or user.deleted_at is not None:  # a deleted account is gone; a deactivated one still opens
        raise HTTPException(status_code=404, detail="ইউজার পাওয়া যায়নি")
    if not viewer.is_super_admin and user.id != viewer.id and not (
        db.query(models.GroupMember.id).filter(
            models.GroupMember.user_id == user.id,
            models.GroupMember.group_id.in_(list(own_group_ids(db, viewer)) or [""]),
        ).first()
    ):
        raise HTTPException(status_code=403, detail="শুধু নিজের গ্রুপের সদস্যদের প্রোফাইল দেখা যাবে")
    return _detail(db, viewer, user)


@router.patch("/{user_id}", response_model=schemas.DirectoryUserDetail)
def update_profile(
    user_id: str,
    payload: schemas.DirectoryProfileUpdate,
    db: Session = Depends(get_db),
    viewer: models.User = Depends(get_current_user),
):
    """Profile details — self-edit only. Not even a Super Admin may change
    someone else's profile; they can only view it."""
    if viewer.id != user_id:
        raise HTTPException(status_code=403, detail="শুধু নিজের প্রোফাইল সম্পাদনা করতে পারবেন")
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="ইউজার পাওয়া যায়নি")
    data = payload.model_dump(exclude_unset=True)
    if "name" in data:
        name = (data["name"] or "").strip()
        if not name:
            raise HTTPException(status_code=400, detail="নাম খালি রাখা যাবে না")
        user.name = name
    if "email" in data:
        email = (data["email"] or "").strip().lower()
        if not email or "@" not in email:
            raise HTTPException(status_code=400, detail="সঠিক ইমেইল ঠিকানা লিখুন")
        if email != (user.email or "").lower() and not contact_keys.valid_email(email):
            raise HTTPException(status_code=400, detail=contact_keys.EMAIL_HINT)
        if db.query(models.User).filter(models.User.email == email, models.User.id != user.id).first():
            raise HTTPException(status_code=400, detail="এই ইমেইল দিয়ে ইতিমধ্যে অ্যাকাউন্ট আছে")
        user.email = email
    if "username" in data and data["username"] is not None:
        username = (data["username"] or "").strip().lstrip("@").lower()
        if username != (user.username or ""):
            # same rule as sign-up (Bangla letters allowed too)
            if not 3 <= len(username) <= 30 or not all(c.isalnum() or c in "._-" or unicodedata.category(c).startswith("M") for c in username):
                raise HTTPException(status_code=400, detail="ইউজারনেম ৩–৩০ অক্ষরের হবে — শুধু অক্ষর, সংখ্যা, . _ - (ফাঁকা জায়গা নয়)")
            if db.query(models.User.id).filter(models.User.username == username, models.User.id != user.id).first():
                raise HTTPException(status_code=400, detail="এই ইউজারনেমটি অন্য কেউ নিয়েছেন — অন্য একটি দিন")
            if db.query(models.User.id).filter(models.User.email == username, models.User.id != user.id).first():
                raise HTTPException(status_code=400, detail="এই ইউজারনেমটি ব্যবহার করা যাবে না")
            user.username = username
    if "phone" in data:
        phone = (data["phone"] or "").strip()
        if not phone:
            raise HTTPException(status_code=400, detail="মোবাইল নম্বর আবশ্যক")
        if phone != (user.phone or "") and not contact_keys.valid_phone(phone):
            raise HTTPException(status_code=400, detail=contact_keys.PHONE_HINT)
        user.phone = phone
    for field in ("designation", "center", "gender", "address"):
        if field in data:
            setattr(user, field, (data[field] or "").strip())
    if "age" in data:
        age = data["age"]
        if age is not None and not (0 < age < 130):
            raise HTTPException(status_code=400, detail="সঠিক বয়স দিন")
        user.age = age
    # Required profile fields are a server-side rule as well as a form rule:
    # API callers cannot save any profile change while a Super Admin-required
    # field remains blank.
    merged = dict(user.extra_data or {})
    if "extra_data" in data and data["extra_data"] is not None:
        merged.update(data["extra_data"])
    field_defs = db.query(models.UserField).all()
    for f in field_defs:
        if f.required and not str(merged.get(f.key, "")).strip():
            raise HTTPException(status_code=400, detail=f"\"{f.label}\" পূরণ করা আবশ্যক")
    if "extra_data" in data and data["extra_data"] is not None:
        user.extra_data = merged
    db.commit()
    db.refresh(user)
    return _detail(db, viewer, user)
