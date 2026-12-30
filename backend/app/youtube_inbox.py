"""YouTube in the Social Inbox (user, 19 Dec 2026: "youtube kaw connected korar feature add koro. kon chanal e ki video
upload hocha. kon video te ki comment ascha. sob read korte parbe abar response korte parbe").

Connect (সেটিংস → সোশ্যাল প্ল্যাটফর্ম সংযোগ → YouTube, social.setup): the admin makes an OAuth client in Google Cloud
(type "Web application", YouTube Data API v3 enabled), enters its Client ID + Client Secret here, adds the redirect URI
this app shows, then presses "YouTube-এ সংযোগ" and allows it with the CHANNEL OWNER's Google account. Google gives a
refresh token: kept encrypted (vault, like every key), never returned. Scope youtube.force-ssl = read + comment.

Read (ইনবক্স → YouTube tab, social.comments): the channel's uploads (title, date, views, comments), every video's
comment threads, and the newest comments over the whole channel (which video they are on). Reply: as the channel
(comments.insert); who replied here is kept (AppSetting `youtube_reply_log`, last 500).

Every Google call goes through `_http` (replaced in tests: nothing leaves the machine there); no token in a log.
"""
from __future__ import annotations

import base64
import json
import logging
import secrets
import time
from typing import Any, Optional
from urllib.parse import urlencode, urlparse

import httpx
from sqlalchemy.orm import Session

from . import models
from .models import bd_now

logger = logging.getLogger(__name__)

CLIENT_ID = "youtube_oauth_client_id"
CLIENT_SECRET = "youtube_oauth_client_secret"  # secret
REFRESH_TOKEN = "youtube_refresh_token"  # secret — the FIRST channel's token before many channels (read as fallback)
CHANNEL = "youtube_channel"  # the first channel before many channels (read as fallback)
CHANNELS = "youtube_channels"  # [{id, title, handle, thumb, uploads, connected_at, connected_by}] — every channel
TOKEN_PREFIX = "youtube_refresh_token_"  # + channel id: that channel's refresh token (secret)
STATE = "youtube_oauth_state"  # {state: {redirect, user, at}} — pending consents (10 minutes)
REPLY_LOG = "youtube_reply_log"
SCOPE = "https://www.googleapis.com/auth/youtube.force-ssl"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3/"
CALLBACK_PATH = "/api/social/youtube/callback"
STATE_TTL = 600
MANY = "m:"  # a page token over several channels: "m:" + base64(json {channel id: its page token})

_access: dict[str, dict[str, Any]] = {}  # channel id → {"token", "until", "for"}: this process's short-lived access tokens


class YouTubeError(ValueError):
    pass


# ── settings ──────────────────────────────────────────────────────────────────
def _row(db: Session, key: str) -> Optional[models.AppSetting]:
    return db.query(models.AppSetting).filter(models.AppSetting.key == key).first()


def _put(db: Session, key: str, value: str, label: str, secret: bool = False) -> None:
    from .routers.agent import _upsert_setting

    _upsert_setting(db, key=key, label=label, value=value, is_secret=secret)
    db.flush()  # the app's sessions do not autoflush: status() right after must see it


def _secret(db: Session, key: str) -> str:
    from .vault import reveal_setting

    return reveal_setting(db, key) or ""


def _json(db: Session, key: str, default: Any) -> Any:
    row = _row(db, key)
    try:
        return json.loads(row.value) if row and row.value else default
    except ValueError:
        return default


def channels(db: Session) -> list[dict[str, Any]]:
    """Every connected channel (MANY channels, user 19 Dec 2026: "multi channel, account add korar feature"); the one
    connected before that (CHANNEL + REFRESH_TOKEN) counts as the first until it is disconnected."""
    out = [c for c in (_json(db, CHANNELS, []) or []) if isinstance(c, dict) and c.get("id")]
    old = _json(db, CHANNEL, None)
    if isinstance(old, dict) and old.get("id") and not any(c["id"] == old["id"] for c in out):
        out.insert(0, old)
    return out


