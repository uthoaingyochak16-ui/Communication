"""Built-in knowledge that ships with the source code and is always in the database.

* Three knowledge sheets that always exist (made on start, brought back if someone deletes the whole sheet):
    qf_contacts   every office / centre / branch / cell of Quantum Foundation (address, phones, e-mail)
    qf_books      the books (title, price, link)
    qf_links      what is where on quantummethod.org.bd (the site for each topic)
  First they are filled from the snapshot files in data/builtin/ (so they are there without any internet); then
  `sync()` refreshes them from the public website API (daily, and on demand).
* The shipped question / answer knowledge (data/social_ai_knowledge.json) is loaded once by itself — before, an
  admin had to press "ডেটা লোড", and a fresh install answered nothing.

"Edit permanently" rule: a row a person changed or deleted is never touched by the refresh again. The refresh only
adds new entries and updates rows that still hold exactly what the last refresh wrote (sync state in app_settings).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from typing import Any, Optional

import httpx
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from . import models
from .database import SessionLocal
from .models import bd_now

logger = logging.getLogger(__name__)

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "builtin")
STATE_KEY = "builtin_data_state"  # {slug: {source key: {"row": row id, "hash": hash of what the refresh wrote}}}
SETTINGS_KEY = "builtin_data_settings"  # {"auto_update": bool, "last_sync": iso, "last_result": {...}}
QA_SEED_KEY = "builtin_qa_seed"  # the version of the shipped Q&A already loaded
QA_SEED_VERSION = "1"

SOURCES = {
    "contacts": "https://quantummethod.org.bd/api/v5/all-find-us?node-language=bn&limit=1000",
    "books": "https://publication.quantummethod.org.bd/api?page_size=1000&language=bn",
    "links": "https://cdn.quantummethod.org.bd/api/central-menu",
}
PUBLIC_PAGE = {
    "content": "https://quantummethod.org.bd/bn/updates",
    "meditations": "https://meditation.quantummethod.org.bd/bn/meditation-list/meditation",
    "contacts": "https://quantummethod.org.bd/bn/contacts",
    "books": "https://publication.quantummethod.org.bd/bn",
    "links": "https://quantummethod.org.bd/bn",
}


def _col(key: str, label: str, kind: str = "text", required: bool = False) -> dict[str, Any]:
    return {"key": key, "label": label, "type": kind, "required": required, "options": []}


SHEETS: dict[str, dict[str, Any]] = {
    "contacts": {
        "slug": "qf_contacts", "name": "যোগাযোগ তালিকা (শাখা, সেন্টার, সেল)", "category": "যোগাযোগ",
        "description": "কোয়ান্টাম ফাউন্ডেশনের কেন্দ্রীয় দফতর, সেন্টার, শাখা, সেল, প্রি-সেল ও বিদেশের কেন্দ্র: ঠিকানা, মোবাইল, ফোন, ই-মেইল। "
                       "ওয়েবসাইট (quantummethod.org.bd/bn/contacts) থেকে নিজে আপডেট হয়।",
        "columns": [_col("name", "নাম", required=True), _col("type", "ধরন"), _col("area", "জেলা / এলাকা"),
                    _col("address", "ঠিকানা"), _col("mobile", "মোবাইল"), _col("phone", "ফোন"), _col("email", "ই-মেইল"),
                    _col("map", "ম্যাপ", "url")],
    },
    "books": {
        "slug": "qf_books", "name": "বইয়ের তালিকা", "category": "প্রকাশনা",
        "description": "কোয়ান্টাম ফাউন্ডেশনের প্রকাশিত বই: নাম, মূল্য, ভাষা, পড়ার / ডাউনলোডের লিংক। "
                       "প্রকাশনা সাইট (publication.quantummethod.org.bd) থেকে নিজে আপডেট হয়।",
        "columns": [_col("title", "বইয়ের নাম", required=True), _col("price", "মূল্য"), _col("language", "ভাষা"),
                    _col("topic", "বিষয়"), _col("link", "লিংক", "url")],
    },
    "links": {
        "slug": "qf_links", "name": "ওয়েবসাইটের লিংক (কোথায় কী আছে)", "category": "ওয়েবসাইট",
        "description": "quantummethod.org.bd-এর কোন বিষয়ের জন্য কোন পাতা / সাইট: মেডিটেশন, রক্তদান, যাকাত, দান, কসমো স্কুল, "
                       "কোয়ান্টামম, প্রকাশনা, ইভেন্ট ইত্যাদি। অতিথির প্রয়োজন অনুযায়ী এই লিংক দেওয়া হয়।",
        "columns": [_col("title", "বিষয়", required=True), _col("english", "ইংরেজি নাম"), _col("about", "কী আছে"),
                    _col("link", "লিংক", "url")],
    },
    "content": {
        "slug": "qf_content", "name": "ওয়েবসাইটের সব লেখা ও কনটেন্ট", "category": "ওয়েবসাইট",
        "description": "quantummethod.org.bd-এর সব কনটেন্ট (২৫,০০০+): আর্টিকেল, ভিডিও, প্রশ্নোত্তর, গুরুজীর আলোচনা, হাদীস, শুদ্ধাচার, "
                       "অনুভূতি, অটোসাজেশন, মেডিটেশন অডিও, কোয়ান্টাপিডিয়া, নিউজ, মিডিয়া, প্রকাশনা, বই, গল্প — শিরোনাম, সারাংশ ও লিংক। "
                       "অতিথি কোনো বিষয়ে লেখা / ভিডিও / আলোচনা / হাদীস / বই চাইলে এখানে খুঁজে লিংক দিন। "
                       "ওয়েবসাইট থেকে প্রতিদিন নতুন লেখা নিজে যোগ হয়, সপ্তাহে একবার সব মিলিয়ে দেখা হয়।",
        # 13 Dec 2026 (user: "data sajano thik nai", links that open nothing): Bangla category / topic words, what the
        # link opens, and the day the site confirmed the item (site_library.check_links)
        "columns": [_col("section", "বিভাগ"), _col("kind", "ধরন"), _col("category", "বিষয়"), _col("tags", "খোঁজার শব্দ"),
                    _col("title", "শিরোনাম", required=True), _col("name", "উপশিরোনাম / নাম"), _col("excerpt", "সারাংশ"),
                    _col("date", "তারিখ"), _col("link", "লিংক", "url"), _col("checked", "লিংক যাচাই")],
    },
}
# 14 Dec 2026 (user: "Alada meditation sheet"): every meditation of the meditation site in its own sheet —
# built and refreshed by meditation_sheet.py (each row's page + audio checked, length read from the MP3).
# Its description goes into every row's search words: no topic words (sleep, anger …) there, they would match every row.
SHEETS["meditations"] = {
    "slug": "qf_meditations", "name": "মেডিটেশন অডিও (সব মেডিটেশন)", "category": "মেডিটেশন",
    "description": "কোয়ান্টাম মেডিটেশন সাইটের (meditation.quantummethod.org.bd) সব মেডিটেশন: নাম, ধরন / ক্যাটাগরি, সময়কাল, "
                   "শোনার পেজ লিংক ও অডিও ফাইলের লিংক। অতিথি কোনো মেডিটেশন / ধ্যান শুনতে চাইলে "
                   "এখান থেকে নাম ও পেজ লিংক দিন। প্রতিদিন সাইট থেকে নিজে আপডেট হয় (প্রতিটি লিংক ও অডিও যাচাই করে)।",
    "columns": [_col("title", "নাম", required=True), _col("category", "ধরন / ক্যাটাগরি"), _col("duration", "সময়কাল"),
                _col("link", "পেজ লিংক", "url"), _col("audio", "অডিও লিংক", "url"), _col("about", "বিবরণ"),
                _col("tags", "খোঁজার শব্দ"), _col("date", "প্রকাশ"), _col("checked", "লিংক যাচাই")],
}
# Removed by the user (14 Dec 2026: "database thake website sheet te remove kore daw"): the website content library
# (qf_content, ~25,000 rows) is no longer seeded / refreshed / permanent / searched; its sheet is soft-deleted ONCE
# (`retire_content`, rows + audit kept). site_library stays for the meditation sheet's link check (item_ok).
CONTENT_SHEET = SHEETS.pop("content")
# 14 Dec 2026 (user: "amar zip folder er sheet gulo set kore daw ... meditation sheet javabe"): the team's own formatted
# website tabs (quantum_method_tabs, 32 Excel files, 26,161 rows) as 32 permanent sheets, one per website section,
# each with a single short name. Rows ship in data/builtin/tabs.json.gz ({slug: rows}); seeded like the meditation
# sheet (only rows not yet in the sheet, so a person's edit / delete stays). No website refresh: the team's file is the
# source. The description holds no topic words (it goes into every row's search words).
TAB_SHEETS = [
    ("qf_tab_meditation", "মেডিটেশন", "https://meditation.quantummethod.org.bd/bn"),
    ("qf_tab_quran", "আল কোরআন", "https://alquran.org.bd/"),
    ("qf_tab_publication", "প্রকাশনা", "https://publication.quantummethod.org.bd/bn"),
    ("qf_tab_dua", "দোয়া", "https://wish.quantummethod.org.bd/"),
    ("qf_tab_video", "ভিডিও", "https://video.quantummethod.org.bd/bn"),
    ("qf_tab_article", "আর্টিকেল", "https://article.quantummethod.org.bd/bn"),
    ("qf_tab_feelings", "অনুভূতি", "https://feelings.quantummethod.org.bd/bn"),
    ("qf_tab_obituary", "অবিচুয়ারি", "https://obituary.quantummethod.org.bd/bn"),
    ("qf_tab_quantapedia", "কোয়ান্টাপিডিয়া", "https://quantapedia.quantummethod.org.bd/bn"),
    ("qf_tab_question", "প্রশ্নোত্তর", "https://question.quantummethod.org.bd/bn"),
    ("qf_tab_autosuggestion", "অটোসাজেশন", "https://autosuggestion.quantummethod.org.bd/bn"),
    ("qf_tab_online_donation", "অনলাইন দান", "https://donate.quantummethod.org.bd/bn"),
    ("qf_tab_media", "মিডিয়া", "https://news.quantummethod.org.bd/bn"),
    ("qf_tab_qorum", "কোরাম", "https://qorum.quantummethod.org.bd/"),
    ("qf_tab_story", "গল্প", "https://story.quantummethod.org.bd/bn"),
    ("qf_tab_speech", "স্পিচ", "https://speech.quantummethod.org.bd/bn"),
    ("qf_tab_book", "বই", "https://book.quantummethod.org.bd/bn"),
    ("qf_tab_manner", "শুদ্ধাচার", "https://manner.quantummethod.org.bd/bn"),
    ("qf_tab_newsletter", "নিউজলেটার", "https://newsletter.quantummethod.org.bd/"),
    ("qf_tab_hadith", "হাদীস", "https://hadith.quantummethod.org.bd/bn"),
    ("qf_tab_blood", "রক্তদান", "https://blood.quantummethod.org.bd/bn"),
    ("qf_tab_healing", "হিলিং", "https://healing.quantummethod.org.bd/bn"),
    ("qf_tab_ramadan", "রমজান", "https://ramadan.quantummethod.org.bd/bn"),
    ("qf_tab_zakat", "যাকাত", "https://zakat.quantummethod.org.bd/bn"),
    ("qf_tab_donation", "দান", "https://charity.quantummethod.org.bd/bn"),
    ("qf_tab_cosmoschool", "কসমো স্কুল", "https://cosmoschool.quantummethod.org.bd/bn"),
    ("qf_tab_quantumom", "কোয়ান্টামম", "https://quantumom.quantummethod.org.bd/"),
    ("qf_tab_news", "নিউজ", "https://news.quantummethod.org.bd/bn"),
    ("qf_tab_event", "ইভেন্ট", "https://event.quantummethod.org.bd/"),
    ("qf_tab_sadakaion", "সাদাকায়ন", "https://sadakaion.quantummethod.org.bd/bn"),
    ("qf_tab_virtualvirus", "ভার্চুয়াল ভাইরাস", "https://virtualvirus.quantummethod.org.bd/bn"),
    ("qf_tab_other", "অন্যান্য তথ্যপাতা", "https://quantummethod.org.bd/bn"),
]
TAB_COLUMNS = [_col("title", "শিরোনাম", required=True), _col("kind", "ধরন"), _col("category", "ক্যাটাগরি"),
               _col("subcategory", "উপ-ক্যাটাগরি"), _col("note", "কনটেন্ট নোট"), _col("link", "কনটেন্ট লিংক", "url")]
TABS: dict[str, str] = {}  # sheet name in SHEETS -> slug
for _slug, _name, _site in TAB_SHEETS:
    _key = "tab_" + _slug[len("qf_tab_"):]
    TABS[_key] = _slug
    SHEETS[_key] = {
        "slug": _slug, "name": _name, "category": "ওয়েবসাইট",
        "description": f"কোয়ান্টাম ওয়েবসাইটের এই ভাগের কনটেন্ট ({_site}): শিরোনাম, ধরন (লিংক খুললে কী পাবেন), "
                       "ক্যাটাগরি, নোট ও লিংক। টিমের নিজের সাজানো তালিকা।",
        "columns": TAB_COLUMNS,
    }
    PUBLIC_PAGE[_key] = _site
# Removed by the user (11 Dec 2026: "keep only the sheet with all the website's data and links"): the book list and
# the website-links list are no longer seeded / refreshed / permanent; their sheets (and the empty `ai_sources`) were
# soft-deleted once (`retire`, audit kept, restorable from the sheet list's deleted view). The contact list (offices),
# the meditation list, the program list and the AI's topic documents stay (the user's choice).
RETIRED_SHEETS = {name: SHEETS.pop(name) for name in ("books", "links")}
RETIRED_SLUGS = {spec["slug"] for spec in RETIRED_SHEETS.values()} | {"ai_sources"}
RETIRE_KEY = "permanent_sheets_retired"  # done once: a sheet the team restores later is not deleted again
SLUGS = {spec["slug"] for spec in SHEETS.values()}
CONTENT_RETIRE_KEY = "content_sheet_retired"  # done once: a sheet the team restores later is not deleted again


def is_builtin(sheet: models.KnowledgeSheet) -> bool:
    return sheet.slug in SLUGS


# The permanent knowledge sheets (AI এজেন্ট → নলেজ বেস → শিট): the meditation list, the program
# list, the contact list and the AI's topic documents. They always exist — on a new database too — cannot be deleted or switched off for the AI,
# and their columns are fixed (the agent reads them by these keys). Their rows can still be edited.
PERMANENT_SLUGS = SLUGS | {"programs", "ai_topics", "qf_videos"}  # qf_videos: video_library.py (15 Dec 2026)  # ai_topics: topic_docs.py (ai_sources was removed 11 Dec 2026)


LINK_CATEGORY = "ওয়েবসাইটের লিংক"
LINK_TAG = "service-link"


def links_to_qa(db: Session) -> int:
    """The website-links list (donate, blood, zakat, school, publication …) becomes Q&A entries before its sheet goes
    (the user's choice 11 Dec 2026), so "dan korte chai" still gets the donation site. From the live sheet (with the
    team's edits) or, on a new database, from the shipped list. The same link is never added twice."""
    from . import agent_sources, knowledge, social_builtin

    sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == RETIRED_SHEETS["links"]["slug"]).first()
    if sheet is not None:
        rows = [r.data for r in db.query(models.KnowledgeSheetRow).filter(
            models.KnowledgeSheetRow.sheet_id == sheet.id, models.KnowledgeSheetRow.deleted_at.is_(None)).all() if r.data]
    else:
        rows = snapshot("links")
    have = {social_builtin.first_link(q.answer) for q in db.query(models.SocialQA).filter(
        models.SocialQA.category == LINK_CATEGORY, models.SocialQA.deleted_at.is_(None)).all()}
    n = 0
    for data in rows:
        title, link = str(data.get("title") or "").strip(), str(data.get("link") or "").strip()
        if not title or not link.startswith("http") or link in have or not agent_sources.ours(link):
            continue  # another project's site (yogafoundation …) never becomes our answer
        have.add(link)
        english, about = str(data.get("english") or "").strip(), str(data.get("about") or "").strip()
        words = social_builtin._LINK_WORDS.get(social_builtin._n(english), "")
        qa = knowledge.create_qa(db, {
            "question": f"{title}" + (f" ({english})" if english else "") + " — লিংক / ওয়েবসাইট কী?",
            "answer": f"{title}" + (f": {about}" if about else "") + f"\nলিংক: {link}",
            "keywords": ", ".join(x for x in (english, words, "link, লিংক, website, ওয়েবসাইট") if x)[:500],
            "category": LINK_CATEGORY}, None, can_approve=True,
            reason="ওয়েবসাইটের লিংক শিট সরানোর আগে লিংকটি প্রশ্নোত্তরে রাখা হলো", source="builtin")
        qa.tags = [LINK_TAG]
        n += 1
    db.flush()
    return n


