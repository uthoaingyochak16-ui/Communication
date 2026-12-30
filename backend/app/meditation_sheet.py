"""The meditation list as its own permanent sheet `qf_meditations` (user's choice, 14 Dec 2026: "Alada meditation sheet").

Source: https://meditation.quantummethod.org.bd/bn/meditation-list/meditation — the page reads
`api/v5/all-meditation` (every meditation) and the group list (site variable `group-wise-meditation`).
One row per meditation: name, category (the site's tags in Bangla), duration (read from the MP3 file itself: the site
has no duration field), the page that plays it (`/bn/meditation-detail/{id}`), the audio file, a short description.

A row is added only when the site confirms it (`site_library.item_ok`: the page's own JSON has a title and its audio
file answers as audio). Seeded on every start from `data/builtin/meditations.json`; refreshed by the daily built-in
data job (`builtin_data.sync`, a COMPLETE list → a meditation gone from the site is soft-deleted, unless a person
changed it); a row a person edited is never touched (`builtin_data.apply_rows`).
The AI reads it like any other sheet (sheet search, meaning search, Meilisearch, knowledge map `open_table`).
"""
from __future__ import annotations

import asyncio
import html
import re
from typing import Any, Optional

import httpx

LIST_API = "https://meditation.quantummethod.org.bd/api/v5/all-meditation?node-language=bn&limit=500"
GROUPS_API = ("https://meditation.quantummethod.org.bd/api/v5/meditation-get-site-variable"
              "?site-language=bn&var-name=group-wise-meditation")
PUBLIC_PAGE = "https://meditation.quantummethod.org.bd/bn/meditation-list/meditation"
PAGE = "https://meditation.quantummethod.org.bd/bn/meditation-detail/{id}"
AUDIO = "https://files.quantummethod.org.bd/media/audio/publication/{f}"
GENERAL = "সাধারণ মেডিটেশন"

# the site's tags in Bangla (the group list gives some; the rest written here). An unknown tag stays as it is.
TAGS = {
    "relaxation": "শিথিলায়ন", "negativity": "নেতিবাচকতা দূর", "success": "সাফল্য", "healing": "নিরাময়",
    "happiness": "সুখী জীবন", "relation": "সুসম্পর্ক", "good-relation": "সুসম্পর্ক", "brain": "মস্তিষ্ক",
    "prayer": "প্রার্থনা", "visualization": "ভিজুয়ালাইজেশন (কল্পনায় দেখা)", "heart_disease": "হৃদরোগ",
    "family": "পরিবার", "student": "শিক্ষার্থী", "anger": "রাগ নিয়ন্ত্রণ", "meditation": "মেডিটেশন",
    "health": "সুস্বাস্থ্য", "gratitude": "কৃতজ্ঞতা", "group-meditation": "দলগত মেডিটেশন",
    "connect-with-nature": "প্রকৃতির সাথে সংযোগ", "compassion": "মমতা", "long-life": "দীর্ঘায়ু",
    "corona-meditation": "করোনা", "confidence": "আত্মবিশ্বাস", "peace": "প্রশান্তি", "faith": "বিশ্বাস",
    "parents": "মা-বাবা", "donation": "দান", "weight-loss": "ওজন কমানো", "virtual_virus": "ভার্চুয়াল ভাইরাস",
    "sleep": "ঘুম", "attention": "মনোযোগ", "self-evaluation": "আত্মপর্যালোচনা", "command-center": "কমান্ড সেন্টার",
    "family-bonding": "পারিবারিক বন্ধন", "joy": "আনন্দ", "shyness": "লাজুকতা দূর", "inferiority-complex": "হীনম্মন্যতা দূর",
    "imagination": "কল্পনা", "sadness": "দুঃখ দূর", "guilt": "অপরাধবোধ দূর", "resentment": "ক্ষোভ দূর", "fear": "ভয় দূর",
}
_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def _s(value: Any) -> str:
    return str(value or "").strip()


