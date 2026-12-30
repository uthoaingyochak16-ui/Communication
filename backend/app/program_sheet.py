"""The permanent "প্রোগ্রাম তালিকা" knowledge sheet: every program of the public event site, refreshed by itself.

* One sheet (slug "programs") that always exists and cannot be deleted; its rows are replaced from the source on
  every sync (several times a day), so finished programs leave and new ones arrive without anyone typing.
* Source: the public event site (default https://event.quantummethod.org.bd/bn). It is an Angular app; its data
  comes from {origin}/api/event?language=bn (list) and {origin}/api/event/{start_date_id}/{event_id} (details).
* Questions such as "আজ / কাল / এই সপ্তাহে / আগামী মাসে / সিলেটে কোনো প্রোগ্রাম আছে?" are answered from these rows
  (`search_block`): the programs in that time / district, or — when there is none — the nearest ones.
* A guest who wants a program that is not there yet can be put on the waiting list (`add_waiter`); when a new
  program that fits arrives, they are told (in the conversation while Meta allows it, otherwise the team is told).
"""
from __future__ import annotations

import html
import json
import logging
import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any, Optional
from urllib.parse import urlparse

import httpx
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from . import models, validity
from .database import SessionLocal
from .models import bd_now

logger = logging.getLogger(__name__)

SLUG = "programs"
NAME = "প্রোগ্রাম তালিকা"
SOURCE_KEY = "program_sheet_source"
DEFAULT_SOURCE = "https://event.quantummethod.org.bd/bn"
# a program with no page of its own (typed by hand / from the AI chat): the guest gets the event site's schedule,
# never "the link is not sure" (user's choice, 12 Dec 2026)
SCHEDULE_PAGE = f"{DEFAULT_SOURCE}/schedule"


def link_for(p: dict[str, Any]) -> str:
    """The program's own page, else the event site's schedule page."""
    return str(p.get("link") or "").strip() or SCHEDULE_PAGE
COLUMNS = [
    {"key": "title", "label": "প্রোগ্রাম", "type": "text", "required": True, "options": []},
    {"key": "start", "label": "শুরু", "type": "date", "required": False, "options": []},
    {"key": "end", "label": "শেষ", "type": "date", "required": False, "options": []},
    {"key": "time", "label": "সময়", "type": "text", "required": False, "options": []},
    {"key": "venue", "label": "স্থান", "type": "text", "required": False, "options": []},
    {"key": "district", "label": "জেলা", "type": "text", "required": False, "options": []},
    {"key": "who", "label": "কারা অংশ নিতে পারেন", "type": "text", "required": False, "options": []},
    {"key": "kind", "label": "ধরন", "type": "text", "required": False, "options": []},
    {"key": "link", "label": "লিংক", "type": "url", "required": False, "options": []},
    # set by the app (tidy): where the row came from, and whether the program has begun (user's request 12 Dec 2026)
    {"key": "status", "label": "অবস্থা", "type": "text", "required": False, "options": []},
    {"key": "source", "label": "উৎস", "type": "text", "required": False, "options": []},
]
SITE, MANUAL, FROM_AI = "ওয়েবসাইট", "হাতে লেখা", "AI চ্যাট"
STARTED, TODAY, UPCOMING = "শুরু হয়ে গেছে", "আজ", "আসন্ন"

# the 64 districts (Bangla, plus how they are often typed in English / Banglish)
DISTRICTS = {
    "ঢাকা": "dhaka", "গাজীপুর": "gazipur", "নারায়ণগঞ্জ": "narayanganj", "নরসিংদী": "narsingdi", "মানিকগঞ্জ": "manikganj",
    "মুন্সীগঞ্জ": "munshiganj", "টাঙ্গাইল": "tangail", "কিশোরগঞ্জ": "kishoreganj", "ফরিদপুর": "faridpur", "গোপালগঞ্জ": "gopalganj",
    "মাদারীপুর": "madaripur", "শরীয়তপুর": "shariatpur", "রাজবাড়ী": "rajbari", "চট্টগ্রাম": "chittagong chattogram ctg",
    "কক্সবাজার": "coxsbazar cox", "কুমিল্লা": "comilla cumilla", "ফেনী": "feni", "নোয়াখালী": "noakhali", "লক্ষ্মীপুর": "lakshmipur laxmipur",
    "চাঁদপুর": "chandpur", "ব্রাহ্মণবাড়িয়া": "brahmanbaria", "রাঙ্গামাটি": "rangamati", "খাগড়াছড়ি": "khagrachari", "বান্দরবান": "bandarban",
    "সিলেট": "sylhet shylet silet sylet", "মৌলভীবাজার": "moulvibazar", "হবিগঞ্জ": "habiganj", "সুনামগঞ্জ": "sunamganj", "রাজশাহী": "rajshahi",
    "নাটোর": "natore", "নওগাঁ": "naogaon", "চাঁপাইনবাবগঞ্জ": "chapainawabganj", "পাবনা": "pabna", "সিরাজগঞ্জ": "sirajganj",
    "বগুড়া": "bogra bogura", "জয়পুরহাট": "joypurhat", "খুলনা": "khulna", "যশোর": "jessore jashore", "সাতক্ষীরা": "satkhira",
    "বাগেরহাট": "bagerhat", "নড়াইল": "narail", "মাগুরা": "magura", "ঝিনাইদহ": "jhenaidah", "কুষ্টিয়া": "kushtia",
    "চুয়াডাঙ্গা": "chuadanga", "মেহেরপুর": "meherpur", "বরিশাল": "barisal barishal", "পটুয়াখালী": "patuakhali", "ভোলা": "bhola",
    "পিরোজপুর": "pirojpur", "ঝালকাঠি": "jhalokathi", "বরগুনা": "barguna", "রংপুর": "rangpur", "দিনাজপুর": "dinajpur",
    "গাইবান্ধা": "gaibandha", "কুড়িগ্রাম": "kurigram", "লালমনিরহাট": "lalmonirhat", "নীলফামারী": "nilphamari", "ঠাকুরগাঁও": "thakurgaon",
    "পঞ্চগড়": "panchagarh", "ময়মনসিংহ": "mymensingh", "জামালপুর": "jamalpur", "শেরপুর": "sherpur", "নেত্রকোনা": "netrokona",
}
_DISTRICT_WORDS = {}
for _bn, _en in DISTRICTS.items():
    _DISTRICT_WORDS[_bn] = _bn
    for _w in _en.split():
        _DISTRICT_WORDS[_w] = _bn
