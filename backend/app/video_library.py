"""Video library (user, 15 Dec 2026: "jekhan thake echa video ana jai"): videos from any link the team adds, in the
permanent sheet `qf_videos`, read by the AI like every other sheet.

Sources (AI এজেন্ট → নলেজ বেস → ভিডিও লাইব্রেরি, `/api/knowledge/videos`):
* a YouTube channel (`/@handle`, `/channel/UC…`, `/user/…`, `/c/…`), a playlist (`?list=`) or one video;
* one video from Vimeo / TikTok (their oEmbed) or any public page that names a video (its og: tags, SSRF-guarded).

YouTube with an API key (YouTube Data API v3, AppSetting `youtube_api_key`, secret): the whole channel / playlist
(`playlistItems.list`, 50 a page) + `videos.list` (title, description, date, length, views) — a 2,000-video channel costs
~80 of the 10,000 free daily units. Without a key: the channel's / playlist's public RSS feed (its newest 15 only) and
oEmbed for one video. A COMPLETE list (API or one video) removes a video the source no longer has; RSS never removes.

New uploads: the job `video_library` reads every source every 2 hours (WebSub push needs a fixed public address, which
the quick tunnel does not have). The AI summary (switch `ai_summary`, off at first): a small model call writes 2-3
Bangla sentences + topic words from the title / description only, for up to `SUMMARY_PER_RUN` videos a run.
NOT built: transcripts / timestamped parts (the Captions API needs the channel owner's Google sign-in; scraping gets
blocked) — the AI finds a video by its title, description, summary and channel.

A row a person edited / deleted is never touched (state hash per row, like builtin_data). Removing a source soft-deletes
its untouched rows (restorable). Ranking: `social_rag` gives rows with a `views` value a small newer / more-viewed
tie-break (`authority`).
"""
from __future__ import annotations

import asyncio
import datetime
import hashlib
import html
import json
import logging
import math
import re
import uuid
from typing import Any, Optional
from urllib.parse import parse_qs, quote, urlparse
from xml.etree import ElementTree

import httpx
from sqlalchemy.orm import Session

from . import models
from .database import SessionLocal
from .models import bd_now

logger = logging.getLogger(__name__)

SLUG = "qf_videos"
SETTINGS_KEY = "video_library"
STATE_KEY = "video_library_state"  # {row key: {"row": id, "hash": hash, "sources": [source ids]}}
API_KEY = "youtube_api_key"
API = "https://www.googleapis.com/youtube/v3/"
RSS = "https://www.youtube.com/feeds/videos.xml?{kind}={id}"
WATCH = "https://www.youtube.com/watch?v={id}"
MAX_PER_SOURCE = 5000
MAX_SOURCES = 100
SUMMARY_PER_RUN = 20
_LOCK = 735_221
_running = {"on": False}


def _col(key: str, label: str, kind: str = "text", required: bool = False) -> dict[str, Any]:
    return {"key": key, "label": label, "type": kind, "required": required, "options": []}


SHEET = {
    "slug": SLUG, "name": "ভিডিও লাইব্রেরি", "category": "ভিডিও",
    # no topic words here: the description goes into every row's search words
    "description": "টিমের যোগ করা লিংক (YouTube চ্যানেল / প্লেলিস্ট / ভিডিও, অন্য সাইটের ভিডিও) থেকে আসা ভিডিও: নাম, চ্যানেল, "
                   "প্রকাশ, সময়কাল, ভিউ, লিংক, সারাংশ। অতিথি ভিডিও চাইলে এখান থেকে নাম ও লিংক দিন। নিজে আপডেট হয়।",
    "columns": [_col("title", "নাম", required=True), _col("channel", "চ্যানেল / উৎস"), _col("date", "প্রকাশ"),
                _col("duration", "সময়কাল"), _col("views", "ভিউ"), _col("link", "লিংক", "url"), _col("summary", "সারাংশ"),
                _col("topics", "বিষয়"), _col("about", "বিবরণ"), _col("platform", "প্ল্যাটফর্ম")],
}
DEFAULTS = {"sources": [], "ai_summary": False, "auto_update": True, "last_run": "", "last_result": {}}
_BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


