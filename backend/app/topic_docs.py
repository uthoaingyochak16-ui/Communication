"""AI-এর টপিক ডকুমেন্ট (11 Dec 2026, the user's rules):

  * A guest asks about a topic our database does not have → the AI writes ONE detailed document on that topic, so the
    next guest who asks about it gets a proper answer.
  * The AI writes ONLY topic documents, ONLY into its own topic database (permanent sheet `ai_topics`). It never creates
    or edits guest / personal data, and never touches the team's own data (Q&A, sheets, programs …): it only READS them.
    There is no tool here — the code alone decides what is written, and where.
  * Its role, character and limits are set beforehand by an admin (`settings`): role, character (style), the topics it
    may write about / must never write about, length, whether it may add general explanations from its own knowledge.
  * Facts (fees, dates, places, phones, links, numbers) only from our data; a document with a number / link that is not
    in the evidence waits for a person (review), it is never published as is.
  * Publish mode: "auto" (default, the user's words: "AI sudhu topic database-e nijer moto banate parbe") — a clean
    document goes into `ai_topics` at once and the agent uses it; "review" — every document waits for approval.
  * A topic document a PERSON edited is never overwritten by the AI: the AI's update then waits for review.

Flow (`run`): open unanswered questions (ai_unanswered) not tried yet → plan call (topic name, in scope?, search
queries) → evidence (staff's inbox replies, Q&A, sheets, website library) → write call (summary, details, FAQ) →
publish / review. Started at once (`kick`, ~20 s after the agent could not answer — so the NEXT guest who asks
already gets the document), job every 15 minutes as a backstop, "এখনই লিখুন" on the page. One writer at a time over
all server workers (PostgreSQL advisory lock). A question from a staff member's TEST chat (`aitest-`) is not put in the
team's unanswered list, but it is still written about (`note_test`, kept in the state as "asked"). Guest agent: `block` (round 0) gives the best
matching document in full. Test: regression/check_topic_docs.py.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
from datetime import timedelta
from types import SimpleNamespace
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import models
from .models import bd_now

logger = logging.getLogger(__name__)

SLUG = "ai_topics"
NAME = "AI-এর টপিক ডকুমেন্ট"
COLUMNS = [
    {"key": "title", "label": "বিষয়", "type": "text", "required": True, "options": []},
    {"key": "summary", "label": "সংক্ষেপ", "type": "text", "required": False, "options": []},
    {"key": "details", "label": "বিস্তারিত", "type": "text", "required": False, "options": []},
    {"key": "faq", "label": "প্রশ্ন ও উত্তর", "type": "text", "required": False, "options": []},
    {"key": "keywords", "label": "অন্য শব্দ", "type": "text", "required": False, "options": []},
    {"key": "sources", "label": "উৎস", "type": "text", "required": False, "options": []},
]
DESCRIPTION = ("অতিথি এমন বিষয়ে প্রশ্ন করলে যার উত্তর ডেটাবেসে নেই, AI নিজে আমাদের তথ্য (ওয়েবসাইট, শিট, প্রশ্নোত্তর, স্টাফের উত্তর) "
               "খুঁজে সেই বিষয়ের একটি বিস্তারিত ডকুমেন্ট লেখে — পরের অতিথিকে এখান থেকে উত্তর দেয়। AI শুধু এই শিটেই লেখে।")
SETTINGS_KEY = "topic_docs"
STATE_KEY = "topic_docs_state"
DEFAULTS: dict[str, Any] = {
    "enabled": True,
    "publish": "auto",  # auto | review
    "role": "কোয়ান্টাম ফাউন্ডেশনের তথ্য-লেখক: অতিথিরা যে বিষয়ে জানতে চান, আমাদের নিজেদের তথ্য থেকে সেই একটি বিষয়ের "
            "পরিষ্কার ও বিস্তারিত ডকুমেন্ট লেখা, যাতে AI এজেন্ট পরের অতিথিকে ঠিক উত্তর দিতে পারে।",
    "character": "সহজ বাংলা, ভদ্র ও আন্তরিক; ছোট অনুচ্ছেদ; অতিরঞ্জন, প্রচারের ভাষা বা নিশ্চয়তার প্রতিশ্রুতি নয়।",
    "allowed_topics": "",  # one per line; empty = any topic about Quantum Foundation / Quantum Method
    "forbidden_topics": "রাজনীতি\nধর্মীয় বিতর্ক\nরোগের চিকিৎসা বা ওষুধের পরামর্শ\nঅন্য প্রতিষ্ঠানের সাথে তুলনা\nকোনো মানুষের ব্যক্তিগত তথ্য",
    "general_knowledge": True,  # general explanations (what meditation is …) may come from the model; facts never
    "build_before_reply": True,  # the user's choice 11 Dec 2026: no document yet → written BEFORE the reply, then used
    "max_words": 600,
    "max_per_run": 5,
}
TEXT_LIMITS = {"role": 1000, "character": 600, "allowed_topics": 2000, "forbidden_topics": 2000}
TRY_AGAIN_DAYS = 7  # a question tried without a document is tried again after this, if asked again
MAX_QUEUE = 200
_running = threading.Event()
_LOCK = 735_214  # PostgreSQL advisory lock: one topic writer over all server workers (job_lock keys 735_2xx)
KICK_DELAY = 20  # seconds: the guest's question is committed (and the reply sent) first
MAX_ASKED = 50

SYSTEM_PLAN = "You plan a knowledge document for an inbox AI agent. Reply with JSON only."
SYSTEM_WRITE = "You write one knowledge document for an inbox AI agent. Reply with JSON only."

PLAN = """YOUR ROLE: {role}
TOPICS YOU MAY WRITE ABOUT: {allowed}
TOPICS YOU MUST NEVER WRITE ABOUT: {forbidden}