KIND = {"open-for-all": "সবার জন্যে", "graduate": "গ্র্যাজুয়েটদের জন্যে", "quantum-course": "কোয়ান্টাম কোর্স",
        "orientation": "ওরিয়েন্টেশন", "sadakaion": "সাদাকায়ন", "weekly-program": "সাপ্তাহিক", "live-streaming": "সরাসরি সম্প্রচার",
        "central-program": "কেন্দ্রীয় প্রোগ্রাম", "heart": "হৃদরোগ", "progga-jalali": "প্রজ্ঞা জালালি"}


# ── the sheet itself ─────────────────────────────────────────────────────


def source_url(db: Session) -> str:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SOURCE_KEY).first()
    return (row.value if row and row.value else DEFAULT_SOURCE).strip()


def set_source(db: Session, url: str) -> None:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SOURCE_KEY).first()
    if row is None:
        db.add(models.AppSetting(key=SOURCE_KEY, label="Program sheet source", category="ai", is_secret=False, value=url))
    else:
        row.value = url
    db.commit()


def ensure_sheet(db: Session) -> models.KnowledgeSheet:
    """The program sheet, made (or brought back if someone deleted it) on demand."""
    sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == SLUG).first()
    if sheet is None:
        sheet = models.KnowledgeSheet(slug=SLUG, name=NAME, category="প্রোগ্রাম", columns=COLUMNS, enabled=True,
                                      review_days=3650, reviewed_at=bd_now(),
                                      description="সব প্রোগ্রাম (ইভেন্ট সাইট থেকে প্রতিদিন নিজে থেকে আপডেট): কবে, কোথায়, কোন জেলায়, কারা অংশ নিতে পারেন, লিংক।")
        db.add(sheet)
        db.commit()
    elif sheet.deleted_at is not None or not sheet.enabled:
        sheet.deleted_at, sheet.enabled = None, True
        db.commit()
    have = {c.get("key") for c in sheet.columns or []}
    missing = [c for c in COLUMNS if c["key"] not in have]
    if missing:  # a sheet made before a column was added (status / source, 12 Dec 2026): added at the end
        sheet.columns = [*(sheet.columns or []), *[dict(c) for c in missing]]
        db.commit()
    return sheet


def is_site_row(row: models.KnowledgeSheetRow) -> bool:
    """A row the event-site sync made (and may replace or remove). A row a person typed in the sheet or confirmed
    from the AI chat has created_by set: the sync never touches it (user's rule, 12 Dec 2026)."""
    return row.created_by is None and (row.data or {}).get("source") in (None, "", SITE)


def status_of(p: dict[str, Any], today: Optional[date] = None) -> str:
    """"শুরু হয়ে গেছে" (began, not over) / "আজ" (a one-day program today) / "আসন্ন" (not begun) / "" (no dates)."""
    today = today or bd_now().date()
    start = _d(p.get("start") or "")
    if start is None:
        return ""
    if start > today:
        return UPCOMING
    if is_open(p, today):
        return TODAY
    return STARTED


def is_over(p: dict[str, Any], today: Optional[date] = None) -> bool:
    today = today or bd_now().date()
    last = _d(p.get("end") or "") or _d(p.get("start") or "")
    return last is not None and last < today


def tidy(db: Session, today: Optional[date] = None) -> dict[str, int]:
    """Dates control the sheet: a program whose last day has passed is removed (soft delete, kept in the history —
    any source, the site's or a person's), every other row gets its status and source. Run after each sync,
    after a save in the sheet and after the AI chat adds programs. Returns {"removed", "changed"}."""
    sheet = ensure_sheet(db)
    today = today or bd_now().date()
    removed = changed = 0
    for row in (db.query(models.KnowledgeSheetRow)
                .filter(models.KnowledgeSheetRow.sheet_id == sheet.id, models.KnowledgeSheetRow.deleted_at.is_(None)).all()):
        data = dict(row.data or {})
        if is_over(data, today):
            from . import knowledge, knowledge_sheets as ks

            before = ks.snap_row(row)
            row.deleted_at = bd_now()
            row.version = int(row.version or 1) + 1
            knowledge.record(db, "row", row.id, row.version, "delete", before, ks.snap_row(row), None,
                             "প্রোগ্রামের তারিখ পার হয়ে গেছে — নিজে থেকে সরানো", "auto")
            removed += 1
            continue
        want = {"status": status_of(data, today), "source": data.get("source") or (SITE if is_site_row(row) else MANUAL)}
        want |= {k: bn(v) for k, v in data.items() if k not in want and isinstance(v, str) and bn(v) != v}
        if any(data.get(k, "") != v for k, v in want.items()):
            row.data = {**data, **want}
            changed += 1
    live = (db.query(models.KnowledgeSheetRow)
            .filter(models.KnowledgeSheetRow.sheet_id == sheet.id, models.KnowledgeSheetRow.deleted_at.is_(None)).all())
    # the same program twice (user's request, 12 Dec 2026: "future-e jeno e problem na hoy"): whatever let it in —
    # an old card, a paste in the sheet, a slip in the spelling — the later person / AI row goes (soft delete, kept
    # in the history); the site's row, else the oldest one, stays. Site rows are never removed here.
    kept: list[models.KnowledgeSheetRow] = []
    for row in sorted(live, key=lambda r: (not is_site_row(r), r.id)):
        twin = next((k for k in kept if is_same(row.data or {}, k.data or {}) and not validity.apart(row, k)), None)
        if twin is None or is_site_row(row):
            kept.append(row)
            continue
        from . import knowledge, knowledge_sheets as ks

        before = ks.snap_row(row)
        row.deleted_at = bd_now()
        row.version = int(row.version or 1) + 1
        knowledge.record(db, "row", row.id, row.version, "delete", before, ks.snap_row(row), None,
                         f"একই প্রোগ্রাম দুবার — সারি {twin.id} থেকে গেল", "auto")
        removed += 1
    live = [r for r in live if r.deleted_at is None]
    # date order (user's report, 12 Dec 2026: rows added later stood at the end): by start, end, title
    live.sort(key=lambda r: ((r.data or {}).get("start") or "9999", (r.data or {}).get("end") or "", (r.data or {}).get("title") or "", r.id))
    for pos, row in enumerate(live):
        if row.position != pos:
            row.position = pos
            changed += 1
    if removed or changed:
        db.commit()
    return {"removed": removed, "changed": changed}


