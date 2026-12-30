"""Social Inbox: the Meta Business Suite tools — conversation labels, chat buttons (ice breakers / menu), the comment
keyword filter, Lead Ads import, Page insights and Page reviews. The work is in the social_* modules named below;
this file only checks who may do what.

  labels           social_labels.py          see / put on: social.view (+ the conversation's access); manage: social.manage
  chat buttons     social_chat_buttons.py    social.manage
  comment filter   social_comment_filter.py  see: social.comments; change: social.manage
  Lead Ads         social_lead_ads.py        social.leads
  Page insights    social_page_insights.py   social.view
  reviews          social_reviews.py         social.comments
"""
from __future__ import annotations

from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import (models, social_bot, social_chat_buttons, social_comment_filter, social_config, social_labels,
                social_lead_ads, social_page_insights, social_reviews)
from ..database import get_db
from ..permissions import require_perm
from .social import _contact

router = APIRouter(prefix="/api/social", tags=["social-meta"])


# ── labels ───────────────────────────────────────────────────────────────


class LabelIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    color: str = "blue"


class LabelPatch(BaseModel):
    name: Optional[str] = Field(default=None, max_length=60)
    color: Optional[str] = None


class ContactLabelsIn(BaseModel):
    label_ids: list[int] = Field(default_factory=list)


def _label(db: Session, label_id: int) -> models.SocialLabel:
    label = db.get(models.SocialLabel, label_id)
    if label is None:
        raise HTTPException(status_code=404, detail="লেবেল পাওয়া যায়নি")
    return label