# ── settings ─────────────────────────────────────────────────────────────


def _get(db: Session, key: str) -> Any:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    try:
        return json.loads(row.value) if row and row.value else None
    except ValueError:
        return None


def _put(db: Session, key: str, label: str, value: Any, secret: bool = False) -> None:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    if row is None:
        db.add(models.AppSetting(key=key, label=label, category="ai", is_secret=secret, value=text))
    else:
        row.value = text


def settings(db: Session) -> dict[str, Any]:
    stored = _get(db, SETTINGS_KEY)
    out = {**DEFAULTS, **(stored if isinstance(stored, dict) else {})}
    out["sources"] = [s for s in out.get("sources") or [] if isinstance(s, dict) and s.get("sid")]
    return out


def save_settings(db: Session, **changes: Any) -> dict[str, Any]:
    current = settings(db)
    current.update({k: v for k, v in changes.items() if k in DEFAULTS})
    _put(db, SETTINGS_KEY, "Video library", current)
    db.commit()
    return current


def api_key(db: Session) -> str:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == API_KEY).first()
    return (row.value or "").strip() if row else ""


def set_api_key(db: Session, value: str) -> None:
    _put(db, API_KEY, "YouTube Data API key", (value or "").strip(), secret=True)
    db.commit()


# ── what a link is ───────────────────────────────────────────────────────

_YT_ID = re.compile(r"^[\w-]{11}$")


