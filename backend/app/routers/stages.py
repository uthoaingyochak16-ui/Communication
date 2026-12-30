from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import followup_options, models, schemas, stages
from ..auth import get_current_user
from ..database import get_db
from ..permissions import get_effective_permissions, is_legacy_admin, managed_group_ids

router = APIRouter(prefix="/api/stages", tags=["stages"])


def _out(values: list[str]) -> dict:
    return {"stages": values, "new_stage": stages.NEW_STAGE, "drop_stage": stages.DROP_STAGE}


@router.get("")
def list_stages(db: Session = Depends(get_db), _user: models.User = Depends(get_current_user)):
    """The guest stage list every stage dropdown uses (Settings → Guest Stages)."""
    return _out(stages.get_stages(db))


def can_edit_stage_list(db: Session, user: models.User) -> bool:
    """The task / follow-up dropdown lists (stage, সমস্যা, পরামর্শ / প্রোগ্রামের ধরন) are edited ONLY by a Super Admin
    (or legacy admin) and a GROUP ADMIN (user's rule, 14 Dec 2026: "sobaike diwo na"). A group admin = in the same
    group holds the member-management right (group.manage_members) AND stages.manage. stages.manage given to any
    other role / person (communicator, ইউজার …) never opens the ✎ — everyone else only picks from the lists."""
    if is_legacy_admin(user):
        return True
    if "stages.manage" not in get_effective_permissions(db, user):
        return False
    return bool(managed_group_ids(db, user, "stages.manage") & managed_group_ids(db, user, "group.manage_members"))


@router.put("")
def replace_stages(payload: schemas.StagesUpdate, db: Session = Depends(get_db),
                   current_user: models.User = Depends(get_current_user)):
    """Reorder / add / remove stages. New and Dropped always stay: the
    follow-up cycle depends on them. Existing guests keep their stage."""
    if not can_edit_stage_list(db, current_user):
        raise HTTPException(status_code=403, detail="স্টেজ তালিকা বদলাতে পারেন শুধু সুপার এডমিন ও গ্রুপ এডমিন")
    values = stages.set_stages(db, payload.stages)
    db.commit()
    return _out(values)


# ── the follow-up form's dropdowns: সমস্যা (Problem) / পরামর্শ (Suggestion) ──


class FollowupOptionsIn(BaseModel):
    options: list[str] = Field(default_factory=list, max_length=200)


def _options_out(db: Session, user: models.User) -> dict[str, Any]:
    return {**followup_options.get(db), "keys": followup_options.KINDS, "can_edit": can_edit_stage_list(db, user)}


@router.get("/followup-options")
def list_followup_options(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """The option lists every follow-up form shows (and whether this person may edit them)."""
    return _options_out(db, current_user)


@router.put("/followup-options/{kind}")
def replace_followup_options(kind: str, payload: FollowupOptionsIn, db: Session = Depends(get_db),
                             current_user: models.User = Depends(get_current_user)):
    """Add / rename / reorder / remove options of one list. Old follow-ups keep the value they were given."""
    if kind not in followup_options.KINDS:
        raise HTTPException(status_code=404, detail="এই তালিকা নেই")
    if not can_edit_stage_list(db, current_user):
        raise HTTPException(status_code=403, detail="এই তালিকা বদলাতে পারেন শুধু সুপার এডমিন ও গ্রুপ এডমিন")
    followup_options.save(db, kind, payload.options)
    db.commit()
    return _options_out(db, current_user)
