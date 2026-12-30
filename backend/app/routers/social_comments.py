"""Social Inbox → কমেন্ট: comments on the connected Facebook Pages' and Instagram accounts' posts.

Staff read them, reply, like (Facebook only), hide / show again, delete, mark done, or send the commenter one
Messenger message. "Scan" reads the comments already on the latest posts (see social_comments.py)."""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import models, social_bot, social_comments, social_config, social_demo, social_mentions, social_posts
from ..database import get_db
from ..models import bd_now
from ..permissions import require_perm

router = APIRouter(prefix="/api/social/comments", tags=["social-comments"])

GROUPS = {"todo": ("new",), "done": ("replied", "done"), "removed": ("hidden", "deleted")}


class CommentOut(BaseModel):
    id: int
    channel_id: Optional[str] = None
    channel_name: str = ""
    platform: str
    page_id: str
    post_id: str = ""
    comment_id: str = ""
    from_name: str
    message: str
    post_text: str
    post_url: str
    comment_url: str
    status: str
    liked: bool
    private_replied: bool
    reply_text: str
    replied_by_name: str = ""
    replied_at: Optional[datetime] = None
    error: str
    from_id: str = ""
    avatar: str = ""  # the commenter's profile picture (Facebook, when Meta lets this Page's token see it)
    profile_url: str = ""  # opens the commenter's profile on Facebook / Instagram
    in_thread: bool
    source: str
    received_at: Optional[datetime] = None


def _posts(db: Session, rows: list[models.SocialPostComment]) -> dict[str, models.SocialPost]:
    """The posts of these comments (the post's text is kept once, in social_posts)."""
    ids = list({c.post_id for c in rows})
    return {p.post_id: p for p in db.query(models.SocialPost).filter(models.SocialPost.post_id.in_(ids or [""])).all()}


def _out(c: models.SocialPostComment, names: dict[str, str], posts: Optional[dict[str, models.SocialPost]] = None,
         avatars: Optional[dict[str, str]] = None) -> CommentOut:
    post = (posts or {}).get(c.post_id)
    post_text = (post.message if post else "") or c.post_text or ""  # older rows still carry a copy
    if c.platform == "instagram":
        post_url = comment_url = (post.permalink if post else "") or c.post_url or ""
    else:
        page, _, post = c.post_id.partition("_")
        post_url = f"https://www.facebook.com/{page}/posts/{post or page}"
        comment_url = f"https://www.facebook.com/{c.comment_id}"
    return CommentOut(
        id=c.id, channel_id=c.channel_id, channel_name=names.get(c.channel_id or "", ""), platform=c.platform,
        page_id=c.page_id or "", post_id=c.post_id or "", comment_id=c.comment_id or "", from_name=c.from_name or "", message=c.message or "", post_text=post_text[:600],
        post_url=post_url, comment_url=comment_url, status=c.status, liked=bool(c.liked),
        private_replied=bool(c.private_replied), reply_text=c.reply_text or "",
        replied_by_name=(c.replier.username or c.replier.name or "") if c.replier else "", replied_at=c.replied_at,
        error=c.error or "", in_thread=bool(c.parent_id and c.parent_id != c.post_id), source=c.source or "",
        from_id=c.from_id or "", avatar=(avatars or {}).get(c.from_id or "", ""),
        profile_url=social_posts.profile_url(c.platform, c.from_id, c.from_name or "") if not social_demo.is_demo(c.comment_id) else "",
        received_at=c.received_at,
    )


def _channel_names(db: Session) -> dict[str, str]:
    return {row.id: row.display_name or row.external_id or "" for row in db.query(models.SocialChannel).all()}


def _comment(db: Session, comment_id: int) -> models.SocialPostComment:
    c = db.query(models.SocialPostComment).filter(models.SocialPostComment.id == comment_id).first()
    if c is None:
        raise HTTPException(status_code=404, detail="কমেন্ট পাওয়া যায়নি")
    return c


def _channel(db: Session, c: models.SocialPostComment) -> dict:
    channel = social_config.get_channel(db, c.channel_id) if c.channel_id else None
    if not channel or not channel["active"]:
        raise HTTPException(status_code=409, detail="এই Page/অ্যাকাউন্ট এখন সংযুক্ত নেই (সেটআপ দেখুন)")
    return channel


async def _on_platform(db: Session, c: models.SocialPostComment, action, *args):
    """Run one Graph action with the comment's channel. A demo comment is only changed here."""
    if social_demo.is_demo(c.comment_id):
        return None
    return await action(_channel(db, c), c, *args)


def _done(db: Session, c: models.SocialPostComment) -> CommentOut:
    db.commit()
    db.refresh(c)
    social_comments.publish(c.id)
    return _out(c, _channel_names(db), _posts(db, [c]))


