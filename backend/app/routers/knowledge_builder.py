"""AI-এর বানানো নলেজ (AI এজেন্ট → AI-কে শেখানো): what the AI drafted from new / repeated guest topics, for review.

GET  /api/knowledge/builder                 settings, running, counts, drafts (?status=pending|approved|rejected|all)
PUT  /api/knowledge/builder/settings        on / off, how often, how many (knowledge.approve)
POST /api/knowledge/builder/run             look for topics now (knowledge.edit)
POST /api/knowledge/builder/{qa_id}/decide  approve (with edits) or reject one draft (knowledge.approve)
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import knowledge_builder, models
from ..database import get_db
from ..permissions import require_perm

router = APIRouter(prefix="/api/knowledge/builder", tags=["knowledge"])


@router.get("")
def overview(status: str = "pending", db: Session = Depends(get_db),
             _me: models.User = Depends(require_perm("knowledge.view"))):
    if status not in ("pending", "approved", "rejected", "all"):
        status = "pending"
    return {"settings": knowledge_builder.settings(db), "running": knowledge_builder.running(),
            "counts": knowledge_builder.counts(db), "items": knowledge_builder.items(db, status)}


class BuilderSettings(BaseModel):
    enabled: Optional[bool] = None
    every_hours: Optional[int] = Field(None, ge=1, le=168)
    min_repeats: Optional[int] = Field(None, ge=2, le=50)
    max_per_run: Optional[int] = Field(None, ge=1, le=30)
    days: Optional[int] = Field(None, ge=1, le=180)


@router.put("/settings")
def save_settings(payload: BuilderSettings, db: Session = Depends(get_db),
                  _me: models.User = Depends(require_perm("knowledge.approve"))):
    out = knowledge_builder.save_settings(db, payload.model_dump(exclude_none=True))
    db.commit()
    return out


@router.post("/run")
def run_now(_db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.edit"))):
    if not knowledge_builder.run_in_background(force=True):
        raise HTTPException(status_code=409, detail="AI এখন খুঁজছে — একটু পরে দেখুন")
    return {"started": True}


class Decision(BaseModel):
    approve: bool
    question: Optional[str] = Field(None, max_length=1000)
    answer: Optional[str] = Field(None, max_length=4000)
    keywords: Optional[str] = Field(None, max_length=500)
    category: Optional[str] = Field(None, max_length=60)
    reason: str = Field("", max_length=500)


@router.post("/{qa_id}/decide")
def decide(qa_id: int, payload: Decision, db: Session = Depends(get_db),
           me: models.User = Depends(require_perm("knowledge.approve"))):
    edits = {k: v for k, v in payload.model_dump().items() if k in ("question", "answer", "keywords", "category") and v is not None}
    if payload.approve and "answer" in edits and not edits["answer"].strip():
        raise HTTPException(status_code=400, detail="উত্তর খালি রাখা যাবে না")
    item = knowledge_builder.decide(db, qa_id, me, payload.approve, edits, payload.reason)
    db.commit()
    return item
