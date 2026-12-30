"""More than one Super Admin, and handing the role over.

  GET    /api/super-admins            list
  POST   /api/super-admins            promote a user (they become an additional Super Admin)
  DELETE /api/super-admins/{user_id}  remove the role (never the last one)
  POST   /api/super-admins/handover   give the role to somebody else and step down (password required)
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import verify_password
from ..database import get_db
from ..permissions import check_super_admin_room, count_super_admins, require_super_admin, sync_legacy_role
from .notifications import notify

router = APIRouter(prefix="/api/super-admins", tags=["super-admins"])


def _out(u: models.User, me_id: str) -> schemas.SuperAdminOut:
    return schemas.SuperAdminOut(
        id=u.id,
        name=u.name,
        username=u.username or "",
        email=u.email or "",
        profile_image_url=u.profile_image_url or "",
        is_me=u.id == me_id,
        since=u.updated_at,
    )


def _target(db: Session, user_id: str) -> models.User:
    user = db.query(models.User).filter(models.User.id == user_id, models.User.is_active.is_(True)).first()
    if user is None:
        raise HTTPException(status_code=404, detail="ইউজার পাওয়া যায়নি")
    return user


def _promote(db: Session, user: models.User) -> None:
    user.is_super_admin = True
    user.role = "admin"  # what the older endpoints check


def _demote(db: Session, user: models.User) -> None:
    user.is_super_admin = False
    user.role = "new_user"  # falls back to whatever their group roles give (sync below)
    db.flush()
    sync_legacy_role(db, user)


@router.get("", response_model=list[schemas.SuperAdminOut])
def list_super_admins(db: Session = Depends(get_db), me: models.User = Depends(require_super_admin)):
    rows = db.query(models.User).filter(models.User.is_super_admin.is_(True), models.User.is_active.is_(True)).order_by(models.User.name).all()
    return [_out(u, me.id) for u in rows]


@router.post("", response_model=schemas.SuperAdminOut)
def add_super_admin(payload: schemas.SuperAdminAdd, db: Session = Depends(get_db), me: models.User = Depends(require_super_admin)):
    user = _target(db, payload.user_id)
    if user.is_super_admin:
        raise HTTPException(status_code=400, detail="ইতিমধ্যে সুপার এডমিন")
    check_super_admin_room(db)  # never more than MAX_SUPER_ADMINS
    _promote(db, user)
    notify(db, user.id, f"{me.name} আপনাকে সুপার এডমিন করেছেন।", "super_admin", "/admin")
    db.commit()
    db.refresh(user)
    return _out(user, me.id)


@router.delete("/{user_id}")
def remove_super_admin(user_id: str, db: Session = Depends(get_db), me: models.User = Depends(require_super_admin)):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if user is None or not user.is_super_admin:
        raise HTTPException(status_code=404, detail="এই ইউজার সুপার এডমিন নন")
    if count_super_admins(db) <= 1:
        raise HTTPException(status_code=400, detail="শেষ সুপার এডমিনকে সরানো যাবে না। আগে অন্য কাউকে সুপার এডমিন করুন বা দায়িত্ব হস্তান্তর করুন।")
    _demote(db, user)
    if user.id != me.id:
        notify(db, user.id, f"{me.name} আপনার সুপার এডমিন রোল সরিয়ে দিয়েছেন।", "super_admin", "/admin")
    db.commit()
    return {"ok": True, "self": user.id == me.id}


@router.post("/handover")
def handover(payload: schemas.SuperAdminHandover, db: Session = Depends(get_db), me: models.User = Depends(require_super_admin)):
    """Give the Super Admin role to `user_id` and step down. Needs the current password."""
    if not verify_password(payload.password, me.password_hash):
        raise HTTPException(status_code=400, detail="পাসওয়ার্ড সঠিক নয়")
    if payload.user_id == me.id:
        raise HTTPException(status_code=400, detail="নিজের কাছে দায়িত্ব হস্তান্তর করা যায় না")
    target = _target(db, payload.user_id)
    if not target.is_super_admin:
        _promote(db, target)
    _demote(db, me)
    notify(db, target.id, f"{me.name} আপনার কাছে সুপার এডমিনের দায়িত্ব হস্তান্তর করেছেন।", "super_admin", "/admin")
    db.commit()
    return {"ok": True}
