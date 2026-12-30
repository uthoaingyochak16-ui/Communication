"""AI-এর টপিক ডকুমেন্ট (AI এজেন্ট → AI-কে শেখানো): the AI's own topic database, its preset role / limits, review.

GET  /api/knowledge/topics                       settings, documents, review queue, what was tried (knowledge.view)
PUT  /api/knowledge/topics/settings              role, character, limits, publish mode (knowledge.approve)
POST /api/knowledge/topics/run                   write documents for new unanswered topics now (knowledge.edit)
POST /api/knowledge/topics/review/{key}          approve (with edits) or reject a waiting document (knowledge.approve)
PUT  /api/knowledge/topics/docs/{row_id}         a person edits a document — the AI never overwrites it then (knowledge.edit)
DELETE /api/knowledge/topics/docs/{row_id}       remove (soft; restorable on the sheet page) (knowledge.edit)
"""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, topic_docs
from ..database import get_db
from ..permissions import require_perm

router = APIRouter(prefix="/api/knowledge/topics", tags=["knowledge"])


@router.get("")
def overview(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    topic_docs.ensure_sheet(db)
    db.commit()
    return topic_docs.overview(db)


class TopicSettings(BaseModel):
    enabled: Optional[bool] = None
    publish: Optional[Literal["auto", "review"]] = None
    role: Optional[str] = Field(None, max_length=1000)
    character: Optional[str] = Field(None, max_length=600)
    allowed_topics: Optional[str] = Field(None, max_length=2000)
    forbidden_topics: Optional[str] = Field(None, max_length=2000)
    general_knowledge: Optional[bool] = None
    build_before_reply: Optional[bool] = None
    max_words: Optional[int] = Field(None, ge=150, le=1500)
    max_per_run: Optional[int] = Field(None, ge=1, le=20)


@router.put("/settings")
def save_settings(payload: TopicSettings, db: Session = Depends(get_db),
                  _me: models.User = Depends(require_perm("knowledge.approve"))):
    out = topic_docs.save_settings(db, payload.model_dump(exclude_none=True))
    db.commit()
    return out


@router.post("/run")
def run_now(_db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.edit"))):
    if not topic_docs.run_in_background():
        raise HTTPException(status_code=409, detail="AI এখন লিখছে — একটু পরে দেখুন")
    return {"started": True}


class Doc(BaseModel):
    title: Optional[str] = Field(None, max_length=200)
    summary: Optional[str] = Field(None, max_length=1500)
    details: Optional[str] = Field(None, max_length=8000)
    faq: Optional[str] = Field(None, max_length=8000)
    keywords: Optional[str] = Field(None, max_length=500)


class Decision(Doc):
    approve: bool


@router.post("/review/{key}")
def decide(key: str, payload: Decision, db: Session = Depends(get_db),
           me: models.User = Depends(require_perm("knowledge.approve"))):
    out = topic_docs.decide(db, key, me, payload.approve, payload.model_dump(exclude={"approve"}, exclude_none=True))
    db.commit()
    return out


@router.put("/docs/{row_id}")
def edit_doc(row_id: int, payload: Doc, db: Session = Depends(get_db),
             me: models.User = Depends(require_perm("knowledge.edit"))):
    topic_docs.edit_doc(db, row_id, me, payload.model_dump(exclude_none=True))
    db.commit()
    return {"ok": True}


@router.delete("/docs/{row_id}")
def delete_doc(row_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    topic_docs.delete_doc(db, row_id, me)
    db.commit()
    return {"ok": True}