def _plain(text: str, limit: int = 300) -> str:
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


def group_names(payload: Any) -> dict[str, str]:
    """tag -> Bangla title from the site's group list (the JSON text inside the site variable)."""
    import json

    out: dict[str, str] = {}
    for item in (payload or {}).get("data") or []:
        try:
            groups = json.loads(item.get("var_value") or "[]")
        except (ValueError, TypeError, AttributeError):
            continue
        for g in groups if isinstance(groups, list) else []:
            if isinstance(g, dict) and _s(g.get("tag")) and _s(g.get("title")):
                out[_s(g["tag"])] = _s(g["title"])
    return out


def category(tags: list[str], groups: Optional[dict[str, str]] = None) -> str:
    names: list[str] = []
    for tag in tags or []:
        tag = _s(tag)
        name = (groups or {}).get(tag) or TAGS.get(tag) or tag.replace("_", " ").replace("-", " ")
        if name and name not in names:
            names.append(name)
    return ", ".join(names) or GENERAL


def duration_text(seconds: Optional[float]) -> str:
    if not seconds or seconds <= 0:
        return ""
    total = int(round(seconds))
    minutes, sec = divmod(total, 60)
    text = f"{minutes} মিনিট" + (f" {sec} সেকেন্ড" if sec else "")
    return text.translate(_BN_DIGITS)


def parse(payload: Any, groups: Optional[dict[str, str]] = None) -> list[dict[str, str]]:
    """The list API's answer -> sheet rows (without duration / check; `_audio` = the file name for the checks)."""
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in (payload or {}).get("data") or []:
        if not isinstance(item, dict):
            continue
        node = _s(item.get("nod_node_id"))
        title = _s(item.get("nod_title"))
        audio = next((_s(a) for a in item.get("nod_audio") or [] if _s(a)), "")
        if not node or not title or node in seen or item.get("nod_is_published") is False:
            continue
        seen.add(node)
        tags = [_s(t) for t in item.get("nod_tags") or [] if _s(t)]
        rows.append({
            "_key": f"meditation:{node}", "_id": node, "_audio": audio,
            "title": title, "category": category(tags, groups),
            "duration": "",
            "link": PAGE.format(id=node),
            "audio": AUDIO.format(f=audio) if audio else "",
            "about": _plain(_s(item.get("nod_description")), 160),  # short: a long text drowns the name + category in search
            "tags": " ".join(t.replace("_", " ").replace("-", " ") for t in tags),
            "date": _s(item.get("nod_content_published_date") or item.get("nod_published_date"))[:10],
            "checked": "",
        })
    return rows


# ── MP3 length (the site has no duration field) ─────────────────────────

_BITRATES = {  # (MPEG-1, MPEG-2/2.5) Layer III, kbit/s
    1: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
    2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
}
_RATES = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def id3_size(head: bytes) -> int:
    """Bytes taken by an ID3v2 tag at the start of the file (0 without one)."""
    if len(head) >= 10 and head[:3] == b"ID3":
        size = (head[6] & 0x7F) << 21 | (head[7] & 0x7F) << 14 | (head[8] & 0x7F) << 7 | (head[9] & 0x7F)
        return 10 + size + (10 if head[5] & 0x10 else 0)
    return 0