# Bangla letters written two ways look the same but are different text: য় = য + ় (AI / OCR) or U+09DF (the event
# site). The site's form is kept, so the same program is never a second row (user's report, 12 Dec 2026).
_BN_SAME = (("\u09af\u09bc", "\u09df"), ("\u09a1\u09bc", "\u09dc"), ("\u09a2\u09bc", "\u09dd"))


def bn(text_: Any) -> str:
    out = " ".join(str(text_ or "").replace("\u200c", "").replace("\u200d", "").split())
    for two, one in _BN_SAME:
        out = out.replace(two, one)
    return out


def _title_key(title: str) -> str:
    return re.sub(r"[\s\-–—_.,:;!?'\"()\[\]/।]+", "", bn(title).lower())


def _digits(title: str) -> str:
    return "".join(ch for ch in bn(title) if ch.isdigit())


def title_ratio(a: str, b: str) -> float:
    from difflib import SequenceMatcher

    ka, kb = _title_key(a), _title_key(b)
    if not ka or not kb:
        return 0.0
    return 1.0 if ka == kb else SequenceMatcher(None, ka, kb).ratio()


def is_slip(a: str, b: str) -> bool:
    """`b` is `a` with a spelling slip: nearly the same letters AND nearly the same length (so "ওরিয়েন্টেশন" is never
    "মেডিটেশন কোর্স"), same numbers (so "২য় ব্যাচ" is never "৩য় ব্যাচ")."""
    ka, kb = _title_key(a), _title_key(b)
    if not ka or not kb or _digits(a) != _digits(b):
        return False
    if ka == kb:
        return True
    ratio, gap = title_ratio(a, b), abs(len(ka) - len(kb))
    # a slip changes a letter or two: same length with most letters kept, or a longer name nearly the same
    return (gap == 0 and ratio >= 0.7) or (gap <= 2 and ratio >= 0.85)


def _same_days(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """The two programs share a day (or one has no date)."""
    a_start, b_start = _d(a.get("start") or ""), _d(b.get("start") or "")
    if not a_start or not b_start:
        return True
    a_end, b_end = _d(a.get("end") or "") or a_start, _d(b.get("end") or "") or b_start
    return a_start <= b_end and b_start <= a_end


def is_same(row: dict[str, Any], p: dict[str, Any]) -> bool:
    """The same program: same link; or shared days and (a near-identical title — a spelling slip from a poster —
    or most title words the same). A batch number that differs ("২য় ব্যাচ" / "৩য় ব্যাচ") is never the same."""
    link = (p.get("link") or "").strip()
    if link and (row.get("link") or "").strip() == link:
        return True
    if not _same_days(row, p) or _digits(row.get("title", "")) != _digits(p.get("title", "")):
        return False
    if is_slip(row.get("title", ""), p.get("title", "")):
        return True
    return same_program({**row, "title": bn(row.get("title"))}, {**p, "title": bn(p.get("title")), "names": bn(p.get("title"))})


def find_same(db: Session, p: dict[str, Any]) -> Optional[dict[str, str]]:
    """The live sheet row that is already this program (see is_same), else None."""
    return next((row for row in _sheet_rows(db) if is_same(row, p)), None)


def known_title(db: Session, title: str) -> str:
    """The sheet's own spelling of this program name, when the given one is only a slip ("সজ্জায়ন" read from a
    poster = "সঙ্ঘায়ন" on the site). Numbers must match; the event site's rows are trusted first. Else ''."""
    best, best_ratio = "", 0.0
    rows = sorted(_sheet_rows(db), key=lambda r: r.get("source") != SITE)
    for row in rows:
        known = bn(row.get("title"))
        if not known or not is_slip(known, title):
            continue
        ratio = title_ratio(known, title)
        if ratio > best_ratio:
            best, best_ratio = known, ratio
    if best and _title_key(best) != _title_key(title):
        return best
    return ""


def clean_new(p: dict[str, Any]) -> dict[str, str]:
    """A program given by a person / the AI chat in the sheet's row shape (only the sheet's columns, dates as
    YYYY-MM-DD, end = start when missing). Raises ValueError (Bangla) when it cannot be a row."""
    keys = [c["key"] for c in COLUMNS if c["key"] not in ("status", "source")]
    row = {k: bn(p.get(k)) for k in keys}
    if len(row["title"]) < 2:
        raise ValueError("প্রোগ্রামের নাম নেই")
    for k in ("start", "end"):
        if row[k] and _d(row[k]) is None:
            raise ValueError(f"{row['title'][:60]}: তারিখ YYYY-MM-DD আকারে দিন ({row[k]})")
    row["end"] = row["end"] or row["start"]
    if row["start"] and row["end"] < row["start"]:
        raise ValueError(f"{row['title'][:60]}: শেষের তারিখ শুরুর আগে")
    row["district"] = row["district"] or district_of(row["venue"])
    return row


def add_manual(db: Session, programs: list[dict[str, Any]], user: models.User, source: str = FROM_AI,
               reason: str = "") -> dict[str, Any]:
    """Add the programs the sheet does not have yet (the AI chat's confirmed card). Already there / date passed /
    unusable ones are skipped and named. Returns {"added": [...], "skipped": [(title, why)]}."""
    from . import knowledge_sheets as ks

    sheet = ensure_sheet(db)
    added, skipped = [], []
    for p in programs:
        try:
            row = clean_new(p)
        except ValueError as exc:
            skipped.append((str(p.get("title") or "?")[:80], str(exc)))
            continue
        row["title"] = known_title(db, row["title"]) or row["title"]
        if is_over(row):
            skipped.append((row["title"], "তারিখ পার হয়ে গেছে"))
            continue
        if find_same(db, row) is not None or any(is_same(x, row) for x in added):
            skipped.append((row["title"], "আগে থেকেই শিটে আছে"))
            continue
        ks.add_row(db, sheet, {**row, "source": source, "status": status_of(row)}, user, reason or "AI চ্যাট থেকে যোগ", "ai")
        db.flush()
        added.append(row)
    db.commit()
    return {"added": added, "skipped": skipped}


def is_locked(sheet: models.KnowledgeSheet) -> bool:
    return sheet.slug == SLUG


def seed_snapshot(db: Session) -> int:
    """On every start: the program list exists, and — when it has no rows yet (a new / empty database, the event
    site not reached yet) — it is filled from the snapshot shipped with the code (data/builtin/programs.json).
    The next sync from the event site replaces these rows. Returns how many rows were added."""
    import os

    sheet = ensure_sheet(db)
    has_rows = db.query(models.KnowledgeSheetRow.id).filter(
        models.KnowledgeSheetRow.sheet_id == sheet.id, models.KnowledgeSheetRow.deleted_at.is_(None)).first()
    if has_rows:
        return 0
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "builtin", "programs.json")
    try:
        with open(path, encoding="utf-8") as fh:
            shipped = [r for r in json.load(fh) if isinstance(r, dict) and r.get("title")]
    except (OSError, ValueError):
        return 0
    added = 0
    for pos, row in enumerate(sorted(shipped, key=lambda p: p.get("start", ""))):
        db.add(models.KnowledgeSheetRow(sheet_id=sheet.id, data={k: str(row.get(k) or "") for k in
                                                                 (c["key"] for c in COLUMNS)}, position=pos))
        added += 1
    db.commit()
    return added


