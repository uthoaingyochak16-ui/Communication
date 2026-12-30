"""Tagging people in a Page's comment / reply (like typing @Name on Facebook or Instagram), and the commenters'
names and pictures for the Social Inbox → কমেন্ট list.

The page shows and stores the comment as people read it ("@Rahim Uddin ধন্যবাদ"); what goes to Meta is the platform's
own mention form:
  * Facebook: @[<id>] — Meta shows it as the person's name and tells them they were tagged. Only someone who
    commented on that post can be tagged (the id is the one Meta gave this Page for that person).
  * Instagram: @username (Instagram has no id form; the username in the text is the mention).

Only people who commented on the SAME post may be tagged: the ids are checked against that post's stored comments,
so the request cannot tag anyone else.
"""
from __future__ import annotations

import re
import time
from typing import Any, Iterable, Optional

from sqlalchemy.orm import Session

from . import models, social_bot, social_comments, social_config, social_posts

MAX_MENTIONS = 10


def people_on_post(db: Session, platform: str, post_id: str) -> list[dict[str, str]]:
    """Everyone who commented on this post (newest first, each once): [{id, name, avatar, profile_url}]."""
    rows = (db.query(models.SocialPostComment.from_id, models.SocialPostComment.from_name)
            .filter(models.SocialPostComment.post_id == post_id, models.SocialPostComment.from_id.isnot(None))
            .order_by(models.SocialPostComment.id.desc()).limit(500).all())
    out: dict[str, dict[str, str]] = {}
    for from_id, name in rows:
        name = (name or "").strip()
        if not from_id or not name or from_id in out:
            continue
        cached = social_posts._people.get(from_id)
        out[from_id] = {"id": from_id, "name": name.lstrip("@") if platform == "instagram" else name,
                        "avatar": cached[2] if cached else "", "profile_url": social_posts.profile_url(platform, from_id, name)}
    return list(out.values())


def render(platform: str, text: str, mentions: Iterable[dict[str, Any]], allowed: dict[str, str]) -> tuple[str, list[str]]:
    """The text as Meta wants it: each "@Name" that the writer picked from the list becomes the platform's mention.
    `allowed` = {id: name} of the people on the post. Returns (text for Meta, ids actually tagged)."""
    tagged: list[str] = []
    out = text
    # longest names first: "@Rahim Uddin" before "@Rahim"
    picks = [m for m in mentions if isinstance(m, dict)][:MAX_MENTIONS]
    picks.sort(key=lambda m: -len(str(m.get("name") or "")))
    for m in picks:
        uid = str(m.get("id") or "").strip()
        if uid not in allowed:
            continue  # not someone on this post: left as plain text
        # the name as the page showed it (the live thread may spell it newer than our stored copy)
        name = str(m.get("name") or "").strip() or allowed[uid]
        shown = f"@{name}"
        if shown not in out:
            continue  # the writer deleted the tag again
        if platform == "instagram":
            handle = "@" + re.sub(r"\s+", "", name.lstrip("@"))
            out = out.replace(shown, handle)
        else:
            if not re.fullmatch(r"\d{3,40}", uid):
                continue
            out = out.replace(shown, f"@[{uid}]")
        tagged.append(uid)
    return out, tagged


def for_post(db: Session, platform: str, post_id: str, text: str, mentions: Optional[list]) -> tuple[str, list[str]]:
    if not mentions:
        return text, []
    allowed = {p["id"]: p["name"] for p in people_on_post(db, platform, post_id)}
    return render(platform, text, mentions, allowed)


async def fill_avatars(db: Session, rows: list[models.SocialPostComment]) -> dict[str, str]:
    """{from_id: picture url} for the Facebook commenters in `rows` — from the cache, the rest asked from Meta with the
    Page's token (50 per call, cached 6 hours). Meta answers only what the token may see; a refusal leaves it out."""
    now = time.monotonic()
    by_channel: dict[str, set[str]] = {}
    for r in rows:
        if r.platform != "facebook" or not r.from_id or not r.channel_id or str(r.comment_id).startswith("demo"):
            continue
        hit = social_posts._people.get(r.from_id)
        if hit and now - hit[0] < social_posts.PEOPLE_TTL:
            continue
        by_channel.setdefault(r.channel_id, set()).add(r.from_id)
    for channel_id, ids in by_channel.items():
        channel = social_config.get_channel(db, channel_id)
        if not channel or not channel.get("active") or not channel.get("access_token"):
            continue
        ids_list = sorted(ids)
        for i in range(0, len(ids_list), 50):
            chunk = ids_list[i:i + 50]
            try:
                data = await social_comments._call(channel, "GET", "", params={
                    "ids": ",".join(chunk), "fields": "name,picture.type(normal){url}"})
            except social_bot.SocialSendError:
                for uid in chunk:
                    social_posts._people[uid] = (now, "", "")
                break  # this Page's token may not read people: do not ask again for its other chunks now
            for uid in chunk:
                item = data.get(uid) or {}
                social_posts._people[uid] = (now, str(item.get("name") or ""),
                                             str(((item.get("picture") or {}).get("data") or {}).get("url") or ""))
    return {r.from_id: social_posts._people[r.from_id][2] for r in rows
            if r.from_id and r.from_id in social_posts._people and social_posts._people[r.from_id][2]}