def _host(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def classify(url: str) -> dict[str, str]:
    """{"kind": channel | handle | user | custom | playlist | video | oembed | page, "id": …, "url": …}.
    Raises ValueError for something that is not a web link."""
    url = (url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or "." not in parts.hostname:
        raise ValueError("একটি পূর্ণ লিংক দিন (যেমন https://www.youtube.com/@channel)")
    host = _host(url)
    path = [p for p in parts.path.split("/") if p]
    query = parse_qs(parts.query)
    if host == "youtu.be" and path and _YT_ID.match(path[0]):
        return {"kind": "video", "id": path[0], "url": url}
    if host in ("youtube.com", "m.youtube.com", "music.youtube.com"):
        if path[:1] == ["playlist"] and query.get("list"):
            return {"kind": "playlist", "id": query["list"][0], "url": url}
        if path[:1] == ["watch"] and query.get("v") and _YT_ID.match(query["v"][0]):
            return {"kind": "video", "id": query["v"][0], "url": url}
        if len(path) >= 2 and path[0] in ("shorts", "live", "embed", "v") and _YT_ID.match(path[1]):
            return {"kind": "video", "id": path[1], "url": url}
        if len(path) >= 2 and path[0] == "channel" and path[1].startswith("UC"):
            return {"kind": "channel", "id": path[1], "url": url}
        if path and path[0].startswith("@"):
            return {"kind": "handle", "id": path[0], "url": url}
        if len(path) >= 2 and path[0] == "user":
            return {"kind": "user", "id": path[1], "url": url}
        if len(path) >= 2 and path[0] == "c":
            return {"kind": "custom", "id": path[1], "url": url}
        raise ValueError("এই YouTube লিংক চেনা যায়নি — চ্যানেল, প্লেলিস্ট বা ভিডিওর লিংক দিন")
    from .social_links import _oembed_for

    if _oembed_for(host):
        return {"kind": "oembed", "id": url, "url": url}
    return {"kind": "page", "id": url, "url": url}


def platform(url: str) -> str:
    host = _host(url)
    for name, label in (("youtube.com", "YouTube"), ("youtu.be", "YouTube"), ("vimeo.com", "Vimeo"), ("tiktok.com", "TikTok"),
                        ("facebook.com", "Facebook"), ("fb.watch", "Facebook")):
        if host == name or host.endswith("." + name):
            return label
    return host


# ── small helpers ────────────────────────────────────────────────────────


def iso_duration(value: str) -> str:
    """'PT1H2M3S' -> '১ ঘণ্টা ২ মিনিট ৩ সেকেন্ড' ('' when unknown / live)."""
    m = re.match(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", value or "")
    if not m or not any(m.groups()):
        return ""
    d, h, mi, s = (int(x or 0) for x in m.groups())
    h += d * 24
    parts = [f"{h} ঘণ্টা" if h else "", f"{mi} মিনিট" if mi else "", f"{s} সেকেন্ড" if s and not h else ""]
    return " ".join(p for p in parts if p).translate(_BN)


def _plain(text: str, limit: int = 600) -> str:
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


def _row(key: str, title: str, link: str, *, channel: str = "", date: str = "", duration: str = "", views: Any = "",
         about: str = "") -> dict[str, str]:
    return {"_key": key, "title": _plain(title, 300), "channel": _plain(channel, 160), "date": (date or "")[:10],
            "duration": duration, "views": str(int(views)) if str(views or "").isdigit() else "", "link": link,
            "summary": "", "topics": "", "about": _plain(about), "platform": platform(link)}


# ── reading a source ─────────────────────────────────────────────────────


async def _api(client: httpx.AsyncClient, key: str, path: str, **params: Any) -> dict[str, Any]:
    response = await client.get(API + path, params={**params, "key": key})
    if response.status_code != 200:
        try:
            reason = response.json()["error"]["errors"][0]["reason"]
        except (ValueError, KeyError, IndexError, TypeError):
            reason = f"HTTP {response.status_code}"
        raise ValueError(f"YouTube API: {reason}")
    return response.json()


async def _videos(client: httpx.AsyncClient, key: str, ids: list[str]) -> list[dict[str, str]]:
    rows = []
    for i in range(0, len(ids), 50):
        data = await _api(client, key, "videos", part="snippet,contentDetails,statistics", id=",".join(ids[i:i + 50]),
                          maxResults=50)
        for item in data.get("items") or []:
            sn = item.get("snippet") or {}
            if not sn.get("title") or sn.get("liveBroadcastContent") == "upcoming":
                continue
            rows.append(_row(f"yt:{item['id']}", sn["title"], WATCH.format(id=item["id"]), channel=sn.get("channelTitle", ""),
                             date=sn.get("publishedAt", ""), duration=iso_duration((item.get("contentDetails") or {}).get("duration", "")),
                             views=(item.get("statistics") or {}).get("viewCount", ""), about=sn.get("description", "")))
    return rows


async def _channel_id_from_page(client: httpx.AsyncClient, url: str) -> str:
    response = await client.get(url, headers={"Accept-Language": "en"})
    m = re.search(r'"(?:externalId|channelId)":"(UC[\w-]{22})"', response.text) or \
        re.search(r'youtube\.com/channel/(UC[\w-]{22})', response.text)
    if not m:
        raise ValueError("চ্যানেলটি খুঁজে পাওয়া যায়নি")
    return m.group(1)


def _rss_rows(xml_text: str) -> tuple[str, list[dict[str, str]]]:
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
          "media": "http://search.yahoo.com/mrss/"}
    root = ElementTree.fromstring(xml_text)
    title = (root.findtext("a:title", "", ns) or "").strip()
    rows = []
    for entry in root.findall("a:entry", ns):
        vid = (entry.findtext("yt:videoId", "", ns) or "").strip()
        name = (entry.findtext("a:title", "", ns) or "").strip()
        if not vid or not name:
            continue
        stats = entry.find("media:group/media:community/media:statistics", ns)
        rows.append(_row(f"yt:{vid}", name, WATCH.format(id=vid),
                         channel=(entry.findtext("a:author/a:name", "", ns) or title).strip(),
                         date=entry.findtext("a:published", "", ns) or "",
                         views=stats.get("views", "") if stats is not None else "",
                         about=entry.findtext("media:group/media:description", "", ns) or ""))
    return title, rows


async def _oembed_row(client: httpx.AsyncClient, url: str, key: str) -> list[dict[str, str]]:
    from .social_links import _oembed_for

    template = _oembed_for(_host(url))
    response = await client.get(template.format(url=quote(url, safe="")))
    data = response.json() if response.status_code == 200 else {}
    if not str(data.get("title") or "").strip():
        raise ValueError("ভিডিওটি পাওয়া যায়নি (লিংক ঠিক আছে কিনা দেখুন)")
    return [_row(key, data["title"], url, channel=str(data.get("author_name") or ""))]


async def read_source(client: httpx.AsyncClient, source: dict[str, str], key: str) -> tuple[str, list[dict[str, str]], bool]:
    """(title of the source, rows, complete). Raises ValueError with a Bangla reason."""
    kind, sid, url = source["kind"], source["id"], source["url"]
    if kind == "video":
        if key:
            rows = await _videos(client, key, [sid])
            if not rows:
                raise ValueError("ভিডিওটি পাওয়া যায়নি (মুছে ফেলা / প্রাইভেট?)")
            return rows[0]["title"], rows, True
        rows = await _oembed_row(client, WATCH.format(id=sid), f"yt:{sid}")
        return rows[0]["title"], rows, True
    if kind == "oembed":
        rows = await _oembed_row(client, url, "url:" + hashlib.sha1(url.encode()).hexdigest()[:16])
        return rows[0]["title"], rows, True
    if kind == "page":
        from . import social_links

        page = await social_links.read(url)  # SSRF guard, login-walled sites skipped
        if not page.get("ok") or not page.get("title"):
            raise ValueError(page.get("why") or "পাতাটি পড়া যায়নি")
        row = _row("url:" + hashlib.sha1(url.encode()).hexdigest()[:16], page["title"], page.get("url") or url,
                   about=page.get("text") or "")
        return row["title"], [row], True
    if kind == "playlist":
        playlist, title = sid, ""
    else:  # a channel: its uploads playlist
        if key:
            params = {"channel": {"id": sid}, "handle": {"forHandle": sid}, "user": {"forUsername": sid}}.get(kind)
            if params is None:  # /c/name: the API cannot look it up — the page names the channel id
                params = {"id": await _channel_id_from_page(client, url)}
            data = await _api(client, key, "channels", part="contentDetails,snippet", **params)
            items = data.get("items") or []
            if not items:
                raise ValueError("চ্যানেলটি খুঁজে পাওয়া যায়নি")
            playlist = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
            title = (items[0].get("snippet") or {}).get("title", "")
        else:
            channel = sid if kind == "channel" else await _channel_id_from_page(client, url)
            response = await client.get(RSS.format(kind="channel_id", id=channel))
            if response.status_code != 200:
                raise ValueError(f"চ্যানেলের ফিড খোলেনি (HTTP {response.status_code})")
            title, rows = _rss_rows(response.text)
            return title, rows, False
    if not key:
        response = await client.get(RSS.format(kind="playlist_id", id=playlist))
        if response.status_code != 200:
            raise ValueError(f"প্লেলিস্টের ফিড খোলেনি (HTTP {response.status_code})")
        title, rows = _rss_rows(response.text)
        return title, rows, False
    if not title:
        data = await _api(client, key, "playlists", part="snippet", id=playlist)
        title = ((data.get("items") or [{}])[0].get("snippet") or {}).get("title", "")
    ids: list[str] = []
    token = ""
    while len(ids) < MAX_PER_SOURCE:
        data = await _api(client, key, "playlistItems", part="contentDetails", playlistId=playlist, maxResults=50,
                          **({"pageToken": token} if token else {}))
        ids += [i["contentDetails"]["videoId"] for i in data.get("items") or [] if (i.get("contentDetails") or {}).get("videoId")]
        token = data.get("nextPageToken") or ""
        if not token:
            break
    rows = await _videos(client, key, list(dict.fromkeys(ids)))
    return title, rows, not token


# ── the sheet ────────────────────────────────────────────────────────────


def ensure_sheet(db: Session) -> models.KnowledgeSheet:
    sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == SLUG).first()
    if sheet is None:
        sheet = models.KnowledgeSheet(slug=SLUG, name=SHEET["name"], category=SHEET["category"], columns=SHEET["columns"],
                                      enabled=True, review_days=3650, reviewed_at=bd_now(), description=SHEET["description"])
        db.add(sheet)
        db.flush()
    else:
        if sheet.deleted_at is not None:
            sheet.deleted_at = None
        if not sheet.enabled:
            sheet.enabled = True
    return sheet


def _hash(data: dict[str, Any]) -> str:
    return hashlib.sha1(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _same_but_views(old: dict[str, Any], new: dict[str, Any]) -> bool:
    """Views move every hour: a row is not rewritten for them unless they changed by a tenth."""
    a = {k: v for k, v in old.items() if k != "views"}
    b = {k: v for k, v in new.items() if k != "views"}
    if a != b:
        return False
    try:
        x, y = int(old.get("views") or 0), int(new.get("views") or 0)
    except ValueError:
        return False
    return abs(x - y) <= max(x, y) * 0.1


def apply(db: Session, source_id: str, rows: list[dict[str, str]], complete: bool) -> dict[str, int]:
    """new -> added; untouched -> updated (keeping its AI summary); edited / deleted by a person -> kept; with a complete
    list, a video this source no longer has (and no other source has) is soft-deleted when untouched. A row WE removed
    (`dropped`: its source was removed or no longer had it) comes back when a source lists it again."""
    sheet = ensure_sheet(db)
    state: dict[str, Any] = dict(_get(db, STATE_KEY) or {})
    existing = {r.id: r for r in db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id).all()}
    position = max([r.position or 0 for r in existing.values()] or [0])
    added = updated = kept = removed = 0
    listed: set[str] = set()
    fresh = []
    for item in rows:
        key = item["_key"]
        if key in listed:
            continue
        listed.add(key)
        data = {k: v for k, v in item.items() if not k.startswith("_")}
        known = state.get(key)
        row = existing.get(known["row"]) if known else None
        if known is None:
            position += 1
            row = models.KnowledgeSheetRow(sheet_id=sheet.id, data=data, position=position, version=1, created_at=bd_now())
            fresh.append((key, row))
            added += 1
            continue
        known["sources"] = sorted(set(known.get("sources") or []) | {source_id})
        if known.get("dropped") and row is not None and row.deleted_at is not None and _hash(row.data or {}) == known["hash"]:
            old = dict(row.data or {})
            data["summary"], data["topics"] = old.get("summary", ""), old.get("topics", "")
            row.data, row.deleted_at = data, None
            row.version = (row.version or 1) + 1
            row.updated_at = bd_now()
            known["hash"] = _hash(data)
            known.pop("dropped", None)
            added += 1
            continue
        known.pop("dropped", None)
        if row is None or row.deleted_at is not None or _hash(row.data or {}) != known["hash"]:
            kept += 1
            continue
        old = dict(row.data or {})
        data["summary"], data["topics"] = old.get("summary", ""), old.get("topics", "")
        if old == data or _same_but_views(old, data):
            continue
        row.data = data
        row.version = (row.version or 1) + 1
        row.updated_at = bd_now()
        known["hash"] = _hash(data)
        updated += 1
    if fresh:
        db.add_all([r for _, r in fresh])
        db.flush()
        for key, r in fresh:
            state[key] = {"row": r.id, "hash": _hash(r.data), "sources": [source_id]}
    if complete:
        removed += _drop(state, existing, source_id, keep=listed)
    _put(db, STATE_KEY, "Video library sync state", state)
    if added or updated or removed:
        sheet.updated_at = bd_now()
    db.commit()
    return {"added": added, "updated": updated, "kept": kept, "removed": removed, "total": len(listed)}


def _drop(state: dict[str, Any], existing: dict[int, models.KnowledgeSheetRow], source_id: str, keep: set[str]) -> int:
    removed = 0
    for key, known in state.items():
        sources = set(known.get("sources") or [])
        if source_id not in sources or key in keep:
            continue
        known["sources"] = sorted(sources - {source_id})
        if known["sources"]:
            continue  # another source still has it
        r = existing.get(known["row"])
        if r is not None and r.deleted_at is None and _hash(r.data or {}) == known["hash"]:
            r.deleted_at = bd_now()
            known["dropped"] = True  # ours, not a person's: a source listing it again brings it back
            removed += 1
    return removed


# ── sources ──────────────────────────────────────────────────────────────


async def add_source(db: Session, url: str, user: Optional[models.User] = None) -> dict[str, Any]:
    found = classify(url)
    current = settings(db)
    if any(s["kind"] == found["kind"] and s["id"] == found["id"] for s in current["sources"]):
        raise ValueError("এই লিংক আগেই যোগ করা আছে")
    if len(current["sources"]) >= MAX_SOURCES:
        raise ValueError(f"সর্বোচ্চ {MAX_SOURCES}টি উৎস রাখা যায়")
    source = {**found, "sid": uuid.uuid4().hex[:10], "title": "", "added_at": bd_now().isoformat(timespec="seconds"),
              "added_by": getattr(user, "name", "") or "", "last_sync": "", "count": 0, "error": "", "complete": False}
    current["sources"].append(source)
    save_settings(db, sources=current["sources"])
    return source


def remove_source(db: Session, sid: str) -> int:
    current = settings(db)
    if not any(s.get("sid") == sid for s in current["sources"]):
        raise KeyError(sid)
    sheet = ensure_sheet(db)
    state: dict[str, Any] = dict(_get(db, STATE_KEY) or {})
    existing = {r.id: r for r in db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id).all()}
    removed = _drop(state, existing, sid, keep=set())
    _put(db, STATE_KEY, "Video library sync state", state)
    save_settings(db, sources=[s for s in current["sources"] if s.get("sid") != sid])
    return removed


