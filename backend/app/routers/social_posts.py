"""Social Inbox → পোস্ট: every connected Facebook Page's and Instagram account's posts in one feed.

* GET  /api/social/posts                    the feed: filter, search and sort across all Pages (see `_order`)
* POST /api/social/posts/sync               read the latest posts from Meta now (the scheduler does it every few minutes)
* POST /api/social/posts                    a new Facebook Page post
* GET  /api/social/posts/{id}               one post; POST …/refresh reads it (and its views) again
* GET  /api/social/posts/{id}/comments      the whole comment thread (live from Meta, merged with the local status)
* POST /api/social/posts/{id}/comments      comment on the post / reply in a thread, as the Page
* POST /api/social/posts/{id}/like          the Page likes the post (Facebook)
* POST /api/social/posts/{id}/seen          every new comment of the post -> done
* POST /api/social/posts/{id}/comments/{comment}/{action}   like / hide / unhide / delete / message one comment

Comment rows are the same as the কমেন্ট tab's, so a reply here is "replied" there too, and the other way round.
"""
from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta
from types import SimpleNamespace
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from .. import models, social_bot, social_comments, social_config, social_posts
from ..database import get_db
from ..models import bd_now
from ..permissions import require_perm

router = APIRouter(prefix="/api/social/posts", tags=["social-posts"])

SORTS = ("smart", "activity", "newest", "oldest", "comments", "reactions", "views", "shares", "new_comments")


class PostOut(BaseModel):
    id: int
    channel_id: Optional[str] = None
    channel_name: str = ""
    platform: str
    page_id: str
    post_id: str
    message: str
    media_type: str
    picture: str
    permalink: str
    video_url: str = ""
    created_time: Optional[datetime] = None
    reactions: int
    comments: int
    shares: int
    views: Optional[int] = None
    reach: Optional[int] = None
    liked: bool
    new_comments: int = 0
    stored_comments: int = 0
    last_comment_at: Optional[datetime] = None
    last_new_at: Optional[datetime] = None
    synced_at: Optional[datetime] = None


def _permalink(p: models.SocialPost) -> str:
    if p.permalink:
        return p.permalink
    if p.platform == "facebook" and not p.post_id.startswith("demo-"):
        page, _, post = p.post_id.partition("_")
        return f"https://www.facebook.com/{page}/posts/{post or page}"
    return ""


def _out(p: models.SocialPost, names: dict[str, str], new: int = 0, last_new=None, stored: int = 0) -> PostOut:
    return PostOut(
        id=p.id, channel_id=p.channel_id, channel_name=names.get(p.channel_id or "", ""), platform=p.platform,
        page_id=p.page_id or "", post_id=p.post_id, message=p.message or "", media_type=p.media_type or "",
        picture=p.picture or "", permalink=_permalink(p), video_url=p.video_url or "", created_time=p.created_time, reactions=p.reactions or 0,
        comments=max(p.comments or 0, stored or 0), shares=p.shares or 0, views=p.views, reach=p.reach,
        liked=bool(p.liked), new_comments=int(new or 0), stored_comments=int(stored or 0),
        last_comment_at=p.last_comment_at, last_new_at=last_new, synced_at=p.synced_at,
    )


def _names(db: Session) -> dict[str, str]:
    return {row.id: row.display_name or row.external_id or "" for row in db.query(models.SocialChannel).all()}


def _comment_stats(db: Session):
    """Per post: how many comments are waiting ("new"), the newest waiting one, and how many are stored."""
    C = models.SocialPostComment
    return (db.query(C.post_id.label("post_id"),
                     func.sum(case((C.status == "new", 1), else_=0)).label("new"),
                     func.max(case((C.status == "new", C.received_at), else_=None)).label("last_new"),
                     func.count(C.id).label("stored"))
            .group_by(C.post_id).subquery())


