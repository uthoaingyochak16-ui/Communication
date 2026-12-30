"""What our knowledge base holds, for the guest agent (guest_agent.py) — like Claude Code listing a folder before it
opens a file.

* `prompt_block` — the KNOWLEDGE MAP in the agent's prompt: every table (name + description + columns), every file
  (title) and the question-answer topics (categories). A topic added today is on the map at once, so the agent can
  open it even when the guest's words are not the words in the data ("থাকার ব্যবস্থা" → the file "হোস্টেল নিয়ম").
* `open_table` / `open_file` — the agent's tools: the rows of one table / the text of one file (the part that fits
  the question when it is long).

Reads only: tables follow the access board (`ai_access.sheet_allowed`), internal / disabled / deleted tables and
disabled / deleted files are never shown. No table of its own (nothing to migrate).
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import models

MAX_TABLES = 80  # the 32 website-tab sheets (14 Dec 2026) are listed on one line, see prompt_block
TAB_PREFIX = "qf_tab_"
MAX_FILES = 40
MAX_TOPICS = 30
OPEN_CHARS = 3400


def _tables(db: Session, access: dict[str, bool]) -> list[models.KnowledgeSheet]:
    from . import ai_access

    rows = (db.query(models.KnowledgeSheet)
            .filter(models.KnowledgeSheet.enabled.is_(True), models.KnowledgeSheet.deleted_at.is_(None),
                    models.KnowledgeSheet.visibility != "internal")
            .order_by(models.KnowledgeSheet.id).all())
    return [s for s in rows if ai_access.sheet_allowed(access, s.slug or "")]


def _files(db: Session):
    return (db.query(models.SocialKnowledgeFile)
            .filter(models.SocialKnowledgeFile.enabled.is_(True), models.SocialKnowledgeFile.deleted_at.is_(None))
            .order_by(models.SocialKnowledgeFile.id.desc()))


def _labels(sheet: models.KnowledgeSheet) -> list[str]:
    return [str(c.get("label") or c.get("key") or "") for c in (sheet.columns or []) if isinstance(c, dict)]


def prompt_block(db: Session, access: dict[str, bool]) -> str:
    lines: list[str] = []
    tables = _tables(db, access)[:MAX_TABLES]
    if tables:
        counts = dict(db.query(models.KnowledgeSheetRow.sheet_id, func.count(models.KnowledgeSheetRow.id))
                      .filter(models.KnowledgeSheetRow.deleted_at.is_(None),
                              models.KnowledgeSheetRow.sheet_id.in_([t.id for t in tables]))
                      .group_by(models.KnowledgeSheetRow.sheet_id).all())
        lines.append("TABLES — open_table {\"name\"}:")
        # the team's website sections (builtin_data.TAB_SHEETS): same columns, so one short line, not 32 long ones
        tabs = [t for t in tables if (t.slug or "").startswith(TAB_PREFIX)]
        if tabs:
            lines.append("- WEBSITE SECTIONS (one table per section of our websites; columns: "
                         f"{', '.join(_labels(tabs[0]))}; ধরন = what the link opens: লেখা / ভিডিও / অডিও / বই …; "
                         "read_page a row's link for the item's whole text): "
                         + ", ".join(f"{t.slug} {t.name} ({counts.get(t.id, 0)})" for t in tabs))
        for t in tables:
            if t in tabs:
                continue
            about = (t.description or "").strip().replace("\n", " ")[:140]
            lines.append(f"- {t.slug}: {t.name}" + (f" — {about}" if about else "")
                         + f" ({counts.get(t.id, 0)} rows; columns: {', '.join(_labels(t))[:160]})")
    if access.get("qa"):
        files = _files(db).limit(MAX_FILES).all()
        if files:
            lines.append("FILES — open_file {\"id\"}:")
            lines += [f"- {f.id}: {(f.title or f.filename)[:120]}" + (f" [{f.category}]" if f.category else "") for f in files]
        topics = _topics(db)
        if topics:
            lines.append("QUESTION-ANSWER TOPICS — open_topic {\"name\"}: " + ", ".join(f"{c} ({n})" for c, n in topics))
    if access.get("variables"):
        variables = _variables(db)
        if variables:  # Step 5b: current values (price, seats, offer end …) are data too — open_variable
            total = len(variables)
            lines.append("VARIABLES (current values) — open_variable {\"key\"} or {\"words\"}: "
                         + ", ".join(f"{v.key} ({(v.label or '')[:40]})" for v in variables[:MAX_VARIABLES])
                         + (f" … ({total} in all — open_variable with words finds any)" if total > MAX_VARIABLES else ""))
    if not lines:
        return ""
    return ("KNOWLEDGE MAP — everything our data holds. When search does not find the answer, open the table / file "
            "whose name or description fits the guest's need (the guest's words may differ from ours):\n" + "\n".join(lines))


MAX_VARIABLES = 40


def _variables(db: Session) -> list[models.KnowledgeVariable]:
    return (db.query(models.KnowledgeVariable).filter(models.KnowledgeVariable.deleted_at.is_(None),
                                                      models.KnowledgeVariable.visibility != "internal")
            .order_by(models.KnowledgeVariable.updated_at.desc()).limit(2000).all())


def entries(db: Session, access: dict[str, bool]) -> list[dict[str, str]]:
    """Every table and file on the map: [{"kind", "key", "label"}] (for the "which one could hold it?" pick)."""
    out = [{"kind": "table", "key": t.slug, "label": f"{t.name} — {(t.description or '')[:120]}".strip(" —")}
           for t in _tables(db, access)[:MAX_TABLES]]
    if access.get("qa"):
        out += [{"kind": "file", "key": str(f.id), "label": (f.title or f.filename)[:120]} for f in _files(db).limit(MAX_FILES)]
        out += [{"kind": "topic", "key": c, "label": f"question-answers about: {c} ({n})"} for c, n in _topics(db)]
    if access.get("variables"):
        out += [{"kind": "variable", "key": v.key, "label": f"current value: {(v.label or v.key)[:100]}"}
                for v in _variables(db)[:200]]
    return out


def _topics(db: Session) -> list[tuple[str, int]]:
    return [(c, n) for c, n in (db.query(models.SocialQA.category, func.count(models.SocialQA.id))
                                .filter(models.SocialQA.enabled.is_(True), models.SocialQA.deleted_at.is_(None),
                                        models.SocialQA.status == "active", models.SocialQA.category != "")
                                .group_by(models.SocialQA.category).order_by(func.count(models.SocialQA.id).desc())
                                .limit(MAX_TOPICS).all()) if c]


def open_topic(db: Session, access: dict[str, bool], name: str, query: str = "") -> str:
    """The question-answers of one topic (category) — the ones that fit the query first when there are many."""
    from . import agent_sources

    if not access.get("qa"):
        return "no access to the question-answers"
    rows = (db.query(models.SocialQA)
            .filter(models.SocialQA.category == (name or "").strip(), models.SocialQA.enabled.is_(True),
                    models.SocialQA.deleted_at.is_(None), models.SocialQA.status == "active")
            .order_by(models.SocialQA.id.desc()).limit(300).all())
    if not rows:
        return f"no topic '{name}' — pick one from the KNOWLEDGE MAP"
    text = "\n\n".join(f"Q: {r.question}\nA: {r.answer}" for r in rows)
    head = f"TOPIC {name} ({len(rows)} question-answers)\n"
    if len(text) > OPEN_CHARS:
        return head + agent_sources.relevant_part(text, query or name, OPEN_CHARS)
    return head + text


async def pick(db: Session, text: str, topic: str, items: list[dict[str, str]]) -> list[dict[str, str]]:
    """A small, separate model call: which tables / files could hold the answer to the guest's question, by meaning.
    The agent alone often says "not found" without opening the map (real-model test 11 Dec 2026)."""
    import json
    import re

    from . import social_ai

    if not items:
        return []
    listing = "\n".join(f"{i + 1}. [{e['kind']}] {e['label']}" for i, e in enumerate(items))
    message = (f"GUEST QUESTION: {text[:400]}\n" + (f"CHAT TOPIC: {topic[:300]}\n" if topic else "")
               + f"\nOUR TABLES AND FILES:\n{listing}\n\nWhich of them could hold the answer, by MEANING (the guest's "
               "words may differ: 'থাকার ব্যবস্থা' = hostel, 'gari rakhar jayga' = parking, 'bachcha' = children / kids)? "
               'Reply ONLY JSON: {"pick": [numbers, at most 3, best first]} — [] when none fits.')
    try:
        raw = await social_ai._llm(db, "You choose where to look in a knowledge base. Reply with JSON only.", message, [],
                                   social_ai.load_config(db), max_tokens=60, json_mode=True)
    except Exception:  # noqa: BLE001 - no pick: the agent's own answer stands
        return []
    m = re.search(r"\{.*\}", raw or "", re.S)
    try:
        nums = json.loads(m.group(0)).get("pick") if m else []
    except ValueError:
        nums = re.findall(r"\d+", raw or "")
    out = []
    for n in nums or []:
        try:
            i = int(n) - 1
        except (TypeError, ValueError):
            continue
        if 0 <= i < len(items) and items[i] not in out:
            out.append(items[i])
    return out[:3]


def _find_table(db: Session, access: dict[str, bool], name: str):
    key = (name or "").strip().lower()
    if not key:
        return None
    tables = _tables(db, access)
    for t in tables:
        if key in ((t.slug or "").lower(), (t.name or "").strip().lower()):
            return t
    return next((t for t in tables if key in (t.name or "").lower() or key in (t.slug or "").lower()), None)


BIG_TABLE = 400


def _cut_lines(lines: list[str]) -> str:
    text = "\n".join(f"- {t}" for t in lines)
    return text if len(text) <= OPEN_CHARS else text[:OPEN_CHARS] + " …"


def open_table(db: Session, access: dict[str, bool], name: str, query: str = "") -> str:
    from . import agent_sources, site_library, social_rag, validity

    sheet = _find_table(db, access, name)
    if sheet is None:
        return f"no table '{name}' (or no access) — pick a name from the KNOWLEDGE MAP"
    from . import social_ai, topic_docs

    # a place in Banglish / misspelt ("Shylet") is searched in Bangla too: the rows are in Bangla (real-model run
    # 11 Dec 2026: "Shylet" opened the contacts table and got Dhaka rows — "no branch in Sylhet")
    district = social_ai.find_district(query) if query else None
    if district and district not in query:
        query = f"{query} {district}"

    if sheet.slug == topic_docs.SLUG:  # long documents: the ones that fit the question, in full
        hits = topic_docs.search(db, query or name, top=2, min_score=0.2)
        if hits:
            return f"TABLE {sheet.name} — the documents that fit '{query}':\n\n" + "\n\n".join(topic_docs.for_agent(h["data"]) for h in hits)
    if sheet.slug == site_library.SLUG:  # 25,000 rows: only the ones that fit the question
        hits = site_library.search(db, query or name, top_k=12, min_score=0.1)
        if not hits:
            return (f"TABLE {sheet.name}: nothing fits '{query}' — try other words (Bangla), or the website "
                    f"{site_library.PUBLIC_PAGE}")
        return (f"TABLE {sheet.name} — the {len(hits)} items that best fit '{query}' (give the link):\n"
                + "\n".join(f"- {site_library.line(h['data'])}" for h in hits))
    big = (db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id,
                                                      models.KnowledgeSheetRow.deleted_at.is_(None)).count() > BIG_TABLE)
    if big and query:  # a big table: the rows with the question's words, not the first few hundred
        from . import knowledge_sheets, meili

        # ranked by Meilisearch inside this table first (typos, word order), then every word as written
        ranked = meili.hits(query, "row", 15, sheets=[sheet.slug]) if meili.configured() else []
        if ranked:
            got = {r.id: r for r in db.query(models.KnowledgeSheetRow).filter(
                models.KnowledgeSheetRow.id.in_([h["id"] for h in ranked]), models.KnowledgeSheetRow.sheet_id == sheet.id,
                models.KnowledgeSheetRow.deleted_at.is_(None), validity.clause(models.KnowledgeSheetRow)).all()}
            lines = [t for t in (social_rag._row_text(sheet, got[h["id"]].data) for h in ranked if h["id"] in got) if t]
            if lines:
                return f"TABLE {sheet.name} (the rows that best fit '{query}')\n" + _cut_lines(lines)

        found = [r for r in knowledge_sheets.query(db, sheet, query, limit=40) if validity.is_current(r)]
        if found:
            lines = [t for t in (social_rag._row_text(sheet, r.data) for r in found) if t]
            return f"TABLE {sheet.name} (rows with '{query}')\n" + _cut_lines(lines)
    rows = (db.query(models.KnowledgeSheetRow)
            .filter(models.KnowledgeSheetRow.sheet_id == sheet.id, models.KnowledgeSheetRow.deleted_at.is_(None),
                    validity.clause(models.KnowledgeSheetRow))  # only rows in force now (Step 5)
            .order_by(models.KnowledgeSheetRow.position, models.KnowledgeSheetRow.id).all())
    from . import program_sheet

    if sheet.slug == program_sheet.SLUG:  # a program already running is never offered (is_open)
        rows = [r for r in rows if program_sheet.is_open(r.data or {})]
    lines = [t for t in (social_rag._row_text(sheet, r.data) for r in rows) if t]
    head = f"TABLE {sheet.name} ({len(lines)} rows)\n"
    if not lines:
        return head + "(empty)"
    local = [t for t in lines if district and district in t]
    if local:  # the guest named a place: that place's rows, not the first rows of the table
        return (f"TABLE {sheet.name} — the {len(local)} rows for {district}\n"
                + _cut_lines(local))
    text = "\n".join(f"- {t}" for t in lines)
    if len(text) > OPEN_CHARS and query:
        return head + "(the rows that fit the question)\n" + agent_sources.relevant_part(text, query, OPEN_CHARS)
    return head + (text if len(text) <= OPEN_CHARS else text[:OPEN_CHARS] + " … (more rows: open again with a query)")


def open_file(db: Session, access: dict[str, bool], file_id: Any, query: str = "") -> str:
    from . import agent_sources

    if not access.get("qa"):
        return "no access to the knowledge files"
    try:
        fid = int(file_id)
    except (TypeError, ValueError):
        return "give the file's id from the KNOWLEDGE MAP"
    f = _files(db).filter(models.SocialKnowledgeFile.id == fid).first()
    if f is None:
        return f"no file {fid} — pick an id from the KNOWLEDGE MAP"
    text = (f.text or "").strip()
    head = f"FILE {f.title or f.filename}\n"
    if not text:
        return head + "(no text could be read from this file)"
    if len(text) > OPEN_CHARS:
        return head + agent_sources.relevant_part(text, query or f.title or "", OPEN_CHARS)
    return head + text