def retire(db: Session) -> int:
    """Once: soft-delete the removed sheets (qf_books, qf_links, ai_sources) — rows kept, audit kept. The website
    links first become Q&A entries (`links_to_qa`)."""
    from . import knowledge_sheets

    if _get_json(db, RETIRE_KEY).get("done"):
        return 0
    links_to_qa(db)
    n = 0
    for sheet in db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug.in_(sorted(RETIRED_SLUGS))).all():
        if sheet.deleted_at is None:
            knowledge_sheets.set_sheet_deleted(db, sheet, None, True,
                                               "ব্যবহারকারীর নির্দেশে স্থায়ী শিট সরানো হলো — শুধু ওয়েবসাইটের সব লেখার শিট থাকে")
            sheet.enabled = False
            n += 1
    _set_json(db, RETIRE_KEY, "সরানো স্থায়ী শিট", {"done": True, "at": bd_now().isoformat(timespec="seconds"),
                                                     "sheets": sorted(RETIRED_SLUGS), "count": n})
    return n


def retire_content(db: Session) -> int:
    """Once (user, 14 Dec 2026): soft-delete the website content library sheet (qf_content) — rows and audit kept,
    restorable from the sheet list's deleted view; never deleted again after a person restores it."""
    from . import knowledge_sheets

    if _get_json(db, CONTENT_RETIRE_KEY).get("done"):
        return 0
    n = 0
    sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == CONTENT_SHEET["slug"]).first()
    if sheet is not None and sheet.deleted_at is None:
        knowledge_sheets.set_sheet_deleted(db, sheet, None, True, "ব্যবহারকারীর নির্দেশে ওয়েবসাইটের সব লেখার শিট সরানো হলো")
        sheet.enabled = False
        n = 1
    _set_json(db, CONTENT_RETIRE_KEY, "সরানো ওয়েবসাইট লাইব্রেরি শিট",
              {"done": True, "at": bd_now().isoformat(timespec="seconds"), "count": n})
    return n


