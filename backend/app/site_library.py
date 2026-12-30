"""The website library: every article, video, Q&A, talk, hadith, autosuggestion … of quantummethod.org.bd
(the content list the team gave, 10 Dec 2026: 25,534 items) as the permanent sheet `qf_content`.

- Rows: section, category, tags, title, subtitle / name, excerpt, date, link (`builtin_data.SHEETS["content"]`).
- Shipped snapshot: data/builtin/content.json.gz, loaded once per snapshot version.
- Refresh (`fetch`): every section's own public API, newest first — daily only the newest pages (new items, changes to
  recent ones), once a week everything (changes to old items). The site's sections without a list API (hadith, the
  শুদ্ধাচার book) stay as shipped. A row a person edited or deleted is never touched (`builtin_data.apply_rows`).
- Link check (`item_ok`, before a row is added): the JSON the item's own page reads (the pages are JavaScript apps)
  has a title, AND the file its page plays / offers answers (`MEDIA`: meditation / talk / hadith / story audio, video,
  publication download) — a meditation with no working audio is not added; শুদ্ধাচার (no item page) counts when the
  site's own search, which is its link, shows it.
- Search (`search`): its own word index (the sheet is too big for the general sheet search, `social_rag`), used by the
  guest agent (`open_table qf_content`, round-0 prefetch).
"""
from __future__ import annotations

import asyncio
import html
import logging
import math
import re
import threading
import unicodedata
from array import array
from collections import Counter
from typing import Any, Optional

import httpx
from urllib.parse import quote
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import models

logger = logging.getLogger(__name__)

SLUG = "qf_content"

SECTION_BN = {
    "article": "আর্টিকেল", "video": "ভিডিও", "question": "প্রশ্নোত্তর", "manner": "শুদ্ধাচার", "news": "নিউজ",
    "media": "মিডিয়া", "hadith": "হাদীস", "static_content": "স্থায়ী পেজ", "feelings": "অনুভূতি", "obituary": "অবিচুয়ারি",
    "autosuggestion": "অটোসাজেশন", "speech": "গুরুজীর আলোচনা", "photo": "ছবি / গ্যালারি", "publication": "প্রকাশনা (ডাউনলোড)",
    "newsletter": "নিউজলেটার", "meditation": "মেডিটেশন (অডিও)", "book": "বই / বুলেটিন", "story": "গল্প",
    "quantapedia": "কোয়ান্টাপিডিয়া",
}

# the page of one item (as on the website)
LINK = {
    "article": "https://article.quantummethod.org.bd/bn/detail/{id}",
    "autosuggestion": "https://quantummethod.org.bd/bn/detail/autosuggestion/{id}",
    "feelings": "https://feelings.quantummethod.org.bd/bn/detail/{id}",
    # checked in a browser 13 Dec 2026: `/bn/hadith-detail/{id}` opens a CHAPTER (a single hadith's id showed the
    # first chapter), `/bn/detail/hadith/{id}` shows that one hadith
    "hadith": "https://hadith.quantummethod.org.bd/bn/detail/hadith/{id}",
    # শুদ্ধাচার has no item page anywhere (its detail API is 404): the site's own search page shows the item's text
    "manner": "https://manner.quantummethod.org.bd/bn/search/{q}",
    "media": "https://media.quantummethod.org.bd/bn/detail/{id}",
    # checked in a headless browser 13 Dec 2026: `/bn/detail/meditation/{id}` shows the text but its player points at
    # a file that does not exist (0:00, never plays); the site's own list links to `/bn/meditation-detail/{id}`, whose
    # player plays (the audio comes from files…/media/audio/publication/)
    "meditation": "https://meditation.quantummethod.org.bd/bn/meditation-detail/{id}",
    "news": "https://news.quantummethod.org.bd/bn/news/detail/{id}",
    # the newsletter sub-site's own item page stays empty (their bug); the main site shows the whole letter
    "newsletter": "https://quantummethod.org.bd/bn/detail/newsletter/{id}",
    "obituary": "https://quantummethod.org.bd/bn/detail/obituary/{id}",
    "publication": "https://publication.quantummethod.org.bd/bn/detail/{id}",
    "quantapedia": "https://quantummethod.org.bd/bn/detail/quantapedia/{id}",
    "question": "https://question.quantummethod.org.bd/bn/detail/question/{id}",
    "speech": "https://speech.quantummethod.org.bd/bn/detail/{id}",
    "static_content": "https://quantummethod.org.bd/bn/detail/static_content/{id}",
    "story": "https://story.quantummethod.org.bd/bn/detail/{id}",
    "video": "https://video.quantummethod.org.bd/bn/detail/{id}",
}