Guests of Quantum Foundation (Quantum Method, Bangladesh) asked this, and our knowledge base had no answer:
{questions}

Name the ONE topic behind it (a short Bangla title, like a document title), say whether it is within your role and the
allowed topics and not a forbidden one (a question about one guest's own personal matter is NOT a topic: in_scope
false), and give 3–5 short search queries (Bangla / Banglish words people use) to find our data on it.
JSON only: {{"topic": "...", "in_scope": true | false, "why": "<one line, Bangla>", "queries": ["...", "..."]}}"""

WRITE = """YOUR ROLE: {role}
YOUR CHARACTER (how you write): {character}
TOPICS YOU MUST NEVER WRITE ABOUT: {forbidden}

TOPIC: {topic}
GUESTS ASKED (masked):
{questions}
{existing}
EVIDENCE — our own data, the ONLY source of facts:
{evidence}

Write ONE knowledge document on this topic for our inbox AI agent (it answers guests from it):
- in Bangla, about {max_words} words at most; summary (2–3 sentences), details (short paragraphs or points), and 5–12
  questions guests would ask with their answers (FAQ).
- FACTS — fees, prices, dates, times, places, addresses, phone numbers, links, names of courses / people, numbers — ONLY
  exactly as written in the EVIDENCE; never guess, never round, never add one. What the evidence does not say, leave out
  (say "বিস্তারিত জানতে আমাদের অফিসে যোগাযোগ করুন" instead).
- never a list of program / course / event DATES: they change every week and the agent always has the live program
  list. Say what the program is and where its schedule is (the events link in the evidence), not when it runs.
- {general}
- never anything about one guest / person (no name, phone, address, story of a guest); no greeting.
- if the EVIDENCE says nothing useful about this topic, write nothing: {{"ok": false, "missing": "..."}}.

JSON only:
{{"ok": true, "title": "...", "summary": "...", "details": "...", "faq": [{{"q": "...", "a": "..."}}],
  "keywords": "<other words / Banglish spellings guests use, comma separated>", "general_parts": "<which parts are a
  general explanation, not from the evidence; empty if none>", "missing": "<what the evidence does not say>"}}"""

GENERAL_YES = ("a general explanation (what something is, why it helps, how to practise) may come from your own "
               "knowledge — only if it agrees with Quantum Method and our data, and name those parts in general_parts")
GENERAL_NO = "nothing from your own knowledge: every sentence must come from the EVIDENCE"


# ── settings and state ───────────────────────────────────────────────────


def _get(db: Session, key: str) -> dict[str, Any]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    try:
        data = json.loads(row.value) if row and row.value else {}
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def _set(db: Session, key: str, label: str, data: dict[str, Any]) -> None:
    payload = json.dumps(data, ensure_ascii=False, default=str)
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    if row is None:
        db.add(models.AppSetting(key=key, label=label, category="ai", is_secret=False, value=payload, updated_at=bd_now()))
    else:
        row.value = payload
        row.updated_at = bd_now()


def settings(db: Session) -> dict[str, Any]:
    stored = _get(db, SETTINGS_KEY)
    out = {key: stored.get(key, default) for key, default in DEFAULTS.items()}
    out["enabled"] = bool(out["enabled"])
    out["general_knowledge"] = bool(out["general_knowledge"])
    out["build_before_reply"] = bool(out["build_before_reply"])
    out["publish"] = out["publish"] if out["publish"] in ("auto", "review") else "auto"
    for key, limit in TEXT_LIMITS.items():
        out[key] = str(out[key] or "").strip()[:limit]
    for key, low, high in (("max_words", 150, 1500), ("max_per_run", 1, 20)):
        try:
            out[key] = max(low, min(high, int(out[key])))
        except (TypeError, ValueError):
            out[key] = DEFAULTS[key]
    for key in ("role", "character"):
        out[key] = out[key] or DEFAULTS[key]
    return out


def save_settings(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    stored = _get(db, SETTINGS_KEY)
    for key in DEFAULTS:
        if key in data and data[key] is not None:
            stored[key] = data[key]
    _set(db, SETTINGS_KEY, "AI-এর টপিক ডকুমেন্ট: ভূমিকা ও সীমা", stored)
    db.flush()
    return settings(db)


def _state(db: Session) -> dict[str, Any]:
    data = _get(db, STATE_KEY)
    for key, empty in (("tried", {}), ("queue", []), ("log", []), ("asked", [])):
        data.setdefault(key, empty)
    return data


def _save_state(db: Session, state: dict[str, Any]) -> None:
    cutoff = (bd_now() - timedelta(days=90)).isoformat()
    state["tried"] = {k: v for k, v in state["tried"].items() if str(v.get("at", "")) >= cutoff}
    state["queue"] = state["queue"][:MAX_QUEUE]
    state["log"] = state["log"][:100]
    state["asked"] = state["asked"][:MAX_ASKED]
    _set(db, STATE_KEY, "AI-এর টপিক ডকুমেন্ট: অবস্থা", state)


def _lines(text: str) -> list[str]:
    return [x.strip() for x in re.split(r"[\n,;]+", text or "") if x.strip()]


# ── the topic database (permanent sheet) ─────────────────────────────────


def ensure_sheet(db: Session) -> models.KnowledgeSheet:
    sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == SLUG).first()
    if sheet is None:
        sheet = models.KnowledgeSheet(slug=SLUG, name=NAME, category="AI", columns=COLUMNS, enabled=True,
                                      review_days=3650, reviewed_at=bd_now(), description=DESCRIPTION)
        db.add(sheet)
        db.flush()
    else:
        sheet.deleted_at, sheet.enabled, sheet.columns = None, True, COLUMNS
    return sheet


def _live_rows(db: Session, current_only: bool = True) -> list[models.KnowledgeSheetRow]:
    """The topic documents (not deleted); current_only = only the ones in force now (validity window, Step 5) — what
    the guest AI reads. The AI chat's own same-topic check sees every version (current_only=False)."""
    from . import validity

    sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == SLUG,
                                                   models.KnowledgeSheet.deleted_at.is_(None)).first()
    if sheet is None:
        return []
    query = db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id,
                                                      models.KnowledgeSheetRow.deleted_at.is_(None))
    if current_only:
        query = query.filter(validity.clause(models.KnowledgeSheetRow))
    return query.order_by(models.KnowledgeSheetRow.id).all()