def is_permanent(sheet: models.KnowledgeSheet) -> bool:
    return sheet.slug in PERMANENT_SLUGS


# ── reading the website's public API (and the snapshot files) ─────────────

_DIVISIONS = {"dhaka-division": "ঢাকা বিভাগ", "chattogram-division": "চট্টগ্রাম বিভাগ", "rajshahi-division": "রাজশাহী বিভাগ",
              "sylhet-division": "সিলেট বিভাগ", "khulna-division": "খুলনা বিভাগ", "rangpur-division": "রংপুর বিভাগ",
              "barishal-division": "বরিশাল বিভাগ", "mymensingh-division": "ময়মনসিংহ বিভাগ"}
_PLACES = {
    "dhaka": "ঢাকা", "mirpur": "মিরপুর", "uttara": "উত্তরা", "mohammadpur": "মোহাম্মদপুর", "gazipur": "গাজীপুর",
    "narayanganj": "নারায়ণগঞ্জ", "narsingdi": "নরসিংদী", "munshiganj": "মুন্সীগঞ্জ", "chattogram": "চট্টগ্রাম",
    "chittagong": "চট্টগ্রাম", "chattagram": "চট্টগ্রাম", "cox's-bazar": "কক্সবাজার", "bandarban": "বান্দরবান", "lama": "লামা",
    "cumilla": "কুমিল্লা", "comilla": "কুমিল্লা", "feni": "ফেনী", "brahmanbaria": "ব্রাহ্মণবাড়িয়া", "rajshahi": "রাজশাহী",
    "bogura": "বগুড়া", "sylhet": "সিলেট", "khulna": "খুলনা", "jashore": "যশোর", "jessore": "যশোর", "rangpur": "রংপুর",
    "barishal": "বরিশাল", "barisal": "বরিশাল", "mymensingh": "ময়মনসিংহ",
}
_CONTINENT = {"north-america": "উত্তর আমেরিকা", "europe": "ইউরোপ", "asia": "এশিয়া", "australia": "অস্ট্রেলিয়া"}


