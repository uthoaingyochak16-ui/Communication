"""Extra retrieval for the inbox AI (social_ai.respond), on top of the Q&A search in social_ai.retrieve.

* Knowledge SHEETS (knowledge_sheets / knowledge_sheet_rows): every row of an enabled sheet is a small document
  ("sheet name — column: value; column: value"); the rows that match the guest's question go to the model as
  SHEET DATA, so tables (fees per course, branch addresses, batch dates...) answer questions directly.
* Follow-up questions: "koto?", "oita kobe?" carry no subject of their own, so the guest's previous messages are
  searched together with the new one when the new one alone finds little.

Same lexical scoring as the Q&A search (social_ai._features: words, Bangla stems, Banglish synonyms, character
trigrams, IDF over the rows), so no extra service or model is needed.
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import models, validity

_cache: dict[str, Any] = {"key": None, "data": None}
MAX_ROWS = 20000
TAB_LIKE = "qf_tab_%"  # builtin_data.TAB_SHEETS: kept out of the in-process indexes (Meilisearch searches them)


_PROGRAMS = "programs"  # program_sheet.SLUG


def _open(data: dict) -> bool:
    from . import program_sheet

    return program_sheet.is_open(data)


def _row_text(sheet: models.KnowledgeSheet, data: dict) -> str:
    labels = {c.get("key"): c.get("label") or c.get("key") for c in (sheet.columns or []) if isinstance(c, dict)}
    parts = [f"{labels.get(k, k)}: {v}" for k, v in (data or {}).items() if v not in (None, "", [])]
    return "; ".join(parts)


def video_authority(data: Any) -> float:
    from . import video_library

    return video_library.authority(data or {})


def _index(db: Session) -> dict[str, Any] | None:
    from . import social_ai

    live = (db.query(models.KnowledgeSheetRow)
            .join(models.KnowledgeSheet, models.KnowledgeSheet.id == models.KnowledgeSheetRow.sheet_id)
            .filter(models.KnowledgeSheet.enabled.is_(True), models.KnowledgeSheet.deleted_at.is_(None),
                    models.KnowledgeSheet.visibility != "internal", models.KnowledgeSheetRow.deleted_at.is_(None),
                    # the website library (25,000 rows) has its own search: site_library.search
                    models.KnowledgeSheet.slug != "qf_content",
                    # the team's 32 website-tab sheets (26,000 rows, builtin_data.TAB_SHEETS): searched by Meilisearch
                    # (with_meili) — in this index they cost ~600 MB and a minute of CPU per worker (measured 14 Dec 2026)
                    ~models.KnowledgeSheet.slug.like(TAB_LIKE)))
    key = tuple(str(x) for x in live.with_entities(
        func.count(models.KnowledgeSheetRow.id), func.max(models.KnowledgeSheetRow.updated_at),
        func.max(models.KnowledgeSheet.updated_at)).one())
    if _cache["key"] == key:
        return _cache["data"]
    rows = live.with_entities(models.KnowledgeSheetRow, models.KnowledgeSheet).limit(MAX_ROWS).all()
    if not rows:
        _cache.update(key=key, data=None)
        return None
    docs = []
    for row, sheet in rows:
        text = _row_text(sheet, row.data)
        if not text:
            continue
        head = social_ai._features(f"{sheet.name} {sheet.description or ''}")
        feats: Counter = Counter()
        # a link column is an address, not meaning: its words (https, file names …) would drown the row's own words
        # (14 Dec 2026: the sleep meditation lost "ঘুমের মেডিটেশন" to rows with shorter links)
        urls = {c.get("key") for c in (sheet.columns or []) if isinstance(c, dict) and c.get("type") == "url"}
        meaning = _row_text(sheet, {k: v for k, v in (row.data or {}).items() if k not in urls}) if urls else text
        for f, w in social_ai._features(meaning).items():
            feats[f] += w * 1.5  # the row's own values say most about it
        for f, w in head.items():
            feats[f] += w * 0.5
        docs.append({"sheet": sheet.name, "slug": sheet.slug, "sheet_id": sheet.id, "row_id": row.id, "text": text, "feats": feats,
                     "program": dict(row.data or {}) if sheet.slug == _PROGRAMS else None,
                     # a video row (video_library): newer / more viewed first among rows matching almost equally
                     "authority": video_authority(row.data) if "views" in (row.data or {}) else 0.0})
    df: Counter = Counter()
    for d in docs:
        df.update(d["feats"].keys())
    total = len(docs)
    idf = {f: math.log((total + 1) / (c + 0.5)) + 1.0 for f, c in df.items()}
    for d in docs:
        d["norm"] = social_ai._norm(d["feats"], idf)
    data = {"idf": idf, "docs": docs}
    _cache.update(key=key, data=data)
    return data


def sheet_rows(db: Session, query: str, top_k: int = 8, min_score: float = 0.12) -> list[dict[str, Any]]:
    """The sheet rows that best match `query`: [{sheet, row_id, text, score}], best first."""
    from . import social_ai

    q = social_ai._features(query)
    if not q:
        return []
    index = _index(db)
    if not index:
        return []
    idf = index["idf"]
    qn = social_ai._norm(q, idf)
    if not qn:
        return []
    scored = []
    for d in index["docs"]:
        if not d["norm"] or (d.get("program") is not None and not _open(d["program"])):
            continue  # a program already running is never offered (program_sheet.is_open)
        score = social_ai._dot(q, d["feats"], idf) / (qn * d["norm"])
        if score >= min_score:
            score *= 1 + d.get("authority", 0.0)  # at most +8 %: a tie-break, never a weak match over a strong one
            scored.append({"sheet": d["sheet"], "slug": d["slug"], "sheet_id": d["sheet_id"], "row_id": d["row_id"], "text": d["text"],
                           "score": round(score, 3)})
    scored.sort(key=lambda r: -r["score"])
    # only rows in force now (validity window, Step 5): exact, also within the cached index's lifetime
    keep = validity.keep_current(db, models.KnowledgeSheetRow, [r["row_id"] for r in scored[:top_k * 4]])
    return [r for r in scored if r["row_id"] in keep][:top_k]


def sheet_block(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return ""
    return ("SHEET DATA (rows from our tables that match the question; facts here are confirmed):\n"
            + "\n".join(f"- [{r['sheet']}] {r['text'][:600]}" for r in rows))


def context_query(text: str, earlier_guest_messages: list[str]) -> str:
    """The new message plus the guest's previous messages (newest last), for questions that lean on them."""
    earlier = [m for m in earlier_guest_messages if m and m.strip() and m.strip() != text.strip()][-2:]
    return " ".join([*earlier, text])


