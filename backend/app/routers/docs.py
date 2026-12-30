"""Settings → সফটওয়্যার ডকুমেন্টেশন: the software's documentation, only the features this person can use."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import docs_store, models
from ..auth import get_current_user
from ..database import get_db

router = APIRouter(prefix="/api/docs", tags=["docs"])


@router.get("")
def list_docs(db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    """The table of contents: sections in order, each with its docs."""
    sections: dict[str, list] = {}
    for doc in docs_store.visible(db, me):
        sections.setdefault(doc.section, []).append(doc.brief())
    return {"sections": [{"title": title, "docs": docs} for title, docs in sections.items()]}


@router.get("/search")
def search_docs(q: str = Query("", max_length=200), db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    return {"results": docs_store.search(db, me, q, limit=12)}


@router.get("/{slug}")
def get_doc(slug: str, db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    doc = docs_store.get(db, me, slug)
    if doc is None:
        raise HTTPException(status_code=404, detail="ডকুমেন্ট পাওয়া যায়নি")
    return doc.full()