def mp3_seconds(frame_bytes: bytes, audio_bytes: int) -> Optional[float]:
    """Length of an MP3 from the bytes at its first frame: the Xing / Info / VBRI frame count when there is one,
    else size / bitrate (constant bitrate). None when no Layer III frame is found."""
    data = frame_bytes
    for i in range(0, max(0, len(data) - 4)):
        if data[i] != 0xFF or (data[i + 1] & 0xE0) != 0xE0:
            continue
        b1, b2, b3 = data[i + 1], data[i + 2], data[i + 3]
        version = (b1 >> 3) & 0x03  # 3 = MPEG-1, 2 = MPEG-2, 0 = MPEG-2.5
        layer = (b1 >> 1) & 0x03  # 1 = Layer III
        bitrate_i, rate_i = (b2 >> 4) & 0x0F, (b2 >> 2) & 0x03
        if version == 1 or layer != 1 or bitrate_i in (0, 15) or rate_i == 3:
            continue
        rate = _RATES[version][rate_i]
        bitrate = _BITRATES[1 if version == 3 else 2][bitrate_i] * 1000
        mono = (b3 >> 6) & 0x03 == 3
        per_frame = 1152 if version == 3 else 576
        side = (17 if mono else 32) if version == 3 else (9 if mono else 17)
        at = i + 4 + side
        tag = data[at:at + 4]
        if tag in (b"Xing", b"Info") and len(data) >= at + 12:
            flags = int.from_bytes(data[at + 4:at + 8], "big")
            if flags & 1:
                frames = int.from_bytes(data[at + 8:at + 12], "big")
                if frames:
                    return frames * per_frame / rate
        vbri = i + 4 + 32
        if data[vbri:vbri + 4] == b"VBRI" and len(data) >= vbri + 18:
            frames = int.from_bytes(data[vbri + 14:vbri + 18], "big")
            if frames:
                return frames * per_frame / rate
        return max(0, audio_bytes - i) * 8 / bitrate
    return None


async def audio_seconds(client: httpx.AsyncClient, url: str) -> Optional[float]:
    """Two small range reads: the start (ID3 size + total size), then the first frame after the tag."""
    try:
        first = await client.get(url, headers={"Range": "bytes=0-9"})
        if first.status_code not in (200, 206):
            return None
        total_m = re.search(r"/(\d+)$", first.headers.get("content-range") or "")
        total = int(total_m.group(1)) if total_m else int(first.headers.get("content-length") or 0)
        skip = id3_size(first.content[:10])
        part = await client.get(url, headers={"Range": f"bytes={skip}-{skip + 8191}"})
        if part.status_code not in (200, 206) or not total:
            return None
        return mp3_seconds(part.content[:8192], total - skip - 128)  # 128: a possible ID3v1 tag at the end
    except httpx.HTTPError:
        return None


async def fetch(day: str) -> tuple[list[dict[str, str]], bool]:
    """Every meditation from the site, each checked (page JSON + its audio plays) and timed.
    Returns (rows, complete): a meditation the site says is gone comes as `_gone` (soft-deleted unless a person changed
    it); one the site did not answer for is left out and `complete` is False (then nothing is pruned).
    Raises ValueError when the site gives no list (the refresh then changes nothing)."""
    from . import site_library

    async with httpx.AsyncClient(timeout=40, follow_redirects=True,
                                 headers={"User-Agent": "Mozilla/5.0 (knowledge-sync)"}) as client:
        listed = await client.get(LIST_API)
        if listed.status_code != 200:
            raise ValueError(f"HTTP {listed.status_code}")
        try:
            groups = group_names((await client.get(GROUPS_API)).json())
        except (httpx.HTTPError, ValueError):
            groups = {}
        rows = parse(listed.json(), groups)
        if not rows:
            raise ValueError("the website returned no meditations")
        gate = asyncio.Semaphore(6)

        async def one(row: dict[str, str]) -> Optional[dict[str, Any]]:
            async with gate:
                ok = await site_library.item_ok(client, {"_section": "meditation", "_key": row["_id"], "link": row["link"]})
                if ok is None:
                    return None
                if ok is False:
                    return {"_key": row["_key"], "_gone": True}
                seconds = await audio_seconds(client, row["audio"]) if row["audio"] else None
            return {**row, "duration": duration_text(seconds), "checked": day}

        checked = await asyncio.gather(*(one(r) for r in rows))
    out = [{k: v for k, v in r.items() if k not in ("_id", "_audio")} for r in checked if r]
    if not any(not r.get("_gone") for r in out):
        raise ValueError("no meditation could be confirmed")
    return out, all(checked)