# the list API of each section: (kind, url) — "v5": {..., "page_next": n | id, "data": [...]};
# "old": {"results": [...], "page_next"?}; "book": {"data": [...]} all at once
_V5 = "https://{h}.quantummethod.org.bd/api/v5/all-{h}?node-language=bn&limit={n}"
SOURCES: dict[str, tuple[str, str]] = {
    **{s: ("v5", _V5.replace("{h}", s.replace("_", "-"))) for s in (
        "article", "video", "question", "media", "static_content", "feelings", "obituary", "autosuggestion", "speech",
        "newsletter", "meditation", "quantapedia")},
    "news": ("v5", "https://news.quantummethod.org.bd/api/v5/all-news/news?node-language=bn&limit={n}&reverse=true"),
    "story": ("old", "https://story.quantummethod.org.bd/api?language=bn&page_size={n}"),
    "photo": ("old", "https://image.quantummethod.org.bd/api?language=bn&page_size={n}"),
    "publication": ("old", "https://publication.quantummethod.org.bd/api?language=bn&page_size={n}"),
    "book": ("book", "https://book.quantummethod.org.bd/api/v5/book-all"),
    "hadith": ("v5", "https://hadith.quantummethod.org.bd/api/v5/all-hadith/hadith?node-language=bn&limit={n}"),
    "manner": ("book", "https://manner.quantummethod.org.bd/api/v5/contents-by-tag/manner?node-language=bn&node-type=manner"),
}

# does the item still exist on the site (and has a title)? — the API its own page reads
_V5_DETAIL = "https://{h}.quantummethod.org.bd/api/v5/{h}-details/{id}?node-language=bn"
DETAIL: dict[str, str] = {
    **{s: _V5_DETAIL.replace("{h}", s.replace("_", "-")) for s in (
        "article", "video", "question", "media", "static_content", "feelings", "obituary", "autosuggestion", "speech",
        "newsletter", "meditation")},
    "news": "https://news.quantummethod.org.bd/api/v5/news-details/news/{id}?node-language=bn",
    # the main site's item page reads a quantapedia item from the news site (its JS: getNodeV5 → newsDetailURL)
    "quantapedia": "https://news.quantummethod.org.bd/api/v5/news-details/quantapedia/{id}?node-language=bn",
    # শুদ্ধাচার: the item's link is the site's search page — the item counts when that search shows it
    "manner": "https://manner.quantummethod.org.bd/api/v5/search?q={q}",
    "hadith": "https://hadith.quantummethod.org.bd/api/v5/hadith-details/hadith/{id}?node-language=bn",
    "story": "https://story.quantummethod.org.bd/api/{id}?language=bn",
    "publication": "https://publication.quantummethod.org.bd/api/{id}?language=bn",
    "photo": "https://image.quantummethod.org.bd/api/{id}?language=bn",
    "book": "https://book.quantummethod.org.bd/api/v5/book-detail/{kind}/{id}",
}
_FILES = "https://files.quantummethod.org.bd/"
# the file an item's page plays / offers (read from each sub-site's own JS, 13 Dec 2026): (field of the detail JSON,
# address). A row whose page has a player / download and whose file is gone is broken — it is not added.
MEDIA: dict[str, list[tuple[str, str]]] = {
    "meditation": [("nod_audio", _FILES + "media/audio/publication/{f}")],
    "speech": [("nod_audio", _FILES + "media/audio/speech/{f}")],
    "hadith": [("nod_audio", _FILES + "media/audio/hadith/{f}")],
    "story": [("nod_audio", _FILES + "media/audioStory/story/{f}")],
    "video": [("nod_video", _FILES + "media/video/video/{f}")],
    "publication": [("nod_audio", _FILES + "media/audio/publication/{f}"),
                    ("nod_files", _FILES + "download?filename=/files/publication/{f}")],
}
MEDIA_REQUIRED = {"meditation"}  # a meditation without its audio is nothing to open
_MEDIA_TYPES = ("audio/", "video/", "application/pdf", "application/octet-stream", "application/zip",
                "application/epub", "image/")
DAILY_PAGES = 3   # newest pages read every day (per section)
FULL_PAGES = 200  # once a week: everything
PAGE_SIZE = 50
PUBLIC_PAGE = "https://quantummethod.org.bd/bn/updates"

_TAG = re.compile(r"<[^>]+>")


def _text(value: Any, limit: int = 300) -> str:
    text = html.unescape(_TAG.sub(" ", str(value or "")))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def _tags(value: Any) -> str:
    if isinstance(value, list):
        out = [str(t.get("name") or t.get("tag") or "") if isinstance(t, dict) else str(t) for t in value]
        return "; ".join(t for t in out if t)
    return str(value or "")


def parse_item(section: str, item: dict[str, Any]) -> Optional[dict[str, str]]:
    """One item of a section's API as a row of the sheet (with `_key` = the site's id), laid out for people / the AI."""
    row = _parse(section, item)
    if row is None:
        return None
    from . import site_arrange

    row["_section"] = section
    row["category"] = site_arrange.category(row.get("category", ""))
    row["tags"] = site_arrange.tags(row.get("tags", ""))
    row["kind"] = site_arrange.kind(row["section"])
    row.setdefault("checked", "")
    return row


def _manner_chapter(tags: Any) -> str:
    from .site_arrange import manner_chapter

    return manner_chapter(tags)


