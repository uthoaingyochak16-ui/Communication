"""Publishing new posts from Social Inbox → পোস্ট to Facebook Pages and Instagram accounts.

Facebook Page (Page token with pages_manage_posts):
* text / link                 POST {page}/feed
* photos (1–10)               each POST {page}/photos (published=false), then POST {page}/feed with attached_media
* one video                   POST graph-video.facebook.com/{page}/videos (the file itself)
* schedule                    published=false + scheduled_publish_time (10 minutes to 30 days ahead)

Instagram (instagram_content_publish): Meta fetches the media from a public https address, so the file is saved in
this server's uploads and its link is given; a caption alone is not allowed.
* one photo                   POST {ig}/media image_url → POST {ig}/media_publish
* one video (posted as Reel)  POST {ig}/media media_type=REELS video_url → wait until FINISHED → media_publish
* photos (2–10)               a carousel: one container per photo, then CAROUSEL → media_publish
"""
from __future__ import annotations

import asyncio
import logging
import mimetypes
import os
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

import httpx

from . import social_bot, social_comments
from .config import settings

logger = logging.getLogger(__name__)

IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
VIDEO_TYPES = {"video/mp4", "video/quicktime", "video/webm"}
MAX_IMAGE = 10 * 1024 * 1024
MAX_VIDEO = 500 * 1024 * 1024
FOLDER = "social_posts"


@dataclass
class Media:
    path: str  # on disk
    name: str  # file name in uploads/social_posts
    mime: str

    @property
    def is_video(self) -> bool:
        return self.mime in VIDEO_TYPES


def save_upload(data: bytes, filename: str, content_type: str) -> Media:
    mime = (content_type or mimetypes.guess_type(filename)[0] or "").lower()
    if mime not in IMAGE_TYPES | VIDEO_TYPES:
        raise social_bot.SocialSendError(f"{filename}: শুধু ছবি (JPG, PNG, GIF, WEBP) বা ভিডিও (MP4, MOV) দেওয়া যাবে")
    if len(data) > (MAX_VIDEO if mime in VIDEO_TYPES else MAX_IMAGE):
        raise social_bot.SocialSendError(f"{filename}: ফাইল খুব বড় (ছবি ১০MB, ভিডিও ৫০০MB পর্যন্ত)")
    ext = mimetypes.guess_extension(mime) or os.path.splitext(filename)[1] or ""
    ext = {".jpe": ".jpg", ".jpeg": ".jpg"}.get(ext, ext)
    folder = os.path.join(settings.upload_dir, FOLDER)
    os.makedirs(folder, exist_ok=True)
    name = f"{uuid.uuid4().hex}{ext}"
    path = os.path.join(folder, name)
    with open(path, "wb") as fh:
        fh.write(data)
    return Media(path=path, name=name, mime=mime)


def public_url(media: Media) -> str:
    from .site_url import site_base

    base = site_base()
    if not base.startswith("https://") or "localhost" in base or "127.0.0.1" in base:
        raise social_bot.SocialSendError(
            "Instagram-এ পোস্ট দিতে সফটওয়্যারটি একটি পাবলিক https ঠিকানায় চালু থাকতে হবে (Meta সেখান থেকে ছবি/ভিডিও নেয়)")
    return f"{base}/uploads/{FOLDER}/{media.name}"


async def _multipart(channel: dict, url: str, fields: dict[str, Any], media: Media, timeout: float) -> dict:
    with open(media.path, "rb") as fh:
        try:
            response = await social_bot.graph_client().post(
                url, headers={"Authorization": f"Bearer {channel['access_token']}"},
                data={k: str(v) for k, v in fields.items()}, files={"source": (media.name, fh, media.mime)}, timeout=timeout)
        except httpx.RequestError as exc:
            raise social_bot.SocialSendError("Meta-র সঙ্গে সংযোগ করা যায়নি (আপলোড)") from exc
    if response.status_code >= 400:
        raise social_bot.SocialSendError(social_bot._graph_error(response))
    return response.json() or {}


