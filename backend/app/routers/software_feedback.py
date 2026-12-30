from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, selectinload

from .. import models, permissions, schemas
from ..auth import get_current_user
from ..database import get_db
from ..models import bd_now


router = APIRouter(prefix="/api/software-feedback", tags=["software-feedback"])


def _require_group(db: Session, user: models.User) -> None:
    """A brand-new account in no group has no Feedback option (user's rule, 2026-12-09)."""
    if permissions.is_ungrouped_new_user(db, user):
        raise HTTPException(status_code=403, detail="গ্রুপে যোগ দেওয়ার পর ফিডব্যাক পাঠাতে পারবেন।")


def _out(row: models.SoftwareFeedback, viewer: models.User) -> schemas.SoftwareFeedbackOut:
    is_super = bool(viewer.is_super_admin)
    return schemas.SoftwareFeedbackOut(
        id=row.id,
        user_id=row.user_id,
        user_name=row.user.name if row.user else "অজানা ইউজার",
        user_email=row.user.email if row.user else "",
        category=row.category,
        subject=row.subject,
        message=row.message,
        reply=row.reply,
        replied_by_name=row.replier.name if row.replier else "",
        replied_at=row.replied_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        unread=row.super_admin_read_at is None if is_super else bool(row.reply and row.user_read_at is None),
    )


@router.get("", response_model=list[schemas.SoftwareFeedbackOut])
def list_feedback(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    _require_group(db, current_user)
    query = db.query(models.SoftwareFeedback).options(
        selectinload(models.SoftwareFeedback.user),
        selectinload(models.SoftwareFeedback.replier),
    )
    if not current_user.is_super_admin:
        query = query.filter(models.SoftwareFeedback.user_id == current_user.id)
    rows = query.order_by(models.SoftwareFeedback.updated_at.desc(), models.SoftwareFeedback.id.desc()).all()
    now = bd_now()
    changed = False
    for row in rows:
        if current_user.is_super_admin and row.super_admin_read_at is None:
            row.super_admin_read_at = now
            changed = True
        elif not current_user.is_super_admin and row.reply and row.user_read_at is None:
            row.user_read_at = now
            changed = True
    result = [_out(row, current_user) for row in rows]
    if changed:
        db.commit()
    return result


@router.get("/unread-count")
def unread_count(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if permissions.is_ungrouped_new_user(db, current_user):
        return {"count": 0}  # no Feedback option yet: no badge either
    query = db.query(models.SoftwareFeedback.id)
    if current_user.is_super_admin:
        query = query.filter(models.SoftwareFeedback.super_admin_read_at.is_(None))
    else:
        query = query.filter(
            models.SoftwareFeedback.user_id == current_user.id,
            models.SoftwareFeedback.reply != "",
            models.SoftwareFeedback.user_read_at.is_(None),
        )
    return {"count": query.count()}


@router.post("", response_model=schemas.SoftwareFeedbackOut)
def create_feedback(
    payload: schemas.SoftwareFeedbackCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    _require_group(db, current_user)
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="ফিডব্যাক লিখুন")
    category = payload.category.strip().lower()
    if category not in {"feedback", "complaint", "problem", "suggestion"}:
        category = "feedback"
    row = models.SoftwareFeedback(
        user_id=current_user.id,
        category=category,
        subject=payload.subject.strip()[:200],
        message=message,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    row.user = current_user
    return _out(row, current_user)


@router.patch("/{feedback_id}/reply", response_model=schemas.SoftwareFeedbackOut)
def reply_feedback(
    feedback_id: int,
    payload: schemas.SoftwareFeedbackReply,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if not current_user.is_super_admin:
        raise HTTPException(status_code=403, detail="শুধু সুপার অ্যাডমিন উত্তর দিতে পারবেন")
    row = db.query(models.SoftwareFeedback).options(
        selectinload(models.SoftwareFeedback.user),
    ).filter(models.SoftwareFeedback.id == feedback_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="ফিডব্যাক পাওয়া যায়নি")
    reply = payload.reply.strip()
    if not reply:
        raise HTTPException(status_code=400, detail="উত্তর লিখুন")
    now = bd_now()
    row.reply = reply
    row.replied_by = current_user.id
    row.replied_at = now
    row.user_read_at = None
    row.super_admin_read_at = now
    db.commit()
    db.refresh(row)
    row.replier = current_user
    return _out(row, current_user)
