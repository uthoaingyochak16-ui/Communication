from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..auth import get_current_user

router = APIRouter(prefix="/api/user-fields", tags=["user-fields"])


@router.get("", response_model=list[schemas.UserFieldOut])
def list_user_fields(db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    # every signed-in account fills these fields in on its own profile
    return db.query(models.UserField).order_by(models.UserField.position).all()


@router.put("", response_model=list[schemas.UserFieldOut])
def replace_user_fields(
    fields: list[schemas.UserFieldIn],
    db: Session = Depends(get_db),
    me: models.User = Depends(get_current_user),
):
    # Required profile data affects every account, so this policy belongs to
    # the Super Admin instead of a role permission that may be broadly shared.
    if not me.is_super_admin:
        raise HTTPException(status_code=403, detail="শুধু Super Admin প্রোফাইলের ঘর ও বাধ্যতামূলক তথ্য ঠিক করতে পারবেন")
    db.query(models.UserField).delete()
    for i, f in enumerate(fields):
        db.add(models.UserField(key=f.key, label=f.label, type=f.type, options=f.options, required=f.required, position=i))
    db.commit()
    return db.query(models.UserField).order_by(models.UserField.position).all()