async def sync(db: Session, only: Optional[str] = None) -> dict[str, Any]:
    """Read every source (or one) and bring the sheet in line; then the AI summaries when switched on."""
    key = api_key(db)
    current = settings(db)
    totals = {"added": 0, "updated": 0, "removed": 0, "errors": 0}
    async with httpx.AsyncClient(timeout=30, follow_redirects=True,
                                 headers={"User-Agent": "Mozilla/5.0 (knowledge-video-sync)"}) as client:
        for source in current["sources"]:
            if only and source["sid"] != only:
                continue
            try:
                title, rows, complete = await read_source(client, source, key)
                result = apply(db, source["sid"], rows, complete)
                source.update(title=title or source.get("title", ""), count=result["total"], error="", complete=complete)
                for k in ("added", "updated", "removed"):
                    totals[k] += result[k]
            except (httpx.HTTPError, ValueError, KeyError, TypeError, ElementTree.ParseError) as exc:
                db.rollback()
                source["error"] = str(exc)[:200] if isinstance(exc, ValueError) else f"পড়া যায়নি ({type(exc).__name__})"
                totals["errors"] += 1
            source["last_sync"] = bd_now().isoformat(timespec="seconds")
    latest = settings(db)  # a source added / removed meanwhile stays as it is
    by_id = {s["sid"]: s for s in current["sources"]}
    sources = [by_id.get(s["sid"], s) for s in latest["sources"]]
    if latest.get("ai_summary"):
        totals["summaries"] = await summarize(db)
    save_settings(db, sources=sources, last_run=bd_now().isoformat(timespec="seconds"), last_result=totals)
    return totals