def _words(text: str) -> set[str]:
    from . import social_ai

    return {w for w in social_ai._words(text) if len(w) > 1}


def _feats(text: str) -> set[str]:
    """Words with their Banglish / English / Bangla forms (social_ai's word map), no letter pieces."""
    from . import social_ai

    return {f for f in social_ai._features(text) if not f.startswith("#")}


def search(db: Session, text: str, top: int = 2, min_score: float = 0.34) -> list[dict[str, Any]]:
    """The topic documents that fit `text`: each of the guest's words found in the title / other words counts 2, in the
    summary / FAQ 1 (any spelling: "promastery course" finds "প্রো-মাস্টারি কোর্স"), best first."""
    from . import social_ai

    terms = [t for t in social_ai.content_terms(text) if len(t) > 1][:12]
    if not terms:
        return []
    term_feats = [_feats(t) or {t} for t in terms]
    out = []
    for row in _live_rows(db):
        data = row.data or {}
        head = _feats(f"{data.get('title', '')} {data.get('keywords', '')}")
        body = _feats(f"{data.get('summary', '')} {data.get('details', '')} {data.get('faq', '')}")
        got = sum(2 if f & head else 1 if f & body else 0 for f in term_feats)
        score = got / (2 * len(term_feats))
        if score >= min_score and any(f & head for f in term_feats):
            out.append({"row_id": row.id, "data": data, "score": round(score, 3)})
    out.sort(key=lambda r: -r["score"])
    return out[:top]


def removed_by_person(db: Session, topic: str) -> bool:
    """A topic document a person deleted is not written again by the AI."""
    sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == SLUG).first()
    words = _words(topic)
    if sheet is None or not words:
        return False
    for row in db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id,
                                                         models.KnowledgeSheetRow.deleted_at.isnot(None)):
        head = _words(f"{(row.data or {}).get('title', '')} {(row.data or {}).get('keywords', '')}")
        if head and len(words & head) / len(words) >= 0.6:
            return True
    return False


def as_text(data: dict[str, Any], limit: int = 3500) -> str:
    parts = [f"বিষয়: {data.get('title', '')}", data.get("summary") or "", data.get("details") or "", data.get("faq") or ""]
    if data.get("sources"):
        parts.append(f"উৎস: {data['sources']}")
    text = "\n".join(p for p in parts if p)
    return text if len(text) <= limit else text[:limit] + " …"


_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_DATE = re.compile(r"(\d{1,2})(?:\s*(?:থেকে|-|–|to)\s*(\d{1,2}))?\s*(জানুয়ারি|ফেব্রুয়ারি|মার্চ|এপ্রিল|মে|জুন|জুলাই|আগস্ট|"
                   r"সেপ্টেম্বর|অক্টোবর|নভেম্বর|ডিসেম্বর|january|february|march|april|may|june|july|august|september|"
                   r"october|november|december)(?:\s*,?\s*(\d{4}))?", re.I)


