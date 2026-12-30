"""Post comments of the connected Facebook Pages (webhook field `feed`) and Instagram accounts (field `comments`).

Comments come in through the same Meta webhook as messages and wait in Social Inbox → কমেন্ট, where staff
reply, like, hide / show again, delete, or send the commenter one Messenger message (a "private reply": their
answer then arrives in the inbox like any other conversation, and becomes a lead there). There is no AI here.

Channels: a Facebook comment belongs to the Messenger channel row of its Page (external_id = Page ID), an Instagram
comment to the Instagram row (external_id = Instagram account ID); both use that row's access token.

Token permissions: Facebook pages_read_engagement, pages_read_user_content, pages_manage_engagement (reply, like,
hide, delete), pages_manage_metadata (subscribe `feed`), pages_messaging (private reply);
Instagram instagram_basic + instagram_manage_comments. Apps can only *like* a Facebook comment (no other
reactions, and Instagram comments cannot be liked through the API).
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Optional

import httpx
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import meta_quota, models, social_bot, social_config
from .database import SessionLocal
from .realtime import broker, utc_iso

logger = logging.getLogger(__name__)

PLATFORM_CHANNEL = {"facebook": "messenger", "instagram": "instagram"}


@dataclass
class CommentEvent:
    platform: str  # facebook | instagram
    page_id: str
    post_id: str
    comment_id: str
    parent_id: Optional[str]
    from_id: Optional[str]
    from_name: str
    message: str
    post_text: str = ""
    post_url: str = ""
    created_at: Optional[Any] = None  # Meta's created_time (a scan finds OLD comments: they keep their real time)


# ── webhook payload -> comment events ────────────────────────────────────


def parse_payload(payload: dict[str, Any]) -> list[CommentEvent]:
    """New comments in a `page` (field feed) or `instagram` (field comments) webhook. Edits, deletions, reactions,
    new posts and the account's own comments (our replies come back through the same webhook) are left out."""
    obj = payload.get("object")
    out: list[CommentEvent] = []
    for entry in payload.get("entry", []) or []:
        account = str(entry.get("id") or "")
        for change in entry.get("changes", []) or []:
            v = change.get("value") or {}
            who = v.get("from") or {}
            if obj == "page" and change.get("field") == "feed":
                if v.get("item") != "comment" or v.get("verb") != "add":
                    continue
                if not v.get("comment_id") or not v.get("post_id") or str(who.get("id") or "") == account:
                    continue
                out.append(CommentEvent(
                    platform="facebook", page_id=account, post_id=str(v["post_id"]), comment_id=str(v["comment_id"]),
                    parent_id=str(v["parent_id"]) if v.get("parent_id") else None,
                    from_id=str(who["id"]) if who.get("id") else None, from_name=str(who.get("name") or ""),
                    message=str(v.get("message") or "").strip(),
                ))
            elif obj == "instagram" and change.get("field") == "comments":
                media = v.get("media") or {}
                if not v.get("id") or not media.get("id") or str(who.get("id") or "") == account:
                    continue
                out.append(CommentEvent(
                    platform="instagram", page_id=account, post_id=str(media["id"]), comment_id=str(v["id"]),
                    parent_id=str(v.get("parent_id") or media["id"]),
                    from_id=str(who["id"]) if who.get("id") else None, from_name=str(who.get("username") or ""),
                    message=str(v.get("text") or "").strip(),
                ))
    return out


# ── Graph API ────────────────────────────────────────────────────────────


async def _call(channel: dict, method: str, path: str, **kw) -> dict:
    """One Graph call with the channel's token. Raises social_bot.SocialSendError with Meta's message."""
    if not channel.get("access_token"):
        raise social_bot.SocialSendError("এই Page/অ্যাকাউন্টের Access Token সেট করা নেই")
    try:
        response = await social_bot.graph_client().request(
            method, social_bot.graph_for(channel, path),
            headers={"Authorization": f"Bearer {channel['access_token']}"}, timeout=20, **kw,
        )
    except httpx.RequestError as exc:
        raise social_bot.SocialSendError("Meta-র সঙ্গে সংযোগ করা যায়নি") from exc
    if response.status_code >= 400:
        raise social_bot.SocialSendError(social_bot._graph_error(response))
    try:
        return response.json() or {}
    except ValueError:
        return {}


