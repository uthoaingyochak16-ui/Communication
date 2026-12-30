"""ভিডিও লাইব্রেরি (AI এজেন্ট → নলেজ বেস → ভিডিও লাইব্রেরি): videos from any link the team adds (video_library.py).

GET    /api/knowledge/videos                 sources, counts, switches, whether a YouTube key is set (knowledge.view)
POST   /api/knowledge/videos/sources         add a channel / playlist / video / page link, then read it (knowledge.edit)
DELETE /api/knowledge/videos/sources/{sid}   remove a link; its untouched videos are soft-deleted (knowledge.edit)
POST   /api/knowledge/videos/sync            read every link now (knowledge.edit)
PUT    /api/knowledge/videos/settings        AI summary / auto-update (knowledge.approve); YouTube API key (knowledge.admin)
The key itself is never sent back — only whether one is set.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, video_library
from ..database import get_db
from ..permissions import has_perm, require_perm

router = APIRouter(prefix="/api/knowledge/videos", tags=["knowledge"])


@router.get("")
def overview(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    out = video_library.overview(db)
    db.commit()
    return out


class SourceIn(BaseModel):
    url: str = Field(..., min_length=4, max_length=1000)


@router.post("/sources")
async def add_source(payload: SourceIn, db: Session = Depends(get_db),
                     me: models.User = Depends(require_perm("knowledge.edit"))):
    try:
        source = await video_library.add_source(db, payload.url, me)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    started = video_library.run_in_background(source["sid"])
    return {"source": source, "started": started, **video_library.overview(db)}


@router.delete("/sources/{sid}")
def remove_source(sid: str, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.edit"))):
    try:
        removed = video_library.remove_source(db, sid)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="এই লিংক তালিকায় নেই") from exc
    return {"removed": removed, **video_library.overview(db)}


@router.post("/sync")
async def sync_now(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.edit"))):
    if not video_library.settings(db)["sources"]:
        raise HTTPException(status_code=400, detail="আগে একটি লিংক যোগ করুন")
    if not video_library.run_in_background():
        raise HTTPException(status_code=409, detail="ভিডিও আনা চলছে — একটু পরে দেখুন")
    return {"started": True}


class SettingsIn(BaseModel):
    ai_summary: Optional[bool] = None
    auto_update: Optional[bool] = None
    api_key: Optional[str] = Field(None, max_length=200)  # "" = remove the key


@router.put("/settings")
def save_settings(payload: SettingsIn, db: Session = Depends(get_db),
                  me: models.User = Depends(require_perm("knowledge.approve"))):
    if payload.api_key is not None:
        if not has_perm(db, me, "knowledge.admin"):
            raise HTTPException(status_code=403, detail="YouTube API কী বদলাতে knowledge.admin অনুমতি লাগে")
        key = payload.api_key.strip()
        if key and (len(key) < 20 or " " in key):
            raise HTTPException(status_code=400, detail="API কী ঠিক মনে হচ্ছে না")
        video_library.set_api_key(db, key)
    changes = {k: v for k, v in (("ai_summary", payload.ai_summary), ("auto_update", payload.auto_update)) if v is not None}
    if changes:
        video_library.save_settings(db, **changes)
    return video_library.overview(db)