def _parse(section: str, item: dict[str, Any]) -> Optional[dict[str, str]]:
    if section == "book":
        node = str(item.get("book_id") or "")
        kind = "bulletin" if "bulletin" in str(item.get("book_type") or "").lower() else "book"
        title = _text(item.get("title"), 200)
        if not node or not title:
            return None
        return {"_key": node, "section": SECTION_BN["book"], "category": str(item.get("book_type") or "book"), "tags": "",
                "title": title, "name": _text(item.get("author") or item.get("subtitle"), 120),
                "excerpt": _text(item.get("teaser") or item.get("description")),
                "date": str(item.get("published_on") or item.get("release_date") or "")[:10],
                "link": f"https://book.quantummethod.org.bd/bn/detail/{kind}/{node}"}
    node = str(item.get("nod_node_id") or "")
    title = _text(item.get("nod_title"), 200)
    if not node or not title:
        return None
    if section == "photo":
        images = item.get("nod_image") or []
        first = images[0] if isinstance(images, list) and images else ""
        if not first:
            return None  # no picture: nothing to open (the photo site's own page is gone — HTTP 404)
        link = f"https://files.quantummethod.org.bd/media/image/photo/{first}"
    elif section == "manner":
        # no "/" (13 Dec 2026: "টিভি/ স্ক্রিন" made the search address two path parts — a page that opens nothing)
        words = " ".join(re.sub(r"[।,;:!?—–\-\"'“”‘’()\[\]|/\\#%?]", " ", title).split()[:6])
        link = LINK["manner"].format(q=quote(words))
    else:
        link = LINK[section].format(id=node)
    return {"_key": node, "section": SECTION_BN[section], "category": str(item.get("nod_category") or "uncategorized"),
            "tags": _tags(item.get("nod_tags")), "title": title,
            "name": _text(item.get("nod_subtitle") or item.get("nod_name"), 120),
            "excerpt": _text(item.get("nod_teaser") or item.get("nod_description")),
            "date": str(item.get("nod_published_date") or "")[:10], "link": link,
            **({"category": _manner_chapter(item.get("nod_private_tags")),
                "tags": ""} if section == "manner" else {})}


async def _section(client: httpx.AsyncClient, section: str, pages: int, known: set[str]) -> list[dict[str, str]]:
    """The newest `pages` pages of one section; a daily run stops at a page with nothing new."""
    kind, base = SOURCES[section]
    out: list[dict[str, str]] = []
    cursor: Any = None
    for page in range(pages):
        url = base.replace("{n}", str(1000 if kind == "old" else (200 if section == "hadith" else PAGE_SIZE)))
        if cursor not in (None, "", 0):
            url += ("&page-next=" if kind == "v5" else "&page_next=") + str(cursor)
        response = await client.get(url)
        if response.status_code != 200:
            if page == 0:
                raise ValueError(f"{section}: HTTP {response.status_code}")
            break
        payload = response.json()
        items = payload.get("data") if kind in ("v5", "book") else payload.get("results")
        if isinstance(items, dict):  # some lists wrap the rows once more
            items = items.get("data") or items.get("results") or []
        rows = [r for r in (parse_item(section, i) for i in (items or []) if isinstance(i, dict)) if r]
        out += rows
        previous, cursor = cursor, payload.get("page_next")
        if kind != "v5" or not rows or cursor in (None, "", 0) or cursor == previous:
            break
        if pages <= DAILY_PAGES and all(r["_key"] in known for r in rows):
            break  # nothing new further back
        await asyncio.sleep(0.2)
    return out


async def fetch(known: set[str], full: bool = False) -> tuple[list[dict[str, str]], dict[str, str]]:
    """(rows, {section: error}) — the newest items of every section (everything when `full`)."""
    rows: list[dict[str, str]] = []
    errors: dict[str, str] = {}
    async with httpx.AsyncClient(timeout=40, follow_redirects=True,
                                 headers={"User-Agent": "Mozilla/5.0 (knowledge-sync)"}) as client:
        for section in SOURCES:
            try:
                rows += await _section(client, section, FULL_PAGES if full else DAILY_PAGES, known)
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                errors[section] = f"{type(exc).__name__}: {exc}"[:200]
    if not rows:
        raise ValueError("the website returned no entries" + (f" ({'; '.join(errors.values())})" if errors else ""))
    seen: dict[str, dict[str, str]] = {}
    for r in rows:
        seen.setdefault(r["_key"], r)
    return list(seen.values()), errors


# ── reading an item's page (user, 14 Dec 2026: "ai agent ki sheet e je link acha se link te open kore se link er
#    modha thaka data gulo khuje ante parbe?") ─────────────────────────────────
# The item pages are JavaScript apps: a plain fetch is an empty shell. The text is in the JSON the page itself reads
# (DETAIL). Only addresses built here from fixed templates are fetched; the id is letters, digits and dashes only.
OWN_DOMAIN = "quantummethod.org.bd"
_ID_RE = r"[A-Za-z0-9][A-Za-z0-9_-]{2,80}"
READ_CHARS = 20000


