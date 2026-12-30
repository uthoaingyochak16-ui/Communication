"""Ranked search over every knowledge sheet, any size (user, 13 Dec 2026: "jekono data khatra erokom problem na hoi").

The staff AI chat used to match sheet rows by exact substrings (every word had to appear as written) and skipped
sheets above 2,000 rows — so "bandarban" never met "বান্দরবান" and a misspelling met nothing. This search uses the
same features as the guest AI (`social_ai._features`): whole words and their stems, the Banglish word map, the
SOUND KEY (Bangla and Banglish reduced to one consonant skeleton: "bandarban" = বান্দরবান = "bndrbn",
"maditation" = মেডিটেশন = "mdtsn") and letter pieces (a typo shares most of them). Rows are ranked by idf-weighted
cosine, so a row matching most of the query comes first even when one word is missing or misspelled.

One small inverted index per sheet, cached until the sheet changes (row count / last update / last id). The website
library (qf_content) has its own index in site_library and is not indexed twice here.
"""
from __future__ import annotations

import math
import threading
from collections import Counter
from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import models

SKIP = {"qf_content"}  # searched by site_library (its own index)
TAB_PREFIX = "qf_tab_"  # builtin_data.TAB_SHEETS: ~600 MB of index per worker here — Meilisearch searches them
_lock = threading.Lock()
_cache: dict[int, tuple[tuple, dict[str, Any]]] = {}


def _row_text(sheet: models.KnowledgeSheet, data: dict[str, Any]) -> str:
    keys = [c.get("key") for c in (sheet.columns or []) if isinstance(c, dict) and c.get("type") != "url"]
    values = [str(data.get(k) or "") for k in keys] if keys else [str(v) for v in data.values()]
    return " ".join(v.replace("_", " ") for v in values if v)[:2000]


def _feats(text: str) -> Counter:
    from .social_ai import _features

    return _features(text)


def _index(db: Session, sheet: models.KnowledgeSheet) -> Optional[dict[str, Any]]:
    live = db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id,
                                                    models.KnowledgeSheetRow.deleted_at.is_(None))
    key = tuple(str(x) for x in live.with_entities(func.count(models.KnowledgeSheetRow.id),
                                                   func.max(models.KnowledgeSheetRow.updated_at),
                                                   func.max(models.KnowledgeSheetRow.id)).one())
    cached = _cache.get(sheet.id)
    if cached and cached[0] == key:
        return cached[1]
    ids, rows_feats = [], []
    df: Counter = Counter()
    for row in live.order_by(models.KnowledgeSheetRow.id).yield_per(500):
        f = _feats(_row_text(sheet, row.data or {}))
        if not f:
            continue
        ids.append(row.id)
        rows_feats.append(f)
        df.update(f.keys())
    n = len(ids) or 1
    idf = {t: math.log(1 + n / c) for t, c in df.items()}
    postings: dict[str, list[tuple[int, float]]] = {}
    norms = []
    for i, f in enumerate(rows_feats):
        norms.append(math.sqrt(sum((w * idf[t]) ** 2 for t, w in f.items())) or 1.0)
        for t, w in f.items():
            postings.setdefault(t, []).append((i, w))
    data = {"ids": ids, "idf": idf, "postings": postings, "norms": norms}
    with _lock:
        _cache[sheet.id] = (key, data)
    return data


def search_sheet(db: Session, sheet: models.KnowledgeSheet, query: str, top_k: int = 5,
                 min_score: float = 0.06) -> list[tuple[float, models.KnowledgeSheetRow]]:
    q = _feats(query or "")
    if not q:
        return []
    index = _index(db, sheet)
    if not index or not index["ids"]:
        return []
    idf = index["idf"]
    qn = math.sqrt(sum((w * idf.get(t, 0.0)) ** 2 for t, w in q.items())) or 1.0
    scores: dict[int, float] = {}
    for t, w in q.items():
        weight = idf.get(t)
        if not weight:
            continue
        for i, dw in index["postings"].get(t, ()):
            scores[i] = scores.get(i, 0.0) + w * dw * weight * weight
    best = sorted(((s / (qn * index["norms"][i]), i) for i, s in scores.items()), reverse=True)[:top_k]
    best = [(s, i) for s, i in best if s >= min_score]
    if not best:
        return []
    rows = {r.id: r for r in db.query(models.KnowledgeSheetRow)
            .filter(models.KnowledgeSheetRow.id.in_([index["ids"][i] for _, i in best])).all()}
    return [(round(s, 3), rows[index["ids"][i]]) for s, i in best
            if index["ids"][i] in rows and rows[index["ids"][i]].deleted_at is None]


def search(db: Session, query: str, top_k: int = 8, per_sheet: int = 3) -> list[dict[str, Any]]:
    """The best rows of every sheet (website library excluded), best first:
    [{"sheet", "sheet_id", "row_id", "data", "score"}]."""
    out = []
    sheets = (db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.deleted_at.is_(None))
              .order_by(models.KnowledgeSheet.id).all())
    for sheet in sheets:
        if sheet.slug in SKIP or (sheet.slug or "").startswith(TAB_PREFIX):
            continue  # the website tabs (26,000 rows) are searched by Meilisearch, not held in this process
        for score, row in search_sheet(db, sheet, query, top_k=per_sheet):
            out.append({"sheet": sheet.name, "sheet_id": sheet.id, "row_id": row.id, "data": row.data or {}, "score": score})
    out.sort(key=lambda r: -r["score"])
    return out[:top_k]