def _refresh(db: Session, channel_id: str) -> str:
    tok = _secret(db, TOKEN_PREFIX + channel_id)
    if tok:
        return tok
    old = _json(db, CHANNEL, None)
    return _secret(db, REFRESH_TOKEN) if isinstance(old, dict) and old.get("id") == channel_id else ""


def status(db: Session) -> dict[str, Any]:
    client_id = (_row(db, CLIENT_ID).value if _row(db, CLIENT_ID) else "") or ""
    chans = [c for c in channels(db) if _refresh(db, c["id"])]
    return {
        "client_id": client_id,
        "has_secret": bool(_secret(db, CLIENT_SECRET)),
        "connected": bool(chans),
        "channel": chans[0] if chans else None,  # the first one (older pages read this)
        "channels": chans,
        "callback_path": CALLBACK_PATH,
    }


def save_client(db: Session, client_id: str, client_secret: str = "") -> dict[str, Any]:
    cid = (client_id or "").strip()
    if not cid.endswith(".apps.googleusercontent.com"):
        raise YouTubeError("Client ID এমন হয়: 1234-abc.apps.googleusercontent.com (Google Cloud → Credentials)")
    _put(db, CLIENT_ID, cid, "YouTube OAuth Client ID")
    if (client_secret or "").strip():
        _put(db, CLIENT_SECRET, client_secret.strip(), "YouTube OAuth Client Secret", secret=True)
    return status(db)


def disconnect(db: Session, channel_id: str = "") -> dict[str, Any]:
    """Remove one channel ("" = every channel) and its token. Nothing is deleted on YouTube."""
    gone = [c["id"] for c in channels(db) if not channel_id or c["id"] == channel_id]
    if channel_id and not gone:
        raise YouTubeError("এই চ্যানেল সংযুক্ত নেই")
    keep = [c for c in (_json(db, CHANNELS, []) or []) if isinstance(c, dict) and c.get("id") not in gone]
    _put(db, CHANNELS, json.dumps(keep, ensure_ascii=False), "YouTube channels")
    keys = [TOKEN_PREFIX + cid for cid in gone]
    old = _json(db, CHANNEL, None)
    if isinstance(old, dict) and old.get("id") in gone:
        keys += [REFRESH_TOKEN, CHANNEL]
    for key in keys:
        row = _row(db, key)
        if row is not None:
            db.delete(row)
    db.flush()
    for cid in gone:
        _access.pop(cid, None)
    return status(db)


