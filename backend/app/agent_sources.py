"""Data sources for the guest agent: web links the team keeps, read by the agent when a guest's question needs them.

The links live in a permanent knowledge sheet `ai_sources` (AI এজেন্ট → নলেজ বেস → শিট → "AI-এর তথ্যের উৎস (লিংক)"):
one row per page — what it is about, WHEN the agent should open it, the link. The page itself is not copied into the
database: the agent opens it at the moment it needs it (social_links.read: public pages only, 2 MB, 1-hour cache) and
takes only the part that fits the question (`relevant_part`).

Which pages may be opened (`allowed`): the links in this sheet, the website-links sheet (qf_links), any page of
quantummethod.org.bd / alquran.org.bd, and the links the guest sent in this very message (access switch read_links).
"""
from __future__ import annotations

import re
from typing import Any, Optional
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from . import models
from .models import bd_now

SLUG = "ai_sources"
NAME = "AI-এর তথ্যের উৎস (লিংক)"
COLUMNS = [
    {"key": "title", "label": "বিষয়", "type": "text", "required": True, "options": []},
    {"key": "when", "label": "কখন খুলবে / কী আছে", "type": "text", "required": False, "options": []},
    {"key": "link", "label": "লিংক", "type": "url", "required": True, "options": []},
]
DESCRIPTION = ("AI এজেন্ট অতিথির প্রশ্নের দরকারে এই লিংকগুলো খুলে পড়ে উত্তর খুঁজে নেয় — পাতার লেখা ডেটাবেসে রাখা হয় না। "
               "“কখন খুলবে” ঘরে লিখুন কোন প্রশ্নে এটা কাজে লাগবে (যেমন: কোর্সের ফি ও নিয়ম জানতে চাইলে)।")
OWN_DOMAINS = ("quantummethod.org.bd", "alquran.org.bd")
MAX_IN_PROMPT = 40


def ensure_sheet(db: Session) -> models.KnowledgeSheet:
    sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == SLUG).first()
    if sheet is None:
        sheet = models.KnowledgeSheet(slug=SLUG, name=NAME, category="ওয়েবসাইট", columns=COLUMNS, enabled=True,
                                      review_days=3650, reviewed_at=bd_now(), description=DESCRIPTION)
        db.add(sheet)
        db.flush()
    else:
        if sheet.deleted_at is not None:
            sheet.deleted_at = None
        if not sheet.enabled:
            sheet.enabled = True
    return sheet


def _rows(db: Session, slug: str) -> list[dict[str, str]]:
    sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == slug,
                                                   models.KnowledgeSheet.deleted_at.is_(None)).first()
    if sheet is None:
        return []
    rows = (db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id)
            .order_by(models.KnowledgeSheetRow.position, models.KnowledgeSheetRow.id).all())
    out = []
    for row in rows:
        if getattr(row, "deleted_at", None) is not None:
            continue
        data = {k: str(v or "").strip() for k, v in (row.data or {}).items()}
        if data.get("link"):
            out.append(data)
    return out


def sources(db: Session) -> list[dict[str, str]]:
    """The team's links: [{title, when, link}]."""
    return _rows(db, SLUG)


def add(db: Session, title: str, link: str, when: str = "") -> dict[str, Any]:
    """A new source row (the trainer chat's `save_source`). The same link again only updates its text.
    The sheet was removed by the user (11 Dec 2026): unless the team restores it, nothing is added (never re-created)."""
    current = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == SLUG).first()
    if current is None or current.deleted_at is not None:
        return {"error": "the data-sources sheet was removed by the team: add the link as a Q&A, or ask an admin to restore the sheet"}
    link = (link or "").strip()
    if not re.match(r"https?://", link):
        return {"error": "link must start with http:// or https://"}
    sheet = ensure_sheet(db)
    rows = db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id).all()
    for row in rows:
        if str((row.data or {}).get("link") or "").strip() == link and getattr(row, "deleted_at", None) is None:
            row.data = {**(row.data or {}), "title": title or row.data.get("title", ""), "when": when or row.data.get("when", "")}
            db.flush()
            return {"id": row.id, "updated": True}
    row = models.KnowledgeSheetRow(sheet_id=sheet.id, position=len(rows), data={"title": title or link, "when": when, "link": link})
    db.add(row)
    db.flush()
    return {"id": row.id, "added": True}


def prompt_block(db: Session) -> str:
    """For the agent's system prompt: the team's links and when to open them (the page is read with read_page)."""
    rows = sources(db)[:MAX_IN_PROMPT]
    if not rows:
        return ""
    return ("DATA SOURCES (web pages the team keeps for you — open one with read_page when the guest's question needs it):\n"
            + "\n".join(f"- {r.get('title') or r['link']}: {r['link']}" + (f" — {r['when']}" if r.get("when") else "") for r in rows))


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def ours(url: str) -> bool:
    """A page on one of our own sites (quantummethod.org.bd and its sub-sites)."""
    host = _host(url)
    return bool(host) and any(host == d or host.endswith("." + d) for d in OWN_DOMAINS)


def allowed(db: Session, url: str, guest_links: Optional[list[str]] = None) -> bool:
    host = _host(url)
    if not host:
        return False
    if any(host == d or host.endswith("." + d) for d in OWN_DOMAINS):
        return True
    if url in (guest_links or []):
        return True
    known = {_host(r["link"]) for r in sources(db)} | {_host(r["link"]) for r in _rows(db, "qf_links")}
    return host in known


def relevant_part(text: str, query: str, limit: int = 2500) -> str:
    """The parts of a page that fit the question (paragraphs that share the most words with it, in page order);
    the start of the page when nothing fits or there is no question."""
    from . import social_ai

    text = (text or "").strip()
    if len(text) <= limit or not (query or "").strip():
        return text[:limit]
    terms: set[str] = set()
    for word in social_ai.content_terms(query):
        terms.update(w.lower() for w in social_ai._same(word))
        terms.add(word.lower())
    if not terms:
        return text[:limit]
    parts = [p.strip() for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    scored = []
    for i, part in enumerate(parts):
        low = part.lower()
        score = sum(1 for t in terms if t and t in low)
        if score:
            scored.append((score, i))
    if not scored:
        return text[:limit]
    keep: set[int] = set()
    used = 0
    for _score, i in sorted(scored, key=lambda s: (-s[0], s[1])):
        for j in (i - 1, i, i + 1):  # a line of context around each hit
            if 0 <= j < len(parts) and j not in keep:
                if used + len(parts[j]) > limit:
                    continue
                keep.add(j)
                used += len(parts[j]) + 1
        if used >= limit:
            break
    return "\n".join(parts[j] for j in sorted(keep))