async def publish_facebook(channel: dict, message: str, link: str, media: list[Media],
                           scheduled: Optional[datetime]) -> str:
    page = channel["external_id"]
    schedule: dict[str, Any] = {}
    if scheduled:
        schedule = {"published": "false", "scheduled_publish_time": int(scheduled.timestamp())}
    videos = [m for m in media if m.is_video]
    if videos:
        version = channel.get("graph_version") or social_bot.social_config.get()["meta_graph_version"]
        data = await _multipart(channel, f"https://graph-video.facebook.com/{version}/{page}/videos",
                                {"description": message, **schedule}, videos[0], timeout=900)
        return str(data.get("id") or "")
    body: dict[str, Any] = {"message": message, **schedule}
    if link and not media:
        body["link"] = link
    for i, photo in enumerate(media):
        data = await _multipart(channel, social_bot.graph_for(channel, f"{page}/photos"),
                                {"published": "false", "temporary": "true" if scheduled else "false"}, photo, timeout=120)
        body[f"attached_media[{i}]"] = {"media_fbid": str(data["id"])}
    if scheduled:
        body["published"] = False
    result = await social_comments._call(channel, "POST", f"{page}/feed", json=body)
    return str(result.get("id") or "")


async def _ig_ready(channel: dict, container: str, wait_s: int = 180) -> None:
    for _ in range(wait_s // 4):
        status = await social_comments._call(channel, "GET", container, params={"fields": "status_code,status"})
        code = str(status.get("status_code") or "")
        if code == "FINISHED":
            return
        if code in ("ERROR", "EXPIRED"):
            raise social_bot.SocialSendError(f"Instagram ভিডিওটি নিতে পারেনি ({status.get('status') or code})")
        await asyncio.sleep(4)
    raise social_bot.SocialSendError("Instagram ভিডিও প্রস্তুত হতে বেশি সময় নিচ্ছে; কিছুক্ষণ পর Instagram-এ দেখুন")


async def publish_instagram(channel: dict, message: str, media: list[Media]) -> str:
    if not media:
        raise social_bot.SocialSendError("Instagram-এ অন্তত একটি ছবি বা ভিডিও লাগবে")
    account = channel["external_id"]
    if len(media) == 1:
        m = media[0]
        body = {"caption": message, **({"media_type": "REELS", "video_url": public_url(m)} if m.is_video else {"image_url": public_url(m)})}
        container = str((await social_comments._call(channel, "POST", f"{account}/media", json=body))["id"])
        if m.is_video:
            await _ig_ready(channel, container)
    else:
        children = []
        for m in media[:10]:
            item = {"is_carousel_item": True, **({"media_type": "VIDEO", "video_url": public_url(m)} if m.is_video else {"image_url": public_url(m)})}
            child = str((await social_comments._call(channel, "POST", f"{account}/media", json=item))["id"])
            if m.is_video:
                await _ig_ready(channel, child)
            children.append(child)
        container = str((await social_comments._call(channel, "POST", f"{account}/media", json={
            "media_type": "CAROUSEL", "children": ",".join(children), "caption": message}))["id"])
        await _ig_ready(channel, container)
    result = await social_comments._call(channel, "POST", f"{account}/media_publish", json={"creation_id": container})
    return str(result.get("id") or "")


def discard(media: list[Media]) -> None:
    """The uploaded files are only needed while Meta takes them (Facebook gets the bytes, Instagram fetches the
    link while the container is made), so they are removed once every Page has been tried."""
    for m in media:
        try:
            os.remove(m.path)
        except OSError:
            pass


async def publish(channel: dict, message: str, link: str, media: list[Media], scheduled: Optional[datetime]) -> str:
    if not channel.get("access_token"):
        raise social_bot.SocialSendError("এই Page/অ্যাকাউন্টের Access Token সেট করা নেই")
    if channel["channel"] == "instagram":
        if scheduled:
            raise social_bot.SocialSendError("Instagram-এ শিডিউল পোস্ট API দিয়ে দেওয়া যায় না; এখনই প্রকাশ করুন")
        return await publish_instagram(channel, message, media)
    return await publish_facebook(channel, message, link, media, scheduled)