# ── AI summary (switch) ──────────────────────────────────────────────────

SUMMARY_SYSTEM = (
    "You summarise one video for a search index. Use ONLY the title, channel and description given — never add facts, "
    "numbers, names or claims that are not there. Answer JSON {\"summary\": \"2-3 short Bangla sentences: what the video "
    "is about and who it helps\", \"topics\": \"5-10 Bangla topic words, comma separated\"}. If the description says "
    "almost nothing, write one sentence from the title only."
)


async def summarize(db: Session, limit: int = SUMMARY_PER_RUN) -> int:
    from . import social_ai

    sheet = ensure_sheet(db)
    state: dict[str, Any] = dict(_get(db, STATE_KEY) or {})
    by_row = {v["row"]: (k, v) for k, v in state.items()}
    rows = (db.query(models.KnowledgeSheetRow)
            .filter(models.KnowledgeSheetRow.sheet_id == sheet.id, models.KnowledgeSheetRow.deleted_at.is_(None))
            .order_by(models.KnowledgeSheetRow.id.desc()).all())
    done = 0
    for row in rows:
        if done >= limit:
            break
        data = dict(row.data or {})
        known = by_row.get(row.id)
        if data.get("summary") or known is None or _hash(data) != known[1]["hash"]:
            continue  # has one, or a person's row
        message = f"Title: {data.get('title', '')}\nChannel: {data.get('channel', '')}\nDescription: {data.get('about', '')[:1500]}"
        try:
            raw = await social_ai._llm(db, SUMMARY_SYSTEM, message, [], {**social_ai.load_config(db), "timeout_seconds": 30},
                                       max_tokens=400, json_mode=True)
        except Exception as exc:  # noqa: BLE001 - one failed call stops this run, never the sync
            logger.warning("video summary failed: %s", type(exc).__name__)
            break
        out = social_ai._parse_json(raw or "") or {}
        summary = _plain(str(out.get("summary") or ""), 500)
        if not summary:
            continue
        data["summary"], data["topics"] = summary, _plain(str(out.get("topics") or ""), 200)
        row.data = data
        row.version = (row.version or 1) + 1
        row.updated_at = bd_now()
        known[1]["hash"] = _hash(data)
        done += 1
    _put(db, STATE_KEY, "Video library sync state", state)
    db.commit()
    return done