# ── reading the event site ───────────────────────────────────────────────


def _plain(text_: str) -> str:
    text_ = re.sub(r"<br\s*/?>|</p>", "\n", text_ or "", flags=re.I)
    return re.sub(r"[ \t]+", " ", html.unescape(re.sub(r"<[^>]+>", "", text_))).strip()


_TOKEN = re.compile(r"[a-z0-9ঀ-৿]+")


def _tokens(text_: str) -> list[str]:
    """Words, lower-case, with য় / ড় / ঢ় in one form (sites and guests type them two ways). Unicode's own rule: the two
    forms written out here had become the same letters, so "ওরিয়েন্টেশন" never met its title (guest bug 28 Dec 2026)."""
    t = unicodedata.normalize("NFC", (text_ or "").lower())
    return _TOKEN.findall(t)


# English / Banglish words of program titles → their Bangla form in the titles
_PROGRAM_WORD_BN = {w: bn for bn, others in {
    "ইয়োগা": "yoga yog joga yogaa", "ওরিয়েন্টেশন": "orientation orientetion oriantation orienteshon",
    "মেডিটেশন": "meditation meditaion meditetion", "সাদাকায়ন": "sadakayon sadakaion sadakayan shadakayon",
    "প্রজ্ঞা": "progga prajna pragga", "জালালি": "jalali", "পুরুষ": "male men purush", "মহিলা": "female women mohila",
    "শিশু": "child children kids shishu", "কিশোর": "teen teenager kishor"}.items()
    for w in others.split()}
_PROGRAM_WORD_BN = {k: unicodedata.normalize("NFC", v) for k, v in _PROGRAM_WORD_BN.items()}

# words that say nothing about WHICH program is meant
_GENERIC = {"program", "programs", "course", "event", "প্রোগ্রাম", "কোর্স", "অনুষ্ঠান", "ইভেন্ট", "আছে", "কবে", "কোনো", "কোন",
            "কী", "কি", "আমি", "আমার", "চাই", "জানতে", "জন্য", "জন্যে", "করতে", "করার", "jonno", "korte", "korar", "ache", "kobe", "kono", "ki", "ami", "ase", "hobe", "হবে", "কোথায়", "kothay"}


def _said(tokens: list[str], text_: str, word: str) -> bool:
    """`word` is said: a phrase as a substring, a single word as a whole word (Bangla also with an ending:
    "কালকে", "ঢাকায়"); so "সকাল" is not "কাল"."""
    if " " in word:
        return word in text_
    if len(word) <= 2:  # "মে" (May) is not "মেথড" / "মেডিটেশন": a short word only with a real case ending
        return any(t == word or (t.startswith(word) and t[len(word):] in ("তে", "র", "ের", "য়", "য়", "তেই", "রই")) for t in tokens)
    return any(t == word or (t.startswith(word) and len(t) - len(word) <= 3 and "ঀ" <= word[0] <= "৿")
               for t in tokens)


def district_of(text_: str) -> str:
    """The district named in a venue / question ("আইডিইবি ভবন, কাকরাইল, ঢাকা" -> ঢাকা, "sylhet e" -> সিলেট)."""
    tokens = _tokens(text_)
    for word, bn in _DISTRICT_WORDS.items():
        if _said(tokens, (text_ or "").lower(), word):
            return bn
    return ""