def drop_started(text: str, today=None) -> str:
    """A document keeps the dates it was written with — the 11–14 Dec course was still offered on 11 Dec, the day it
    started (real-model run 11 Dec 2026). A line whose every date has passed (or a course that has already started)
    is left out; the agent's live program list says what is still open."""
    from datetime import date as _date

    from . import program_sheet

    today = today or bd_now().date()
    months = {k.lower(): v for k, v in program_sheet._MONTHS.items()} | {"may": 5}
    out = []
    for line in (text or "").split("\n"):
        found = list(_DATE.finditer(line.translate(_BN_DIGITS)))
        if not found:
            out.append(line)
            continue
        still = False
        for m in found:
            month = months.get(m.group(3).lower())
            year = int(m.group(4)) if m.group(4) else today.year
            try:
                start = _date(year, month, int(m.group(1)))
            except (TypeError, ValueError):
                still = True
                break
            one_day = not m.group(2)
            if start > today or (one_day and start == today):
                still = True
                break
        if still:
            out.append(line)
    return "\n".join(out)


def for_agent(data: dict[str, Any], limit: int = 3500) -> str:
    """The document as the guest agent reads it: without the dates that have passed."""
    return drop_started(as_text(data, limit))


def block(db: Session, text: str) -> str:
    """Round 0 of the guest agent: the topic document that fits the question, in full."""
    hits = search(db, text)
    return "\n\n".join(for_agent(h["data"]) for h in hits)


# ── 1. which questions: open unanswered ones not tried yet ───────────────


def pending_questions(db: Session, state: dict[str, Any]) -> list[models.AiUnanswered]:
    from . import ai_learning

    again = (bd_now() - timedelta(days=TRY_AGAIN_DAYS)).isoformat()
    out: list[Any] = []
    for item in state.get("asked") or []:  # from a staff member's test chat: no row in the team's unanswered list
        tried = state["tried"].get(item["norm"])
        if tried and str(tried.get("at", "")) >= str(item.get("at", "")):
            continue
        out.append(SimpleNamespace(id=f"t:{item['norm']}", question=item["q"], norm=item["norm"],
                                   count=int(item.get("count") or 1), status="test"))
    for row in (db.query(models.AiUnanswered).filter(models.AiUnanswered.status == "open")
                .order_by(models.AiUnanswered.last_at.desc()).limit(300)):
        tried = state["tried"].get(row.norm or ai_learning.norm(row.question))
        if tried and (str(tried.get("at", "")) >= again or int(tried.get("count", 0)) >= int(row.count or 1)):
            continue
        out.append(row)
    return out


# ── 2. evidence: our data only, never a guest's personal data ────────────


def evidence(db: Session, queries: list[str], question_rows: list[models.AiUnanswered]) -> str:
    from . import knowledge_builder, site_library, social_ai, social_rag

    parts: list[str] = []
    inbound = []
    for q in question_rows:
        if not isinstance(getattr(q, "id", None), int):
            continue  # a test-chat question / one written before the reply: no inbox log to read
        log = (db.query(models.SocialAiLog).filter(models.SocialAiLog.guest_text == q.question)
               .order_by(models.SocialAiLog.id.desc()).first())
        if log and log.inbound_message_id:
            inbound.append(log.inbound_message_id)
    staff = [social_ai.mask_contacts(s) for s in knowledge_builder.staff_answers(db, inbound)]
    if staff:
        parts.append("STAFF ANSWERED THESE GUESTS:\n" + "\n".join(f"- {s}" for s in staff))
    qa_seen, rows_seen, pages_seen = set(), set(), set()
    qa_lines, row_lines, page_lines = [], [], []
    for query in queries[:5]:
        for hit in social_ai.retrieve(db, query, 3, 0.15):
            if hit["id"] not in qa_seen:
                qa_seen.add(hit["id"])
                qa_lines.append(f"- {hit['question']} → {hit['answer'][:600]}")
        try:
            rows = social_rag.sheet_rows(db, query, 5, 0.15)
        except Exception:  # noqa: BLE001
            rows = []
        for r in rows:
            if r.get("slug") != SLUG and r["row_id"] not in rows_seen:  # never its own documents as proof
                rows_seen.add(r["row_id"])
                row_lines.append(f"- ({r.get('sheet')}) {str(r.get('text'))[:500]}")
        try:
            pages = site_library.search(db, query, 4, 0.25)
        except Exception:  # noqa: BLE001
            pages = []
        for p in pages:
            line = site_library.line(p["data"])
            if line not in pages_seen:
                pages_seen.add(line)
                page_lines.append(f"- {line}")
    if qa_lines:
        parts.append("OUR Q&A:\n" + "\n".join(qa_lines[:10]))
    if row_lines:
        parts.append("OUR SHEETS:\n" + "\n".join(row_lines[:14]))
    if page_lines:
        parts.append("OUR WEBSITE PAGES:\n" + "\n".join(page_lines[:12]))
    return "\n\n".join(parts)


