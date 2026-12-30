"""AI এজেন্ট → semantic (meaning-based) search for the inbox AI: settings, status, index now, try a search.

GET  /api/social/ai/semantic          settings + how much is indexed (the key itself is never returned)
PUT  /api/social/ai/semantic          settings (the API key only by a super admin)
POST /api/social/ai/semantic/reindex  embed what is new / changed now
POST /api/social/ai/semantic/test     the entries closest in meaning to a question
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, social_semantic
from ..database import get_db
from ..permissions import has_perm, require_perm
from ..auth import get_current_user

router = APIRouter(prefix="/api/social/ai/semantic", tags=["ai-semantic"])


@router.get("")
def get_semantic(db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    if not (has_perm(db, me, "social.view") or has_perm(db, me, "ai.setup")):
        raise HTTPException(status_code=403, detail="এই তথ্য দেখার অনুমতি নেই")
    return social_semantic.status(db)


class SemanticIn(BaseModel):
    enabled: bool = False
    provider: str = Field("local", max_length=40)
    model: str = Field("", max_length=120)
    endpoint: str = Field("", max_length=300)
    use_main_key: bool = True
    min_similarity: float = Field(0.3, ge=0.05, le=0.9)
    api_key: Optional[str] = Field(None, max_length=400)  # None = keep the saved one


@router.put("")
async def put_semantic(payload: SemanticIn, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("ai.setup"))):
    if payload.provider not in social_semantic.PROVIDERS:
        raise HTTPException(status_code=422, detail="অজানা প্রোভাইডার")
    if payload.endpoint and not payload.endpoint.startswith("https://"):
        raise HTTPException(status_code=422, detail="ঠিকানা https:// দিয়ে শুরু হতে হবে")
    data = payload.model_dump(exclude={"api_key"})
    cfg = social_semantic.save(db, data, payload.api_key)
    if cfg["enabled"]:
        try:  # check the key / model at once instead of failing quietly later
            await social_semantic.embed(db, cfg, ["পরীক্ষা"], query=True, timeout=15)
        except social_semantic.EmbedError as exc:
            social_semantic.save(db, {"enabled": False})
            raise HTTPException(status_code=409, detail=f"চালু করা যায়নি: {exc}")
    return social_semantic.status(db)


@router.post("/reindex")
async def reindex(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("ai.setup"))):
    if not social_semantic.load(db)["enabled"]:
        raise HTTPException(status_code=409, detail="আগে অর্থ মিলিয়ে খোঁজা চালু করুন")
    result = await social_semantic.sync_index(db, budget=2000)
    return {**result, "status": social_semantic.status(db)}


class TestIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


@router.post("/test")
async def test_search(payload: TestIn, db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    if not (has_perm(db, me, "social.view") or has_perm(db, me, "ai.setup")):
        raise HTTPException(status_code=403, detail="এই তথ্য দেখার অনুমতি নেই")
    from .. import social_rag

    found = await social_semantic.search(db, payload.question, 6)
    qa = social_rag.qa_hits(db, found["qa"])
    rows = social_rag.sheet_hits(db, found["sheet"])
    return {"items": sorted([{"type": "qa", "title": h["question"][:200], "score": h["score"]} for h in qa]
                            + [{"type": "sheet", "title": f"{r['sheet']}: {r['text'][:160]}", "score": r["score"]} for r in rows],
                            key=lambda x: -x["score"])}