async def fetch_programs(url: str) -> list[dict[str, str]]:
    parts = urlparse(url)
    if parts.scheme != "https" or not parts.netloc:
        raise ValueError("উৎসের ঠিকানা https:// দিয়ে শুরু হতে হবে")
    origin = f"{parts.scheme}://{parts.netloc}"
    lang = (parts.path.strip("/").split("/")[0] or "bn")[:5]
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        r = await client.get(f"{origin}/api/event", params={"language": lang})
        r.raise_for_status()
        items = (r.json() or {}).get("results") or []
        rows = []
        for it in items:
            if it.get("is_published") is False:
                continue
            sid, eid = it.get("start_date_id"), it.get("event_id")
            detail: dict[str, Any] = {}
            if sid and eid:
                try:
                    d = await client.get(f"{origin}/api/event/{sid}/{eid}", params={"language": lang})
                    detail = (d.json() or {}).get("result") or {} if d.status_code == 200 else {}
                except (httpx.HTTPError, ValueError):
                    detail = {}
            desc = _plain(detail.get("description") or "")
            time_ = ""
            m = re.search("\u09b8\u09ae(?:\u09df|\u09af\u09bc)" + r"\s*:?\s*\n?\s*([^\n]+)", desc)  # "time" label, its য় typed either way
            if m:
                time_ = m.group(1).strip()[:80]
            who = ""
            m = re.search(r"(শুধু[^\n]+জন্যে?)", desc)
            if m:
                who = m.group(1).strip()[:120]
            tags = it.get("event_tags") or []
            if not who:
                who = "সবার জন্যে" if "open-for-all" in tags else ("গ্র্যাজুয়েটদের জন্যে" if "graduate" in tags else "")
            venue = (it.get("venue") or "").strip()
            rows.append({
                "title": (it.get("title") or "").strip()[:300], "start": it.get("start_date") or "",
                "end": it.get("end_date") or it.get("start_date") or "", "time": time_, "venue": venue,
                "district": district_of(venue) or ("সব শাখায় / অনলাইন" if not venue else ""), "who": who,
                "kind": ", ".join(KIND.get(t, t) for t in tags[:4]),
                "link": f"{origin}/{lang}/schedule/detail/{sid}/{eid}" if sid and eid else url,
            })
    return rows


async def sync(db: Session) -> dict[str, Any]:
    """Replace the sheet's rows with the programs listed now. Returns counts and the newly listed programs."""
    sheet = ensure_sheet(db)
    url = source_url(db)
    try:
        programs = await fetch_programs(url)
    except (httpx.HTTPError, ValueError) as exc:
        tidy(db)  # the dates still rule, even when the site cannot be reached
        return {"ok": False, "error": str(exc)[:300], "source": url}
    rows = db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id).all()
    # only the rows the sync made: a row typed in the sheet / added from the AI chat is never replaced or removed
    current = {r.data.get("link"): r for r in rows if is_site_row(r)}
    by_hand = [dict(r.data or {}) for r in rows if not is_site_row(r) and r.deleted_at is None]
    seen, new = set(), []
    for pos, p in enumerate(sorted(programs, key=lambda p: p["start"])):
        if is_over(p):
            continue
        p = {**p, "status": status_of(p), "source": SITE}
        row = current.get(p["link"])
        seen.add(p["link"])
        if row is None:
            if any(is_same(h, p) for h in by_hand):
                continue  # a person already entered this program: theirs stays, no second row
            db.add(models.KnowledgeSheetRow(sheet_id=sheet.id, data=p, position=pos))
            new.append(p)
        else:
            if row.updated_by is None and (row.data != p or row.deleted_at is not None):
                row.data, row.deleted_at = p, None  # (a site row a person edited keeps the person's words)
                row.version = (row.version or 1) + 1
            row.position = pos
    gone = 0
    for link, row in current.items():
        if link not in seen and row.deleted_at is None and row.updated_by is None:
            row.deleted_at = bd_now()  # finished / taken off the site
            gone += 1
    sheet.reviewed_at = bd_now()
    db.commit()
    gone += tidy(db)["removed"]
    told = await notify_waiters(db, new) if new else 0
    return {"ok": True, "programs": len(programs), "new": len(new), "removed": gone, "waiters_told": told, "source": url}


_LOCK = 735_205


async def run_sync() -> None:
    """Scheduled every 6 hours (and soon after start)."""
    from . import job_lock

    async with job_lock.only_one(_LOCK) as mine:
        if not mine:
            return
        with SessionLocal() as db:
            try:
                result = await sync(db)
                if not result.get("ok"):
                    logger.warning("program sheet sync failed: %s", result.get("error"))
            except Exception:  # noqa: BLE001 - a scheduled job must never crash the scheduler
                db.rollback()
                logger.exception("program sheet sync failed")


# ── answering "when / where is a program" ───────────────────────────────

_WEEKDAYS = {"শনিবার": 5, "রবিবার": 6, "সোমবার": 0, "মঙ্গলবার": 1, "বুধবার": 2, "বৃহস্পতিবার": 3, "শুক্রবার": 4,
             "saturday": 5, "sunday": 6, "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4,
             "shukrobar": 4, "sukrobar": 4, "shonibar": 5, "robibar": 6}