# ── OAuth ─────────────────────────────────────────────────────────────────────
def redirect_for(origin: str) -> str:
    """The redirect URI for the address the admin opened the app at. Only http(s) without a path; localhost may be
    http (Google allows it), anything else must be https."""
    parsed = urlparse((origin or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.path not in ("", "/"):
        raise YouTubeError("ঠিকানা বোঝা যায়নি")
    host = parsed.hostname or ""
    if parsed.scheme == "http" and host not in ("localhost", "127.0.0.1"):
        raise YouTubeError("Google-এ সংযোগের জন্য https ঠিকানা লাগে (বা কম্পিউটারে localhost থেকে খুলুন)")
    return f"{parsed.scheme}://{parsed.netloc}{CALLBACK_PATH}"


def consent_url(db: Session, user: models.User, origin: str) -> dict[str, str]:
    st = status(db)
    if not st["client_id"] or not st["has_secret"]:
        raise YouTubeError("আগে Google OAuth Client ID ও Client Secret দিন")
    redirect = redirect_for(origin)
    pending = {k: v for k, v in (_json(db, STATE, {}) or {}).items() if time.time() - v.get("at", 0) < STATE_TTL}
    state = secrets.token_urlsafe(24)
    pending[state] = {"redirect": redirect, "user": user.id, "at": time.time()}
    _put(db, STATE, json.dumps(dict(list(pending.items())[-20:])), "YouTube OAuth pending")
    query = {"client_id": st["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
             "access_type": "offline", "prompt": "select_account consent", "include_granted_scopes": "true", "state": state}
    return {"url": f"{AUTH_URL}?{urlencode(query)}", "redirect_uri": redirect}


async def _http(method: str, url: str, **kwargs: Any) -> tuple[int, dict[str, Any]]:
    async with httpx.AsyncClient(timeout=25) as client:
        response = await client.request(method, url, **kwargs)
    try:
        return response.status_code, response.json()
    except ValueError:
        return response.status_code, {}


def _google_error(data: dict[str, Any], status_code: int) -> str:
    err = data.get("error")
    if isinstance(err, dict):
        reason = ((err.get("errors") or [{}])[0] or {}).get("reason", "")
        text = err.get("message") or reason or f"HTTP {status_code}"
        hints = {"quotaExceeded": "আজকের YouTube API কোটা শেষ — কাল আবার চেষ্টা করুন",
                 "commentsDisabled": "এই ভিডিওতে কমেন্ট বন্ধ",
                 "forbidden": "এই কাজের অনুমতি নেই — চ্যানেলের মালিকের অ্যাকাউন্ট দিয়ে আবার সংযোগ করুন",
                 "insufficientPermissions": "অনুমতি কম — আবার সংযোগ করে সব অনুমতি দিন"}
        return f"{hints[reason]} ({text})" if reason in hints else text
    if err == "invalid_grant":
        return "Google সংযোগ বাতিল হয়েছে বা মেয়াদ শেষ — আবার \"YouTube-এ সংযোগ\" চাপুন"
    return str(data.get("error_description") or err or f"HTTP {status_code}")


async def finish(db: Session, state: str, code: str) -> dict[str, Any]:
    """Google came back with a code: exchange it, read which channel it is, keep that channel's refresh token. A channel
    connected again replaces its old token; a new one is added to the list."""
    pending = _json(db, STATE, {}) or {}
    item = pending.pop(state or "", None)
    _put(db, STATE, json.dumps(pending), "YouTube OAuth pending")
    if not item or time.time() - item.get("at", 0) > STATE_TTL:
        raise YouTubeError("সংযোগের অনুরোধের মেয়াদ শেষ — আবার \"YouTube-এ সংযোগ\" চাপুন")
    st = status(db)
    code_status, data = await _http("POST", TOKEN_URL, data={
        "code": code, "client_id": st["client_id"], "client_secret": _secret(db, CLIENT_SECRET),
        "redirect_uri": item["redirect"], "grant_type": "authorization_code"})
    if code_status >= 400 or not data.get("refresh_token"):
        raise YouTubeError("Google টোকেন দেয়নি: " + _google_error(data, code_status))
    channel = await my_channel(db, access_token=data.get("access_token", ""))
    cid = channel["id"]
    _put(db, TOKEN_PREFIX + cid, data["refresh_token"], f"YouTube refresh token ({channel.get('title') or cid})"[:120], secret=True)
    _access[cid] = {"token": data.get("access_token", ""), "until": time.time() + int(data.get("expires_in") or 0) - 60,
                    "for": st["client_id"]}
    channel.update(connected_at=bd_now().isoformat(timespec="seconds"), connected_by=item.get("user"))
    stored = [c for c in (_json(db, CHANNELS, []) or []) if isinstance(c, dict) and c.get("id")]
    old = _json(db, CHANNEL, None)
    if isinstance(old, dict) and old.get("id") and not any(c["id"] == old["id"] for c in stored):
        stored.insert(0, old)  # the channel connected before many channels: kept, in order
    at = next((i for i, c in enumerate(stored) if c["id"] == cid), None)
    if at is None:
        stored.append(channel)
    else:
        stored[at] = channel
    _put(db, CHANNELS, json.dumps(stored, ensure_ascii=False), "YouTube channels")
    if isinstance(old, dict) and old.get("id") == cid:  # its new token is under the per-channel key now
        for key in (REFRESH_TOKEN, CHANNEL):
            row = _row(db, key)
            if row is not None:
                db.delete(row)
        db.flush()
    return status(db)


def pick(db: Session, channel_id: str = "") -> dict[str, Any]:
    """The channel to use ("" = the first connected one)."""
    chans = status(db)["channels"]
    if not chans:
        raise YouTubeError("YouTube সংযুক্ত নয় — সেটিংস → সোশ্যাল প্ল্যাটফর্ম সংযোগ → YouTube")
    if not channel_id:
        return chans[0]
    ch = next((c for c in chans if c["id"] == channel_id), None)
    if ch is None:
        raise YouTubeError("এই YouTube চ্যানেল আর সংযুক্ত নেই — পাতা রিফ্রেশ করুন")
    return ch


async def _token(db: Session, channel_id: str = "") -> str:
    ch = pick(db, channel_id)
    cid = ch["id"]
    client_id = status(db)["client_id"]
    have = _access.get(cid) or {}
    if have.get("token") and have.get("until", 0) > time.time() and have.get("for") == client_id:
        return have["token"]
    code, data = await _http("POST", TOKEN_URL, data={
        "client_id": client_id, "client_secret": _secret(db, CLIENT_SECRET),
        "refresh_token": _refresh(db, cid), "grant_type": "refresh_token"})
    if code >= 400 or not data.get("access_token"):
        raise YouTubeError(_google_error(data, code))
    _access[cid] = {"token": data["access_token"], "until": time.time() + int(data.get("expires_in") or 3600) - 60,
                    "for": client_id}
    return data["access_token"]


async def _call(tok: str, method: str, path: str, params: Optional[dict[str, Any]], body: Optional[dict[str, Any]]):
    try:
        return await _http(method, API + path, params=params or {}, json=body, headers={"Authorization": f"Bearer {tok}"})
    except (httpx.HTTPError, OSError) as exc:
        raise YouTubeError(f"YouTube-এর সঙ্গে সংযোগ করা যায়নি ({type(exc).__name__})") from exc


async def _api(db: Session, method: str, path: str, params: Optional[dict[str, Any]] = None,
               body: Optional[dict[str, Any]] = None, channel: str = "") -> dict[str, Any]:
    cid = pick(db, channel)["id"]
    code, data = await _call(await _token(db, cid), method, path, params, body)
    if code == 401:  # the access token ran out early: once more with a fresh one
        _access.pop(cid, None)
        code, data = await _call(await _token(db, cid), method, path, params, body)
    if code >= 400:
        raise YouTubeError(_google_error(data, code)[:300])
    return data


# ── reading ───────────────────────────────────────────────────────────────────
async def my_channel(db: Session, access_token: str = "") -> dict[str, Any]:
    params = {"part": "snippet,contentDetails,statistics", "mine": "true"}
    if access_token:  # right after the consent: the channel is not in the list yet
        code, data = await _call(access_token, "GET", "channels", params, None)
        if code >= 400:
            raise YouTubeError(_google_error(data, code)[:300])
    else:
        data = await _api(db, "GET", "channels", params)
    items = data.get("items") or []
    if not items:
        raise YouTubeError("এই Google অ্যাকাউন্টে কোনো YouTube চ্যানেল নেই — চ্যানেলের মালিকের অ্যাকাউন্ট দিয়ে সংযোগ করুন")
    ch = items[0]
    sn, stats = ch.get("snippet") or {}, ch.get("statistics") or {}
    return {"id": ch.get("id"), "title": sn.get("title") or "", "handle": sn.get("customUrl") or "",
            "thumb": ((sn.get("thumbnails") or {}).get("default") or {}).get("url", ""),
            "uploads": ((ch.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads", ""),
            "subscribers": stats.get("subscriberCount"), "videos": stats.get("videoCount")}


def _channel(db: Session, channel_id: str = "") -> dict[str, Any]:
    return pick(db, channel_id)


def _pages(page: str, chans: list[dict[str, Any]]) -> dict[str, str]:
    """Which channels to read and from which page: a plain token = the first channel's page (one channel)."""
    if page.startswith(MANY):
        try:
            data = json.loads(base64.urlsafe_b64decode(page[len(MANY):].encode()).decode())
        except (ValueError, UnicodeDecodeError):
            raise YouTubeError("পাতার চিহ্ন বোঝা যায়নি — পাতা রিফ্রেশ করুন")
        return {k: str(v) for k, v in data.items() if isinstance(k, str)} if isinstance(data, dict) else {}
    if page:
        return {chans[0]["id"]: page} if chans else {}
    return {c["id"]: "" for c in chans}


def _next(nexts: dict[str, str], single: bool) -> str:
    """The next page token: one channel → its own plain token (like before many channels), else a MANY token."""
    nexts = {k: v for k, v in nexts.items() if v}
    if not nexts:
        return ""
    if single and len(nexts) == 1:
        return next(iter(nexts.values()))
    return MANY + base64.urlsafe_b64encode(json.dumps(nexts).encode()).decode()


def _brief(ch: dict[str, Any]) -> dict[str, str]:
    return {"channel_id": ch["id"], "channel_title": ch.get("title") or "", "channel_thumb": ch.get("thumb") or ""}


async def _videos_of(db: Session, ch: dict[str, Any], page: str) -> tuple[list[dict[str, Any]], str]:
    params = {"part": "contentDetails", "playlistId": ch["uploads"], "maxResults": 25}
    if page:
        params["pageToken"] = page
    listing = await _api(db, "GET", "playlistItems", params, channel=ch["id"])
    ids = [(i.get("contentDetails") or {}).get("videoId") for i in listing.get("items") or []]
    ids = [i for i in ids if i]
    details = await _api(db, "GET", "videos", {"part": "snippet,statistics,status", "id": ",".join(ids)},
                         channel=ch["id"]) if ids else {}
    out = []
    for v in details.get("items") or []:
        sn, stats = v.get("snippet") or {}, v.get("statistics") or {}
        thumbs = sn.get("thumbnails") or {}
        out.append({"id": v.get("id"), "title": sn.get("title") or "", "published": sn.get("publishedAt"),
                    "thumb": (thumbs.get("medium") or thumbs.get("default") or {}).get("url", ""),
                    "views": int(stats.get("viewCount") or 0), "likes": int(stats.get("likeCount") or 0),
                    "comments": int(stats.get("commentCount") or 0),
                    "privacy": (v.get("status") or {}).get("privacyStatus", ""),
                    "url": f"https://www.youtube.com/watch?v={v.get('id')}", **_brief(ch)})
    return out, listing.get("nextPageToken") or ""


async def _over(db: Session, page: str, channel: str, read) -> tuple[list[dict[str, Any]], str, list[str]]:
    """Run `read(channel, its page)` over one channel or every channel; one failing channel does not hide the others
    (its error comes back in `errors`), all failing → the error."""
    chans = [pick(db, channel)] if channel else status(db)["channels"]
    if not chans:
        pick(db)  # raises "not connected"
    pages = _pages(page, chans)
    items: list[dict[str, Any]] = []
    nexts: dict[str, str] = {}
    errors: list[str] = []
    for ch in chans:
        if ch["id"] not in pages:
            continue
        try:
            got, nxt = await read(ch, pages[ch["id"]])
        except YouTubeError as exc:
            if len(pages) == 1:
                raise
            errors.append(f"{ch.get('title') or ch['id']}: {exc}")
            continue
        items += got
        nexts[ch["id"]] = nxt
    if errors and not items and not nexts:
        raise YouTubeError("; ".join(errors)[:300])
    return items, _next(nexts, len(chans) == 1), errors


async def videos(db: Session, page: str = "", channel: str = "") -> dict[str, Any]:
    """The uploads of one channel, or of every connected channel together (newest first)."""
    out, nxt, errors = await _over(db, page, channel, lambda ch, pg: _videos_of(db, ch, pg))
    out.sort(key=lambda x: x["published"] or "", reverse=True)
    return {"channel": pick(db, channel), "channels": status(db)["channels"], "videos": out, "next": nxt, "errors": errors}


def _comment(c: dict[str, Any], own: str) -> dict[str, Any]:
    sn = c.get("snippet") or {}
    author = (sn.get("authorChannelId") or {}).get("value", "")
    return {"id": c.get("id"), "author": sn.get("authorDisplayName") or "", "author_pic": sn.get("authorProfileImageUrl") or "",
            "author_url": sn.get("authorChannelUrl") or "", "text": sn.get("textOriginal") or sn.get("textDisplay") or "",
            "at": sn.get("publishedAt"), "likes": int(sn.get("likeCount") or 0), "mine": bool(own and author == own)}


async def _threads_of(db: Session, ch: dict[str, Any], video_id: str, page: str) -> tuple[list[dict[str, Any]], str]:
    params: dict[str, Any] = {"part": "snippet,replies", "maxResults": 50, "order": "time", "textFormat": "plainText"}
    if video_id:
        params["videoId"] = video_id
    else:
        params["allThreadsRelatedToChannelId"] = ch["id"]
    if page:
        params["pageToken"] = page
    data = await _api(db, "GET", "commentThreads", params, channel=ch["id"])
    who = {x["thread"]: x for x in _json(db, REPLY_LOG, [])}
    threads = []
    for t in data.get("items") or []:
        sn = t.get("snippet") or {}
        top = _comment(sn.get("topLevelComment") or {}, ch["id"])
        replies = [_comment(r, ch["id"]) for r in ((t.get("replies") or {}).get("comments") or [])]
        replies.sort(key=lambda r: r["at"] or "")
        threads.append({"id": t.get("id"), "video_id": sn.get("videoId") or video_id, **{k: top[k] for k in top if k != "id"},
                        "comment_id": top["id"], "reply_count": int(sn.get("totalReplyCount") or 0), "replies": replies,
                        "can_reply": bool(sn.get("canReply", True)),
                        "answered": top["mine"] or any(r["mine"] for r in replies),
                        "replied_by": (who.get(t.get("id")) or {}).get("by_name", ""), **_brief(ch)})
    return threads, data.get("nextPageToken") or ""


async def comments(db: Session, video_id: str = "", page: str = "", channel: str = "") -> dict[str, Any]:
    """Comment threads of one video (its channel: `channel`, else the first), or (no video) the newest over one channel
    / every channel together, with their replies."""
    if video_id:
        ch = pick(db, channel)
        threads, nxt = await _threads_of(db, ch, video_id, page)
        return {"channel": ch, "threads": threads, "next": nxt, "errors": []}
    threads, nxt, errors = await _over(db, page, channel, lambda ch, pg: _threads_of(db, ch, "", pg))
    if not channel and len(status(db)["channels"]) > 1:  # several channels: one newest-first list (one = YouTube's order)
        threads.sort(key=lambda x: x.get("at") or "", reverse=True)
    return {"channel": pick(db, channel), "threads": threads, "next": nxt, "errors": errors}


async def reply(db: Session, user: Optional[models.User], thread_id: str, text: str, channel: str = "") -> dict[str, Any]:
    """Reply as the channel the comment is on (`channel`; "" = the first); user None = the AI (youtube_ai.py) — logged
    as "AI"."""
    body = (text or "").strip()
    if not body:
        raise YouTubeError("উত্তর লিখুন")
    if len(body) > 9000:
        raise YouTubeError("উত্তর খুব লম্বা (সর্বোচ্চ ৯০০০ অক্ষর)")
    ch = pick(db, channel)
    data = await _api(db, "POST", "comments", {"part": "snippet"},
                      {"snippet": {"parentId": thread_id, "textOriginal": body}}, channel=ch["id"])
    log = _json(db, REPLY_LOG, [])
    log.append({"thread": thread_id, "comment": data.get("id"), "by": user.id if user else None,
                "by_name": (user.name or user.username or "") if user else "AI", "channel": ch["id"],
                "at": bd_now().isoformat(timespec="seconds"), "text": body[:300]})
    _put(db, REPLY_LOG, json.dumps(log[-500:], ensure_ascii=False), "YouTube replies from this app")
    out = _comment(data, ch["id"])
    out["mine"] = True
    out.update(_brief(ch))
    return out
