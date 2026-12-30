from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, permissions, schemas
from ..auth import get_current_user
from ..database import get_db

router = APIRouter(prefix="/api/registrations", tags=["registrations"])


@router.get("/{registration_id}", response_model=schemas.RegistrationOut)
def get_registration(
    registration_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """
    Get a single registration by its integer ID.
    """
    reg = db.query(models.Registration).filter(models.Registration.id == registration_id).first()
    if reg is None:
        raise HTTPException(status_code=404, detail="রেজিস্ট্রেশন পাওয়া যায়নি")

    # Authorization: the "events.registrations" permission of the role (within the
    # groups whose events the user may see), a legacy admin, or an old per-event grant
    project = db.query(models.Project).filter(models.Project.id == reg.project_id).first()
    allowed = permissions.is_legacy_admin(current_user) or permissions.has_project_perm(
        db, current_user, project, "events.registrations")
    if not allowed:
        permission = (
            db.query(models.ProjectPermission)
            .filter(
                models.ProjectPermission.user_id == current_user.id,
                models.ProjectPermission.project_id == reg.project_id,
                models.ProjectPermission.can_view_registrations.is_(True),
            )
            .first()
        )
        if permission is None:
            raise HTTPException(status_code=403, detail="এই রেজিস্ট্রেশন দেখার অনুমতি আপনার নেই।")

    return reg
