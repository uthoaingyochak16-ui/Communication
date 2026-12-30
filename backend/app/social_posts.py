"""Posts of the connected Facebook Pages and Instagram accounts (Social Inbox → পোস্ট).

How it works
* A local copy (models.SocialPost) of every connected Page's / account's posts is kept fresh from the Graph API:
  a scheduled sync reads the latest posts of every account, a manual sync can go further back. The list is then
  sorted, filtered and searched in the database, fast, across all Pages at once.
* A post's comments are the same SocialPostComment rows the কমেন্ট tab shows (post_id links them). A comment that
  arrives for a post we do not know yet creates the post row at once (`ensure_post`), so the two tabs never
  disagree.
* Opening a post reads its whole comment thread live from Meta (the Page's own replies included) and merges it
  with the local rows: their status ("new" = nobody answered yet) marks what needs attention, and any customer
  comment that was missing locally is stored on the way.
* Views / reach come from post insights (best effort: the token needs read_insights / instagram_manage_insights,
  and Meta renamed the metrics over time, so the first name that works is used and remembered).
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import meta_quota, models, social_bot, social_comments, social_config
from .database import SessionLocal
from .models import BD_TZ, bd_now

logger = logging.getLogger(__name__)

CHANNEL_PLATFORM = {v: k for k, v in social_comments.PLATFORM_CHANNEL.items()}  # messenger -> facebook
MAX_TREE_COMMENTS = 1500  # one post's thread read live (pages of 100)


def _ts(value: Any) -> Optional[datetime]:
    """Graph time ("2026-11-01T10:00:00+0000") -> Dhaka local time without tzinfo, like every stored time."""
    if not value:
        return None
    s = str(value)
    if len(s) >= 5 and s[-5] in "+-" and s[-3] != ":":
        s = f"{s[:-2]}:{s[-2:]}"
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(BD_TZ).replace(tzinfo=None)


def post_channels(db: Session, channel_id: Optional[str] = None, *, real_only: bool = True) -> list[dict]:
    """Active Pages / Instagram accounts that have posts (WhatsApp has none); demo accounts left out."""
    return [c for c in social_config.list_channels(db, active_only=True)
            if c["channel"] in CHANNEL_PLATFORM and c["id"] and c["external_id"]
            and (channel_id is None or c["id"] == channel_id)
            and not (real_only and (c["display_name"] or "").startswith("[ডেমো]"))]


# ── reading posts from Meta ──────────────────────────────────────────────

FB_FIELDS = ("id,message,story,created_time,permalink_url,full_picture,status_type,attachments{media_type,type,media{source}},"
             "shares,reactions.summary(total_count).limit(0),comments.summary(total_count).limit(0)")
IG_FIELDS = "id,caption,media_type,media_product_type,media_url,thumbnail_url,permalink,timestamp,like_count,comments_count"


def _fb_post(account: str, p: dict) -> dict:
    att = ((p.get("attachments") or {}).get("data") or [{}])[0]
    kind = str(att.get("media_type") or att.get("type") or "").lower()
    if "album" in kind:
        kind = "album"
    elif kind not in ("photo", "video", "link"):
        kind = "video" if "video" in kind else ("photo" if p.get("full_picture") else ("link" if kind else "text"))
    return {
        "platform": "facebook", "page_id": account, "post_id": str(p["id"]),
        "message": str(p.get("message") or p.get("story") or "").strip(),
        "media_type": kind, "picture": str(p.get("full_picture") or ""),
        "video_url": str((att.get("media") or {}).get("source") or "") if kind == "video" else "",
        "permalink": str(p.get("permalink_url") or ""), "created_time": _ts(p.get("created_time")),
        "reactions": int(((p.get("reactions") or {}).get("summary") or {}).get("total_count") or 0),
        "comments": int(((p.get("comments") or {}).get("summary") or {}).get("total_count") or 0),
        "shares": int((p.get("shares") or {}).get("count") or 0),
    }


def _ig_post(account: str, m: dict) -> dict:
    kind = str(m.get("media_type") or "").lower()  # image | video | carousel_album
    if str(m.get("media_product_type") or "").upper() == "REELS":
        kind = "reel"
    kind = {"image": "photo", "carousel_album": "album"}.get(kind, kind or "photo")
    return {
        "platform": "instagram", "page_id": account, "post_id": str(m["id"]),
        "message": str(m.get("caption") or "").strip(), "media_type": kind,
        "picture": str(m.get("thumbnail_url") or m.get("media_url") or ""),
        "video_url": str(m.get("media_url") or "") if kind in ("video", "reel") else "",
        "permalink": str(m.get("permalink") or ""), "created_time": _ts(m.get("timestamp")),
        "reactions": int(m.get("like_count") or 0), "comments": int(m.get("comments_count") or 0), "shares": 0,
    }


async def _paged(channel: dict, path: str, params: dict, limit: int) -> list[dict]:
    """Follow the Graph cursor until `limit` items (or the end)."""
    out: list[dict] = []
    params = {**params, "limit": min(100, limit)}
    while len(out) < limit:
        data = await social_comments._call(channel, "GET", path, params=params)
        out.extend(data.get("data") or [])
        after = ((data.get("paging") or {}).get("cursors") or {}).get("after")
        if not after or not (data.get("paging") or {}).get("next"):
            break
        params = {**params, "after": after}
    return out[:limit]


async def fetch_posts(channel: dict, limit: int = 25) -> list[dict]:
    account = channel["external_id"]
    if channel["channel"] == "instagram":
        return [_ig_post(account, m) for m in await _paged(channel, f"{account}/media", {"fields": IG_FIELDS}, limit)]
    return [_fb_post(account, p) for p in await _paged(channel, f"{account}/posts", {"fields": FB_FIELDS}, limit)]


# views / reach: Meta has renamed these metrics (impressions -> views); the first name that answers is remembered
METRICS = {
    "facebook": {"views": ("post_media_view", "post_impressions"), "reach": ("post_total_media_view_unique", "post_impressions_unique")},
    "instagram": {"views": ("views", "impressions", "plays"), "reach": ("reach",)},
}
_metric_ok: dict[tuple[str, str], str] = {}  # (channel id, views|reach) -> working metric name
_insights_off: dict[str, float] = {}  # channel id -> until when insights are not tried again (no permission)


def _metric_value(data: dict) -> Optional[int]:
    for item in data.get("data") or []:
        if "total_value" in item:
            return int((item.get("total_value") or {}).get("value") or 0)
        values = item.get("values") or []
        if values:
            v = values[-1].get("value")
            return int(v) if isinstance(v, (int, float)) else None
    return None


async def _insight(channel: dict, platform: str, post_id: str, what: str) -> Optional[int]:
    key = (channel["id"], what)
    names = (_metric_ok[key],) if key in _metric_ok else METRICS[platform][what]
    for name in names:
        try:
            data = await social_comments._call(channel, "GET", f"{post_id}/insights", params={"metric": name})
        except social_bot.SocialSendError as exc:
            msg = str(exc)
            if "(code 10," in msg or "(code 200," in msg or "permission" in msg.lower():
                _insights_off[channel["id"]] = time.monotonic() + 3600
                return None
            continue  # unknown metric name (code 100) or not available for this media: try the next name
        value = _metric_value(data)
        if value is not None:
            _metric_ok[key] = name
            return value
    return None


async def refresh_insights(channel: dict, row: models.SocialPost) -> None:
    if _insights_off.get(channel["id"], 0) > time.monotonic():
        return
    views = await _insight(channel, row.platform, row.post_id, "views")
    if _insights_off.get(channel["id"], 0) > time.monotonic():
        return
    reach = await _insight(channel, row.platform, row.post_id, "reach")
    if views is not None:
        row.views = views
    if reach is not None:
        row.reach = reach
    row.insights_at = bd_now()


# ── keeping the local copy ───────────────────────────────────────────────


def ensure_post(db: Session, channel_id: Optional[str], platform: str, page_id: str, post_id: str,
                message: str = "", permalink: str = "", seen_at: Optional[datetime] = None) -> None:
    """Make sure a post row exists (a comment can arrive before the next sync) and move its last-comment time.
    Commits only its own change; a race with another worker is harmless."""
    row = db.query(models.SocialPost).filter(models.SocialPost.post_id == post_id).first()
    if row is None:
        db.add(models.SocialPost(channel_id=channel_id, platform=platform, page_id=page_id or "", post_id=post_id,
                                 message=message or "", permalink=permalink or "", last_comment_at=seen_at,
                                 media_type="", synced_at=None))
    else:
        if seen_at and (row.last_comment_at is None or seen_at > row.last_comment_at):
            row.last_comment_at = seen_at
        if not row.message and message:
            row.message = message
    try:
        db.commit()
    except IntegrityError:
        db.rollback()


def backfill_from_comments(db: Session) -> int:
    """Posts known only through their comments (stored before this tab existed, or demo data) get a row."""
    rows = (db.query(models.SocialPostComment.post_id, func.max(models.SocialPostComment.channel_id),
                     func.max(models.SocialPostComment.platform), func.max(models.SocialPostComment.page_id),
                     func.max(models.SocialPostComment.post_text), func.max(models.SocialPostComment.post_url),
                     func.max(models.SocialPostComment.received_at))
            .outerjoin(models.SocialPost, models.SocialPost.post_id == models.SocialPostComment.post_id)
            .filter(models.SocialPost.id.is_(None))
            .group_by(models.SocialPostComment.post_id).limit(500).all())
    for post_id, channel_id, platform, page_id, post_text, post_url, last in rows:
        db.add(models.SocialPost(channel_id=channel_id, platform=platform or "facebook", page_id=page_id or "",
                                 post_id=post_id, message=post_text or "", permalink=post_url or "",
                                 last_comment_at=last, media_type="", synced_at=None))
    if rows:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    return len(rows)


def _upsert(db: Session, channel: dict, item: dict) -> tuple[models.SocialPost, bool]:
    row = db.query(models.SocialPost).filter(models.SocialPost.post_id == item["post_id"]).first()
    created = row is None
    if created:
        row = models.SocialPost(post_id=item["post_id"])
        db.add(row)
    row.channel_id = channel["id"]
    for key in ("platform", "page_id", "message", "media_type", "picture", "video_url", "permalink", "created_time",
                "reactions", "comments", "shares"):
        setattr(row, key, item[key])
    row.removed = False
    row.synced_at = bd_now()
    return row, created


async def sync(db: Session, channel_id: Optional[str] = None, limit: int = 25, insights: int = 10,
               insights_minutes: int = 30) -> dict[str, Any]:
    """Read the latest `limit` posts of every connected account (or one) into the local copy, and refresh views
    of up to `insights` recent posts per account (the oldest-refreshed first)."""
    backfill_from_comments(db)
    channels = post_channels(db, channel_id)
    found = new = 0
    errors: list[str] = []
    for channel in channels:
        try:
            items = await fetch_posts(channel, limit)
        except social_bot.SocialSendError as exc:
            errors.append(f"{channel['display_name'] or channel['external_id']}: {exc}")
            continue
        rows = []
        for item in items:
            row, created = _upsert(db, channel, item)
            rows.append(row)
            new += created
        found += len(items)
        db.commit()
        if insights:
            fresh = bd_now() - timedelta(minutes=insights_minutes)
            recent = bd_now() - timedelta(days=90)
            due = sorted((r for r in rows if (r.created_time or bd_now()) >= recent
                          and (r.insights_at is None or r.insights_at < fresh)),
                         key=lambda r: r.insights_at or datetime.min)[:insights]
            for row in due:
                try:
                    await refresh_insights(channel, row)
                except Exception:  # noqa: BLE001 - views are a bonus, never a reason to fail the sync
                    logger.exception("insights for %s failed", row.post_id)
            db.commit()
    if new:
        social_comments.publish()
    return {"accounts": len(channels), "posts": found, "new": new, "errors": errors}


_SYNC_LOCK = 735_215  # was 735_202 = the overdue-reply job's key too: one blocked the other (12 Dec 2026)


async def poll_posts() -> None:
    """Scheduled: keep the latest posts (and their numbers) of every account fresh."""
    from . import job_lock

    async with job_lock.only_one(_SYNC_LOCK) as mine:
        if not mine:
            return
        with SessionLocal() as db:
            try:
                if meta_quota.due(db, "posts", 15):
                    await sync(db, limit=15, insights=3, insights_minutes=180)  # light on Meta's hourly limit
            except Exception:  # noqa: BLE001 - a scheduled job must never crash the scheduler
                db.rollback()
                logger.exception("post sync failed")


# ── one post's comment thread ────────────────────────────────────────────


def profile_url(platform: str, author_id: Optional[str], author: str) -> str:
    """Where the commenter's own profile opens: Instagram by username; Facebook by the id Meta gives the Page
    (Facebook sends a visitor on to the person's profile when it may)."""
    if platform == "instagram":
        name = (author or "").lstrip("@").strip()
        return f"https://www.instagram.com/{name}/" if name else ""
    return f"https://www.facebook.com/{author_id}" if author_id else ""


def _node(cid: str, parent: Optional[str], author: str, author_id: Optional[str], message: str,
          created: Any, likes: int = 0, hidden: bool = False, picture: str = "", is_page: bool = False,
          platform: str = "facebook", avatar: str = "") -> dict:
    return {"id": cid, "parent": parent, "author": author, "author_id": author_id, "message": message,
            "created_time": _ts(created) if isinstance(created, str) else created, "likes": likes,
            "hidden": hidden, "picture": picture, "is_page": is_page, "avatar": avatar,
            "profile_url": "" if is_page else profile_url(platform, author_id, author)}


_avatar_ok: dict[str, bool] = {}  # channel id -> whether Meta returns the commenters' profile pictures


async def _live_thread(channel: dict, post: models.SocialPost) -> list[dict]:
    account = post.page_id or channel["external_id"]
    out: list[dict] = []
    if post.platform == "instagram":
        fields = "id,text,username,from,timestamp,like_count,hidden,replies.limit(100){id,text,username,from,timestamp,like_count,hidden}"
        for top in await _paged(channel, f"{post.post_id}/comments", {"fields": fields}, MAX_TREE_COMMENTS):
            for c, parent in [(top, None), *((r, str(top["id"])) for r in (top.get("replies") or {}).get("data", []))]:
                who = c.get("from") or {}
                wid = str(who.get("id") or "") or None
                out.append(_node(str(c["id"]), parent, str(c.get("username") or who.get("username") or ""), wid,
                                 str(c.get("text") or ""), c.get("timestamp"), int(c.get("like_count") or 0),
                                 bool(c.get("hidden")), is_page=wid == account, platform="instagram"))
        return out
    # the commenter's picture comes with `from` when Meta allows it for this Page's token; otherwise without
    base = "id,message,created_time,like_count,is_hidden,attachment{media,type},parent{id},"
    rich = base + "from{id,name,picture.type(normal){url}}"
    params = {"filter": "stream", "order": "chronological"}
    comments = None
    if _avatar_ok.get(channel["id"], True):
        try:
            comments = await _paged(channel, f"{post.post_id}/comments", {**params, "fields": rich}, MAX_TREE_COMMENTS)
            _avatar_ok[channel["id"]] = True
        except social_bot.SocialSendError as exc:
            if "(code 100" not in str(exc) and "(code 200" not in str(exc):
                raise
            _avatar_ok[channel["id"]] = False
    if comments is None:
        comments = await _paged(channel, f"{post.post_id}/comments", {**params, "fields": base + "from"}, MAX_TREE_COMMENTS)
    for c in comments:
        who = c.get("from") or {}
        wid = str(who.get("id") or "") or None
        parent = str((c.get("parent") or {}).get("id") or "") or None
        picture = str((((c.get("attachment") or {}).get("media") or {}).get("image") or {}).get("src") or "")
        avatar = str((((who.get("picture") or {}).get("data")) or {}).get("url") or "")
        out.append(_node(str(c["id"]), parent, str(who.get("name") or ""), wid, str(c.get("message") or ""),
                         c.get("created_time"), int(c.get("like_count") or 0), bool(c.get("is_hidden")), picture,
                         is_page=wid == account, avatar=avatar))
    return out


WRITTEN = ("comment", "reply")  # log kinds that are a comment of the Page in the thread


def log_reply(db: Session, post_id: str, comment_id: Optional[str], parent_id: Optional[str], kind: str,
              message: str, user_id: Optional[str], source: str = "staff") -> None:
    """Remember who wrote this as the Page — a staff member or the AI agent (the caller commits).
    kind: comment | reply | message | ai_action (what the AI did to a comment, with its reason)."""
    db.add(models.SocialPostReply(post_id=post_id, comment_id=comment_id, parent_id=parent_id, kind=kind,
                                  message=message or "", user_id=user_id, source=source))


def _author(lg: models.SocialPostReply) -> dict:
    if lg.source == "ai":
        return {"name": "AI এজেন্ট", "at": lg.created_at, "ai": True}
    if lg.source == "filter":
        return {"name": "কমেন্ট ফিল্টার", "at": lg.created_at, "ai": True}
    return {"name": _staff(lg.user), "at": lg.created_at, "ai": False}


def _staff(user: Optional[models.User]) -> str:
    return (user.name or user.username or "") if user else ""


def _local_thread(rows: list[models.SocialPostComment], logs: list[models.SocialPostReply],
                  post: models.SocialPost) -> list[dict]:
    """Without Meta (demo, no token, an error): the stored comments and what was written here as the Page."""
    out = []
    logged_parents = {lg.parent_id for lg in logs if lg.kind in WRITTEN}
    for r in rows:
        parent = r.parent_id if r.parent_id and r.parent_id != post.post_id else None
        out.append(_node(r.comment_id, parent, r.from_name or "", r.from_id, r.message or "", r.received_at,
                         hidden=r.status == "hidden", platform=r.platform))
        if r.reply_text and r.comment_id not in logged_parents:  # replied before the log existed
            out.append(_node(r.reply_comment_id or f"{r.comment_id}:reply", r.comment_id, "", None, r.reply_text,
                             r.replied_at, is_page=True))
    for lg in logs:
        if lg.kind not in WRITTEN:
            continue
        out.append(_node(lg.comment_id or f"log:{lg.id}", lg.parent_id, "", None, lg.message or "", lg.created_at,
                         is_page=True))
    return out


def _db_info(r: models.SocialPostComment) -> dict:
    return {"id": r.id, "status": r.status, "liked": bool(r.liked), "private_replied": bool(r.private_replied),
            "replied_by": (r.replier.username or r.replier.name or "") if r.replier else "", "error": r.error or ""}


async def thread(db: Session, post: models.SocialPost) -> dict[str, Any]:
    """The post's comments as a flat list (each with its parent id), merged with the local status.
    Missing customer comments are stored, so they show in the কমেন্ট tab too."""
    rows = db.query(models.SocialPostComment).filter(models.SocialPostComment.post_id == post.post_id).all()
    by_id = {r.comment_id: r for r in rows}
    logs = (db.query(models.SocialPostReply).filter(models.SocialPostReply.post_id == post.post_id)
            .order_by(models.SocialPostReply.id).all())
    channel = social_config.get_channel(db, post.channel_id) if post.channel_id else None
    live, error = None, ""
    if channel and channel["active"] and channel["access_token"] and not post.post_id.startswith("demo-"):
        try:
            live = await _live_thread(channel, post)
        except social_bot.SocialSendError as exc:
            error = str(exc)
    nodes = live if live is not None else _local_thread(rows, logs, post)
    if live is not None:
        added = 0
        for n in live:
            if n["is_page"] or n["id"] in by_id:
                continue
            event = social_comments.CommentEvent(
                platform=post.platform, page_id=post.page_id, post_id=post.post_id, comment_id=n["id"],
                parent_id=n["parent"] or post.post_id, from_id=n["author_id"], from_name=n["author"],
                message=n["message"].strip(), post_text=(post.message or "")[:3000], post_url=post.permalink or "",
                created_at=n.get("created_time"))
            row = social_comments.store(db, post.channel_id, event, "scan")
            if row is not None:
                by_id[row.comment_id] = row
                added += 1
        post.comments = max(post.comments or 0, len(live))
        # the name Meta sent with the webhook (kept here) fills a node the Graph read left without one, and a
        # name the read did give is kept for the next time
        for n in live:
            r = by_id.get(n["id"])
            if n["is_page"] or r is None:
                continue
            if not n["author"] and r.from_name:
                n["author"], n["author_id"] = r.from_name, n["author_id"] or r.from_id
                n["profile_url"] = profile_url(post.platform, n["author_id"], n["author"])
            elif n["author"] and not r.from_name:
                r.from_name, r.from_id = n["author"][:160], r.from_id or n["author_id"]
        db.commit()
        if added:
            social_comments.publish()
    if channel and channel["access_token"] and post.platform == "facebook" and not post.post_id.startswith("demo-"):
        await _fill_people(channel, nodes, by_id)
        db.commit()
    written = {lg.comment_id or f"log:{lg.id}": lg for lg in logs if lg.kind in WRITTEN}
    messaged = {lg.parent_id: lg for lg in logs if lg.kind == "message"}
    ai_did = {lg.parent_id: lg for lg in logs if lg.kind == "ai_action"}
    for n in nodes:
        r = by_id.get(n["id"])
        n["db"] = _db_info(r) if r else None
        n["is_new"] = bool(r and r.status == "new")
        lg = written.get(n["id"])
        if lg is None and n["is_page"] and n["parent"] in by_id and by_id[n["parent"]].reply_comment_id == n["id"]:
            r0 = by_id[n["parent"]]  # replied from the কমেন্ট tab before the log existed
            n["by"] = {"name": _staff(r0.replier), "at": r0.replied_at, "ai": False} if r0.replier else None
        else:
            n["by"] = _author(lg) if lg else None
        m = messaged.get(n["id"])
        n["messaged_by"] = {"name": _staff(m.user), "at": m.created_at} if m else None
        a = ai_did.get(n["id"])
        n["ai"] = {"note": a.message or "", "at": a.created_at} if a else None
        # the Page's own comments can be edited (Facebook); a reply only known locally cannot
        n["editable"] = bool(n["is_page"] and post.platform == "facebook" and ":" not in n["id"])
    hidden = sum(1 for n in nodes if not n["is_page"] and not n["author"])
    return {"nodes": nodes, "live": live is not None, "error": error,
            "authors_hidden": hidden, "authors_total": sum(1 for n in nodes if not n["is_page"])}


_people: dict[str, tuple[float, str, str]] = {}  # Facebook id -> (when, name, picture url)
PEOPLE_TTL = 6 * 3600


async def _fill_people(channel: dict, nodes: list[dict], by_id: dict[str, models.SocialPostComment]) -> None:
    """Names / pictures the comment read did not carry, looked up by the commenter's id (50 per call, cached
    6 hours). Meta answers only what this Page's token may see; anything it refuses is simply left out."""
    now = time.monotonic()
    wanted = {n["author_id"] for n in nodes
              if not n["is_page"] and n["author_id"] and (not n["author"] or not n["avatar"])
              and not (n["author_id"] in _people and now - _people[n["author_id"]][0] < PEOPLE_TTL)}
    ids = sorted(wanted)
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        try:
            data = await social_comments._call(channel, "GET", "", params={
                "ids": ",".join(chunk), "fields": "name,picture.type(normal){url}"})
        except social_bot.SocialSendError as exc:
            logger.info("commenter lookup refused (%s): %s", channel.get("display_name"), exc)
            for uid in chunk:
                _people[uid] = (now, "", "")
            continue
        for uid in chunk:
            item = data.get(uid) or {}
            _people[uid] = (now, str(item.get("name") or ""),
                            str(((item.get("picture") or {}).get("data") or {}).get("url") or ""))
    for n in nodes:
        hit = _people.get(n["author_id"] or "")
        if n["is_page"] or not hit:
            continue
        if not n["author"] and hit[1]:
            n["author"] = hit[1]
            r = by_id.get(n["id"])
            if r is not None and not r.from_name:
                r.from_name = hit[1][:160]
        if not n["avatar"] and hit[2]:
            n["avatar"] = hit[2]


# ── actions on the platform ──────────────────────────────────────────────


async def like_post(channel: dict, post: models.SocialPost) -> None:
    if post.platform == "instagram":
        raise social_bot.SocialSendError("Instagram পোস্টে API দিয়ে লাইক দেওয়া যায় না")
    await social_comments._call(channel, "POST", f"{post.post_id}/likes")


async def add_comment(channel: dict, post: models.SocialPost, parent_id: Optional[str], message: str) -> Optional[str]:
    """A comment on the post (parent_id None) or a reply under a comment, as the Page. Returns the new id."""
    if post.platform == "instagram":
        path = f"{parent_id}/replies" if parent_id else f"{post.post_id}/comments"
    else:
        path = f"{parent_id or post.post_id}/comments"
    return (await social_comments._call(channel, "POST", path, json={"message": message})).get("id")


async def create_post(channel: dict, message: str, link: str = "") -> Optional[str]:
    """A new text (and link) post on a Facebook Page."""
    if channel["channel"] != "messenger":
        raise social_bot.SocialSendError("অ্যাপ থেকে এখন শুধু Facebook Page-এ পোস্ট দেওয়া যায়")
    body: dict[str, Any] = {"message": message}
    if link:
        body["link"] = link
    return (await social_comments._call(channel, "POST", f"{channel['external_id']}/feed", json=body)).get("id")


async def fetch_one(channel: dict, post_id: str) -> Optional[dict]:
    fields = IG_FIELDS if channel["channel"] == "instagram" else FB_FIELDS
    data = await social_comments._call(channel, "GET", post_id, params={"fields": fields})
    if not data.get("id"):
        return None
    account = channel["external_id"]
    return _ig_post(account, data) if channel["channel"] == "instagram" else _fb_post(account, data)


async def edit_comment(channel: dict, post: models.SocialPost, comment_id: str, message: str) -> None:
    """Change the text of a comment the Page wrote (Facebook only: Instagram has no edit)."""
    if post.platform == "instagram":
        raise social_bot.SocialSendError("Instagram-এ কমেন্ট এডিট করা যায় না, মুছে আবার লিখুন")
    await social_comments._call(channel, "POST", comment_id, json={"message": message})


async def resolve_video(channel: dict, post: models.SocialPost) -> str:
    """A fresh, playable file for a video / reel post ("" when Meta gives none, e.g. a shared or live video).
    Meta's video links expire after some hours, so this is asked again whenever the player cannot load one."""
    if post.platform == "instagram":
        data = await social_comments._call(channel, "GET", post.post_id, params={"fields": "media_type,media_url"})
        return str(data.get("media_url") or "") if str(data.get("media_type") or "").upper() == "VIDEO" else ""
    data = await social_comments._call(channel, "GET", post.post_id, params={
        "fields": "attachments{media_type,target{id},media{source},subattachments{media_type,target{id},media{source}}}"})
    for att in (data.get("attachments") or {}).get("data") or []:
        for item in [att, *((att.get("subattachments") or {}).get("data") or [])]:
            source = str((item.get("media") or {}).get("source") or "")
            if source:
                return source
            target = str((item.get("target") or {}).get("id") or "")
            if target and "video" in str(item.get("media_type") or "").lower():
                try:
                    video = await social_comments._call(channel, "GET", target, params={"fields": "source"})
                except social_bot.SocialSendError:
                    continue  # the video belongs to someone else (a share): only Facebook's player can show it
                if video.get("source"):
                    return str(video["source"])
    return ""
