import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import account_archive, contact_keys, models, schemas
from ..auth import get_current_user, hash_password, require_admin, validate_new_password
from ..database import get_db
from .notifications import notify
from .directory import same_group_user_ids
from ..permissions import get_effective_permissions, get_memberships, is_legacy_admin, managed_group_ids, require_any_perm, require_perm, require_super_admin

# Listing people is needed by several pages (task assignment, reports, performance);
# Listing profiles and creating an account are separate permissions. Editing,
# resetting or deleting somebody else's account remains Super Admin-only.
router = APIRouter(prefix="/api/users", tags=["users"])
logger = logging.getLogger(__name__)
_CREATE = Depends(require_perm("users.create"))
_SUPER_MANAGE = Depends(require_super_admin)
_LIST = Depends(require_any_perm("tasks.assign", "performance.view", "reports.view", "user_list.view"))

VALID_ROLES = {"admin", "executive", "user"}


def _get_or_404(db: Session, user_id: str) -> models.User:
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="ইউজার পাওয়া যায়নি")
    return user


def _guard_target(current_user: models.User, user: models.User) -> None:
    """Account managers cannot take over someone above them: only a Super Admin
    may change a Super Admin, and only an admin may change an admin."""
    if user.id == current_user.id:
        return
    if user.is_super_admin and not current_user.is_super_admin:
        raise HTTPException(status_code=403, detail="সুপার এডমিনের অ্যাকাউন্ট শুধু সুপার এডমিন পরিবর্তন করতে পারবেন")
    if is_legacy_admin(user) and not (current_user.is_super_admin or is_legacy_admin(current_user)):
        raise HTTPException(status_code=403, detail="এডমিনের অ্যাকাউন্ট পরিবর্তনের অনুমতি নেই")