# ── ranking help for social_rag ──────────────────────────────────────────


def authority(data: dict[str, Any], today: Optional[datetime.date] = None) -> float:
    """A small factor (0 … 0.08) for a video row: newer and more viewed first among rows that match almost equally."""
    try:
        views = int(str(data.get("views") or "0"))
    except ValueError:
        views = 0
    boost = min(0.04, math.log10(views + 1) / 200) if views > 0 else 0.0
    try:
        day = datetime.date.fromisoformat(str(data.get("date") or "")[:10])
        age = ((today or bd_now().date()) - day).days
        boost += max(0.0, 0.04 * (1 - age / 1825)) if age >= 0 else 0.0
    except ValueError:
        pass
    return round(boost, 4)


# ── jobs ─────────────────────────────────────────────────────────────────


async def scheduled() -> None:
    """Every 2 hours: new videos from every source (when auto-update is on)."""
    from . import job_lock

    async with job_lock.only_one(_LOCK) as mine:
        if not mine:
            return
        with SessionLocal() as db:
            try:
                ensure_sheet(db)
                db.commit()
                if settings(db)["auto_update"] and settings(db)["sources"]:
                    await sync(db)
            except Exception:  # noqa: BLE001 - a scheduled job must never crash the scheduler
                db.rollback()
                logger.exception("video library refresh failed")


def run_in_background(only: Optional[str] = None) -> bool:
    if _running["on"]:
        return False
    _running["on"] = True

    async def go() -> None:
        try:
            with SessionLocal() as db:
                await sync(db, only)
        except Exception:  # noqa: BLE001
            logger.exception("video library sync failed")
        finally:
            _running["on"] = False

    asyncio.get_running_loop().create_task(go())
    return True


def overview(db: Session) -> dict[str, Any]:
    sheet = ensure_sheet(db)
    count = (db.query(models.KnowledgeSheetRow)
             .filter(models.KnowledgeSheetRow.sheet_id == sheet.id, models.KnowledgeSheetRow.deleted_at.is_(None)).count())
    current = settings(db)
    return {"sheet_id": sheet.id, "videos": count, "key_set": bool(api_key(db)), "running": _running["on"],
            "sources": current["sources"], "ai_summary": current["ai_summary"], "auto_update": current["auto_update"],
            "last_run": current["last_run"], "last_result": current["last_result"]}