async def reply(channel: dict, comment: models.SocialPostComment, text: str) -> Optional[str]:
    """A public reply under the comment. Returns the new comment's id."""
    edge = "replies" if comment.platform == "instagram" else "comments"
    return (await _call(channel, "POST", f"{comment.comment_id}/{edge}", json={"message": text})).get("id")


async def like(channel: dict, comment: models.SocialPostComment) -> None:
    if comment.platform == "instagram":
        raise social_bot.SocialSendError("Instagram কমেন্টে API দিয়ে লাইক দেওয়া যায় না")
    await _call(channel, "POST", f"{comment.comment_id}/likes")


async def set_hidden(channel: dict, comment: models.SocialPostComment, hidden: bool) -> None:
    """Hidden comments stay visible to their author and friends; quieter than deleting, and can be undone."""
    if comment.platform == "instagram":
        await _call(channel, "POST", comment.comment_id, params={"hide": "true" if hidden else "false"})
    else:
        await _call(channel, "POST", comment.comment_id, json={"is_hidden": hidden})


async def delete(channel: dict, comment: models.SocialPostComment) -> None:
    await _call(channel, "DELETE", comment.comment_id)


async def private_reply(channel: dict, comment: models.SocialPostComment, text: str) -> None:
    """One Messenger message to the commenter (once per comment, within 7 days). Facebook only."""
    if comment.platform != "facebook":
        raise social_bot.SocialSendError("শুধু Facebook কমেন্টে মেসেজ পাঠানো যায়")
    endpoint = f"{channel['external_id']}/messages" if channel.get("external_id") else "me/messages"
    await _call(channel, "POST", endpoint, json={"recipient": {"comment_id": comment.comment_id}, "message": {"text": text}})


async def _post_details(channel: dict, event: CommentEvent) -> None:
    """Fill in what the post says (and the Instagram permalink); best effort, the comment is kept either way."""
    try:
        if event.platform == "instagram":
            data = await _call(channel, "GET", event.post_id, params={"fields": "caption,permalink"})
            event.post_text = str(data.get("caption") or "").strip()[:3000]
            event.post_url = str(data.get("permalink") or "")
        else:
            data = await _call(channel, "GET", event.post_id, params={"fields": "message,story"})
            event.post_text = str(data.get("message") or data.get("story") or "").strip()[:3000]
    except social_bot.SocialSendError as exc:
        logger.info("post details for %s not read: %s", event.post_id, exc)


async def has_replies(channel: dict, platform: str, comment_id: str) -> bool:
    """Whether Meta shows any reply under this comment (anyone's: the Page, a staff member, the AI, a guest)."""
    path = f"{comment_id}/replies" if platform == "instagram" else f"{comment_id}/comments"
    data = await _call(channel, "GET", path, params={"fields": "id", "limit": 1})
    return bool(data.get("data"))


async def recent_comments(channel: dict, posts: int = 10, per_post: int = 100) -> list[CommentEvent]:
    """Comments (and replies) on the account's latest posts, its own left out."""
    account = channel["external_id"]
    out: list[CommentEvent] = []
    if channel["channel"] == "instagram":
        media = await _call(channel, "GET", f"{account}/media", params={"fields": "id,caption,permalink", "limit": posts})
        for m in media.get("data", []):
            data = await _call(channel, "GET", f"{m['id']}/comments", params={
                "fields": "id,text,username,from,timestamp,replies{id,text,username,from,timestamp}", "limit": per_post})
            for top in data.get("data", []):
                for c, parent in [(top, m["id"]), *((r, top["id"]) for r in (top.get("replies") or {}).get("data", []))]:
                    who = c.get("from") or {}
                    if str(who.get("id") or "") == account:
                        continue
                    out.append(CommentEvent(
                        platform="instagram", page_id=account, post_id=str(m["id"]), comment_id=str(c["id"]),
                        parent_id=str(parent), from_id=str(who["id"]) if who.get("id") else None,
                        from_name=str(c.get("username") or who.get("username") or ""),
                        message=str(c.get("text") or "").strip(), post_text=str(m.get("caption") or "").strip()[:3000],
                        post_url=str(m.get("permalink") or ""), created_at=c.get("timestamp"),
                    ))
        return out
    feed = await _call(channel, "GET", f"{account}/posts", params={"fields": "id,message,story", "limit": posts})
    for post in feed.get("data", []):
        data = await _call(channel, "GET", f"{post['id']}/comments", params={
            "fields": "id,message,from,parent{id},created_time", "filter": "stream", "limit": per_post})
        for c in data.get("data", []):
            who = c.get("from") or {}
            if str(who.get("id") or "") == account:
                continue
            out.append(CommentEvent(
                platform="facebook", page_id=account, post_id=str(post["id"]), comment_id=str(c["id"]),
                parent_id=str((c.get("parent") or {}).get("id") or post["id"]),
                from_id=str(who["id"]) if who.get("id") else None, from_name=str(who.get("name") or ""),
                message=str(c.get("message") or "").strip(),
                post_text=str(post.get("message") or post.get("story") or "").strip()[:3000],
                created_at=c.get("created_time"),
            ))
    return out