def _order(sort: str, P, stats):
    """The feed's order. "smart" (the default) is the work queue:
    1. posts with comments nobody answered yet, the one with the most recent waiting comment first;
    2. then the rest by latest activity (newest comment, or when it was posted).
    The others are plain orders on one number / time; ties fall back to the newest post."""
    new = func.coalesce(stats.c.new, 0)
    activity = func.coalesce(P.last_comment_at, P.created_time, P.synced_at)
    newest = func.coalesce(P.created_time, P.last_comment_at)
    tail = [newest.desc().nulls_last(), P.id.desc()]
    return {
        "smart": [case((new > 0, 0), else_=1), stats.c.last_new.desc().nulls_last(), activity.desc().nulls_last(), *tail],
        "activity": [activity.desc().nulls_last(), *tail],
        "newest": tail,
        "oldest": [newest.asc().nulls_last(), P.id.asc()],
        "comments": [P.comments.desc(), *tail],
        "reactions": [P.reactions.desc(), *tail],
        "views": [P.views.desc().nulls_last(), *tail],
        "shares": [P.shares.desc(), *tail],
        "new_comments": [new.desc(), stats.c.last_new.desc().nulls_last(), *tail],
    }[sort]


def _day(value: Optional[str], end: bool = False) -> Optional[datetime]:
    if not value:
        return None
    try:
        d = date.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=422, detail="তারিখ YYYY-MM-DD আকারে দিন")
    return datetime.combine(d + timedelta(days=1), dtime.min) if end else datetime.combine(d, dtime.min)


@router.get("")
def list_posts(
    platform: Optional[str] = None,
    channel_id: Optional[str] = Query(None, description="one id, or several separated by commas"),
    q: Optional[str] = None,
    state: Optional[Literal["new", "answered", "quiet"]] = None,
    media_type: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    post_id: Optional[str] = None,
    sort: str = "smart",
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _me: models.User = Depends(require_perm("social.comments")),
):
    """The feed. `state`: new = has comments waiting for an answer; answered = has comments, none waiting;
    quiet = no comments yet."""
    if not db.query(models.SocialPost.id).first():
        social_posts.backfill_from_comments(db)  # first visit: the posts already known through comments
    P = models.SocialPost
    stats = _comment_stats(db)
    new = func.coalesce(stats.c.new, 0)
    base = db.query(P).outerjoin(stats, stats.c.post_id == P.post_id).filter(P.removed.is_(False))
    if post_id:
        base = base.filter(P.post_id == post_id)
    if platform in ("facebook", "instagram"):
        base = base.filter(P.platform == platform)
    ids = [x for x in (channel_id or "").split(",") if x.strip()]
    if ids:
        base = base.filter(P.channel_id.in_(ids))
    if q and q.strip():
        base = base.filter(P.message.ilike(f"%{q.strip()}%"))
    if media_type:
        base = base.filter(P.media_type == media_type)
    start, end = _day(date_from), _day(date_to, end=True)
    if start:
        base = base.filter(func.coalesce(P.created_time, P.last_comment_at) >= start)
    if end:
        base = base.filter(func.coalesce(P.created_time, P.last_comment_at) < end)

    # numbers for the filter chips, before the state filter narrows the list
    summary = base.with_entities(
        func.count(P.id), func.sum(case((new > 0, 1), else_=0)), func.coalesce(func.sum(new), 0),
        func.sum(case(((new == 0) & ((P.comments > 0) | (func.coalesce(stats.c.stored, 0) > 0)), 1), else_=0)),
    ).one()
    total, with_new, new_total, answered = (int(x or 0) for x in summary)

    if state == "new":
        base = base.filter(new > 0)
    elif state == "answered":
        base = base.filter(new == 0, (P.comments > 0) | (func.coalesce(stats.c.stored, 0) > 0))
    elif state == "quiet":
        base = base.filter(P.comments == 0, func.coalesce(stats.c.stored, 0) == 0)

    sort = sort if sort in SORTS else "smart"
    rows = (base.add_columns(new, stats.c.last_new, func.coalesce(stats.c.stored, 0))
            .order_by(*_order(sort, P, stats)).offset(offset).limit(limit + 1).all())
    names = _names(db)
    per_channel = dict(db.query(P.channel_id, func.count(P.id)).filter(P.removed.is_(False)).group_by(P.channel_id).all())
    last_sync = db.query(func.max(P.synced_at)).scalar()
    return {
        "items": [_out(p, names, n, ln, st) for p, n, ln, st in rows[:limit]],
        "has_more": len(rows) > limit,
        "summary": {"total": total, "with_new": with_new, "new_comments": new_total, "answered": answered,
                    "quiet": max(0, total - with_new - answered)},
        "channels": [{"id": c["id"], "name": c["display_name"] or c["external_id"], "platform": social_posts.CHANNEL_PLATFORM[c["channel"]],
                      "posts": per_channel.get(c["id"], 0)}
                     for c in social_posts.post_channels(db, real_only=False)],
        "last_sync": last_sync,
    }


