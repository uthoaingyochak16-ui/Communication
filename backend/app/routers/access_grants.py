from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import get_current_user
from ..database import get_db
from ..permissions import require_super_admin
from .notifications import notify
from ..models import BD_TZ, bd_now

router = APIRouter(prefix="/api/access-grants", tags=["access-grants"])


def _serialize(grant: models.DataAccessGrant) -> schemas.GrantOut:
    now = bd_now()
    return schemas.GrantOut(
        id=grant.id,
        grantee_id=grant.grantee_id,
        grantee_name=grant.grantee.name if grant.grantee else "",
        group_id=grant.group_id,
        group_name=grant.group.name if grant.group else "",
        scope="group" if grant.group_id else "main_db",
        note=grant.note or "",
        starts_at=grant.starts_at,
        expires_at=grant.expires_at,
        granted_by_name="",
        revoked_at=grant.revoked_at,
        active=grant.revoked_at is None and (grant.starts_at or now) <= now < grant.expires_at,
    )


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is not None:
        from datetime import timezone

        # stored times are Dhaka local (see models.bd_now)
        return value.astimezone(BD_TZ).replace(tzinfo=None)
    return value


@router.get("", response_model=list[schemas.GrantOut])
def list_grants(db: Session = Depends(get_db), _su: models.User = Depends(require_super_admin)):
    rows = db.query(models.DataAccessGrant).order_by(models.DataAccessGrant.created_at.desc()).limit(200).all()
    names = {u.id: u.name for u in db.query(models.User).filter(models.User.id.in_({r.granted_by for r in rows if r.granted_by})).all()} if rows else {}
    out = []
    for r in rows:
        item = _serialize(r)
        item.granted_by_name = names.get(r.granted_by, "")
        out.append(item)
    return out


@router.get("/mine", response_model=list[schemas.GrantOut])
def my_grants(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    rows = (
        db.query(models.DataAccessGrant)
        .filter(models.DataAccessGrant.grantee_id == user.id, models.DataAccessGrant.revoked_at.is_(None))
        .order_by(models.DataAccessGrant.expires_at.desc())
        .all()
    )
    return [g for g in (_serialize(r) for r in rows) if g.active]


@router.post("", response_model=schemas.GrantOut)
def create_grant(payload: schemas.GrantCreate, db: Session = Depends(get_db), su: models.User = Depends(require_super_admin)):
    grantee = db.query(models.User).filter(models.User.id == payload.grantee_id, models.User.is_active.is_(True)).first()
    if grantee is None:
        raise HTTPException(status_code=404, detail="ইউজার পাওয়া যায়নি")
    if grantee.is_super_admin:
        raise HTTPException(status_code=400, detail="সুপার এডমিনের আগে থেকেই সব অ্যাকসেস আছে")
    if payload.group_id and not db.query(models.Group).filter(models.Group.id == payload.group_id).first():
        raise HTTPException(status_code=404, detail="গ্রুপ পাওয়া যায়নি")
    expires_at = _naive_utc(payload.expires_at)
    if expires_at <= bd_now():
        raise HTTPException(status_code=400, detail="মেয়াদ শেষের সময় ভবিষ্যতে হতে হবে")
    grant = models.DataAccessGrant(
        grantee_id=grantee.id,
        group_id=payload.group_id,
        note=payload.note.strip()[:300],
        expires_at=expires_at,
        granted_by=su.id,
    )
    db.add(grant)
    scope = "মূল ডেটাবেস" if not payload.group_id else "একটি গ্রুপের ডেটা"
    notify(db, grantee.id, f"আপনাকে সাময়িকভাবে {scope}-এর অ্যাকসেস দেওয়া হয়েছে।", "access_granted", "/admin")
    db.commit()
    db.refresh(grant)
    item = _serialize(grant)
    item.granted_by_name = su.name
    return item


@router.delete("/{grant_id}")
def revoke_grant(grant_id: int, db: Session = Depends(get_db), _su: models.User = Depends(require_super_admin)):
    grant = db.query(models.DataAccessGrant).filter(models.DataAccessGrant.id == grant_id).first()
    if grant is None:
        raise HTTPException(status_code=404, detail="অ্যাকসেসের অনুমোদনটি পাওয়া যায়নি")
    if grant.revoked_at is None:
        grant.revoked_at = bd_now()
        db.commit()
    return {"ok": True}