# ── storing ──────────────────────────────────────────────────────────────


def publish(comment_id: Optional[int] = None) -> None:
    broker.publish_from_sync({"type": "social_update", "comment_id": comment_id, "timestamp": utc_iso()})


def store(db: Session, channel_id: Optional[str], event: CommentEvent, source: str) -> Optional[models.SocialPostComment]:
    """Insert a comment unless it is already stored. Returns the new row (None for a duplicate)."""
    if db.query(models.SocialPostComment.id).filter(models.SocialPostComment.comment_id == event.comment_id).first():
        return None
    row = models.SocialPostComment(
        channel_id=channel_id, platform=event.platform, page_id=event.page_id, post_id=event.post_id,
        comment_id=event.comment_id, parent_id=event.parent_id, from_id=event.from_id,
        from_name=(event.from_name or "")[:160], message=event.message, post_text="", post_url="", source=source,
    )
    if event.created_at:  # an old comment found by a scan is not "new" to the AI comment agent (user's report,
        from . import social_posts  # 12 Dec 2026: the AI answered old, already answered comments)

        when = event.created_at if not isinstance(event.created_at, str) else social_posts._ts(event.created_at)
        if when is not None:
            row.received_at = when
    db.add(row)
    try:
        db.commit()
    except IntegrityError:  # the same comment arrived twice at once
        db.rollback()
        return None
    from . import social_posts  # the পোস্ট tab: the post exists and moves up with its newest comment

    try:
        social_posts.ensure_post(db, channel_id, event.platform, event.page_id, event.post_id,
                                 event.post_text, event.post_url, row.received_at)
    except Exception:  # noqa: BLE001 - the comment is stored either way
        db.rollback()
        logger.exception("post row for %s not updated", event.post_id)
    from . import omni_bridge  # Omni Agent moderates comments too: tell it at once

    omni_bridge.notify("comment", row.id, db)
    return row


def _known_post(db: Session, post_id: str) -> Optional[models.SocialPost]:
    return (db.query(models.SocialPost)
            .filter(models.SocialPost.post_id == post_id, models.SocialPost.message != "")
            .first())


async def handle_payload(payload: dict[str, Any], allowed_channel_ids: set[str | None] | None = None) -> None:
    """Webhook entry point (runs in the background after Meta got its 200)."""
    for event in parse_payload(payload):
        try:
            with SessionLocal() as db:
                channel = social_config.resolve_channel(db, PLATFORM_CHANNEL[event.platform], event.page_id, allowed_channel_ids)
                if channel is None:
                    logger.warning("comment ignored: no active %s channel for account %s", event.platform, event.page_id)
                    continue
                known = _known_post(db, event.post_id)
            if known:
                event.post_text, event.post_url = known.message, known.permalink or ""
            else:
                await _post_details(channel, event)
            with SessionLocal() as db:
                row = store(db, channel["id"], event, "webhook")
                if row is not None:
                    from . import social_access, social_comment_filter  # the people who look after comments are told

                    if await social_comment_filter.apply(db, channel, row):  # a filter word: hidden, nobody is bothered
                        publish(row.id)
                        continue
                    social_access.notify_comment(db, row)
                    db.commit()
                    publish(row.id)
        except Exception:  # noqa: BLE001 - one bad comment must not stop the rest
            logger.exception("Failed to store %s comment %s", event.platform, event.comment_id)