@router.get("")
async def list_comments(
    group: Optional[str] = None,
    platform: Optional[str] = None,
    channel_id: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = Query(100, ge=1, le=300),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _me: models.User = Depends(require_perm("social.comments")),
):
    base = db.query(models.SocialPostComment)
    if platform in ("facebook", "instagram"):
        base = base.filter(models.SocialPostComment.platform == platform)
    if channel_id:
        base = base.filter(models.SocialPostComment.channel_id == channel_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        base = base.filter(or_(
            models.SocialPostComment.message.ilike(like), models.SocialPostComment.from_name.ilike(like),
            models.SocialPostComment.reply_text.ilike(like),
            models.SocialPostComment.post_id.in_(db.query(models.SocialPost.post_id).filter(models.SocialPost.message.ilike(like))),
        ))
    counts = dict(base.with_entities(models.SocialPostComment.status, func.count()).group_by(models.SocialPostComment.status).all())
    rows = base
    if group in GROUPS:
        rows = rows.filter(models.SocialPostComment.status.in_(GROUPS[group]))
    rows = rows.order_by(models.SocialPostComment.id.desc()).offset(offset).limit(limit).all()
    names = _channel_names(db)
    posts = _posts(db, rows)
    avatars = await social_mentions.fill_avatars(db, rows)  # the commenters' pictures (cached; best effort)
    return {
        "items": [_out(c, names, posts, avatars) for c in rows],
        "groups": {g: sum(counts.get(s, 0) for s in st) for g, st in GROUPS.items()},
        "total": sum(counts.values()),
    }


@router.get("/permissions")
async def comment_permissions(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.comments"))):
    """Pages / Instagram accounts whose access token lacks the permissions to read or answer comments."""
    return {"problems": await social_comments.permission_problems(db)}


@router.get("/unread-count")
def new_count(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.comments"))):
    return {"count": db.query(func.count(models.SocialPostComment.id)).filter(models.SocialPostComment.status == "new").scalar() or 0}


class MentionIn(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=160)


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    like: bool = False
    mentions: list[MentionIn] = Field(default_factory=list, max_length=10)  # people tagged with @ (from this post)


@router.post("/{comment_id}/reply", response_model=CommentOut)
async def reply_comment(
    comment_id: int, payload: ReplyIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.comments")),
):
    c = _comment(db, comment_id)
    if c.status == "deleted":
        raise HTTPException(status_code=409, detail="কমেন্টটি মুছে ফেলা হয়েছে")
    text = payload.text.strip()
    sent, _tagged = social_mentions.for_post(db, c.platform, c.post_id, text, [m.model_dump() for m in payload.mentions])
    try:
        c.reply_comment_id = await _on_platform(db, c, social_comments.reply, sent)
    except social_bot.SocialSendError as exc:
        c.error = str(exc)[:500]
        db.commit()
        raise HTTPException(status_code=502, detail=str(exc))
    c.reply_text, c.replied_by, c.replied_at, c.error = text, me.id, bd_now(), ""
    from .. import social_posts  # the পোস্ট tab shows who wrote each Page reply

    social_posts.log_reply(db, c.post_id, c.reply_comment_id, c.comment_id, "reply", text, me.id)
    if c.status != "hidden":
        c.status = "replied"
    if payload.like and c.platform == "facebook" and not c.liked:
        try:
            await _on_platform(db, c, social_comments.like)
            c.liked = True
        except social_bot.SocialSendError as exc:
            c.error = f"রিপ্লাই গেছে, লাইক হয়নি: {exc}"[:500]
    return _done(db, c)


@router.get("/{comment_id}/people")
def comment_people(comment_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.comments"))):
    """Who can be tagged in a reply to this comment: everyone who commented on the same post."""
    c = _comment(db, comment_id)
    return social_mentions.people_on_post(db, c.platform, c.post_id)


@router.post("/{comment_id}/like", response_model=CommentOut)
async def like_comment(comment_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.comments"))):
    c = _comment(db, comment_id)
    if c.liked:
        return _out(c, _channel_names(db), _posts(db, [c]))
    try:
        await _on_platform(db, c, social_comments.like)
    except social_bot.SocialSendError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    c.liked, c.error = True, ""
    return _done(db, c)


class PrivateReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@router.post("/{comment_id}/message", response_model=CommentOut)
async def message_commenter(
    comment_id: int, payload: PrivateReplyIn, db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("social.comments")),
):
    """One Messenger message to the commenter; their answer arrives in the inbox and becomes a lead there."""
    c = _comment(db, comment_id)
    if c.private_replied:
        raise HTTPException(status_code=409, detail="এই কমেন্টে আগেই মেসেজ পাঠানো হয়েছে (প্রতি কমেন্টে একবার)")
    try:
        await _on_platform(db, c, social_comments.private_reply, payload.text.strip())
    except social_bot.SocialSendError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    c.private_replied, c.error = True, ""
    from .. import social_posts

    social_posts.log_reply(db, c.post_id, None, c.comment_id, "message", payload.text.strip(), me.id)
    if c.status == "new":
        c.status = "done"
    return _done(db, c)


@router.post("/{comment_id}/{action}", response_model=CommentOut)
async def moderate_comment(
    comment_id: int, action: Literal["hide", "unhide", "delete", "done", "reopen"], db: Session = Depends(get_db),
    _me: models.User = Depends(require_perm("social.manage")),
):
    """hide (can be undone) / unhide / delete for good on the platform; done / reopen only change the list here."""
    c = _comment(db, comment_id)
    if c.status == "deleted":
        raise HTTPException(status_code=409, detail="কমেন্টটি আগেই মুছে ফেলা হয়েছে")
    if action in ("done", "reopen"):
        c.status = "done" if action == "done" else "new"
        return _done(db, c)
    if action == "unhide" and c.status != "hidden":
        raise HTTPException(status_code=409, detail="কমেন্টটি লুকানো নেই")
    try:
        if action == "delete":
            await _on_platform(db, c, social_comments.delete)
        else:
            await _on_platform(db, c, social_comments.set_hidden, action == "hide")
    except social_bot.SocialSendError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    if action == "unhide":
        c.status = "replied" if c.replied_at else "new"
    else:
        c.status = "hidden" if action == "hide" else "deleted"
    c.error = ""
    return _done(db, c)


class ScanIn(BaseModel):
    posts: int = Field(10, ge=1, le=50)
    channel_id: Optional[str] = None


@router.post("/scan")
async def scan_comments(payload: ScanIn, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.comments"))):
    return await social_comments.scan(db, payload.channel_id, payload.posts)
