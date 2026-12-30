"""Social Inbox → রিভিউ: the recommendations / reviews people leave on the connected Facebook Pages, and the Page's
public reply to them.

Read with GET {page}/ratings (job `social_reviews` every 30 minutes + "এখনই আনুন"); a `ratings` webhook adds a new
one at once. Each review is kept once (social_page_reviews, key = its story id, else reviewer + time). A reply goes
under the review as the Page (POST {story id}/comments) and who wrote it is kept. Meta hides the reviewer's name from
apps unless the person allows it, so the name is often empty ("একজন অতিথি").

Instagram has no reviews. Token permissions: pages_read_user_content (read), pages_manage_engagement (reply).
Permission here: social.comments (see and reply).
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import job_lock, meta_quota, models, social_bot, social_comments, social_config
from .models import bd_now

logger = logging.getLogger(__name__)

FIELDS = "created_time,recommendation_type,review_text,rating,reviewer{id,name},open_graph_story{id}"


def _when(raw: Any) -> Optional[datetime]:
    if isinstance(raw, (int, float)):  # the webhook gives seconds
        return datetime.fromtimestamp(raw, models.BD_TZ).replace(tzinfo=None)
    try:
        return datetime.fromisoformat(str(raw).replace("+0000", "+00:00")).astimezone(models.BD_TZ).replace(tzinfo=None)
    except (TypeError, ValueError):
        return None


def store(db: Session, channel: dict, item: dict[str, Any]) -> Optional[models.SocialPageReview]:
    """One review from Meta (the ratings edge or a webhook value). Returns the new row (None = known / empty)."""
    story = str((item.get("open_graph_story") or {}).get("id") or item.get("open_graph_story_id") or "")
    reviewer = item.get("reviewer") or {}
    reviewer_id = str(reviewer.get("id") or item.get("reviewer_id") or "")
    created = str(item.get("created_time") or "")
    key = story or (f"{channel['id']}:{reviewer_id}:{created}" if (reviewer_id or created) else "")
    if not key:
        return None
    row = db.query(models.SocialPageReview).filter(models.SocialPageReview.review_key == key[:200]).first()
    text = str(item.get("review_text") or "").strip()
    if row is not None:
        if text and text != row.text:  # the person edited it
            row.text = text
            db.commit()
        return None
    rating = item.get("rating")
    row = models.SocialPageReview(
        channel_id=channel["id"], review_key=key[:200], story_id=story or None, reviewer_id=reviewer_id or None,
        reviewer_name=str(reviewer.get("name") or item.get("reviewer_name") or "")[:160],
        recommendation=str(item.get("recommendation_type") or "")[:16], rating=int(rating) if isinstance(rating, (int, float)) else None,
        text=text, created_time=_when(item.get("created_time")),
    )
    try:
        with db.begin_nested():  # the webhook / another worker may store the same review at the same moment
            db.add(row)
            db.flush()
    except IntegrityError:
        return None
    db.commit()
    return row


def parse_webhook(payload: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """`ratings` changes of a page webhook (new reviews only): [(page id, value)]."""
    if payload.get("object") != "page":
        return []
    out = []
    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            v = change.get("value") or {}
            if change.get("field") == "ratings" and v.get("item") in ("rating", "review", None) and v.get("verb", "add") == "add":
                if v.get("open_graph_story_id") or v.get("reviewer_id"):
                    out.append((str(entry.get("id") or ""), v))
    return out


async def handle_webhook(payload: dict[str, Any], allowed_channel_ids: set[str | None] | None = None) -> int:
    from .database import SessionLocal

    new = 0
    for page_id, value in parse_webhook(payload):
        try:
            with SessionLocal() as db:
                channel = social_config.resolve_channel(db, "messenger", page_id, allowed_channel_ids)
                if channel is not None and store(db, channel, value) is not None:
                    new += 1
        except Exception:  # noqa: BLE001
            logger.exception("review webhook failed")
    if new:
        social_comments.publish()
    return new


def pages(db: Session, channel_id: Optional[str] = None) -> list[dict]:
    return [c for c in social_config.list_channels(db, active_only=True)
            if c["channel"] == "messenger" and c["id"] and c["external_id"] and c["access_token"]
            and not (c["display_name"] or "").startswith("[ডেমো]") and (channel_id is None or c["id"] == channel_id)]


async def sync(db: Session, channel_id: Optional[str] = None, limit: int = 100) -> dict[str, Any]:
    new, found, errors = 0, 0, []
    for channel in pages(db, channel_id):
        try:
            body = await social_comments._call(channel, "GET", f"{channel['external_id']}/ratings",
                                               params={"fields": FIELDS, "limit": limit})
        except social_bot.SocialSendError as exc:
            errors.append(f"{channel['display_name'] or channel['external_id']}: {exc}")
            continue
        for item in body.get("data") or []:
            found += 1
            if store(db, channel, item) is not None:
                new += 1
    if new:
        social_comments.publish()
    return {"pages": len(pages(db, channel_id)), "reviews": found, "new": new, "errors": errors}


async def reply(db: Session, review: models.SocialPageReview, text: str, user_id: Optional[str]) -> models.SocialPageReview:
    """The Page's public reply under the review."""
    if not review.story_id:
        raise social_bot.SocialSendError("এই রিভিউতে Meta উত্তর দেওয়ার জায়গা দেয়নি (পুরোনো স্টার রেটিং) — Facebook-এ উত্তর দিন")
    channel = social_config.get_channel(db, review.channel_id)
    if channel is None or not channel["active"]:
        raise social_bot.SocialSendError("এই Page এখন সংযুক্ত নেই")
    await social_comments._call(channel, "POST", f"{review.story_id}/comments", json={"message": text})
    review.reply_text, review.replied_at, review.replied_by = text, bd_now(), user_id
    db.commit()
    return review


async def run_job() -> None:
    from .database import SessionLocal

    try:
        async with job_lock.only_one(job_lock.REVIEWS) as mine:
            if not mine:
                return  # another worker is already reading
            with SessionLocal() as db:
                if not meta_quota.paused() and pages(db):
                    await sync(db)
    except Exception:  # noqa: BLE001 - a scheduled job must never crash the scheduler
        logger.exception("reviews sync failed")
