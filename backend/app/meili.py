"""Meilisearch: the search engine for the AI's knowledge (user's choice 13 Dec 2026: "popular search tools te amar
jonno ene daw").

Every knowledge sheet row (offices, programs, the website library, the team's own sheets) and every Q&A entry is a
document in one Meilisearch index. Meilisearch ranks by words, typos ("maditation" → মেডিটেশন within its typo rules),
word proximity and attribute; its hits are fused BY RANK with the app's own word / sound-key search and meaning search
(`social_rag.fuse`), never trusted alone: which entries the AI may use (enabled sheet, approved Q&A, open program) is
still decided by the database at read time.

Banglish → Bangla is not something any search engine does: the guest agent's understand-first call writes Bangla
search phrases, and the app's sound-key search stays in the fusion for Banglish.

Runs as its own container (docker-compose: `meilisearch`, internal network only). MEILI_URL + MEILI_MASTER_KEY unset
(tests, a machine without it) or the engine down → every function returns nothing and search works as before.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any, Iterable, Optional

import httpx
from sqlalchemy.orm import Session

from . import models
from .database import SessionLocal
from .models import bd_now

logger = logging.getLogger(__name__)

INDEX = "knowledge"
SETTINGS_VERSION = "1"  # bump when the document shape / index settings change: a full re-index follows
STATE_KEY = "meili_index_state"
_LOCK = 735_216
BATCH = 1000
SEARCH_TIMEOUT = 2.0
_down_until = 0.0  # after a failure the engine is left alone for a minute (a guest's reply never waits on it)
_state_lock = threading.Lock()


def _url() -> str:
    return (os.getenv("MEILI_URL") or "").rstrip("/")


def _key() -> str:
    return os.getenv("MEILI_MASTER_KEY") or ""


def configured() -> bool:
    return bool(_url() and _key())


def _client(timeout: float) -> httpx.Client:
    return httpx.Client(base_url=_url(), timeout=timeout, headers={"Authorization": f"Bearer {_key()}"})


def _mark_down() -> None:
    global _down_until
    with _state_lock:
        _down_until = time.monotonic() + 60


def _usable() -> bool:
    return configured() and time.monotonic() >= _down_until


# ── documents ───────────────────────────────────────────────────────────


def _title_and_text(sheet: models.KnowledgeSheet, data: dict[str, Any]) -> tuple[str, str]:
    cols = [c for c in (sheet.columns or []) if isinstance(c, dict)]
    keys = [c.get("key") for c in cols if c.get("type") != "url"] or list(data)
    first = next((k for k in ("title", "name", "question", "program", "topic") if str(data.get(k) or "").strip()), None)
    first = first or next((k for k in keys if str(data.get(k) or "").strip()), "")
    title = str(data.get(first) or "")[:300] if first else ""
    rest = " · ".join(str(data.get(k)).replace("_", " ") for k in keys if k != first and str(data.get(k) or "").strip())
    return title, rest[:3000]


def row_doc(sheet: models.KnowledgeSheet, row: models.KnowledgeSheetRow) -> dict[str, Any]:
    title, text = _title_and_text(sheet, row.data or {})
    return {"id": f"row-{row.id}", "kind": "row", "ref": row.id, "sheet": sheet.slug or str(sheet.id),
            "sheet_name": sheet.name, "title": title, "text": text}


def qa_doc(qa: models.SocialQA) -> dict[str, Any]:
    return {"id": f"qa-{qa.id}", "kind": "qa", "ref": qa.id, "sheet": "", "sheet_name": "",
            "title": (qa.question or "")[:500], "text": f"{qa.answer or ''} {qa.keywords or ''}"[:3000]}


# ── the index (scheduled every 2 minutes) ───────────────────────────────


def _wait(client: httpx.Client, task: dict[str, Any], limit: float = 120) -> None:
    uid = task.get("taskUid")
    if uid is None:
        return
    end = time.monotonic() + limit
    while time.monotonic() < end:
        status = client.get(f"/tasks/{uid}").json().get("status")
        if status in ("succeeded", "failed", "canceled"):
            if status != "succeeded":
                raise RuntimeError(f"meilisearch task {uid} {status}")
            return
        time.sleep(0.5)


def _settings(client: httpx.Client) -> None:
    r = client.post("/indexes", json={"uid": INDEX, "primaryKey": "id"})
    if r.status_code not in (200, 201, 202):
        r.raise_for_status()
    try:
        _wait(client, r.json())
    except RuntimeError:
        pass  # "index already exists" fails the task: that is fine
    r = client.patch(f"/indexes/{INDEX}/settings", json={
        "searchableAttributes": ["title", "text", "sheet_name"],
        "filterableAttributes": ["kind", "sheet"],
        "displayedAttributes": ["id", "kind", "ref", "sheet"],
    })
    r.raise_for_status()
    _wait(client, r.json())


def _push(client: httpx.Client, docs: list[dict[str, Any]]) -> None:
    for i in range(0, len(docs), BATCH):
        r = client.post(f"/indexes/{INDEX}/documents", json=docs[i:i + BATCH])
        r.raise_for_status()
        _wait(client, r.json())


def _delete(client: httpx.Client, ids: list[str]) -> None:
    for i in range(0, len(ids), BATCH):
        r = client.post(f"/indexes/{INDEX}/documents/delete-batch", json=ids[i:i + BATCH])
        r.raise_for_status()
        _wait(client, r.json())


def _state(db: Session) -> dict[str, Any]:
    from .builtin_data import _get_json

    return _get_json(db, STATE_KEY) or {}


def _save_state(db: Session, state: dict[str, Any]) -> None:
    from .builtin_data import _set_json

    _set_json(db, STATE_KEY, "Meilisearch index state", state)
    db.commit()


def _live_rows(db: Session, since: Optional[Any] = None) -> Iterable[tuple[models.KnowledgeSheetRow, models.KnowledgeSheet]]:
    q = (db.query(models.KnowledgeSheetRow, models.KnowledgeSheet)
         .join(models.KnowledgeSheet, models.KnowledgeSheet.id == models.KnowledgeSheetRow.sheet_id))
    if since is not None:
        q = q.filter((models.KnowledgeSheetRow.updated_at > since) | (models.KnowledgeSheet.updated_at > since))
    return q.order_by(models.KnowledgeSheetRow.id).yield_per(1000)


def sync(db: Session) -> dict[str, Any]:
    """Bring the index in line with the database: everything the first time (or after SETTINGS_VERSION / once a
    day), then only what changed since the last run. Deleted rows / sheets are removed from the index."""
    if not configured():
        return {"skipped": "not configured"}
    import datetime as _dt

    state = _state(db)
    started = bd_now().replace(tzinfo=None)  # the columns are naive Dhaka time
    full = (state.get("version") != SETTINGS_VERSION or not state.get("since")
            or str(state.get("full_day") or "") != started.date().isoformat())
    since = None if full else _dt.datetime.fromisoformat(state["since"]).replace(tzinfo=None) - _dt.timedelta(seconds=5)
    added: list[dict[str, Any]] = []
    sent = 0
    removed: list[str] = []
    with _client(60) as client:
        if full:
            _settings(client)
        for row, sheet in _live_rows(db, since):
            if row.deleted_at is not None or sheet.deleted_at is not None:
                removed.append(f"row-{row.id}")
            else:
                added.append(row_doc(sheet, row))
            if len(added) >= BATCH * 5:
                _push(client, added)
                sent += len(added)
                added = []
        qa = db.query(models.SocialQA)
        if since is not None:
            qa = qa.filter(models.SocialQA.updated_at > since)
        for entry in qa.yield_per(1000):
            added.append(qa_doc(entry))
        if added:
            _push(client, added)
            sent += len(added)
        if removed:
            _delete(client, removed)
        if full:  # entries gone from the database for good (a hard-deleted Q&A): dropped by a fresh document set
            known = {f"row-{i}" for (i,) in db.query(models.KnowledgeSheetRow.id).filter(
                models.KnowledgeSheetRow.deleted_at.is_(None)).all()} | {f"qa-{i}" for (i,) in db.query(models.SocialQA.id).all()}
            stale, offset = [], 0
            while True:
                page = client.get(f"/indexes/{INDEX}/documents", params={"fields": "id", "limit": 5000, "offset": offset}).json()
                ids = [d["id"] for d in page.get("results", [])]
                stale += [i for i in ids if i not in known]
                offset += len(ids)
                if not ids or offset >= int(page.get("total") or 0):
                    break
            if stale:
                _delete(client, stale)
    state.update(version=SETTINGS_VERSION, since=started.isoformat(),
                 **({"full_day": started.date().isoformat()} if full else {}))
    _save_state(db, state)
    return {"full": full, "sent": sent, "removed": len(removed)}


def run_index() -> None:
    """Scheduled every 2 minutes (one server worker at a time)."""
    if not configured():
        return
    from . import job_lock

    with job_lock.hold(_LOCK) as mine:
        if not mine:
            return
        with SessionLocal() as db:
            try:
                sync(db)
            except Exception as exc:  # noqa: BLE001 - a scheduled job must never crash the scheduler
                db.rollback()
                logger.warning("meilisearch index failed: %s", exc)


# ── search ──────────────────────────────────────────────────────────────


def hits(query: str, kind: str, limit: int = 10, sheets: Optional[list[str]] = None,
         not_sheets: Optional[list[str]] = None) -> list[dict[str, Any]]:
    """[{"id": <row id | Q&A id>, "score": 0..1}] best first; [] when not configured / down / nothing found."""
    query = (query or "").strip()[:300]
    if not query or not _usable():
        return []
    parts = [f'kind = "{kind}"']
    if sheets:
        parts.append("sheet IN [" + ", ".join(f'"{s}"' for s in sheets) + "]")
    if not_sheets:
        parts.append("sheet NOT IN [" + ", ".join(f'"{s}"' for s in not_sheets) + "]")
    try:
        with _client(SEARCH_TIMEOUT) as client:
            r = client.post(f"/indexes/{INDEX}/search", json={
                "q": query, "limit": limit, "filter": " AND ".join(parts), "showRankingScore": True,
                "attributesToRetrieve": ["ref"]})
            if r.status_code == 404:  # not indexed yet
                return []
            r.raise_for_status()
            return [{"id": int(h["ref"]), "score": round(float(h.get("_rankingScore") or 0), 3)}
                    for h in r.json().get("hits", []) if h.get("ref") is not None]
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        logger.info("meilisearch search skipped: %s", exc)
        _mark_down()
        return []


def status() -> dict[str, Any]:
    if not configured():
        return {"configured": False}
    try:
        with _client(SEARCH_TIMEOUT) as client:
            stats = client.get(f"/indexes/{INDEX}/stats").json()
            return {"configured": True, "ok": True, "documents": stats.get("numberOfDocuments", 0),
                    "indexing": stats.get("isIndexing", False)}
    except (httpx.HTTPError, ValueError) as exc:
        return {"configured": True, "ok": False, "error": type(exc).__name__}