def _s(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _contact_type(tags: list[str], title: str) -> str:
    if "head-office" in tags:
        return "কেন্দ্রীয় দফতর"
    if "international" in tags:
        return "বিদেশ (ভার্চুয়াল সেল)" if "virtual_cell" in tags else "বিদেশ"
    for word in ("প্রি-সেল", "সেন্টার", "শাখা", "সেল"):
        if word in title:
            return word
    if "pre-cell" in tags:
        return "প্রি-সেল"
    if "center" in tags:
        return "সেন্টার"
    if "priority-contact" in tags:
        return "বিশেষ সেবা"
    return "শাখা" if "branch" in tags else ""


def parse_contacts(payload: dict[str, Any]) -> list[dict[str, str]]:
    rows = []
    for item in payload.get("data") or []:
        if not item.get("nod_is_published", True) or not _s(item.get("nod_title")):
            continue
        tags = [str(t) for t in (item.get("nod_tags") or [])]
        places: list[str] = []
        for tag in tags:
            name = _PLACES.get(tag) or _CONTINENT.get(tag) or (tag if re.search(r"[ঀ-৿]", tag) else "")
            if name and name not in places:
                places.append(name)
        places += [v for k, v in _DIVISIONS.items() if k in tags]
        geo = _s(item.get("nod_geo_location"))
        rows.append({
            "_key": _s(item.get("nod_node_id")), "name": _s(item.get("nod_title")), "type": _contact_type(tags, _s(item.get("nod_title"))),
            "area": ", ".join(places), "address": _s(item.get("nod_description")), "mobile": _s(item.get("nod_mobile")),
            "phone": _s(item.get("nod_telephone")), "email": _s(item.get("nod_email")),
            "map": f"https://www.google.com/maps?q={geo.replace(' ', '')}" if re.fullmatch(r"-?[\d.]+,\s*-?[\d.]+", geo) else "",
        })
    order = {"কেন্দ্রীয় দফতর": 0, "বিশেষ সেবা": 1, "সেন্টার": 2, "শাখা": 3, "সেল": 4, "প্রি-সেল": 5}
    rows.sort(key=lambda r: (order.get(r["type"], 9), r["name"]))
    return rows


_BOOK_TOPIC = {"1000qna": "হাজারো প্রশ্নের জবাব", "alquran": "আল কোরআন", "ramadan": "রমজান", "manner": "শুদ্ধাচার",
               "charity": "দান", "zakat-booklet": "যাকাত"}


def _price(value: Any) -> str:
    digits = re.search(r"\d[\d,]*", _s(value))
    return f"{digits.group(0)} টাকা" if digits else ""


def parse_books(payload: dict[str, Any]) -> list[dict[str, str]]:
    rows = []
    for item in payload.get("results") or []:
        tags = [str(t) for t in (item.get("nod_tags") or [])]
        category = _s(item.get("nod_category")).lower().replace(" ", "")
        if not (category in ("books", "book-souvenir") or "Book-Souvenir" in tags) or not _s(item.get("nod_title")):
            continue
        node = _s(item.get("nod_node_id"))
        language = _s(item.get("nod_content_language")).title()
        rows.append({
            "_key": node, "title": _s(item.get("nod_title")), "price": _price(item.get("nod_price")),
            "language": {"Bangla": "বাংলা", "English": "ইংরেজি", "Bangla & Arabic": "বাংলা ও আরবি"}.get(language, language),
            "topic": ", ".join(v for k, v in _BOOK_TOPIC.items() if k in tags),
            "link": f"https://publication.quantummethod.org.bd/bn/detail/{node}" if node else PUBLIC_PAGE["books"],
        })
    return rows


# what a guest finds on each site of the central menu (the menu itself only has a name)
_LINK_ABOUT = {
    "quantummethod.org.bd": "কোয়ান্টাম ফাউন্ডেশনের মূল ওয়েবসাইট: পরিচিতি, কোর্স, কার্যক্রম, খবর, যোগাযোগ",
    "meditation": "মেডিটেশন: অনলাইনে মেডিটেশন শোনা, মেডিটেশনের তালিকা ও কোর্সের তারিখ",
    "event": "প্রোগ্রাম / ইভেন্টের সময়সূচি ও রেজিস্ট্রেশন",
    "publication": "প্রকাশনা: বই, বুলেটিন, ব্রোশিউর, অডিও, ওয়ালপেপার ডাউনলোড",
    "Book": "বই অনলাইনে পড়া",
    "blood": "স্বেচ্ছা রক্তদান কার্যক্রম: রক্তদাতা হওয়া, রক্তের প্রয়োজন, কোয়ান্টাম ল্যাব",
    "zakat": "যাকাত: যাকাত ফান্ড, হিসাব ও যাকাত দেওয়ার উপায়",
    "charity": "দান কার্যক্রম: মাটির ব্যাংক, সেবা প্রকল্প, দান দেওয়ার উপায়",
    "donate": "অনলাইনে দান / যাকাত / ফি পরিশোধ",
    "cosmoschool": "কোয়ান্টাম কসমো স্কুল ও কলেজ (লামা, বান্দরবান)",
    "quantumom": "কোয়ান্টামম, লামা: ধ্যান, সেবা ও শিক্ষা কেন্দ্র",
    "sadakaion": "সাদাকায়ন: সাপ্তাহিক আলোচনা ও মেডিটেশন প্রোগ্রাম",
    "yoga": "কোয়ান্টাম ব্যায়াম (ইয়োগা)",
    "heart": "কোয়ান্টাম হার্ট ক্লাব: হৃদরোগ নিরাময় ও প্রতিরোধ",
    "healing": "হিলিং / নিরাময় কার্যক্রম",
    "student": "শিক্ষার্থীদের জন্য: পড়াশোনা, মনোযোগ, ক্যারিয়ার",
    "family": "পরিবার: দাম্পত্য, সন্তান পালন, পারিবারিক জীবন",
    "success": "সাফল্য: সাফল্যগাথা ও সফলতার সূত্র",
    "ramadan": "রমজান: সেহরি-ইফতারের সময়সূচি, খতমে কোরআন, আলোচনা",
    "question": "প্রশ্নোত্তর: গুরুজীর কাছে করা প্রশ্ন ও উত্তর",
    "article": "আর্টিকেল / প্রবন্ধ",
    "video": "ভিডিও",
    "media": "মিডিয়া: অডিও, ভিডিও, ছবি",
    "hadith": "হাদীস শরীফ বাংলা মর্মবাণী",
    "alquran": "আল কোরআন বাংলা মর্মবাণী",
    "autosuggestion": "অটোসাজেশন",
    "quantapedia": "কোয়ান্টাপিডিয়া: পরিভাষা ও ব্যাখ্যা",
    "manner": "শুদ্ধাচার",
    "feelings": "অনুভূতি: অংশগ্রহণকারীদের অভিজ্ঞতা",
    "story": "গল্প",
    "Speech": "স্পিচ / আলোচনা",
    "newsletter": "নিউজলেটার",
    "wish": "দোয়া",
    "obituary": "অবিচুয়ারি / শোক সংবাদ",
    "quantum": "কোয়ান্টাম: পরিচিতি ও দর্শন",
    "coronajoy": "করোনা জয়",
    "virtualvirus": "ভার্চুয়াল ভাইরাস: স্ক্রিন আসক্তি নিয়ে সচেতনতা",
    "qorum": "কোরাম",
    "likhi": "লিখি",
}


def parse_links(payload: dict[str, Any]) -> list[dict[str, str]]:
    rows = [{"_key": "contacts-page", "title": "যোগাযোগ / শাখার ঠিকানা", "english": "Contacts",
             "about": "সব শাখা, সেন্টার ও সেলের ঠিকানা ও ফোন নম্বর", "link": PUBLIC_PAGE["contacts"]}]
    for item in payload.get("all") or []:
        host = _s(item.get("nod_description")).strip("/")
        if not host or not _s(item.get("nod_title")):
            continue
        teaser = _s(item.get("nod_teaser"))
        link = f"https://{host}" + ("" if host.count("/") or host.endswith("alquran.org.bd") else "/bn")
        rows.append({"_key": _s(item.get("nod_node_id")) or host, "title": _s(item.get("nod_title")),
                     "english": _s(item.get("nod_subtitle")), "about": _LINK_ABOUT.get(teaser, ""), "link": link})
    return rows


PARSERS = {"contacts": parse_contacts, "books": parse_books, "links": parse_links}


_SNAPSHOTS: dict[str, list[dict[str, str]]] = {}
_TAB_COUNTS: dict[str, int] = {}


def tab_rows() -> dict[str, list[dict[str, str]]]:
    """{slug: rows} of the team's website tabs (data/builtin/tabs.json.gz). Not kept in memory (26,000 rows)."""
    import gzip

    try:
        with gzip.open(os.path.join(DATA_DIR, "tabs.json.gz"), "rt", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    out = {slug: [r for r in rows if isinstance(r, dict) and r.get("_key")]
           for slug, rows in (data.items() if isinstance(data, dict) else [])}
    _TAB_COUNTS.update({slug: len(rows) for slug, rows in out.items()})
    return out


def snapshot(name: str) -> list[dict[str, str]]:
    """The rows shipped with the source code (data/builtin/<name>.json, or .json.gz for the big content list)."""
    if name in _SNAPSHOTS:
        return _SNAPSHOTS[name]
    if name in TABS:
        return tab_rows().get(TABS[name], [])
    import gzip

    path = os.path.join(DATA_DIR, f"{name}.json")
    try:
        if os.path.exists(path + ".gz"):
            with gzip.open(path + ".gz", "rt", encoding="utf-8") as fh:
                data = json.load(fh)
        else:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
    except (OSError, ValueError):
        return []
    rows = [r for r in data if isinstance(r, dict) and r.get("_key")]
    _SNAPSHOTS[name] = rows
    return rows


async def fetch(name: str) -> list[dict[str, str]]:
    async with httpx.AsyncClient(timeout=40, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 (knowledge-sync)"}) as client:
        response = await client.get(SOURCES[name])
    if response.status_code != 200:
        raise ValueError(f"HTTP {response.status_code}")
    rows = PARSERS[name](response.json())
    if not rows:
        raise ValueError("the website returned no entries")
    return rows


# ── settings / state ─────────────────────────────────────────────────────


def _get_json(db: Session, key: str) -> dict[str, Any]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    try:
        data = json.loads(row.value) if row and row.value else {}
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def _set_json(db: Session, key: str, label: str, data: dict[str, Any]) -> None:
    payload = json.dumps(data, ensure_ascii=False, default=str)
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    if row is None:
        db.add(models.AppSetting(key=key, label=label, category="ai", is_secret=False, value=payload))
    else:
        row.value = payload


def settings(db: Session) -> dict[str, Any]:
    data = _get_json(db, SETTINGS_KEY)
    return {"auto_update": bool(data.get("auto_update", True)), "last_sync": data.get("last_sync"),
            "last_result": data.get("last_result") or {}, "content_full_sync": data.get("content_full_sync")}


def save_settings(db: Session, **changes: Any) -> dict[str, Any]:
    data = {**settings(db), **changes}
    _set_json(db, SETTINGS_KEY, "Built-in data", data)
    db.commit()
    return settings(db)


def _hash(data: dict[str, Any]) -> str:
    return hashlib.sha1(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


# ── the sheets ───────────────────────────────────────────────────────────


def ensure_sheet(db: Session, name: str) -> models.KnowledgeSheet:
    spec = SHEETS[name]
    sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == spec["slug"]).first()
    if sheet is None:
        sheet = models.KnowledgeSheet(slug=spec["slug"], name=spec["name"], category=spec["category"], columns=spec["columns"],
                                      enabled=True, review_days=3650, reviewed_at=bd_now(), description=spec["description"])
        db.add(sheet)
        db.flush()
    else:
        if sheet.deleted_at is not None:
            sheet.deleted_at = None  # the sheet itself always exists (its rows can be edited / deleted for good)
        if not sheet.enabled:
            sheet.enabled = True  # a permanent sheet is always used by the AI
    return sheet


def apply_rows(db: Session, name: str, rows: list[dict[str, str]], prune: bool = False) -> dict[str, int]:
    """Bring the sheet in line with `rows` without ever touching what a person changed.
    new entry -> added; row still as the last refresh wrote it -> updated; edited or deleted by a person -> kept.
    An entry the site says is gone (`_gone`), or — with `prune` (a COMPLETE list) — one no longer in the list, is
    soft-deleted when the refresh wrote it and nobody changed it (restorable from the sheet's deleted rows)."""
    sheet = ensure_sheet(db, name)
    state_all = _get_json(db, STATE_KEY)
    state: dict[str, Any] = dict(state_all.get(sheet.slug) or {})
    existing = {r.id: r for r in db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id).all()}
    added = updated = kept = duplicates = 0
    position = max([r.position or 0 for r in existing.values()] or [0])
    # the website library: an item already in the sheet under another id / address is not added again
    signatures = None
    if name == "content":
        from . import site_library

        signatures = {}
        for r in existing.values():
            if r.deleted_at is None:
                for sig in site_library.signatures(r.data or {}):
                    signatures.setdefault(sig, r.id)
    fresh: list[tuple[str, models.KnowledgeSheetRow, dict[str, Any]]] = []  # added in one go (25,000 rows at the first start)
    fresh_keys: set[str] = set()
    removed = 0
    listed: set[str] = set()

    def untouched(known: Optional[dict[str, Any]]) -> Optional[models.KnowledgeSheetRow]:
        r = existing.get(known["row"]) if known else None
        if r is None or r.deleted_at is not None or known.get("hash") == "duplicate" or _hash(r.data or {}) != known["hash"]:
            return None
        return r

    for item in rows:
        key = str(item.get("_key") or "")
        data = {k: v for k, v in item.items() if not k.startswith("_")}
        if not key:
            continue
        known = state.get(key)
        if item.get("_gone"):
            gone_row = untouched(known)
            if gone_row is not None:
                gone_row.deleted_at = bd_now()
                removed += 1
            continue
        listed.add(key)
        row = existing.get(known["row"]) if known else None
        if known is None:
            if key in fresh_keys:
                continue  # the same entry twice in one list
            fresh_keys.add(key)
            if signatures is not None:
                sigs = site_library.signatures(data)
                same = next((signatures[x] for x in sigs if x in signatures), None)
                if same is not None:
                    # the same item as a row we have: remember it (never added, never touched by later refreshes)
                    state[key] = {"row": same if isinstance(same, int) else 0, "hash": "duplicate"}
                    duplicates += 1
                    continue
                for x in sigs:
                    signatures[x] = "new"
            position += 1
            row = models.KnowledgeSheetRow(sheet_id=sheet.id, data=data, position=position, version=1, created_at=bd_now())
            fresh.append((key, row, data))
            added += 1
        elif row is None or row.deleted_at is not None or _hash(row.data or {}) != known["hash"]:
            kept += 1  # deleted or edited by a person: theirs for good
        elif name == "content" and not data.get("checked") and (row.data or {}).get("checked") and \
                _hash({**data, "checked": (row.data or {}).get("checked")}) == known["hash"]:
            continue  # the same item, only not re-checked this time: its last check date stays
        elif name == "meditations" and _hash({**data, "checked": (row.data or {}).get("checked", "")}) == known["hash"]:
            continue  # checked again, nothing else changed: not rewritten every day (the date of the last change stays)
        elif _hash(data) != known["hash"]:
            if name == "content" and not data.get("checked"):
                data["checked"] = (row.data or {}).get("checked", "")
            row.data = data
            row.version = (row.version or 1) + 1
            row.updated_at = bd_now()
            state[key] = {"row": row.id, "hash": _hash(data)}
            updated += 1
    if fresh:
        db.add_all([row for _, row, _ in fresh])
        db.flush()
        for key, row, data in fresh:
            state[key] = {"row": row.id, "hash": _hash(data)}
    if prune and listed:
        for key, known in list(state.items()):
            if key not in listed:
                gone_row = untouched(known)
                if gone_row is not None:
                    gone_row.deleted_at = bd_now()
                    removed += 1
    state_all[sheet.slug] = state
    _set_json(db, STATE_KEY, "Built-in data sync state", state_all)
    if added or updated:
        sheet.updated_at = bd_now()
    sheet.reviewed_at = bd_now()
    db.commit()
    out = {"added": added, "updated": updated, "kept": kept, "total": len(rows)}
    if removed:
        out["removed"] = removed
    if duplicates:
        out["duplicates"] = duplicates
    return out


def seed_qa(db: Session) -> dict[str, int]:
    """The shipped question / answer knowledge, loaded once per version (deleted or edited entries stay as they are:
    a question that already exists, deleted or not, is skipped)."""
    marker = db.query(models.AppSetting).filter(models.AppSetting.key == QA_SEED_KEY).first()
    if marker is not None and (marker.value or "") >= QA_SEED_VERSION:
        return {"created": 0, "skipped": 0}
    from . import social_ai_knowledge

    result = social_ai_knowledge.load_shipped(db)
    if marker is None:
        db.add(models.AppSetting(key=QA_SEED_KEY, label="Built-in Q&A loaded", category="internal", is_secret=False,
                                 value=QA_SEED_VERSION))
    else:
        marker.value = QA_SEED_VERSION
    db.commit()
    return result


_SEED_LOCK = 735_208


def repair_duplicates(db: Session) -> dict[str, int]:
    """Undo what several server workers seeding at the same moment left behind (the first deploy of the built-in data
    loaded every shipped entry once per worker): of knowledge entries with exactly the same question, answer and
    category the oldest stays, the others are soft-deleted (restorable, in the audit log); in the built-in sheets a
    row nobody tracks that is an exact copy of a tracked row is removed the same way."""
    from sqlalchemy import func

    from . import knowledge

    removed_qa = removed_rows = 0
    m = models.SocialQA
    groups = (db.query(func.min(m.id), func.count(m.id)).filter(m.deleted_at.is_(None))
              .group_by(m.question, m.answer, m.category).having(func.count(m.id) > 1).all())
    if groups:
        keep = {g[0] for g in groups}
        firsts = {(r.question, r.answer, r.category or "") for r in db.query(m).filter(m.id.in_(keep)).all()}
        for row in db.query(m).filter(m.deleted_at.is_(None), ~m.id.in_(keep)).all():
            if (row.question, row.answer, row.category or "") in firsts:
                knowledge.delete_qa(db, row, None, "একই প্রশ্ন-উত্তরের হুবহু কপি (একসাথে কয়েকবার লোড হয়েছিল)", source="repair")
                removed_qa += 1
    state_all = _get_json(db, STATE_KEY)
    for spec in SHEETS.values():
        sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == spec["slug"]).first()
        if sheet is None:
            continue
        tracked = {v["row"] for v in (state_all.get(spec["slug"]) or {}).values()}
        rows = db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id,
                                                         models.KnowledgeSheetRow.deleted_at.is_(None)).all()
        have = {_hash(r.data or {}) for r in rows if r.id in tracked}
        for r in rows:
            if r.id not in tracked and _hash(r.data or {}) in have:
                r.deleted_at = bd_now()
                removed_rows += 1
    if removed_qa or removed_rows:
        db.commit()
    return {"qa": removed_qa, "rows": removed_rows}