# ── 3. the two model calls ───────────────────────────────────────────────


async def _call(db: Session, system: str, message: str, tokens: int, timeout: int = 60) -> dict[str, Any]:
    from . import social_ai

    try:
        raw = await social_ai._llm(db, system, message, [], {**social_ai.load_config(db), "timeout_seconds": timeout},
                                   max_tokens=tokens, json_mode=True)
    except Exception as exc:  # noqa: BLE001
        logger.warning("topic docs model call failed: %s", type(exc).__name__)
        return {}
    return social_ai._parse_json(raw or "") or {}


def _forbidden_hit(cfg: dict[str, Any], text: str) -> Optional[str]:
    words = _words(text)
    for item in _lines(cfg["forbidden_topics"]):
        item_words = _words(item)
        if item_words and len(item_words & words) >= max(1, (len(item_words) + 1) // 2):
            return item
    return None


def _faq_text(faq: Any) -> str:
    lines = []
    for item in faq if isinstance(faq, list) else []:
        if isinstance(item, dict) and str(item.get("q") or "").strip() and str(item.get("a") or "").strip():
            lines.append(f"প্রশ্ন: {str(item['q']).strip()}\nউত্তর: {str(item['a']).strip()}")
    return "\n\n".join(lines[:15])


# ── 4. publish or review ─────────────────────────────────────────────────


def _publish(db: Session, doc: dict[str, Any], row_id: Optional[int], user: Optional[models.User], reason: str) -> int:
    from . import knowledge_sheets

    sheet = ensure_sheet(db)
    data = {k: doc.get(k, "") for k in ("title", "summary", "details", "faq", "keywords", "sources")}
    row = db.get(models.KnowledgeSheetRow, row_id) if row_id else None
    source = "ai_topics" if user is None else "ui"
    if row is not None and row.deleted_at is None and row.sheet_id == sheet.id:
        knowledge_sheets.update_row(db, sheet, row, data, user, reason, source)
    else:
        row = knowledge_sheets.add_row(db, sheet, data, user, reason, source)
    db.flush()
    return row.id


def _person_edited(row: Optional[models.KnowledgeSheetRow]) -> bool:
    return row is not None and row.updated_by is not None


async def write_one(db: Session, cfg: dict[str, Any], rows: list[models.AiUnanswered], state: dict[str, Any],
                    timeout: int = 60) -> dict[str, Any]:
    """Plan → evidence → document → publish / review, for one question (and the open ones on the same topic)."""
    from . import social_ai

    questions = "\n".join(f"- {social_ai.mask_contacts(r.question)[:300]}" for r in rows[:6])
    allowed = "; ".join(_lines(cfg["allowed_topics"])) or "anything about Quantum Foundation / Quantum Method, its courses, " \
              "meditation, programs, services, books, centres, donation and activities"
    forbidden = "; ".join(_lines(cfg["forbidden_topics"])) or "(none)"
    plan = await _call(db, SYSTEM_PLAN, PLAN.format(role=cfg["role"], allowed=allowed, forbidden=forbidden,
                                                    questions=questions), 500, timeout)
    topic = str(plan.get("topic") or "").strip()[:200]
    result = {"question": rows[0].question[:300], "topic": topic, "at": bd_now().isoformat(timespec="seconds")}
    if not topic:
        return {**result, "outcome": "failed", "why": "AI বিষয় বুঝতে পারেনি"}
    hit = _forbidden_hit(cfg, f"{topic} {rows[0].question}")
    if not plan.get("in_scope", False) or hit:
        return {**result, "outcome": "out_of_scope", "why": (f"নিষেধ: {hit}" if hit else str(plan.get("why") or "ভূমিকার বাইরে"))[:200]}
    queries = [str(q).strip()[:120] for q in (plan.get("queries") or []) if str(q).strip()][:5] or [topic]
    queries = list(dict.fromkeys([topic, rows[0].question[:200], *queries]))
    proof = evidence(db, queries, rows)
    if not proof.strip():
        return {**result, "outcome": "no_data", "why": "আমাদের তথ্যে এই বিষয়ে কিছু পাওয়া যায়নি"}
    if removed_by_person(db, topic):
        return {**result, "outcome": "out_of_scope", "why": "এই বিষয়ের ডকুমেন্ট একজন মানুষ সরিয়ে দিয়েছেন — AI আবার লেখে না"}
    existing = search(db, topic, top=1, min_score=0.5)
    old_row = db.get(models.KnowledgeSheetRow, existing[0]["row_id"]) if existing else None
    old = (f"\nOUR CURRENT DOCUMENT ON THIS TOPIC (improve it, keep what is right):\n{as_text(existing[0]['data'], 3000)}\n"
           if existing else "")
    doc = await _call(db, SYSTEM_WRITE, WRITE.format(
        role=cfg["role"], character=cfg["character"], forbidden=forbidden, topic=topic, questions=questions,
        existing=old, evidence=proof[:12000], max_words=cfg["max_words"],
        general=GENERAL_YES if cfg["general_knowledge"] else GENERAL_NO), 2500, timeout)
    if not doc.get("ok") or not str(doc.get("details") or doc.get("summary") or "").strip():
        return {**result, "outcome": "no_data", "why": str(doc.get("missing") or "তথ্য যথেষ্ট নয়")[:200]}
    sources = sorted({label for key, label in (("STAFF ANSWERED", "স্টাফের উত্তর"), ("OUR Q&A", "প্রশ্নোত্তর"),
                                               ("OUR SHEETS", "শিট"), ("OUR WEBSITE", "ওয়েবসাইট")) if key in proof})
    links = re.findall(r"https?://[^\s)\]]+", proof)
    entry = {"title": str(doc.get("title") or topic).strip()[:200],
             "summary": social_ai.mask_contacts(str(doc.get("summary") or "").strip())[:1500],
             "details": str(doc.get("details") or "").strip()[:8000],
             "faq": _faq_text(doc.get("faq")),
             "keywords": str(doc.get("keywords") or "").strip()[:500],
             "sources": ", ".join(sources) + (" · " + " ".join(dict.fromkeys(links[:4])) if links else "")}
    body = "\n".join([entry["summary"], entry["details"], entry["faq"]])
    unverified = social_ai.ungrounded_facts(body, proof + "\n" + (as_text(existing[0]["data"], 10000) if existing else ""))
    why_review = ""
    if unverified:
        why_review = "প্রমাণে নেই এমন সংখ্যা / লিংক: " + ", ".join(unverified[:6])
    elif cfg["publish"] == "review":
        why_review = "সেটিং: অনুমোদনের পর প্রকাশ"
    elif _person_edited(old_row):
        why_review = "এই ডকুমেন্ট একজন মানুষ সম্পাদনা করেছেন — AI নিজে বদলায় না"
    meta = {"general_parts": str(doc.get("general_parts") or "").strip()[:300],
            "missing": str(doc.get("missing") or "").strip()[:300], "questions": [r.question[:300] for r in rows[:6]],
            "unanswered_ids": [r.id for r in rows if isinstance(r.id, int)]}
    if why_review:
        state["queue"].insert(0, {"key": f"{bd_now().strftime('%Y%m%d%H%M%S')}-{rows[0].id}", "doc": entry,
                                  "row_id": old_row.id if old_row else None, "why": why_review, "unverified": unverified,
                                  "at": result["at"], **meta})
        return {**result, "outcome": "review", "why": why_review}
    row_id = _publish(db, entry, old_row.id if old_row else None, None,
                      f"AI: অতিথিদের প্রশ্ন — {rows[0].question[:120]}")
    _close(db, rows, None)
    return {**result, "outcome": "updated" if old_row else "published", "row_id": row_id, "why": meta["general_parts"]
            and f"সাধারণ ব্যাখ্যা: {meta['general_parts']}"}


def _close(db: Session, rows: list[models.AiUnanswered], user: Optional[models.User]) -> None:
    for r in rows:
        if r.status == "open":  # a test-chat question ("test") has no row to close
            r.status, r.reason = "answered", "topic_doc"
            r.answered_by, r.answered_at = user.id if user else None, bd_now()


async def run(db: Session) -> dict[str, Any]:
    from . import ai_learning, social_ai

    cfg = settings(db)
    out = {"tried": 0, "published": 0, "updated": 0, "review": 0, "no_data": 0, "out_of_scope": 0, "failed": 0}
    if not social_ai.llm_status(db)["configured"]:
        return {**out, "error": "AI মডেল সেট করা নেই"}
    state = _state(db)
    todo = pending_questions(db, state)
    done: set[int] = set()
    for row in todo:
        if out["tried"] >= cfg["max_per_run"]:
            break
        if row.id in done:
            continue
        words = _words(row.question)
        same = [row] + [r for r in todo if r.id != row.id and r.id not in done
                        and len(words & _words(r.question)) >= max(2, len(words) // 2)][:5]
        done.update(r.id for r in same)
        out["tried"] += 1
        result = await write_one(db, cfg, same, state)
        out[result["outcome"]] = out.get(result["outcome"], 0) + 1
        for r in same:
            state["tried"][r.norm or ai_learning.norm(r.question)] = {"at": result["at"], "count": int(r.count or 1),
                                                                    "outcome": result["outcome"]}
        tried_now = {r.norm for r in same if getattr(r, "status", "") == "test"}
        state["asked"] = [a for a in state["asked"] if a["norm"] not in tried_now]
        state["log"].insert(0, result)
        db.flush()
    state["last_run"] = bd_now().isoformat(timespec="seconds")
    state["last_result"] = out
    _save_state(db, state)
    db.commit()
    return out


def _one_writer():
    """PostgreSQL: a session advisory lock on a connection of its own (None = another worker is writing).
    SQLite (tests): always the only one."""
    from .database import engine
    from sqlalchemy import text as sql_text

    if engine.dialect.name != "postgresql":
        return SimpleNamespace(close=lambda: None)
    conn = engine.connect()
    if not conn.execute(sql_text("SELECT pg_try_advisory_lock(:k)"), {"k": _LOCK}).scalar():
        conn.close()
        return None
    conn.commit()

    def close() -> None:
        try:
            conn.execute(sql_text("SELECT pg_advisory_unlock(:k)"), {"k": _LOCK})
            conn.commit()
        finally:
            conn.close()

    return SimpleNamespace(close=close)


def _work(only_if_pending: bool) -> None:
    from .database import SessionLocal

    lock = _one_writer()
    if lock is None:
        return
    try:
        with SessionLocal() as db:
            if only_if_pending and (not settings(db)["enabled"] or not pending_questions(db, _state(db))):
                return
            asyncio.run(run(db))
    except Exception:  # noqa: BLE001
        logger.exception("topic docs run")
    finally:
        lock.close()


def run_in_background(delay: float = 0, only_if_pending: bool = False) -> bool:
    if _running.is_set():
        return False
    _running.set()

    def work() -> None:
        try:
            if delay:
                import time
                time.sleep(delay)
            _work(only_if_pending)
        finally:
            _running.clear()

    threading.Thread(target=work, daemon=True, name="topic-docs").start()
    return True


def can_kick() -> bool:
    """Only on the real server (PostgreSQL): tests on SQLite call `run` themselves."""
    from .database import engine

    return engine.dialect.name == "postgresql"


def kick(db: Session) -> bool:
    """The agent could not answer a question: write its topic document now (in the background, after the reply), so the
    next guest who asks already gets it — not 15 minutes later."""
    try:
        if not can_kick() or not settings(db)["enabled"]:
            return False
        return run_in_background(delay=KICK_DELAY, only_if_pending=True)
    except Exception:  # noqa: BLE001 - never in the way of a guest's reply
        logger.exception("topic docs kick")
        return False


BUILD_TIMEOUT = 20  # seconds per model call when the guest is waiting (2 calls)


def wants_now(db: Session, text: str, before_reply: bool = True) -> bool:
    """Write a topic document now? Switched on (and "before the reply" on, unless it is the search after a failed final
    check), a model, a real question, not tried lately."""
    from . import ai_learning, social_ai

    cfg = settings(db)
    if not cfg["enabled"] or (before_reply and not cfg["build_before_reply"]) or not social_ai.llm_status(db)["configured"]:
        return False
    if not ai_learning.worth_keeping(text) or not social_ai.looks_like_question(text):
        return False
    tried = _state(db)["tried"].get(ai_learning.norm(text))
    again = (bd_now() - timedelta(days=TRY_AGAIN_DAYS)).isoformat()
    return not (tried and str(tried.get("at", "")) >= again)


async def build_now(db: Session, text: str) -> dict[str, Any]:
    """The guest asked about a topic with no document: look at our data (website library, sheets, Q&A) and write the
    document NOW, before the reply (the user's request 11 Dec 2026). Returns {"doc": full text or "", "outcome", "why"}.
    The same rules as the background writer: facts only from our data; unverified numbers / links → review (not used)."""
    from . import ai_learning

    key = ai_learning.norm(text)
    item = SimpleNamespace(id=f"n:{key}", question=text[:600], norm=key, count=1, status="now")
    # PostgreSQL: written in a session of its own, committed at once. In the guest's session the shared state row
    # stayed locked until that guest's whole reply was done, so a second guest asking about an unknown topic at the
    # same time waited 30 s and then crashed (statement timeout; seen in a real-model run 11 Dec 2026). SQLite (the
    # tests) allows one writer at a time: the guest's own session is used there.
    from .database import SessionLocal

    own = db.get_bind().dialect.name != "sqlite"
    work = SessionLocal() if own else db
    try:
        cfg = settings(work)
        state = _state(work)
        try:
            result = await write_one(work, cfg, [item], state, timeout=BUILD_TIMEOUT)
        except Exception:  # noqa: BLE001 - never in the way of the guest's reply
            logger.exception("topic docs build before reply")
            if own:
                work.rollback()
                state = _state(work)
            result = {"question": text[:300], "topic": "", "at": bd_now().isoformat(timespec="seconds"),
                      "outcome": "failed", "why": "ত্রুটি"}
        state["tried"][key] = {"at": result["at"], "count": 1, "outcome": result["outcome"]}
        state["log"].insert(0, {**result, "when": "উত্তরের আগে"})
        _save_state(work, state)
        if own:
            work.commit()
        else:
            work.flush()
        doc = ""
        if result["outcome"] in ("published", "updated") and result.get("row_id"):
            row = work.get(models.KnowledgeSheetRow, result["row_id"])
            doc = for_agent(row.data or {}) if row is not None else ""
        return {"doc": doc, "outcome": result["outcome"], "why": result.get("why") or ""}
    except Exception:  # noqa: BLE001 - a lock / database error here never breaks the guest's reply
        logger.exception("topic docs build before reply (saving)")
        if own:
            work.rollback()
        return {"doc": "", "outcome": "failed", "why": "ত্রুটি"}
    finally:
        if own:
            work.close()


def note_test(db: Session, question: str) -> None:
    """A question from a staff member's TEST chat the agent could not answer: not a guest, so it stays out of the
    team's unanswered list — but the topic writer still writes about it (the staff member is testing exactly this)."""
    from . import ai_learning

    key = ai_learning.norm(question)
    if not key:
        return
    from .database import SessionLocal

    own = db.get_bind().dialect.name != "sqlite"  # PostgreSQL: own short transaction (see build_now: the row lock)
    work = SessionLocal() if own else db
    try:
        state = _state(work)
        old = next((a for a in state["asked"] if a["norm"] == key), None)
        if old:
            state["asked"].remove(old)
        state["asked"].insert(0, {"q": question[:600], "norm": key, "count": int(old["count"]) + 1 if old else 1,
                                  "at": bd_now().isoformat(timespec="seconds")})
        _save_state(work, state)
        if own:
            work.commit()
    except Exception:  # noqa: BLE001 - a test chat's note never breaks the reply
        logger.exception("topic docs: test question not noted")
        if own:
            work.rollback()
    finally:
        if own:
            work.close()


def running() -> bool:
    return _running.is_set()


def scheduled() -> None:
    """Every 15 minutes while switched on: new unanswered questions get their topic document soon after."""
    from .database import SessionLocal

    if _running.is_set():
        return
    _running.set()
    try:
        _work(only_if_pending=True)
    finally:
        _running.clear()


# ── 5. the page: documents, review queue, what was tried ─────────────────


def overview(db: Session) -> dict[str, Any]:
    state = _state(db)
    docs = []
    for row in reversed(_live_rows(db)):
        docs.append({"row_id": row.id, **{k: (row.data or {}).get(k, "") for k in ("title", "summary", "details", "faq", "keywords", "sources")},
                     "by_person": _person_edited(row), "version": row.version,
                     "updated_at": (row.updated_at or row.created_at).isoformat() if (row.updated_at or row.created_at) else None})
    sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == SLUG).first()
    return {"settings": settings(db), "running": running(), "sheet_id": sheet.id if sheet else None, "docs": docs,
            "queue": state["queue"], "log": state["log"][:40], "last_run": state.get("last_run"),
            "last_result": state.get("last_result") or {}}


def decide(db: Session, key: str, user: models.User, approve: bool, edits: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    from fastapi import HTTPException

    state = _state(db)
    item = next((i for i in state["queue"] if i.get("key") == key), None)
    if item is None:
        raise HTTPException(status_code=404, detail="এই ডকুমেন্টটি আর অপেক্ষায় নেই")
    state["queue"] = [i for i in state["queue"] if i.get("key") != key]
    doc = {**item["doc"], **{k: str(v).strip() for k, v in (edits or {}).items()
                              if k in ("title", "summary", "details", "faq", "keywords") and v is not None}}
    result = {"key": key, "approved": approve}
    if approve:
        if not doc.get("title") or not (doc.get("details") or doc.get("summary")):
            raise HTTPException(status_code=400, detail="বিষয় ও বিস্তারিত খালি রাখা যাবে না")
        result["row_id"] = _publish(db, doc, item.get("row_id"), user, "AI-এর টপিক ডকুমেন্ট অনুমোদন")
        rows = db.query(models.AiUnanswered).filter(models.AiUnanswered.id.in_(item.get("unanswered_ids") or [-1])).all()
        _close(db, rows, user)
    state["log"].insert(0, {"question": (item.get("questions") or [""])[0], "topic": doc.get("title", ""),
                            "outcome": "approved" if approve else "rejected", "by": user.id,
                            "at": bd_now().isoformat(timespec="seconds")})
    _save_state(db, state)
    db.flush()
    return result


def edit_doc(db: Session, row_id: int, user: models.User, data: dict[str, Any]) -> None:
    from fastapi import HTTPException

    from . import knowledge_sheets

    sheet = ensure_sheet(db)
    row = db.get(models.KnowledgeSheetRow, row_id)
    if row is None or row.sheet_id != sheet.id or row.deleted_at is not None:
        raise HTTPException(status_code=404, detail="ডকুমেন্ট পাওয়া যায়নি")
    clean = {k: str(v).strip() for k, v in data.items() if k in ("title", "summary", "details", "faq", "keywords") and v is not None}
    try:
        knowledge_sheets.update_row(db, sheet, row, clean, user, "টপিক ডকুমেন্ট সম্পাদনা")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def delete_doc(db: Session, row_id: int, user: models.User) -> None:
    """Soft delete (can be restored from the sheet page); the audit keeps who and when."""
    from fastapi import HTTPException

    from . import knowledge_sheets

    sheet = ensure_sheet(db)
    row = db.get(models.KnowledgeSheetRow, row_id)
    if row is None or row.sheet_id != sheet.id:
        raise HTTPException(status_code=404, detail="ডকুমেন্ট পাওয়া যায়নি")
    knowledge_sheets.set_row_deleted(db, row, user, True, "টপিক ডকুমেন্ট সরানো")