# Page token permissions each job needs (Meta answers "(#200) Missing Permissions" without them)
NEEDED = {
    "messenger": {"read": ("pages_read_engagement", "pages_read_user_content"), "reply": ("pages_manage_engagement",)},
    "instagram": {"read": ("instagram_basic", "instagram_manage_comments"), "reply": ("instagram_manage_comments",)},
}
_scopes_cache: dict[str, tuple[float, Optional[set[str]]]] = {}


async def token_scopes(channel: dict) -> Optional[set[str]]:
    """The permissions of the channel's access token (cached an hour; None = could not be checked)."""
    key = f"{channel['id']}:{channel['access_token'][-12:]}"
    cached = _scopes_cache.get(key)
    if cached and time.monotonic() - cached[0] < 3600:
        return cached[1]
    scopes: Optional[set[str]] = None
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(social_bot._graph("debug_token", channel.get("graph_version")),
                                 params={"input_token": channel["access_token"], "access_token": channel["access_token"]})
        if r.status_code == 200:
            scopes = set(((r.json() or {}).get("data") or {}).get("scopes") or [])
    except (httpx.RequestError, ValueError):
        scopes = None
    _scopes_cache[key] = (time.monotonic(), scopes)
    return scopes


async def permission_problems(db: Session) -> list[dict[str, Any]]:
    """Connected Pages / Instagram accounts whose token cannot read or answer comments, and what is missing."""
    out = []
    for channel in social_config.list_channels(db, active_only=True):
        need = NEEDED.get(channel["channel"])
        if not need or not channel["id"] or not channel["access_token"] or channel["display_name"].startswith("[ডেমো]"):
            continue
        scopes = await token_scopes(channel)
        if scopes is None:
            continue
        missing = [p for p in dict.fromkeys(need["read"] + need["reply"]) if p not in scopes]
        if missing:
            out.append({"channel_id": channel["id"], "channel": channel["channel"],
                        "name": channel["display_name"] or channel["external_id"], "missing": missing,
                        "can_read": all(p in scopes for p in need["read"])})
    return out


_POLL_LOCK = 735_201  # one comment check at a time, whichever server worker's scheduler fires


async def poll_recent() -> None:
    """Scheduled every 5 minutes: new comments on the latest posts appear without anyone pressing a button
    (the webhook brings them at once; this catches what a missed / unsubscribed webhook did not). Pages whose token
    may not read comments are skipped (the comments tab says what is missing)."""
    from . import job_lock

    async with job_lock.only_one(_POLL_LOCK) as mine:
        if not mine:
            return  # another worker is already checking
        with SessionLocal() as db:
            if meta_quota.due(db, "comments", 5):
                await _poll_recent(db)


async def _poll_recent(db: Session) -> None:
    if True:
        try:
            blocked = {p["channel_id"] for p in await permission_problems(db) if not p["can_read"]}
            active = [c for c in social_config.list_channels(db, active_only=True)
                      if c["channel"] in PLATFORM_CHANNEL.values() and c["id"] and c["external_id"] and c["access_token"]
                      and c["id"] not in blocked and not c["display_name"].startswith("[ডেমো]")]
            check_answered = meta_quota.due(db, "answered", 60)  # one call per waiting comment: hourly, not every time
            for channel in active:
                result = await scan(db, channel["id"], posts=3, max_answer_calls=15 if check_answered else 0)
                if result["new"]:
                    logger.info("comment poll: %s new comment(s) on %s", result["new"], channel["display_name"])
        except Exception:  # noqa: BLE001 - a scheduled job must never crash the scheduler
            db.rollback()
            logger.exception("comment poll failed")


def _answer_by(child: dict, account: str) -> bool:
    """A reply that counts as OUR answer: from the Page / account itself, or (when Meta hides who wrote it — a
    token without user-content access) any reply, since guests rarely answer each other there."""
    who = child.get("from") or {}
    return not who.get("id") or str(who["id"]) == str(account)