@router.get("", response_model=list[schemas.UserOut], dependencies=[_LIST])
def list_users(db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    from sqlalchemy.orm import selectinload

    # one query for all project permissions instead of one per user (N+1)
    users = (
        db.query(models.User)
        .options(selectinload(models.User.permissions))
        .filter(models.User.deleted_at.is_(None))  # deleted (archived) accounts are not listed
        .filter(*(() if me.is_super_admin else (
            # only the people of the viewer's own groups (and the viewer) — not every account
            or_(models.User.id == me.id, models.User.id.in_(same_group_user_ids(db, me))),
        )))
        .order_by(models.User.created_at.desc())
        .all()
    )
    perms = get_effective_permissions(db, me)
    if is_legacy_admin(me) or "users.view_contacts" in perms:
        return users
    # everyone else gets the list without other people's email / phone
    out = []
    for u in users:
        item = schemas.UserOut.model_validate(u)
        if u.id != me.id:
            item.email, item.phone, item.address = "", "", ""
        out.append(item)
    return out


@router.post("", response_model=schemas.UserOut, dependencies=[_CREATE])
def create_user(payload: schemas.UserCreate, db: Session = Depends(get_db),
                current_user: models.User = Depends(get_current_user)):
    email = payload.email.lower().strip()
    username = payload.username.lower().strip()
    phone = payload.phone.strip()
    if not phone:
        raise HTTPException(status_code=400, detail="মোবাইল নম্বর আবশ্যক")
    if not email:
        raise HTTPException(status_code=400, detail="ইমেইল আবশ্যক")
    if error := contact_keys.contact_error(phone=phone, email=email):
        raise HTTPException(status_code=400, detail=error)
    validate_new_password(payload.password)
    if db.query(models.User).filter(models.User.email == email).first():
        raise HTTPException(status_code=400, detail="এই ইমেইল দিয়ে ইতিমধ্যে অ্যাকাউন্ট আছে")
    if not username or not all(char.isalnum() or char in "._-" for char in username):
        raise HTTPException(status_code=400, detail="ইউজারনেমে শুধু ইংরেজি অক্ষর, সংখ্যা, ডট (.), আন্ডারস্কোর (_) ও হাইফেন (-) ব্যবহার করুন")
    if db.query(models.User).filter(models.User.username == username).first():
        raise HTTPException(status_code=400, detail="এই ইউজারনেম ইতিমধ্যে ব্যবহৃত হচ্ছে")

    # same phone / email as a deleted account: that account (and its data) comes back
    archived = account_archive.find_archived(db, phone, email)
    if archived is not None:
        account_archive.restore_user(
            db, archived, name=payload.name, username=username, email=email, phone=phone,
            designation=payload.designation.strip(), center=payload.center.strip(),
            password_hash=hash_password(payload.password), actor=current_user,
        )
        db.commit()
        db.refresh(archived)
        return archived

    user = models.User(
        name=payload.name,
        username=username,
        email=email,
        password_hash=hash_password(payload.password),
        # A manually created account has NO role, exactly like a self-signup. A role is only
        # ever given when someone is added to a group (see routers/groups.py).
        role="new_user",
        phone=phone,
        designation=payload.designation.strip(),
        center=payload.center.strip(),
    )
    db.add(user)
    db.flush()
    account_archive.log(db, user.id, "created", current_user, {"via": "admin"})
    db.commit()
    db.refresh(user)
    return user


@router.patch("/{user_id}", response_model=schemas.UserOut, dependencies=[_SUPER_MANAGE])
def update_user(
    user_id: str,
    payload: schemas.UserUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    user = _get_or_404(db, user_id)
    _guard_target(current_user, user)
    # Personal profile details (name/username/email/phone/designation/center) are
    # intentionally not on UserUpdate: only the user themself can change those,
    # via PATCH /api/directory/{user_id}. This endpoint only touches account
    # administration fields (active status, feature flags, daily limits, role).
    data = payload.model_dump(exclude_unset=True)
    data.pop("role", None)  # roles are never edited here: only via group membership
    data.pop("permissions", None)  # per-project permissions have their own endpoint
    for limit_field in ("daily_task_limit", "daily_followup_limit"):
        if limit_field in data and data[limit_field] is not None and data[limit_field] < 1:
            raise HTTPException(status_code=400, detail="দৈনিক সীমা কমপক্ষে ১ হতে হবে, অথবা সীমাহীন (Limitless) নির্বাচন করুন")
    if data.get("is_active") and user.is_super_admin and not user.is_active:
        from ..permissions import check_super_admin_room

        check_super_admin_room(db)  # reactivating a Super Admin counts toward the limit of 4
    for field, value in data.items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user


class LimitsIn(BaseModel):
    daily_task_limit: Optional[int] = None
    daily_followup_limit: Optional[int] = None


@router.patch("/{user_id}/limits", response_model=schemas.UserOut)
def set_user_limits(
    user_id: str,
    payload: LimitsIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_perm("users.set_limits")),
):
    """Daily task / follow-up limits ("লিমিট" on the Tasks page). A group admin
    may set them only for members of a group where they hold users.set_limits."""
    user = _get_or_404(db, user_id)
    _guard_target(current_user, user)
    if not (current_user.is_super_admin or is_legacy_admin(current_user)):
        groups = managed_group_ids(db, current_user, "users.set_limits") or set()
        member_groups = {m.group_id for m in get_memberships(db, user.id)}
        if not groups & member_groups:
            raise HTTPException(status_code=403, detail="এই ইউজারের সীমা নির্ধারণের অনুমতি আপনার নেই")
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        if value is not None and value < 1:
            raise HTTPException(status_code=400, detail="দৈনিক সীমা কমপক্ষে ১ হতে হবে, অথবা সীমাহীন (Limitless) নির্বাচন করুন")
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user


@router.post("/{user_id}/reset-password", dependencies=[_SUPER_MANAGE])
def reset_password(user_id: str, payload: schemas.UserResetPassword, db: Session = Depends(get_db),
                   current_user: models.User = Depends(get_current_user)):
    user = _get_or_404(db, user_id)
    _guard_target(current_user, user)
    validate_new_password(payload.new_password)
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"ok": True}