def seed(db: Session) -> dict[str, Any]:
    """On every start: the sheets exist and hold at least the shipped snapshot; the shipped Q&A is loaded once.
    One server worker at a time (PostgreSQL advisory lock): the others wait and then find it done."""
    from . import job_lock

    with job_lock.hold(_SEED_LOCK, wait=True):
        return _seed(db)


def _seed(db: Session) -> dict[str, Any]:
    if True:
        out: dict[str, Any] = {}
        tabs = tab_rows()
        for name in SHEETS:
            rows = tabs.get(TABS[name], []) if name in TABS else snapshot(name)
            if (name == "meditations" or name in TABS) and rows:  # only meditations not yet in the sheet: the daily refresh's newer
                # check date / length is never put back to the shipped copy on a restart
                sheet = ensure_sheet(db, name)
                known = set((_get_json(db, STATE_KEY).get(sheet.slug) or {}).keys())
                rows = [r for r in rows if r["_key"] not in known]
                if not rows:
                    db.commit()
                    out[name] = {"added": 0, "updated": 0, "kept": 0, "total": 0}
                    continue
            out[name] = apply_rows(db, name, rows) if rows else {"added": 0, "updated": 0, "kept": 0, "total": 0}
        out["qa"] = seed_qa(db)
        out["repair"] = repair_duplicates(db)
        from . import program_sheet  # the 4th permanent sheet: exists, and has the shipped programs if still empty

        out["programs"] = {"added": program_sheet.seed_snapshot(db)}
        out["retired"] = {"removed": retire(db)}  # books / website links / ai_sources: removed by the user (11 Dec 2026)
        out["content_retired"] = {"removed": retire_content(db)}  # the website library: removed by the user (14 Dec 2026)
        from . import topic_docs  # the AI's own topic documents (the only place it writes)

        topic_docs.ensure_sheet(db)
        from . import video_library  # the video library: videos from the links the team adds (15 Dec 2026)

        video_library.ensure_sheet(db)
        db.commit()
        from . import ai_learning

        out["examples"] = {"added": ai_learning.seed_examples(db)}  # one rule / lesson / skill of each kind to start from
        # once: the old free-text instruction boxes (AI settings / comment agent) become rules in the one store
        out["absorbed"] = {"created": ai_learning.absorb_old_instructions(db)}
        return out