def item_of(url: str) -> Optional[tuple[str, str, str]]:
    """(section, id, book kind) of a link to one item of our website, else None."""
    from urllib.parse import urlparse

    try:
        parts = urlparse((url or "").strip())
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not (host == OWN_DOMAIN or host.endswith("." + OWN_DOMAIN)):
        return None
    path = parts.path.rstrip("/")
    sub = host[: -len(OWN_DOMAIN) - 1] if host != OWN_DOMAIN else ""
    sub = sub[4:] if sub.startswith("www.") else ("" if sub == "www" else sub)
    m = re.fullmatch(rf"/(?:bn|en)/meditation-detail/({_ID_RE})", path)
    if m:
        return "meditation", m.group(1), ""
    m = re.fullmatch(rf"/(?:bn|en)/news/detail/({_ID_RE})", path)
    if m and sub == "news":
        return "news", m.group(1), ""
    m = re.fullmatch(rf"/(?:bn|en)/detail/(book|bulletin)/({_ID_RE})", path)
    if m and sub == "book":
        return "book", m.group(2), m.group(1)
    m = re.fullmatch(rf"/(?:bn|en)/detail/([a-z_]+)/({_ID_RE})", path)
    if m and m.group(1) in DETAIL and m.group(1) not in ("manner", "photo", "book"):
        return m.group(1), m.group(2), ""
    m = re.fullmatch(rf"/(?:bn|en)/detail/({_ID_RE})", path)
    if m and sub in DETAIL and sub not in ("manner", "photo", "book", "news", "quantapedia", "hadith"):
        return sub, m.group(1), ""
    return None


def _plain_html(value: Any) -> str:
    import html as html_lib

    text = re.sub(r"(?i)<\s*(br|/p|/div|/li|/h[1-6])\s*/?>", "\n", str(value or ""))
    text = html_lib.unescape(re.sub(r"<[^>]+>", " ", text))
    lines = [re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def item_text(section: str, data: dict[str, Any]) -> tuple[str, str]:
    """(title, readable text) of an item's JSON: title, subtitle / teaser, the whole text, source, date, category,
    and which files the page plays / offers (with their addresses)."""
    pick = lambda *keys: next((data.get(k) for k in keys if str(data.get(k) or "").strip()), "")  # noqa: E731
    title = _plain_html(pick("nod_title", "title", "name", "book_name")).replace("\n", " ")[:300]
    parts = [title]
    for key in ("nod_subtitle", "nod_teaser", "subtitle", "summary"):
        value = _plain_html(data.get(key))
        if value and value != title:
            parts.append(value)
    body = _plain_html(pick("nod_description", "nod_body", "description", "details", "content", "body"))
    if body:
        parts.append(body)
    if str(data.get("nod_news_source") or "").strip():
        parts.append(f"উৎস: {_plain_html(data['nod_news_source'])}")
    date = str(pick("nod_published_date", "published_date", "date") or "")[:10]
    if date:
        parts.append(f"প্রকাশ: {date}")
    if str(data.get("nod_category") or "").strip():
        parts.append(f"বিষয়: {data['nod_category']}")
    for field, address in MEDIA.get(section, []):
        names = _files_of(_list_value(data.get(field)))[:2]
        if names:
            kind = {"nod_audio": "অডিও", "nod_video": "ভিডিও", "nod_files": "ডাউনলোড"}.get(field, field)
            parts.append(f"{kind} ফাইল: " + ", ".join(address.format(f=quote(n)) for n in names))
    return title, "\n".join(p for p in parts if p)[:READ_CHARS]


def _list_value(value: Any) -> Any:
    """Some fields come as the TEXT of a list ("['a.mp3', 'b.mp3']")."""
    if isinstance(value, str) and value.strip().startswith("["):
        import ast

        try:
            parsed = ast.literal_eval(value.strip())
            return parsed if isinstance(parsed, list) else value
        except (ValueError, SyntaxError):
            return value
    return value


async def read_item(url: str, timeout: float = 15) -> Optional[dict[str, Any]]:
    """A link to one item of our website, read from the JSON its page reads: {"url", "ok", "title", "text",
    "full_text", "why", "via": "site_json"}; None when the link is not one of our item pages."""
    found = item_of(url)
    if not found:
        return None
    section, key, kind = found
    address = DETAIL["book"].format(kind=kind, id=key) if section == "book" else DETAIL[section].format(id=key)
    out: dict[str, Any] = {"url": url, "ok": False, "title": "", "text": "", "full_text": "", "why": "", "via": "site_json"}
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False,
                                     headers={"User-Agent": "Mozilla/5.0 (knowledge-reader)"}) as client:
            response = await client.get(address)
        payload = response.json() if response.status_code == 200 else {}
    except (httpx.HTTPError, ValueError):
        out["why"] = "ওয়েবসাইট সাড়া দেয়নি"
        return out
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload.get("result")
    if not isinstance(data, dict) or payload.get("success") is False:
        out["why"] = f"এই লেখাটি ওয়েবসাইটে পাওয়া যায়নি (HTTP {response.status_code})"
        return out
    title, text = item_text(section, data)
    if not text:
        out["why"] = "লেখাটিতে পড়ার মতো কিছু নেই"
        return out
    out.update(ok=True, title=title, text=text[:3500], full_text=text)
    return out


