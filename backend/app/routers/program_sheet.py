"""AI এজেন্ট → নলেজ বেস → শিট → প্রোগ্রাম তালিকা: the permanent, self-updating program sheet and its waiting list.

GET  /api/knowledge/programs            source address, when it last updated, how many are waiting
PUT  /api/knowledge/programs/source     change the source address
POST /api/knowledge/programs/sync       update now
GET  /api/knowledge/programs/waitlist   guests waiting for a program (done=1: also those already told)
DELETE /api/knowledge/programs/waitlist/{id}
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, program_sheet
from ..database import get_db
from ..permissions import require_perm

router = APIRouter(prefix="/api/knowledge/programs", tags=["program-sheet"])


@router.get("")
def program_state(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    sheet = program_sheet.ensure_sheet(db)
    waiting = db.query(models.ProgramWaiter).filter(models.ProgramWaiter.notified_at.is_(None)).count()
    return {"sheet_id": sheet.id, "source": program_sheet.source_url(db), "updated_at": sheet.reviewed_at, "waiting": waiting}


class SourceIn(BaseModel):
    url: str = Field(min_length=8, max_length=300)


@router.put("/source")
def set_source(payload: SourceIn, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.edit"))):
    if not payload.url.startswith("https://"):
        raise HTTPException(status_code=422, detail="ঠিকানা https:// দিয়ে শুরু হতে হবে")
    program_sheet.set_source(db, payload.url.strip())
    return {"source": payload.url.strip()}


@router.post("/sync")
async def sync_now(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.edit"))):
    result = await program_sheet.sync(db)
    if not result.get("ok"):
        raise HTTPException(status_code=502, detail=f"প্রোগ্রাম আনা যায়নি: {result.get('error')}")
    return result


@router.get("/waitlist")
def get_waitlist(done: bool = False, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    return {"items": program_sheet.waiters(db, include_done=done)}


@router.delete("/waitlist/{waiter_id}")
def delete_waiter(waiter_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.edit"))):
    row = db.get(models.ProgramWaiter, waiter_id)
    if row is None:
        raise HTTPException(status_code=404, detail="পাওয়া যায়নি")
    db.delete(row)
    db.commit()
    return {"ok": True}
