"""Ready replies while staff write one: in a Social Inbox conversation and on a post comment (কমেন্ট tab).

POST /api/social/suggest/contact/{contact_id}   3 replies to the guest's latest message
POST /api/social/suggest/comment/{comment_id}   3 replies to a comment
Both need AI এজেন্ট → রিপ্লাই সাজেশন to be on (Social Inbox → পোস্ট → AI), and an AI model.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, social_access, social_ai, social_config, social_post_ai
from ..database import get_db
from ..permissions import require_perm

router = APIRouter(prefix="/api/social/suggest", tags=["ai-suggest"])


def _ready(db: Session) -> None:
    if not social_post_ai.load(db)["suggestions"]:
        raise HTTPException(status_code=409, detail="AI রিপ্লাই সাজেশন বন্ধ আছে (AI এজেন্ট সেটিংসে চালু করুন)")


async def _run(coro):
    try:
        return {"suggestions": await coro}
    except social_ai.AiUnavailable:
        raise HTTPException(status_code=409, detail="AI মডেল সেট করা নেই")
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - the model timed out / failed: say so instead of a 500
        raise HTTPException(status_code=502, detail=f"AI উত্তর দিতে পারেনি: {str(exc)[:120]}")


@router.post("/contact/{contact_id}")
async def suggest_for_contact(contact_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    _ready(db)
    contact = db.query(models.SocialContact).filter(models.SocialContact.id == contact_id).first()
    if contact is None:
        raise HTTPException(status_code=404, detail="কথোপকথন পাওয়া যায়নি")
    social_access.check_contact(db, me, contact)
    return await _run(social_post_ai.inbox_suggestions(db, contact))


@router.post("/comment/{comment_id}")
async def suggest_for_comment(comment_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.comments"))):
    _ready(db)
    c = db.query(models.SocialPostComment).filter(models.SocialPostComment.id == comment_id).first()
    if c is None:
        raise HTTPException(status_code=404, detail="কমেন্ট পাওয়া যায়নি")
    post = db.query(models.SocialPost).filter(models.SocialPost.post_id == c.post_id).first()
    thread = []
    if c.parent_id and c.parent_id != c.post_id:
        parent = db.query(models.SocialPostComment).filter(models.SocialPostComment.comment_id == c.parent_id).first()
        if parent:
            thread.append(f"{parent.from_name}: {parent.message}")
    channel = social_config.get_channel(db, c.channel_id) if c.channel_id else None
    stub = post or models.SocialPost(post_id=c.post_id, message=c.post_text or "", platform=c.platform)
    return await _run(social_post_ai.suggestions(db, stub, c.message or "", thread, (channel or {}).get("display_name") or "Page"))