# ── link check ───────────────────────────────────────────────────────────


async def item_ok(client: httpx.AsyncClient, row: dict[str, Any]) -> Optional[bool]:
    """True = the item is on the site with a title (its page shows it); False = gone / empty; None = could not tell
    (the site did not answer). Uses the JSON the item's own page reads — the pages are JavaScript apps, a plain fetch
    of the page is always an empty shell."""
    section, key = row.get("_section") or "", str(row.get("_key") or "")
    if section == "manner":
        return await _manner_ok(client, row)
    if section == "photo":
        url, title_needed = str(row.get("link") or ""), False
    elif section == "book":
        kind = "bulletin" if "/bulletin/" in str(row.get("link") or "") else "book"
        url, title_needed = DETAIL["book"].format(kind=kind, id=key), False
    elif section in DETAIL:
        url, title_needed = DETAIL[section].format(id=key), section not in ("story", "publication")
    else:
        return None
    try:
        response = await (client.head(url) if section == "photo" else client.get(url))
    except httpx.HTTPError:
        return None
    if response.status_code in (400, 404, 410) or (response.status_code == 500 and section in ("story", "publication", "photo")):
        return False
    if response.status_code != 200:
        return None
    if section == "photo":
        return response.headers.get("content-type", "").startswith("image/")
    try:
        payload = response.json()
    except ValueError:
        return None
    if payload.get("success") is False:
        return False
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload.get("result")
    if section == "book":
        return payload.get("success") is True
    if not isinstance(data, dict):
        return None
    if title_needed and not str(data.get("nod_title") or data.get("title") or "").strip():
        return False
    return await media_ok(client, section, data)