@router.delete("/{user_id}", dependencies=[_SUPER_MANAGE])
def delete_user(
    user_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Delete an account. Super Admin only; never yourself and never another Super
    Admin (remove their Super Admin role first). The account is archived, not
    erased: its data stays, and signing up again with the same phone / email
    brings it back (see account_archive.py)."""
    if not current_user.is_super_admin:
        raise HTTPException(status_code=403, detail="শুধু সুপার এডমিন অ্যাকাউন্ট মুছতে পারবেন")
    user = _get_or_404(db, user_id)
    if user.deleted_at:
        raise HTTPException(status_code=404, detail="ইউজার পাওয়া যায়নি")
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="নিজের অ্যাকাউন্ট নিজে মুছতে পারবেন না")
    if user.is_super_admin:
        raise HTTPException(status_code=400, detail="আগে এই ব্যক্তির সুপার এডমিন রোল সরান, তারপর অ্যাকাউন্ট মুছুন")
    try:
        account_archive.archive_user(db, user, current_user)
        db.commit()
    except Exception as exc:  # noqa: BLE001 - say why instead of a bare 500 (only a Super Admin gets here)
        db.rollback()
        logger.exception("deleting account %s failed", user.id)
        raise HTTPException(
            status_code=500, detail=f"অ্যাকাউন্ট মুছে ফেলা যায়নি ({type(exc).__name__}: {str(exc).splitlines()[0][:200]})",
        ) from exc
    return {"ok": True}


@router.get("/{user_id}/account-log", dependencies=[_SUPER_MANAGE])
def account_log(user_id: str, db: Session = Depends(get_db)):
    """The account's history: created, deleted, restored — who and when."""
    _get_or_404(db, user_id)
    rows = (db.query(models.UserAccountLog).filter(models.UserAccountLog.user_id == user_id)
            .order_by(models.UserAccountLog.created_at.desc(), models.UserAccountLog.id.desc()).all())
    return [{"id": r.id, "action": r.action, "actor_id": r.actor_id, "actor_name": r.actor_name,
             "details": r.details or {}, "created_at": r.created_at} for r in rows]


# ── Access control (per-project, per-feature permissions) ──


@router.get("/{user_id}/permissions", response_model=list[schemas.PermissionOut], dependencies=[_SUPER_MANAGE])
def list_permissions(user_id: str, db: Session = Depends(get_db)):
    _get_or_404(db, user_id)
    rows = (
        db.query(models.ProjectPermission)
        .filter(models.ProjectPermission.user_id == user_id)
        .all()
    )
    out = []
    for r in rows:
        item = schemas.PermissionOut.model_validate(r)
        item.project_name = r.project.name if r.project else None
        out.append(item)
    return out


@router.put("/{user_id}/permissions", response_model=list[schemas.PermissionOut], dependencies=[_SUPER_MANAGE])
def replace_permissions(user_id: str, payload: list[schemas.PermissionIn], db: Session = Depends(get_db),
                        current_user: models.User = Depends(get_current_user)):
    user = _get_or_404(db, user_id)
    _guard_target(current_user, user)
    if user.role == "admin":
        raise HTTPException(status_code=400, detail="এডমিন অ্যাকাউন্টের জন্য অ্যাকসেস নিয়ন্ত্রণ প্রযোজ্য নয়, তারা সবসময় সব অ্যাকসেস পান")

    db.query(models.ProjectPermission).filter(models.ProjectPermission.user_id == user_id).delete()
    for p in payload:
        db.add(models.ProjectPermission(user_id=user_id, **p.model_dump()))
        
    if payload:
        notify(db, user_id, "আপনার অ্যাকসেস পারমিশন আপডেট করা হয়েছে", "access_granted", "/admin/events")
    db.commit()

    rows = (
        db.query(models.ProjectPermission)
        .filter(models.ProjectPermission.user_id == user_id)
        .all()
    )
    out = []
    for r in rows:
        item = schemas.PermissionOut.model_validate(r)
        item.project_name = r.project.name if r.project else None
        out.append(item)
    return out
