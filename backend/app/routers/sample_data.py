"""Demo data for trying the AI agent, the knowledge base and the Social Inbox (AI এজেন্ট → সেটআপ গাইড)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import models, sample_data as demo_data
from ..database import get_db
from ..permissions import require_perm

router = APIRouter(prefix="/api/demo-data", tags=["demo-data"])


@router.get("")
def demo_state(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    return {"present": demo_data.present(db)}


@router.post("")
def add_demo(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    """Adds (or renews) the demo set; real data is never touched."""
    return {"added": demo_data.seed(db), "present": True}


@router.delete("")
def remove_demo(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    return {"removed": demo_data.clear(db), "present": False}