def _files_of(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    return [str(v).strip() for v in (value or []) if isinstance(v, (str, int)) and str(v).strip()]


async def _file_ok(client: httpx.AsyncClient, url: str) -> Optional[bool]:
    """Does the file answer with audio / video / a document (only its first bytes are read)?"""
    try:
        async with client.stream("GET", url, headers={"Range": "bytes=0-1023"}) as response:
            if response.status_code in (403, 404, 410):
                return False
            if response.status_code not in (200, 206):
                return None
            kind = response.headers.get("content-type", "").lower()
            return any(kind.startswith(t) for t in _MEDIA_TYPES)
    except httpx.HTTPError:
        return None


async def media_ok(client: httpx.AsyncClient, section: str, data: dict[str, Any]) -> Optional[bool]:
    """The item's page plays / offers a file: is it really there? True when every listed kind has a working file
    (a video listed in several sizes needs one that works); False when one is gone (the page would show a dead
    player); a meditation without any audio is False."""
    found = False
    for field, address in MEDIA.get(section, []):
        names = _files_of(data.get(field))[:3]
        if not names:
            continue
        found = True
        results = []
        for name in names:
            ok = await _file_ok(client, address.format(f=quote(name)))
            results.append(ok)
            if ok:
                break
        if not any(results):
            return None if None in results else False
    if section in MEDIA_REQUIRED and not found:
        return False
    return True


_MANNER_PUNCT = re.compile(r"[।,;:!?—–\-\"'“”‘’()\[\]|.…/\\#%]")


def _manner_words(text: str) -> str:
    # NFC: "য়" comes as one letter or as য + nukta (both on the site) — compared the same
    return " ".join(_MANNER_PUNCT.sub(" ", unicodedata.normalize("NFC", _text(text, 400))).split())


async def _manner_ok(client: httpx.AsyncClient, row: dict[str, Any]) -> Optional[bool]:
    """শুদ্ধাচার has no item page (its detail API is 404): the row's link is the site's search for the item's first
    words — the item counts when that search really shows it. The site shows a piece of each found text (it may start
    in the middle, "..." between pieces): a result whose first piece is part of this item's text is this item."""
    from urllib.parse import unquote

    link = str(row.get("link") or "")
    if "/search/" not in link:
        return False
    query = unquote(link.rsplit("/search/", 1)[1])
    if "/" in query or not _manner_words(query):  # an extra path part: the search page opens nothing
        return False
    own = _manner_words(row.get("title") or "") or _manner_words(query)
    try:
        response = await client.get(DETAIL["manner"].format(q=quote(query)))
    except httpx.HTTPError:
        return None
    if response.status_code != 200:
        return None
    try:
        items = response.json().get("data") or []
    except ValueError:
        return None
    for item in items:
        if not isinstance(item, dict):
            continue
        piece = _manner_words(re.split(r"\.\.\.|…", _text(item.get("title") or "", 600))[0])[:40]
        if len(piece) >= 8 and piece in own:
            return True
    return False


async def check_links(rows: list[dict[str, Any]], today: str, workers: int = 8) -> dict[str, int]:
    """Mark every row: `checked` = today when the site confirms it; rows the site says are gone get `_gone`.
    Rows the site did not answer for keep their old mark (checked again on the next run)."""
    counts = {"ok": 0, "gone": 0, "unknown": 0}
    sem = asyncio.Semaphore(workers)
    async with httpx.AsyncClient(timeout=25, follow_redirects=True,
                                 headers={"User-Agent": "Mozilla/5.0 (knowledge-sync link check)"}) as client:
        async def one(row: dict[str, Any]) -> None:
            async with sem:
                ok = await item_ok(client, row)
            if ok is True:
                row["checked"] = today
                counts["ok"] += 1
            elif ok is False:
                row["_gone"] = True
                counts["gone"] += 1
            else:
                counts["unknown"] += 1

        await asyncio.gather(*(one(r) for r in rows))
    return counts


# ── duplicates ───────────────────────────────────────────────────────────


def signatures(data: dict[str, Any]) -> set[str]:
    """What makes two rows the same item: the same page link, or (with a real excerpt) the same section + title +
    text — the site sometimes publishes one item twice under two addresses (the content list had 14 + 387 such rows).
    Photos with the same title but other pictures are different items (only the link counts for them)."""
    out = set()
    link = str(data.get("link") or "").strip().rstrip("/")
    if link:
        out.add("link:" + link)
    excerpt = re.sub(r"\s+", " ", str(data.get("excerpt") or "")).strip()
    if len(excerpt) >= 40:
        title = re.sub(r"\s+", " ", str(data.get("title") or "")).strip()
        out.add(f"text:{data.get('section', '')}|{title}|{excerpt[:120]}")
    return out


def dedupe(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per item, the newest (by date) kept."""
    kept: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in sorted(rows, key=lambda r: str(r.get("date") or ""), reverse=True):
        sig = signatures(row)
        if sig & seen:
            continue
        seen |= sig
        kept.append(row)
    order = {id(r): i for i, r in enumerate(rows)}
    return sorted(kept, key=lambda r: order[id(r)])


# ── search ───────────────────────────────────────────────────────────────

_cache: dict[str, Any] = {"key": None, "data": None}

# words that ask for a kind of content → that section counts more
_KIND = {
    "ভিডিও": ("video", "ভিডিও", "vidio", "youtube"), "আর্টিকেল": ("article", "লেখা", "আর্টিকেল", "lekha", "prabandha"),
    "গুরুজীর আলোচনা": ("speech", "আলোচনা", "গুরুজী", "guruji", "gurujee", "alochona", "বক্তব্য"),
    "হাদীস": ("hadith", "হাদিস", "হাদীস"), "অটোসাজেশন": ("autosuggestion", "অটোসাজেশন", "otosajeshon"),
    "মেডিটেশন (অডিও)": ("audio", "অডিও", "শুনতে", "sunte"), "প্রশ্নোত্তর": ("প্রশ্নোত্তর", "জিজ্ঞাসা"),
    "বই / বুলেটিন": ("বই", "boi", "book"), "প্রকাশনা (ডাউনলোড)": ("ডাউনলোড", "download", "pdf"),
    "গল্প": ("গল্প", "golpo", "story"), "শুদ্ধাচার": ("শুদ্ধাচার", "shuddhachar", "adab", "আদব"),
}


# 14 Dec 2026 (user: "medetation er link gulo ektaw kaj kore na"): asked for a meditation ("ঘুমের মেডিটেশন",
# "medetation er link"), the search gave videos / books ABOUT meditation and never the meditation audio itself — the
# word is in thousands of titles. Now a meditation word puts the best meditation audio rows (by the other words) first.
MEDITATION_SECTION = "মেডিটেশন (অডিও)"
_MEDITATION_WORDS = ("মেডিটেশন", "meditation", "medetation", "meditetion", "meditasion", "meditaion", "medition",
                     "meditesion", "ধ্যান")
MEDITATION_FIRST = 3
# asking words that say nothing about the topic ("link din", "kichu dao", "আছে কি")
_FILLER_TEXT = ("link লিংক din দিন dao দাও den দেন chai চাই dite দিতে kichu কিছু gulo গুলো ache আছে ki কি er এর "
                "ta টা ekta একটা please plz amake আমাকে audio অডিও sunte শুনতে")
_FILLER: set = set()


_WANTS = ("লিংক", "link", "পড়তে", "porte", "pora", "দেখতে", "dekhte", "শুনতে", "sunte", "shunte", "লেখা আছে")


def wants_content(text: str) -> bool:
    """Does the guest ask for something to read / watch / hear (an article, a video, a talk, a hadith …)?"""
    low = (text or "").lower()
    return any(w in low for words in _KIND.values() for w in words) or any(w in low for w in _WANTS)


def _sheet(db: Session) -> Optional[models.KnowledgeSheet]:
    return (db.query(models.KnowledgeSheet)
            .filter(models.KnowledgeSheet.slug == SLUG, models.KnowledgeSheet.deleted_at.is_(None)).first())


def _words_only(text: str) -> Counter:
    """Whole words (and their stems / equivalents) — not the letter pieces ("#…"): those make hundreds of
    thousands of index keys for 25,000 rows, and whole words find these titles well."""
    from .social_ai import _features

    return Counter({f: w for f, w in _features(text).items() if not f.startswith("#")})


def _row_terms(data: dict[str, Any]) -> Counter:
    feats: Counter = Counter()
    for f, w in _words_only(f"{data.get('title', '')} {data.get('name', '')}").items():
        feats[f] += w * 2.0
    tags = str(data.get("tags", "")).replace("_", " ").replace("-", " ")
    for f, w in _words_only(f"{data.get('section', '')} {data.get('category', '')} {tags}").items():
        feats[f] += w * 1.0
    for f, w in _words_only(str(data.get("excerpt", ""))[:200]).items():
        feats[f] += w * 0.5
    return feats


def _index(db: Session) -> Optional[dict[str, Any]]:
    sheet = _sheet(db)
    if sheet is None or not sheet.enabled:
        return None
    live = db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id,
                                                    models.KnowledgeSheetRow.deleted_at.is_(None))
    key = tuple(str(x) for x in live.with_entities(func.count(models.KnowledgeSheetRow.id),
                                                   func.max(models.KnowledgeSheetRow.updated_at),
                                                   func.max(models.KnowledgeSheetRow.id)).one())
    if _cache["key"] == key:
        return _cache["data"]
    if _cache["data"] is not None and int(key[0] or 0) > 2000:
        # changed (a daily refresh, an edit): build the new index in the background, answer from the old one meanwhile
        # (building takes ~10 s for 25,000 rows — never inside a guest's reply)
        if not _building.is_set():
            _building.set()
            threading.Thread(target=_rebuild, args=(key,), daemon=True, name="site-library-index").start()
        return _cache["data"]
    return _build(live, key)


_building = threading.Event()


def _rebuild(key: tuple) -> None:
    from .database import SessionLocal

    try:
        with SessionLocal() as db:
            sheet = _sheet(db)
            if sheet is not None:
                _build(db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id,
                                                                 models.KnowledgeSheetRow.deleted_at.is_(None)), key)
    except Exception:  # noqa: BLE001 - the old index stays
        logger.exception("website library index rebuild failed")
    finally:
        _building.clear()


def enabled(db: Session) -> bool:
    """Always off since 14 Dec 2026 (user: "database thake website sheet te remove kore daw"): the library sheet is
    soft-deleted by builtin_data.retire_content and its switch left the access board — no search, no index in memory,
    no website reading. The rows stay in the database (restorable); a restored sheet is still not used by the AI."""
    return False


def warm() -> None:
    """At start-up, in a thread: build the index before the first guest needs it."""
    from .database import SessionLocal

    try:
        with SessionLocal() as db:
            if enabled(db):
                _index(db)
    except Exception:  # noqa: BLE001 - built later, on first use
        logger.exception("website library index warm-up failed")


def _build(live, key: tuple) -> dict[str, Any]:
    # compact postings (two typed arrays per word: ~10 MB for 25,000 rows, not ~100 MB of Python tuples)
    postings: dict[str, tuple[array, array]] = {}
    ids: list[int] = []
    meditations: set[int] = set()
    for i, (row_id, data) in enumerate(live.with_entities(models.KnowledgeSheetRow.id, models.KnowledgeSheetRow.data).all()):
        ids.append(row_id)
        if (data or {}).get("section") == MEDITATION_SECTION:
            meditations.add(i)
        for f, w in _row_terms(data or {}).items():
            plist = postings.get(f)
            if plist is None:
                plist = postings[f] = (array("i"), array("f"))
            plist[0].append(i)
            plist[1].append(w)
    total = len(ids) or 1
    idf = {f: math.log((total + 1) / (len(p[0]) + 0.5)) + 1.0 for f, p in postings.items()}
    norms = [0.0] * len(ids)
    for f, (docs, weights) in postings.items():
        weight = idf[f]
        for i, w in zip(docs, weights):
            norms[i] += (w * weight) ** 2
    data = {"ids": ids, "postings": postings, "idf": idf, "norms": array("f", (math.sqrt(n) or 1.0 for n in norms)),
            "meditations": meditations}
    _cache.update(key=key, data=data)
    return data


def search(db: Session, query: str, top_k: int = 8, min_score: float = 0.18) -> list[dict[str, Any]]:
    """The library rows that best match `query`: [{"row_id", "data", "score"}], best first."""
    if not enabled(db):
        return []
    q = _words_only(query or "")
    low = (query or "").lower()
    asks_meditation = any(w in low for w in _MEDITATION_WORDS)
    boost = {section for section, words in _KIND.items() if any(w in low for w in words)}
    if boost:  # "গুরুজীর আলোচনা সাফল্য": the kind words pick the section, the rest is what it is about
        kind_feats = _words_only(" ".join(w for section in boost for w in _KIND[section]) + " " + " ".join(boost))
        rest = Counter({f: w for f, w in q.items() if f not in kind_feats})
        if rest:
            q = rest
    index = _index(db) if q else None
    if not index:
        return []
    first = _meditation_hits(db, index, query, top_k) if asks_meditation else []
    idf = index["idf"]
    qn = math.sqrt(sum((w * idf.get(f, 0.0)) ** 2 for f, w in q.items())) or 1.0
    scores: dict[int, float] = {}
    for f, w in q.items():
        weight = idf.get(f)
        if not weight:
            continue
        docs, weights = index["postings"][f]
        for i, dw in zip(docs, weights):
            scores[i] = scores.get(i, 0.0) + w * dw * weight * weight
    if not scores:
        return first[:top_k]
    best = sorted(((s / (qn * index["norms"][i]), i) for i, s in scores.items()), reverse=True)[: top_k * 8]
    rows = {r.id: r for r in db.query(models.KnowledgeSheetRow)
            .filter(models.KnowledgeSheetRow.id.in_([index["ids"][i] for _, i in best])).all()}
    out = []
    for score, i in best:
        row = rows.get(index["ids"][i])
        if row is None or row.deleted_at is not None:
            continue
        data = row.data or {}
        if data.get("section") in boost:
            score *= 1.5
        if score >= min_score:
            out.append({"row_id": row.id, "data": data, "score": round(score, 3)})
    out.sort(key=lambda r: -r["score"])
    found = _with_meili(db, query, out, top_k)
    if first:
        taken = {h["row_id"] for h in first}
        found = (first + [h for h in found if h["row_id"] not in taken])[:top_k]
    return found


def _meditation_hits(db: Session, index: dict[str, Any], query: str, top_k: int) -> list[dict[str, Any]]:
    """The meditation audio rows for a question that names a meditation: scored by the OTHER words ("ঘুমের" in
    "ঘুমের মেডিটেশন"); only the meditation word (+ "link din") → the newest meditations."""
    if not _FILLER:
        _FILLER.update(_words_only(_FILLER_TEXT))
    pool = index.get("meditations") or set()
    if not pool:
        return []
    drop = _words_only(" ".join(_MEDITATION_WORDS) + " " + MEDITATION_SECTION) | Counter({f: 1 for f in _FILLER})
    q = Counter({f: w for f, w in _words_only(query or "").items() if f not in drop})
    idf = index["idf"]
    picked: list[tuple[float, int]] = []
    if q:
        qn = math.sqrt(sum((w * idf.get(f, 0.0)) ** 2 for f, w in q.items())) or 1.0
        scores: dict[int, float] = {}
        for f, w in q.items():
            weight = idf.get(f)
            if not weight:
                continue
            docs, weights = index["postings"][f]
            for i, dw in zip(docs, weights):
                if i in pool:
                    scores[i] = scores.get(i, 0.0) + w * dw * weight * weight
        picked = sorted(((s / (qn * index["norms"][i]), i) for i, s in scores.items()), reverse=True)
        picked = [(sc, i) for sc, i in picked if sc >= 0.12][:MEDITATION_FIRST]
        if not picked:
            return []  # a meditation about something we do not have: the normal search answers
    rows_q = db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.deleted_at.is_(None))
    if picked:
        rows = {r.id: r for r in rows_q.filter(models.KnowledgeSheetRow.id.in_([index["ids"][i] for _, i in picked])).all()}
        return [{"row_id": rows[index["ids"][i]].id, "data": rows[index["ids"][i]].data or {}, "score": round(sc, 3)}
                for sc, i in picked if index["ids"][i] in rows]
    newest = sorted((r for r in rows_q.filter(models.KnowledgeSheetRow.id.in_([index["ids"][i] for i in pool])).all()),
                    key=lambda r: str((r.data or {}).get("date") or ""), reverse=True)[:MEDITATION_FIRST]
    return [{"row_id": r.id, "data": r.data or {}, "score": 0.5} for r in newest]


def _with_meili(db: Session, query: str, out: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    """Meilisearch's library hits (meili.py) fused by rank with the word index's (nothing when it is not set up)."""
    from . import meili
    from .social_rag import fuse

    found = meili.hits(query, "row", top_k * 2, sheets=[SLUG]) if meili.configured() else []
    if not found:
        return out[:top_k]
    score = {f["id"]: f["score"] for f in found}
    rows = {r.id: r for r in db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.id.in_(list(score)),
                                                                      models.KnowledgeSheetRow.deleted_at.is_(None)).all()}
    extra = [{"row_id": i, "data": rows[i].data or {}, "score": score[i]} for i in score if i in rows]
    return fuse(out, extra, top_k, key="row_id", via="meili")


def line(data: dict[str, Any], excerpt: int = 160) -> str:
    """One row for the model: [section] title — name (date) link · excerpt."""
    parts = [f"[{data.get('section', '')}] {data.get('title', '')}"]
    if data.get("name"):
        parts.append(f"— {data['name']}")
    if data.get("date"):
        parts.append(f"({data['date']})")
    parts.append(str(data.get("link", "")))
    text = " ".join(parts)
    if excerpt and data.get("excerpt"):
        text += f" · {str(data['excerpt'])[:excerpt]}"
    return text


def block(db: Session, query: str, top_k: int = 6, min_score: float = 0.18) -> str:
    hits = search(db, query, top_k, min_score)
    return "\n".join(f"- {line(h['data'])}" for h in hits)