async def sync(db: Session, only: Optional[str] = None, allow_full: bool = False) -> dict[str, Any]:
    """Refresh from the website now. One source failing does not stop the others."""
    result: dict[str, Any] = {}
    for name in SHEETS:
        if only and name != only:
            continue
        if name in TABS:
            continue  # the team's own list: no website to refresh it from
        try:
            if name == "meditations":
                from . import meditation_sheet

                rows, complete = await meditation_sheet.fetch(bd_now().date().isoformat())
                result[name] = {"ok": True, **apply_rows(db, name, rows, prune=complete)}
                continue
            result[name] = {"ok": True, **apply_rows(db, name, await fetch(name))}
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            db.rollback()
            result[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
    save_settings(db, last_sync=bd_now().isoformat(timespec="seconds"), last_result=result)
    return result


def status(db: Session) -> dict[str, Any]:
    items = []
    state_all = _get_json(db, STATE_KEY)
    if not _TAB_COUNTS:
        tab_rows()
    for name, spec in SHEETS.items():
        sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == spec["slug"]).first()
        rows = (db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id).all()
                if sheet else [])
        state = state_all.get(spec["slug"]) or {}
        by_row = {v["row"]: v["hash"] for v in state.values() if v.get("hash") != "duplicate"}
        live = [r for r in rows if r.deleted_at is None]
        items.append({
            "name": name, "slug": spec["slug"], "title": spec["name"], "sheet_id": sheet.id if sheet else None,
            "enabled": bool(sheet and sheet.enabled and sheet.deleted_at is None), "rows": len(live),
            "edited": sum(1 for r in live if r.id in by_row and _hash(r.data or {}) != by_row[r.id]),
            "added_by_hand": sum(1 for r in live if r.id not in by_row),
            "deleted": sum(1 for r in rows if r.deleted_at is not None),
            "source": PUBLIC_PAGE[name],
            "shipped": (_TAB_COUNTS.get(spec["slug"], 0) if name in TABS else len(snapshot(name))),
        })
    qa_total = db.query(models.SocialQA).filter(models.SocialQA.deleted_at.is_(None)).count()
    return {"sheets": items, "qa_total": qa_total, **settings(db)}