class SyncIn(BaseModel):
    channel_id: Optional[str] = None
    limit: int = Field(50, ge=1, le=300)


@router.post("/sync")
async def sync_posts(payload: SyncIn, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.comments"))):
    """Read the latest `limit` posts of every connected account (or one), their numbers and views, and the
    comments on the newest ones (so the কমেন্ট tab is complete too)."""
    result = await social_posts.sync(db, payload.channel_id, payload.limit, insights=15)
    comments = await social_comments.scan(db, payload.channel_id, posts=min(payload.limit, 10))
    result["new_comments"] = comments["new"]
    result["errors"] = list(dict.fromkeys(result["errors"] + comments["errors"]))
    return result


@router.get("/ai-settings")
def get_ai_settings(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.comments"))):
    """The AI comment agent's settings and whether an AI model is set up at all."""
    from .. import social_ai, social_post_ai

    return {"settings": social_post_ai.load(db), "llm": social_ai.llm_status(db)}


class AiSettingsIn(BaseModel):
    enabled: bool = False
    suggestions: bool = False
    actions: dict[str, bool] = Field(default_factory=dict)
    hide_negative: bool = False  # also hide negative / hostile comments
    instructions: str = Field("", max_length=4000)
    channels: list[str] = Field(default_factory=list)
    youtube: Optional[bool] = None  # AI replies to YouTube comments (youtube_ai.py); None = unchanged


@router.put("/ai-settings")
def put_ai_settings(payload: AiSettingsIn, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    from .. import social_ai, social_post_ai

    # reply suggestions need a model; the comment agent itself also works without one (words decide: praise → like,
    # spam / abuse → hide, a question the knowledge base clearly answers → that answer, anything else → staff)
    if payload.suggestions and not social_ai.llm_status(db)["configured"]:
        raise HTTPException(status_code=409, detail="AI মডেল সেট করা নেই — AI এজেন্ট → মডেল-এ আগে সেট করুন")
    return {"settings": social_post_ai.save(db, payload.model_dump(exclude_none=True)), "llm": social_ai.llm_status(db)}


def _schedule(value: str) -> Optional[datetime]:
    """A time from the form ("2026-11-08T10:30", Dhaka) -> an aware time 10 minutes to 30 days ahead."""
    if not value:
        return None
    try:
        when = datetime.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=422, detail="শিডিউলের সময় ঠিক নেই")
    if when.tzinfo is None:
        when = when.replace(tzinfo=models.BD_TZ)
    now = datetime.now(models.BD_TZ)
    if not now + timedelta(minutes=10) <= when <= now + timedelta(days=30):
        raise HTTPException(status_code=422, detail="শিডিউল এখন থেকে ১০ মিনিট পর থেকে ৩০ দিনের মধ্যে হতে হবে")
    return when


@router.post("")
async def new_post(
    channel_ids: list[str] = Form(...),
    message: str = Form("", max_length=63000),
    link: str = Form("", max_length=2000),
    scheduled_at: str = Form(""),
    files: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("social.manage")),
):
    """Publish one post (text, link, photos or a video) to one or more Pages / Instagram accounts at once.
    Returns what happened on each, so one failing Page does not hide the others' success."""
    from .. import social_post_publish as pub

    message, link = message.strip(), link.strip()
    if not message and not files and not link:
        raise HTTPException(status_code=422, detail="লেখা, ছবি বা ভিডিও — অন্তত একটি দিন")
    if len(files) > 10:
        raise HTTPException(status_code=422, detail="একটি পোস্টে সর্বোচ্চ ১০টি ছবি")
    try:
        media = [pub.save_upload(await f.read(), f.filename or "file", f.content_type or "") for f in files]
    except social_bot.SocialSendError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if any(m.is_video for m in media) and len(media) > 1:
        raise HTTPException(status_code=422, detail="ভিডিও পোস্টে একটি ভিডিওই দেওয়া যায় (ছবি আলাদা পোস্টে দিন)")
    when = _schedule(scheduled_at)
    results = []
    for channel_id in dict.fromkeys(channel_ids):
        channel = social_config.get_channel(db, channel_id)
        name = (channel or {}).get("display_name") or channel_id
        if not channel or not channel["active"]:
            results.append({"channel_id": channel_id, "name": name, "ok": False, "error": "Page সংযুক্ত নেই"})
            continue
        try:
            post_id = await pub.publish(channel, message, link, media, when)
        except social_bot.SocialSendError as exc:
            results.append({"channel_id": channel_id, "name": name, "ok": False, "error": str(exc)})
            continue
        row_id = None
        if post_id and not when:
            try:
                item = await social_posts.fetch_one(channel, post_id)
                if item:
                    row, _ = social_posts._upsert(db, channel, item)
                    db.commit()
                    row_id = row.id
            except social_bot.SocialSendError:
                pass  # published; the next sync brings it in
        results.append({"channel_id": channel_id, "name": name, "ok": True, "post_id": post_id, "id": row_id,
                        "scheduled": bool(when)})
    pub.discard(media)
    if any(r["ok"] for r in results):
        social_comments.publish()
    return {"results": results}


def _post(db: Session, post_id: int) -> models.SocialPost:
    p = db.query(models.SocialPost).filter(models.SocialPost.id == post_id).first()
    if p is None:
        raise HTTPException(status_code=404, detail="পোস্ট পাওয়া যায়নি")
    return p


def _demo(p: models.SocialPost) -> bool:
    return p.post_id.startswith("demo-")


def _channel(db: Session, p: models.SocialPost) -> dict:
    channel = social_config.get_channel(db, p.channel_id) if p.channel_id else None
    if not channel or not channel["active"]:
        raise HTTPException(status_code=409, detail="এই Page/অ্যাকাউন্ট এখন সংযুক্ত নেই (সেটআপ দেখুন)")
    return channel


def _one(db: Session, p: models.SocialPost) -> PostOut:
    C = models.SocialPostComment
    new, last_new, stored = db.query(
        func.sum(case((C.status == "new", 1), else_=0)), func.max(case((C.status == "new", C.received_at), else_=None)),
        func.count(C.id)).filter(C.post_id == p.post_id).one()
    return _out(p, _names(db), new or 0, last_new, stored or 0)


@router.get("/{post_id}", response_model=PostOut)
def get_post(post_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.comments"))):
    return _one(db, _post(db, post_id))


@router.post("/{post_id}/refresh", response_model=PostOut)
async def refresh_post(post_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.comments"))):
    p = _post(db, post_id)
    if not _demo(p):
        channel = _channel(db, p)
        try:
            item = await social_posts.fetch_one(channel, p.post_id)
        except social_bot.SocialSendError as exc:
            if "does not exist" in str(exc) or "(code 100, subcode 33)" in str(exc):
                p.removed = True  # deleted on Facebook / Instagram
                db.commit()
                social_comments.publish()
                raise HTTPException(status_code=410, detail="পোস্টটি আর Facebook/Instagram-এ নেই")
            raise HTTPException(status_code=502, detail=str(exc))
        if item:
            social_posts._upsert(db, channel, item)
            await social_posts.refresh_insights(channel, p)
            db.commit()
    return _one(db, p)


def _embed(p: models.SocialPost) -> str:
    """Facebook's / Instagram's own player for the post: plays even when Meta gives no video file."""
    from urllib.parse import quote

    link = _permalink(p)
    if not link:
        return ""
    if p.platform == "instagram":
        return link.split("?")[0].rstrip("/") + "/embed"
    return f"https://www.facebook.com/plugins/video.php?href={quote(link, safe='')}&show_text=false&width=720"


@router.get("/{post_id}/video")
async def post_video(post_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.comments"))):
    """A fresh playable video link for the post (and the platform's own player as the fallback)."""
    p = _post(db, post_id)
    url = ""
    if not _demo(p) and p.channel_id:
        channel = social_config.get_channel(db, p.channel_id)
        if channel and channel["active"] and channel["access_token"]:
            try:
                url = await social_posts.resolve_video(channel, p)
            except social_bot.SocialSendError:
                url = ""
    if url and url != p.video_url:
        p.video_url = url
        db.commit()
    return {"url": url, "embed": _embed(p)}


@router.get("/{post_id}/comments")
async def post_comments(post_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.comments"))):
    """The thread as a flat list; each node has `parent` (None = on the post) — the screen builds the tree."""
    p = _post(db, post_id)
    return {"post": _one(db, p), **await social_posts.thread(db, p)}


class CommentIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    parent_id: Optional[str] = None  # the comment answered (None = a comment on the post)
    target_id: Optional[str] = None  # where the reply goes: its thread's top comment (Meta nests one level)
    mentions: list[dict] = Field(default_factory=list, max_length=10)  # [{id, name}] tagged with @ (people on this post)


def _row(db: Session, comment_id: Optional[str]) -> Optional[models.SocialPostComment]:
    if not comment_id:
        return None
    return db.query(models.SocialPostComment).filter(models.SocialPostComment.comment_id == comment_id).first()


@router.post("/{post_id}/comments")
async def comment_on_post(post_id: int, payload: CommentIn, db: Session = Depends(get_db),
                          me: models.User = Depends(require_perm("social.comments"))):
    p = _post(db, post_id)
    text = payload.text.strip()
    from .. import social_mentions

    sent, _tagged = social_mentions.for_post(db, p.platform, p.post_id, text, payload.mentions)
    new_id = None
    if not _demo(p):
        try:
            new_id = await social_posts.add_comment(_channel(db, p), p, payload.target_id or payload.parent_id, sent)
        except social_bot.SocialSendError as exc:
            raise HTTPException(status_code=502, detail=str(exc))
    social_posts.log_reply(db, p.post_id, new_id, payload.parent_id, "reply" if payload.parent_id else "comment", text, me.id)
    answered = _row(db, payload.parent_id)
    if answered is not None:  # the customer's comment counts as answered in the কমেন্ট tab too
        answered.reply_text, answered.reply_comment_id = text, new_id
        answered.replied_by, answered.replied_at, answered.error = me.id, bd_now(), ""
        if answered.status not in ("hidden", "deleted"):
            answered.status = "replied"
    p.last_comment_at = bd_now()
    db.commit()
    social_comments.publish(answered.id if answered else None)
    return {"id": new_id}


@router.post("/{post_id}/like", response_model=PostOut)
async def like_post(post_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.comments"))):
    p = _post(db, post_id)
    if not p.liked:
        if not _demo(p):
            try:
                await social_posts.like_post(_channel(db, p), p)
            except social_bot.SocialSendError as exc:
                raise HTTPException(status_code=502, detail=str(exc))
        p.liked = True
        p.reactions = (p.reactions or 0) + 1
        db.commit()
    return _one(db, p)


@router.post("/{post_id}/seen", response_model=PostOut)
def mark_seen(post_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    """Every comment of the post still waiting -> done (nothing changes on Facebook / Instagram)."""
    p = _post(db, post_id)
    (db.query(models.SocialPostComment)
     .filter(models.SocialPostComment.post_id == p.post_id, models.SocialPostComment.status == "new")
     .update({"status": "done"}, synchronize_session=False))
    db.commit()
    social_comments.publish()
    return _one(db, p)


class MessageIn(BaseModel):
    text: str = Field("", max_length=2000)


@router.post("/{post_id}/comments/{comment_id}/{action}")
async def comment_action(
    post_id: int, comment_id: str, action: Literal["like", "hide", "unhide", "delete", "message", "done", "reopen"],
    payload: Optional[MessageIn] = None, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.comments")),
):
    """One comment of the thread, by its Facebook / Instagram id — a customer's or the Page's own."""
    from .. import social_access

    if action in ("hide", "unhide", "delete", "done", "reopen") and not social_access.can(db, me, "social.manage"):
        raise HTTPException(status_code=403, detail="এর জন্য সোশ্যাল ম্যানেজ অনুমতি লাগবে")
    p = _post(db, post_id)
    row = _row(db, comment_id)
    if row is not None and row.post_id != p.post_id:
        raise HTTPException(status_code=404, detail="কমেন্টটি এই পোস্টের নয়")
    target = SimpleNamespace(platform=p.platform, comment_id=comment_id)
    live = not _demo(p) and not comment_id.startswith("demo-")
    try:
        if action == "like":
            if live:
                await social_comments.like(_channel(db, p), target)
            if row is not None:
                row.liked = True
        elif action in ("hide", "unhide"):
            if live:
                await social_comments.set_hidden(_channel(db, p), target, action == "hide")
            if row is not None:
                row.status = "hidden" if action == "hide" else ("replied" if row.replied_at else "new")
        elif action == "delete":
            if live:
                await social_comments.delete(_channel(db, p), target)
            if row is not None:
                row.status = "deleted"
        elif action == "message":
            if row is not None and row.private_replied:
                raise HTTPException(status_code=409, detail="এই কমেন্টে আগেই মেসেজ পাঠানো হয়েছে (প্রতি কমেন্টে একবার)")
            text = ((payload.text if payload else "") or "").strip()
            if not text:
                raise HTTPException(status_code=422, detail="মেসেজ লিখুন")
            if live:
                await social_comments.private_reply(_channel(db, p), target, text)
            social_posts.log_reply(db, p.post_id, None, comment_id, "message", text, me.id)
            if row is not None:
                row.private_replied = True
                if row.status == "new":
                    row.status = "done"
        elif row is not None:  # done / reopen: only the list here
            row.status = "done" if action == "done" else "new"
    except social_bot.SocialSendError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    if row is not None:
        row.error = ""
    db.commit()
    social_comments.publish(row.id if row else None)
    return {"ok": True, "db": social_posts._db_info(row) if row else None}


class EditIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)


def _log_id(comment_id: str) -> int:
    return int(comment_id[4:]) if comment_id.startswith("log:") and comment_id[4:].isdigit() else -1


@router.patch("/{post_id}/comments/{comment_id}")
async def edit_page_comment(post_id: int, comment_id: str, payload: EditIn, db: Session = Depends(get_db),
                            me: models.User = Depends(require_perm("social.comments"))):
    """Change the text of a comment / reply the Page wrote (Facebook only)."""
    p = _post(db, post_id)
    text = payload.text.strip()
    if not _demo(p) and ":" not in comment_id:
        try:
            await social_posts.edit_comment(_channel(db, p), p, comment_id, text)
        except social_bot.SocialSendError as exc:
            raise HTTPException(status_code=502, detail=str(exc))
    lg = (db.query(models.SocialPostReply)
          .filter(models.SocialPostReply.post_id == p.post_id,
                  (models.SocialPostReply.comment_id == comment_id) | (models.SocialPostReply.id == _log_id(comment_id)))
          .first())
    if lg is not None:
        lg.message = text
    answered = db.query(models.SocialPostComment).filter(models.SocialPostComment.reply_comment_id == comment_id).first()
    if answered is not None:
        answered.reply_text = text
    db.commit()
    social_comments.publish()
    return {"ok": True}


@router.post("/{post_id}/comments/{comment_id}/suggest")
async def suggest_replies(post_id: int, comment_id: str, db: Session = Depends(get_db),
                          _me: models.User = Depends(require_perm("social.comments"))):
    """3 ready replies for a comment, while staff write their own (AI -> reply suggestions must be on)."""
    from .. import social_ai, social_post_ai

    if not social_post_ai.load(db)["suggestions"]:
        raise HTTPException(status_code=409, detail="AI রিপ্লাই সাজেশন বন্ধ আছে (AI সেটিংসে চালু করুন)")
    p = _post(db, post_id)
    row = _row(db, comment_id)
    message = (row.message if row else "") or ""
    if not message:
        raise HTTPException(status_code=404, detail="কমেন্টের লেখা পাওয়া যায়নি")
    thread = []
    if row and row.parent_id and row.parent_id != row.post_id:
        parent = _row(db, row.parent_id)
        if parent:
            thread.append(f"{parent.from_name}: {parent.message}")
    channel = social_config.get_channel(db, p.channel_id) if p.channel_id else None
    try:
        items = await social_post_ai.suggestions(db, p, message, thread, (channel or {}).get("display_name") or "Page")
    except social_ai.AiUnavailable:
        raise HTTPException(status_code=409, detail="AI মডেল সেট করা নেই")
    except Exception as exc:  # noqa: BLE001 - the model timed out / failed: say so instead of a 500
        raise HTTPException(status_code=502, detail=f"AI উত্তর দিতে পারেনি: {str(exc)[:120]}")
    return {"suggestions": items}