_MONTHS = {"জানুয়ারি": 1, "ফেব্রুয়ারি": 2, "মার্চ": 3, "এপ্রিল": 4, "মে": 5, "জুন": 6, "জুলাই": 7, "আগস্ট": 8, "সেপ্টেম্বর": 9,
           "অক্টোবর": 10, "নভেম্বর": 11, "ডিসেম্বর": 12, "january": 1, "february": 2, "march": 3, "april": 4, "june": 6,
           "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12}


def _month_range(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return start, nxt - timedelta(days=1)


def parse_when(text_: str, today: Optional[date] = None) -> tuple[Optional[date], Optional[date], str]:
    """A date range named in a question ("আজ", "kal", "এই সপ্তাহে", "next month", "শুক্রবার", "ডিসেম্বরে")."""
    t = (text_ or "").lower()
    tokens = _tokens(t)
    today = today or bd_now().date()
    has = lambda *ws: any(_said(tokens, t, w.strip()) for w in ws)  # noqa: E731
    if has("আজ", "aj ", "aaj", "today", "ajke", "আজকে"):
        return today, today, "আজ"
    if has("পরশু", "porshu", "day after tomorrow"):
        d = today + timedelta(days=2)
        return d, d, "পরশু"
    if has("আগামীকাল", "কাল", "kal ", "kalke", "tomorrow", "কালকে"):
        d = today + timedelta(days=1)
        return d, d, "আগামীকাল"
    if has("আগামী সপ্তাহ", "পরের সপ্তাহ", "next week", "porer shoptah", "agami shoptah"):
        start = today + timedelta(days=(5 - today.weekday()) % 7 or 7)  # the week starts on Saturday here
        return start, start + timedelta(days=6), "আগামী সপ্তাহ"
    if has("এই সপ্তাহ", "this week", "ei shoptah", "চলতি সপ্তাহ"):
        end = today + timedelta(days=(4 - today.weekday()) % 7)  # until Friday
        return today, end, "এই সপ্তাহ"
    if has("আগামী মাস", "পরের মাস", "next month", "porer mash", "agami mash"):
        y, m = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
        s, e = _month_range(y, m)
        return s, e, "আগামী মাস"
    if has("এই মাস", "this month", "ei mash", "চলতি মাস"):
        return today, _month_range(today.year, today.month)[1], "এই মাস"
    for word, wd in _WEEKDAYS.items():
        if has(word):
            d = today + timedelta(days=(wd - today.weekday()) % 7)
            return d, d, word
    for word, mo in _MONTHS.items():
        if has(word):
            y = today.year + (mo < today.month)
            s, e = _month_range(y, mo)
            return max(s, today), e, word
    return None, None, ""


_PROGRAM_WORDS = ("প্রোগ্রাম", "কোর্স", "অনুষ্ঠান", "ইভেন্ট", "সেশন", "ওরিয়েন্টেশন", "সাদাকায়ন", "জালালি", "মেডিটেশন",
                  "program", "course", "event", "session", "orientation", "kobe", "কবে", "কোথায়", "schedule")


def wants_programs(text_: str) -> bool:
    t = (text_ or "").lower()
    tokens = _tokens(t)
    return any(_said(tokens, t, w) for w in _PROGRAM_WORDS) or bool(parse_when(text_)[0]) or bool(district_of(text_))


def _sheet_rows(db: Session, current_only: bool = False) -> list[dict[str, str]]:
    """The sheet's live rows; current_only = without those outside their validity window (what a guest may be told)."""
    sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == SLUG).first()
    if sheet is None:
        return []
    rows = (db.query(models.KnowledgeSheetRow)
            .filter(models.KnowledgeSheetRow.sheet_id == sheet.id, models.KnowledgeSheetRow.deleted_at.is_(None)).all())
    return [dict(r.data) for r in rows if r.data and (not current_only or validity.is_current(r))]


# ── the app's own programs, checked against the sheet ────────────────────


def app_rows(db: Session, today: Optional[date] = None) -> list[dict[str, str]]:
    """The programs made in this app (published, not over) in the sheet's row shape. Their link is the app's own
    registration form — sent in a chat it becomes that chat's "ads" link (chat_program_links)."""
    from . import social_live

    today = today or bd_now().date()
    start_of_day = datetime.combine(today, datetime.min.time())
    projects = (db.query(models.Project)
                .filter(models.Project.published.is_(True),
                        (models.Project.event_date.is_(None)) | (models.Project.event_date >= start_of_day))
                .order_by(models.Project.event_date.is_(None), models.Project.event_date.asc())
                .limit(60).all())
    out = []
    for p in projects:
        title = " ".join(x for x in (p.title_part1, p.title_part2) if x).strip() or p.name
        day = p.event_date.date().isoformat() if p.event_date else ""
        out.append({
            "title": title[:300], "start": day, "end": day, "time": (p.display_time or "").strip(),
            "venue": (p.place or "").strip(), "district": district_of(p.place or ""), "who": "",
            "kind": "অ্যাপের প্রোগ্রাম", "link": social_live.registration_link(p), "project_id": p.id,
            "names": f"{title} {p.name or ''}",
        })
    return out


def _significant(text_: str) -> set[str]:
    return {w for w in _tokens(text_) if len(w) > 2 and w not in _GENERIC and w not in _DISTRICT_WORDS}


def same_program(sheet_row: dict[str, str], app_row: dict[str, str]) -> bool:
    """A sheet program and an app program are the same one: the app program's date falls on the sheet program's
    dates (or one of them has no date), and most of the shorter title's words are in the other title."""
    a_start = _d(app_row.get("start"))
    s_start, s_end = _d(sheet_row.get("start")), _d(sheet_row.get("end")) or _d(sheet_row.get("start"))
    if a_start and s_start and not (s_start <= a_start <= (s_end or s_start)):
        return False
    sheet_words = _significant(sheet_row.get("title", ""))
    app_words = _significant(app_row.get("names") or app_row.get("title", ""))
    if not sheet_words or not app_words:
        return False
    shorter = min(len(sheet_words), len(app_words))
    return len(sheet_words & app_words) >= max(1, (shorter + 1) // 2)


def merged_rows(db: Session) -> list[dict[str, str]]:
    """The program sheet checked against the app's own programs.

    * a sheet program that is also an app program: registration goes through the app's form (`link` = the app
      link, the event-site page stays as `site_link`; `in_app` = "হ্যাঁ")
    * an app program the sheet does not have: added as its own row (so the agent offers it too)"""
    sheet = _sheet_rows(db, current_only=True)
    apps = app_rows(db)
    used: set[str] = set()
    for row in sheet:
        match = next((a for a in apps if a["project_id"] not in used and same_program(row, a)), None)
        if match is None or not match.get("link"):
            continue
        used.add(match["project_id"])
        row["site_link"] = row.get("link", "")
        row["link"] = match["link"]
        row["project_id"] = match["project_id"]
        row["in_app"] = "হ্যাঁ"
    extra = [{k: v for k, v in a.items() if k != "names"} | {"in_app": "হ্যাঁ"} for a in apps
             if a["project_id"] not in used and a.get("link")]
    return sheet + extra


def _rows(db: Session) -> list[dict[str, str]]:
    return merged_rows(db)


def _d(value: str) -> Optional[date]:
    try:
        return date.fromisoformat((value or "")[:10])
    except ValueError:
        return None


def is_open(p: dict[str, Any], today: Optional[date] = None) -> bool:
    """A program a NEW guest can still join: it has not begun yet. A program that began on an earlier day, or a
    several-day one that begins today, is already running — never offered (user's rule, 11 Dec 2026: "the course of
    11-14 Dec" was offered on the 11th). A one-day program today still counts. No dates: open."""
    today = today or bd_now().date()
    start, end = _d(p.get("start") or ""), _d(p.get("end") or "")
    if start is None:
        return (end or today) >= today
    if start > today:
        return True
    return start == today and (end is None or end == start)


def open_rows(db: Session, today: Optional[date] = None) -> list[dict[str, str]]:
    """The programs a new guest can still join (see is_open)."""
    return [p for p in _rows(db) if is_open(p, today)]


def _line(p: dict[str, str]) -> str:
    when = p.get("start", "") + (f" থেকে {p['end']}" if p.get("end") and p.get("end") != p.get("start") else "")
    link = p.get("link", "")
    if p.get("in_app") and link:
        link = f"registration link (this app's form — send THIS one): {link}"
    elif not link:
        link = f"no page of its own — for registration / details give the event schedule: {SCHEDULE_PAGE}"
    parts = [p.get("title", ""), when, p.get("time", ""), p.get("venue") or p.get("district", ""), p.get("who", ""), link]
    return " | ".join(x for x in parts if x)


def search(db: Session, text_: str, today: Optional[date] = None) -> dict[str, Any]:
    """Programs for the time / district / kind asked; the nearest ones when nothing fits exactly."""
    today = today or bd_now().date()
    start, end, label = parse_when(text_, today)
    district = district_of(text_)
    words = [_PROGRAM_WORD_BN.get(w, w) for w in _tokens(text_) if len(w) > 2 and w not in _GENERIC and w not in _DISTRICT_WORDS]
    upcoming = open_rows(db, today)  # not the ones already running (is_open)
    # "next course kobe?": the courses come before the other events — the list is cut at 8, and the course was the last
    # row of it (real-chat test 22 Dec 2026: "the date is not confirmed" though it was in the list)
    wants_course = any(t.startswith(w) for t in _tokens(text_) for w in _COURSE_WORDS)
    upcoming.sort(key=lambda p: (wants_course and not _is_course(p), p.get("start", "")))

    def in_time(p):
        s, e = _d(p.get("start")) or today, _d(p.get("end")) or _d(p.get("start")) or today
        return start is None or (s <= end and e >= start)

    def in_place(p):
        return not district or p.get("district") == district or district in (p.get("venue") or "")

    exact = [p for p in upcoming if in_time(p) and in_place(p)]
    # the programs whose name fits the question best ("ইয়োগা ওরিয়েন্টেশন-পুরুষ" is the men's one, not every yoga one)
    scored = [(_name_score(p, words), p) for p in exact]
    top = max((s for s, _ in scored), default=0)
    focused = [p for s, p in scored if top and s == top] or exact
    nearest: list[dict[str, str]] = []
    if not focused:
        nearest = ([p for p in upcoming if in_place(p)][:3]  # same place, other dates
                   + [p for p in upcoming if in_time(p) and not in_place(p)][:3]  # same time, other places
                   or upcoming[:3])
    return {"label": label, "district": district, "start": start, "end": end, "matches": focused[:8], "nearest": nearest[:5],
            "named": bool(top)}


# the organisation's own name is in most titles: it does not say WHICH program is meant
_ORG_WORDS = set(_tokens("কোয়ান্টাম মেথড ফাউন্ডেশন quantum method foundation"))


def _name_score(p: dict[str, str], words: list[str]) -> int:
    title = " ".join(_tokens(p.get("title", "") + " " + p.get("kind", "")))
    return sum(1 for w in set(words) if w not in _ORG_WORDS and w in title)


def named_programs(db: Session, text_: str, today: Optional[date] = None) -> list[dict[str, str]]:
    """Upcoming programs the guest names ("কোয়ান্টাম ইয়োগা ওরিয়েন্টেশন te korte chai"): two words of a title, or one
    word only that program has. Best match first; [] when no program is clearly named."""
    today = today or bd_now().date()
    words = [w for w in _tokens(text_) if len(w) > 2 and w not in _GENERIC and w not in _DISTRICT_WORDS and w not in _ORG_WORDS]
    if not words:
        return []
    # the titles are Bangla, guests often write English / Banglish ("yoga orientation" = ইয়োগা ওরিয়েন্টেশন)
    words = [_PROGRAM_WORD_BN.get(w, w) for w in words]
    upcoming = sorted(open_rows(db, today),
                      key=lambda p: p.get("start", ""))
    titles = [" ".join(_tokens(p.get("title", ""))) for p in upcoming]
    scored = []
    for p, title in zip(upcoming, titles):
        common = [w for w in set(words) if w in title]
        rare = any(len(w) >= 4 and sum(1 for t in titles if w in t) <= 2 for w in common)
        if len(common) >= 2 or rare:
            scored.append((len(common), p))
    if not scored:
        return []
    top = max(s for s, _ in scored)
    return [p for s, p in scored if s == top]


_COURSE_WORDS = ("কোর্স", "course")


def _is_course(p: dict[str, str]) -> bool:
    return any(w in " ".join(_tokens(p.get("title", ""))) for w in _COURSE_WORDS)


def course_programs(db: Session, text_: str, today: Optional[date] = None) -> list[dict[str, str]]:
    """ "কোর্স কোথায় হবে?" / "course kobe?" — the guest says only "course" and names no program: the upcoming programs
    whose title says "কোর্স" / "course" (the page's course, guest bug 9 Dec 2026). Earliest first; [] when the message
    does not say course or no upcoming title does."""
    tokens = _tokens(text_)
    if not any(t.startswith(w) for t in tokens for w in _COURSE_WORDS):
        return []
    today = today or bd_now().date()
    upcoming = [p for p in open_rows(db, today)
                if _is_course(p)]
    return sorted(upcoming, key=lambda p: p.get("start", ""))


def search_block(db: Session, text_: str, also: list[str] | tuple[str, ...] = ()) -> str:
    """also = the same question in other words (guest_intent's Bangla phrases): the titles are Bangla, so "akheri doa kobe"
    names no program but its phrase "আখেরি দোয়া কবে" does (28 Dec 2026)."""
    if not named_programs(db, text_):
        text_ = next((f"{text_} {t}" for t in also if named_programs(db, t)), text_)  # the guest's own date words stay
    if not wants_programs(text_) and not named_programs(db, text_):
        return ""
    r = search(db, text_)
    asked = " ".join(x for x in (r["label"], r["district"]) if x) or "সাধারণ"
    lines = [f"PROGRAM SEARCH (from the program list, updated daily; today {bd_now().date().isoformat()}; asked: {asked}):"]
    if r["matches"]:
        lines.append("MATCHING PROGRAMS:")
        lines += [f"- {_line(p)}" for p in r["matches"]]
    else:
        lines.append("NO program matches exactly what was asked.")
        if r["nearest"]:
            lines.append("NEAREST PROGRAMS (suggest these, say plainly they are the closest match):")
            lines += [f"- {_line(p)}" for p in r["nearest"]]
        lines.append("If none suits the guest, offer to tell them when a matching program comes; if they agree, set notify_me.")
    return "\n".join(lines)


# ── the waiting list ─────────────────────────────────────────────────────


def add_waiter(db: Session, contact: models.SocialContact, question: str, note: str = "") -> models.ProgramWaiter:
    """Remember what the guest is waiting for (district, time, words); one open entry per guest and wish."""
    start, end, _label = parse_when(question)
    district = district_of(question) or district_of(" ".join(str(v) for v in (contact.workflow_data or {}).values()))
    words = " ".join(w for w in _tokens(question) if len(w) > 2 and w not in _GENERIC and w not in _DISTRICT_WORDS)[:300]
    existing = (db.query(models.ProgramWaiter)
                .filter(models.ProgramWaiter.contact_id == contact.id, models.ProgramWaiter.notified_at.is_(None),
                        models.ProgramWaiter.district == district, models.ProgramWaiter.keywords == words).first())
    if existing:
        return existing
    row = models.ProgramWaiter(contact_id=contact.id, district=district, keywords=words, date_from=start, date_to=end,
                               note=(note or question or "")[:500])
    db.add(row)
    db.flush()
    return row


def _fits(w: models.ProgramWaiter, p: dict[str, str]) -> bool:
    if w.district and w.district != p.get("district") and w.district not in (p.get("venue") or ""):
        return False
    s, e = _d(p.get("start")), _d(p.get("end")) or _d(p.get("start"))
    if w.date_from and s and e and not (s <= (w.date_to or w.date_from) and e >= w.date_from):
        return False
    title = " ".join(_tokens(p.get("title", "") + " " + p.get("kind", "")))
    words = (w.keywords or "").split()
    topical = [x for x in words if x in title]
    return bool(topical) or not words or bool(w.district)


async def notify_waiters(db: Session, new_programs: list[dict[str, str]]) -> int:
    """New programs arrived: every waiting guest they fit is told (in the chat while Meta's 24-hour window is open,
    otherwise the team gets a notification to contact them)."""
    from . import social_access, social_bot

    waiting = db.query(models.ProgramWaiter).filter(models.ProgramWaiter.notified_at.is_(None)).all()
    told = 0
    for w in waiting:
        fit = next((p for p in new_programs if _fits(w, p)), None)
        contact = db.get(models.SocialContact, w.contact_id)
        if fit is None or contact is None:
            continue
        text_ = f"আপনি যে প্রোগ্রামের খোঁজ করছিলেন, তেমন একটি প্রোগ্রাম এসেছে: {fit['title']} — {fit.get('start', '')}" \
                + (f", {fit['venue']}" if fit.get("venue") else "") + (f"\nবিস্তারিত: {fit['link']}" if fit.get("link") else "")
        last_in = (db.query(models.SocialMessage.created_at)
                   .filter(models.SocialMessage.contact_id == contact.id, models.SocialMessage.direction == "in")
                   .order_by(models.SocialMessage.created_at.desc()).first())
        open_window = bool(last_in and last_in[0] and bd_now() - last_in[0] < timedelta(hours=23))
        sent = False
        if open_window and not str(contact.external_id).startswith("demo-"):
            try:
                await social_bot.deliver_bot_reply(db, contact, text_, "waitlist")
                sent = True
            except Exception:  # noqa: BLE001
                sent = False
        if not sent:
            who = contact.name or contact.profile_name or "একজন অতিথি"
            for uid in social_access._ids_with(db, "social.notify"):
                social_access._upsert(db, uid, "program_waitlist", f"/admin/social?c={contact.id}",
                                      f"{who} এমন প্রোগ্রামের অপেক্ষায় ছিলেন — এখন এসেছে: {fit['title']}। যোগাযোগ করুন।")
        w.notified_at, w.notified_program, w.sent_in_chat = bd_now(), fit["title"][:300], sent
        told += 1
    db.commit()
    return told


def waiters(db: Session, include_done: bool = False) -> list[dict[str, Any]]:
    q = db.query(models.ProgramWaiter)
    if not include_done:
        q = q.filter(models.ProgramWaiter.notified_at.is_(None))
    out = []
    for w in q.order_by(models.ProgramWaiter.id.desc()).limit(500).all():
        c = db.get(models.SocialContact, w.contact_id)
        out.append({"id": w.id, "contact_id": w.contact_id, "name": (c.name or c.profile_name or "") if c else "",
                    "district": w.district or "", "when": " – ".join(x.isoformat() for x in (w.date_from, w.date_to) if x),
                    "note": w.note or "", "created_at": w.created_at, "notified_at": w.notified_at,
                    "notified_program": w.notified_program or "", "sent_in_chat": bool(w.sent_in_chat)})
    return out


def run_tidy() -> None:
    """Every 30 minutes, no network (user's rule, 12 Dec 2026: "date over hole automatic delete"): a program whose
    last day has passed leaves the sheet soon after midnight, not only at the 6-hourly site refresh."""
    from . import job_lock

    with job_lock.hold(_LOCK) as mine:
        if not mine:
            return
        with SessionLocal() as db:
            try:
                tidy(db)
            except Exception:  # noqa: BLE001 - a scheduled job must never crash the scheduler
                logger.exception("program sheet tidy failed")
                db.rollback()