_LOCK = 735_207


async def run_sync() -> None:
    """Scheduled daily (and a little after start): refresh when auto-update is on."""
    from . import job_lock

    async with job_lock.only_one(_LOCK) as mine:
        if not mine:
            return
        with SessionLocal() as db:
            try:
                if settings(db)["auto_update"]:
                    result = await sync(db, allow_full=True)
                    failed = [k for k, v in result.items() if not v.get("ok")]
                    if failed:
                        logger.warning("built-in data refresh failed for: %s", ", ".join(failed))
            except Exception:  # noqa: BLE001 - a scheduled job must never crash the scheduler
                db.rollback()
                logger.exception("built-in data refresh failed")


# ── answering from the directory without a model ─────────────────────────


def rows_of(db: Session, name: str) -> list[dict[str, str]]:
    from . import validity

    if name not in SHEETS:
        return []  # a removed sheet (books, links): nothing
    spec = SHEETS[name]
    sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == spec["slug"]).first()
    if sheet is None or not sheet.enabled or sheet.deleted_at is not None or (sheet.visibility or "public") == "internal":
        return []
    rows = (db.query(models.KnowledgeSheetRow)
            .filter(models.KnowledgeSheetRow.sheet_id == sheet.id, models.KnowledgeSheetRow.deleted_at.is_(None),
                    validity.clause(models.KnowledgeSheetRow))
            .order_by(models.KnowledgeSheetRow.position).all())
    return [r.data for r in rows if r.data]