def merge_hits(first: list[dict[str, Any]], second: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    """Q&A hits of two searches, each entry once (its best score), best first."""
    best: dict[Any, dict[str, Any]] = {}
    for h in [*first, *second]:
        if h["id"] not in best or h["score"] > best[h["id"]]["score"]:
            best[h["id"]] = h
    return sorted(best.values(), key=lambda h: -h["score"])[:top_k]


def fuse(words: list[dict[str, Any]], meaning: list[dict[str, Any]], top_k: int, key: str = "id",
         via: str = "meaning") -> list[dict[str, Any]]:
    """Hybrid search: word hits and meaning hits put together by RANK (reciprocal rank fusion), not by score — a
    meaning score (0.6–0.8 for anything) and a word score (0.2–0.6) are on different scales, and merging by score put
    any half-related meaning hit above the right word hit (live test 12 Dec 2026: 12 of 16 guest questions found
    with words alone, 8 of 16 after a score merge). Found by both = first. A hit keeps its word score when it has one."""
    fused: dict[Any, float] = {}
    keep: dict[Any, dict[str, Any]] = {}
    meaning = sorted(meaning, key=lambda h: -h.get("score", 0))
    known = {h.get(key) for h in words}
    # found by meaning only: its score is not a word score — capped, so "a strong word match" checks stay word-based
    meaning = [h if h.get(key) in known else {**h, "score": min(float(h.get("score") or 0), 0.45), "via": via}
               for h in meaning]
    for hits in (words, meaning):
        for rank, h in enumerate(hits):
            k = h.get(key)
            fused[k] = fused.get(k, 0.0) + 1.0 / (60 + rank)
            if k not in keep:
                keep[k] = h
    return sorted(keep.values(), key=lambda h: -fused[h.get(key)])[:top_k]


def with_meili(db: Session, query: str, qa: list[dict[str, Any]], rows: list[dict[str, Any]], top_qa: int,
               top_rows: int = 8) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Meilisearch's hits (meili.py) fused by rank into the Q&A hits and the sheet rows — only entries the AI may use
    (the same filters as the meaning hits). Nothing changes when Meilisearch is not set up or down."""
    from . import meili

    if not meili.configured():
        return qa, rows
    found_qa = meili.hits(query, "qa", max(top_qa * 2, 6))
    if found_qa:
        qa = fuse(qa, qa_hits(db, found_qa), top_qa, via="meili")
    found_rows = meili.hits(query, "row", max(top_rows * 2, 10), not_sheets=["qf_content"])
    if found_rows:
        rows = fuse(rows, sheet_hits(db, found_rows), top_rows, key="row_id", via="meili")
    return qa, rows


def qa_hits(db: Session, found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Semantic matches ({id, score}) as Q&A hits, only entries the AI may still use."""
    from . import knowledge
    from .models import bd_now

    if not found:
        return []
    score = {f["id"]: f["score"] for f in found}
    rows = knowledge.usable_filter(db.query(models.SocialQA), bd_now()).filter(models.SocialQA.id.in_(list(score))).all()
    return [{"id": r.id, "question": r.question, "answer": r.answer, "score": score[r.id], "via": "meaning"} for r in rows]


def sheet_hits(db: Session, found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Semantic matches ({id, score}) as sheet rows, only rows of enabled sheets."""
    if not found:
        return []
    score = {f["id"]: f["score"] for f in found}
    rows = (db.query(models.KnowledgeSheetRow, models.KnowledgeSheet)
            .join(models.KnowledgeSheet, models.KnowledgeSheet.id == models.KnowledgeSheetRow.sheet_id)
            .filter(models.KnowledgeSheetRow.id.in_(list(score)), models.KnowledgeSheetRow.deleted_at.is_(None),
                    validity.clause(models.KnowledgeSheetRow),
                    models.KnowledgeSheet.enabled.is_(True), models.KnowledgeSheet.deleted_at.is_(None),
                    models.KnowledgeSheet.visibility != "internal").all())
    return [{"sheet": sh.name, "slug": sh.slug, "sheet_id": sh.id, "row_id": r.id, "text": _row_text(sh, r.data), "score": score[r.id]}
            for r, sh in rows if sh.slug != _PROGRAMS or _open(r.data or {})]


def merge_rows(first: list[dict[str, Any]], second: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    best: dict[int, dict[str, Any]] = {}
    for r in [*first, *second]:
        if r["row_id"] not in best or r["score"] > best[r["row_id"]]["score"]:
            best[r["row_id"]] = r
    return sorted(best.values(), key=lambda r: -r["score"])[:top_k]