async def mark_answered(db: Session, channel: dict, limit: int = 200, max_calls: int = 40) -> int:
    """Comments still "waiting" that already have an answer — sent from here, or written on Facebook / Instagram /
    Business Suite — become done (user's report, 12 Dec 2026: "reply complete, tobu baki dekhacche")."""
    C = models.SocialPostComment
    waiting = (db.query(C).filter(C.channel_id == channel["id"], C.status == "new")
               .order_by(C.id.desc()).limit(limit).all())
    if not waiting:
        return 0
    done = 0
    sent = {r.parent_id for r in db.query(models.SocialPostReply.parent_id).filter(
        models.SocialPostReply.parent_id.in_([w.comment_id for w in waiting]), models.SocialPostReply.kind == "reply")}
    below = {r.parent_id for r in db.query(C.parent_id).filter(C.parent_id.in_([w.comment_id for w in waiting]))
             .filter(C.status.in_(("replied", "done")) | C.from_id.is_(None) | (C.from_id == channel["external_id"]))}
    rest = []
    for w in waiting:
        if w.comment_id in sent or w.comment_id in below:
            w.status = "replied" if w.comment_id in sent else "done"
            done += 1
        else:
            rest.append(w)
    account = channel["external_id"]
    instagram = channel["channel"] == "instagram"
    edge = "replies{id,from,timestamp}" if instagram else "comments.limit(50){id,from,created_time}"
    roots = {}
    for w in rest:  # a reply inside a thread: look at the whole thread under its top comment
        roots.setdefault(w.comment_id if w.parent_id in (None, w.post_id) else w.parent_id, []).append(w)
    slots = asyncio.Semaphore(5)

    async def thread(root_id: str) -> Optional[dict]:
        async with slots:  # one call per top comment (Graph v26 dropped the ?ids= batch)
            if meta_quota.paused():
                return None
            try:
                return await _call(channel, "GET", root_id, params={"fields": edge})
            except social_bot.SocialSendError as exc:
                logger.info("answered-comment check %s: %s", root_id, exc)
                return None

    keys = list(roots)[:max_calls]
    nodes = await asyncio.gather(*(thread(k) for k in keys))
    for root_id, node in zip(keys, nodes):
        if not isinstance(node, dict):
            continue
        children = ((node.get("replies") if instagram else node.get("comments")) or {}).get("data") or []
        for w in roots[root_id]:
            if w.comment_id == root_id:
                later = children
            else:  # in a thread: only answers written AFTER this comment count
                ids = [str(c.get("id")) for c in children]
                later = children[ids.index(w.comment_id) + 1:] if w.comment_id in ids else []
            if any(_answer_by(c, account) for c in later):
                w.status = "done"
                done += 1
    if done:
        db.commit()
        publish()
    return done


async def scan(db: Session, channel_id: Optional[str] = None, posts: int = 10, max_answer_calls: int = 40) -> dict[str, Any]:
    """Read the comments already on the latest posts of every connected Page / Instagram account (or one).
    `max_answer_calls` 0 = "already answered?" only from our own data, without asking Meta."""
    channels = [c for c in social_config.list_channels(db, active_only=True)
                if c["channel"] in PLATFORM_CHANNEL.values() and c["id"] and c["external_id"]
                and (channel_id is None or c["id"] == channel_id)]
    found = new = answered = 0
    errors: list[str] = []
    for channel in channels:
        try:
            events = await recent_comments(channel, posts)
        except social_bot.SocialSendError as exc:
            errors.append(f"{channel['display_name'] or channel['external_id']}: {exc}")
            continue
        found += len(events)
        for event in events:
            row = store(db, channel["id"], event, "scan")
            if row is not None:
                new += 1
                from . import social_comment_filter

                try:
                    await social_comment_filter.apply(db, channel, row)
                except Exception:  # noqa: BLE001 - the comment is stored either way
                    logger.exception("comment filter failed for %s", row.comment_id)
        try:  # answered already (here, or on Facebook / Instagram / Business Suite) -> not "waiting"
            answered += await mark_answered(db, channel, max_calls=max_answer_calls)
        except Exception:  # noqa: BLE001 - the scan's result stands either way
            db.rollback()
            logger.exception("answered-comment check failed")
    if new:
        publish()
    return {"accounts": len(channels), "comments": found, "new": new, "answered": answered, "errors": errors}