@router.get("/labels")
def list_labels(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    used = dict(db.query(models.SocialContactLabel.label_id, func.count(models.SocialContactLabel.id))
                .group_by(models.SocialContactLabel.label_id).all())
    return {"labels": [social_labels.out(lb, used.get(lb.id, 0)) for lb in social_labels.all_labels(db)],
            "colors": list(social_labels.COLORS)}


@router.post("/labels")
def create_label(payload: LabelIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.manage"))):
    name = social_labels.clean_name(payload.name)
    if not name:
        raise HTTPException(status_code=400, detail="লেবেলের নাম দিন")
    if db.query(models.SocialLabel).count() >= social_labels.MAX_LABELS:
        raise HTTPException(status_code=400, detail=f"সর্বোচ্চ {social_labels.MAX_LABELS}টি লেবেল রাখা যায়")
    if db.query(models.SocialLabel.id).filter(func.lower(models.SocialLabel.name) == name.lower()).first():
        raise HTTPException(status_code=409, detail="এই নামে লেবেল আগেই আছে")
    label = models.SocialLabel(name=name, color=social_labels.clean_color(payload.color), created_by=me.id)
    db.add(label)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="এই নামে লেবেল আগেই আছে")
    return social_labels.out(label)


@router.patch("/labels/{label_id}")
def update_label(label_id: int, payload: LabelPatch, db: Session = Depends(get_db),
                 _me: models.User = Depends(require_perm("social.manage"))):
    label = _label(db, label_id)
    if payload.name is not None:
        name = social_labels.clean_name(payload.name)
        if not name:
            raise HTTPException(status_code=400, detail="লেবেলের নাম দিন")
        clash = db.query(models.SocialLabel.id).filter(func.lower(models.SocialLabel.name) == name.lower(),
                                                       models.SocialLabel.id != label.id).first()
        if clash:
            raise HTTPException(status_code=409, detail="এই নামে লেবেল আগেই আছে")
        label.name = name
    if payload.color is not None:
        label.color = social_labels.clean_color(payload.color)
    db.commit()
    return social_labels.out(label)


@router.delete("/labels/{label_id}")
def delete_label(label_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    social_labels.delete_label(db, _label(db, label_id))
    db.commit()
    return {"ok": True}


@router.put("/contacts/{contact_id}/labels")
def set_contact_labels(contact_id: int, payload: ContactLabelsIn, db: Session = Depends(get_db),
                       me: models.User = Depends(require_perm("social.view"))):
    contact = _contact(db, contact_id, me)
    labels = social_labels.set_for_contact(db, contact, payload.label_ids, me.id)
    db.commit()
    from .. import social_comments

    social_comments.publish()  # other open inboxes refresh their list
    return {"labels": labels}


# ── chat buttons (ice breakers / persistent menu / Get Started) ──────────


def _button_channel(db: Session, channel_id: str) -> dict:
    channel = social_config.get_channel(db, channel_id)
    if channel is None or channel["channel"] not in social_chat_buttons.PLATFORMS:
        raise HTTPException(status_code=404, detail="Messenger Page / Instagram অ্যাকাউন্ট পাওয়া যায়নি")
    return channel


@router.get("/chat-buttons")
def list_chat_buttons(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    return {"accounts": [
        {"channel_id": c["id"], "channel": c["channel"], "name": c["display_name"] or c["external_id"], "active": bool(c["active"]),
         "config": social_chat_buttons.get(db, c)}
        for c in social_config.list_channels(db) if c["channel"] in social_chat_buttons.PLATFORMS and c["id"]
    ], "limits": {"ice_breakers": social_chat_buttons.MAX_ICE, "menu": social_chat_buttons.MAX_MENU}}


@router.put("/chat-buttons/{channel_id}")
def save_chat_buttons(channel_id: str, payload: dict[str, Any], db: Session = Depends(get_db),
                      _me: models.User = Depends(require_perm("social.manage"))):
    return social_chat_buttons.save(db, _button_channel(db, channel_id), payload)


@router.post("/chat-buttons/{channel_id}/push")
async def push_chat_buttons(channel_id: str, db: Session = Depends(get_db),
                            _me: models.User = Depends(require_perm("social.manage"))):
    return await social_chat_buttons.push(db, _button_channel(db, channel_id))


@router.post("/chat-buttons/{channel_id}/check")
async def check_chat_buttons(channel_id: str, db: Session = Depends(get_db),
                             _me: models.User = Depends(require_perm("social.manage"))):
    """Read what Meta really keeps for this account now (nothing is changed on Meta)."""
    return await social_chat_buttons.check(db, _button_channel(db, channel_id))


@router.post("/chat-buttons/{channel_id}/remove")
async def remove_chat_buttons(channel_id: str, db: Session = Depends(get_db),
                              _me: models.User = Depends(require_perm("social.manage"))):
    return await social_chat_buttons.remove(db, _button_channel(db, channel_id))


# ── comment keyword filter ───────────────────────────────────────────────


class FilterTestIn(BaseModel):
    text: str = Field(default="", max_length=4000)


@router.get("/comment-filter")
def get_comment_filter(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.comments"))):
    return social_comment_filter.load(db)


@router.put("/comment-filter")
def put_comment_filter(payload: dict[str, Any], db: Session = Depends(get_db),
                       _me: models.User = Depends(require_perm("social.manage"))):
    return social_comment_filter.save(db, payload)


@router.post("/comment-filter/test")
def test_comment_filter(payload: FilterTestIn, db: Session = Depends(get_db),
                        _me: models.User = Depends(require_perm("social.comments"))):
    cfg = social_comment_filter.load(db)
    return {"word": social_comment_filter.matched_word(cfg, payload.text), "enabled": cfg["enabled"], "action": cfg["action"]}


# ── Lead Ads ─────────────────────────────────────────────────────────────


@router.post("/lead-ads/sync")
async def sync_lead_ads(channel_id: Optional[str] = None, db: Session = Depends(get_db),
                        _me: models.User = Depends(require_perm("social.leads"))):
    return await social_lead_ads.sync(db, channel_id)


# ── Page insights ────────────────────────────────────────────────────────


def _dates(start: Optional[date], end: Optional[date]) -> None:
    if start and end and start > end:
        raise HTTPException(status_code=400, detail="শুরুর তারিখ শেষের তারিখের পরে হতে পারে না")


@router.get("/page-insights")
def page_insights(days: int = Query(28, ge=1, le=366), channel_id: Optional[str] = None,
                  start: Optional[date] = None, end: Optional[date] = None, db: Session = Depends(get_db),
                  _me: models.User = Depends(require_perm("social.view"))):
    """The last `days` days, or the calendar's start..end (at most a year, not older than two years)."""
    _dates(start, end)
    return social_page_insights.report(db, channel_id, days, start, end)


@router.post("/page-insights/refresh")
async def refresh_page_insights(channel_id: Optional[str] = None, days: int = Query(28, ge=1, le=366),
                                start: Optional[date] = None, end: Optional[date] = None, db: Session = Depends(get_db),
                                _me: models.User = Depends(require_perm("social.view"))):
    """Read Meta's numbers again — for the chosen period too, so an older calendar range gets its data."""
    _dates(start, end)
    if start is None and end is None:
        result = await social_page_insights.refresh(db, channel_id, max(days, 28))
    else:
        result = await social_page_insights.refresh(db, channel_id, days, start, end)
    return {**result, "report": social_page_insights.report(db, channel_id, days, start, end)}


# ── Page reviews ─────────────────────────────────────────────────────────


class ReviewReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)


def _review_out(r: models.SocialPageReview, names: dict[str, str], users: dict[str, str]) -> dict[str, Any]:
    return {"id": r.id, "channel_id": r.channel_id, "page": names.get(r.channel_id, ""), "reviewer_name": r.reviewer_name or "",
            "recommendation": r.recommendation or "", "rating": r.rating, "text": r.text or "", "created_time": r.created_time,
            "can_reply": bool(r.story_id), "reply_text": r.reply_text or "", "replied_at": r.replied_at,
            "replied_by": users.get(r.replied_by or "", ""),
            "link": f"https://www.facebook.com/{r.story_id}" if r.story_id else ""}


@router.get("/reviews")
def list_reviews(channel_id: Optional[str] = None, kind: str = Query("", pattern="^(|positive|negative|unreplied)$"),
                 limit: int = Query(200, ge=1, le=500), db: Session = Depends(get_db),
                 _me: models.User = Depends(require_perm("social.comments"))):
    query = db.query(models.SocialPageReview)
    if channel_id:
        query = query.filter(models.SocialPageReview.channel_id == channel_id)
    base = query
    if kind in ("positive", "negative"):
        query = query.filter(models.SocialPageReview.recommendation == kind)
    elif kind == "unreplied":
        query = query.filter(models.SocialPageReview.replied_at.is_(None))
    rows = query.order_by(models.SocialPageReview.created_time.desc(), models.SocialPageReview.id.desc()).limit(limit).all()
    names = {c.id: c.display_name or c.external_id or "" for c in db.query(models.SocialChannel).all()}
    users = {u.id: u.name or u.username or "" for u in db.query(models.User).filter(
        models.User.id.in_({r.replied_by for r in rows if r.replied_by} or {""})).all()}
    counts = {
        "all": base.count(),
        "positive": base.filter(models.SocialPageReview.recommendation == "positive").count(),
        "negative": base.filter(models.SocialPageReview.recommendation == "negative").count(),
        "unreplied": base.filter(models.SocialPageReview.replied_at.is_(None)).count(),
    }
    return {"reviews": [_review_out(r, names, users) for r in rows], "counts": counts,
            "pages": [{"id": c["id"], "name": c["display_name"] or c["external_id"]} for c in social_reviews.pages(db)]}


@router.post("/reviews/sync")
async def sync_reviews(channel_id: Optional[str] = None, db: Session = Depends(get_db),
                       _me: models.User = Depends(require_perm("social.comments"))):
    return await social_reviews.sync(db, channel_id)


@router.post("/reviews/{review_id}/reply")
async def reply_review(review_id: int, payload: ReviewReplyIn, db: Session = Depends(get_db),
                       me: models.User = Depends(require_perm("social.comments"))):
    review = db.get(models.SocialPageReview, review_id)
    if review is None:
        raise HTTPException(status_code=404, detail="রিভিউ পাওয়া যায়নি")
    try:
        await social_reviews.reply(db, review, payload.text.strip(), me.id)
    except social_bot.SocialSendError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    names = {review.channel_id: ""}
    return _review_out(review, names, {me.id: me.name or me.username or ""})
