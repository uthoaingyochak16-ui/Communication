"""Semantic (meaning-based) search for the inbox AI, next to the word-based search in social_ai.retrieve.

Every knowledge entry (social_qa, incl. file chunks) and every sheet row gets a meaning-vector ("embedding") from an
embedding API; a guest's question gets one too, and the entries whose vectors point the same way are found even
when no word is shared ("দাম কত" ↔ "ফি কত টাকা", "kobe shuru" ↔ "পরবর্তী ব্যাচের তারিখ").

* Providers: OpenAI (text-embedding-3-small), Google Gemini (gemini-embedding-001), Voyage (voyage-3.5-lite),
  or any OpenAI-compatible endpoint. The main AI key is reused when it is the same provider.
* 256-dimension vectors (all three shorten their vectors without losing much), unit length, float32 — a few
  thousand entries are compared in a fraction of a second in plain Python; no extra package or service.
* Kept fresh by a background job (every 2 minutes, only changed / new texts are sent), or "index now".
* Off by default; when off, unreachable or not yet indexed, answers simply use the word search as before.
"""
from __future__ import annotations

import array
import hashlib
import json
import logging
import math
import time
from typing import Any, Optional

import httpx
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from . import models
from .database import SessionLocal
from .models import bd_now

logger = logging.getLogger(__name__)

CONFIG_KEY = "ai_semantic_config"
SECRET_KEY = "ai_semantic_api_key"
DIM = 256
PROVIDERS = {
    # on THIS server: no API, no key, no quota, no cost (user's choice 13 Dec 2026) — app/local_embed.py
    "local": {"label": "এই সার্ভারে (Gemini / API ছাড়া, ফ্রি)", "endpoint": "", "model": "multilingual-e5-small"},
    "openai": {"label": "OpenAI", "endpoint": "https://api.openai.com/v1", "model": "text-embedding-3-small"},
    "gemini": {"label": "Google Gemini", "endpoint": "https://generativelanguage.googleapis.com/v1beta", "model": "gemini-embedding-001"},
    "voyage": {"label": "Voyage AI", "endpoint": "https://api.voyageai.com/v1", "model": "voyage-3.5-lite"},
    "openai_compatible": {"label": "OpenAI-compatible", "endpoint": "", "model": ""},
}
DEFAULTS = {"enabled": False, "provider": "local", "model": "", "endpoint": "", "use_main_key": True,
            "min_similarity": 0.3, "last_error": "", "last_indexed_at": None}


class EmbedError(Exception):
    pass


# ── settings ─────────────────────────────────────────────────────────────


def load(db: Session) -> dict[str, Any]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == CONFIG_KEY).first()
    try:
        stored = json.loads(row.value) if row and row.value else {}
    except ValueError:
        stored = {}
    cfg = {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}
    if cfg["provider"] not in PROVIDERS:
        cfg["provider"] = "local"
    base = PROVIDERS[cfg["provider"]]
    cfg["model"] = (cfg["model"] or base["model"]).strip()
    cfg["endpoint"] = (cfg["endpoint"] or base["endpoint"]).rstrip("/")
    cfg["min_similarity"] = min(0.9, max(0.05, float(cfg["min_similarity"] or 0.3)))
    return cfg


def _write(db: Session, key: str, value: str, secret: bool = False) -> None:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    if row is None:
        db.add(models.AppSetting(key=key, label="AI semantic search", category="ai", is_secret=secret, value=value))
    else:
        row.value, row.is_secret = value, secret


def save(db: Session, data: dict[str, Any], api_key: Optional[str] = None) -> dict[str, Any]:
    current = load(db)
    merged = {**current, **{k: v for k, v in data.items() if k in DEFAULTS and k not in ("last_error", "last_indexed_at")}}
    _write(db, CONFIG_KEY, json.dumps(merged, ensure_ascii=False, default=str))
    if api_key is not None:
        _write(db, SECRET_KEY, api_key.strip(), secret=True)
    db.commit()
    _matrix.update(key=None)
    return load(db)


def _note(db: Session, **fields) -> None:
    cfg = load(db)
    cfg.update(fields)
    _write(db, CONFIG_KEY, json.dumps(cfg, ensure_ascii=False, default=str))
    db.commit()


def credentials(db: Session, cfg: dict[str, Any]) -> tuple[str, str]:
    """(api key, endpoint): the main AI's key when it is the same provider and "use the main key" is on,
    otherwise the key saved here."""
    own = _own_key(db)
    if cfg["use_main_key"]:
        from .routers.agent import _resolved_config

        main = _resolved_config(db)
        key, provider, main_endpoint = main.get("api_key"), main.get("provider"), main.get("endpoint") or ""
        if key:
            if cfg["provider"] == "gemini" and provider == "gemini":
                return key, cfg["endpoint"]
            if cfg["provider"] == "openai" and provider == "openai_compatible" and "api.openai.com" in main_endpoint:
                return key, cfg["endpoint"]
            if cfg["provider"] == "openai_compatible" and provider == "openai_compatible":
                return key, cfg["endpoint"] or main_endpoint
    return own, cfg["endpoint"]


LOCAL_CROWD = 10  # the local model's hit must beat the median of its own top 10 …
LOCAL_STANDOUT = 0.012  # … by this much


def dim_of(cfg: dict[str, Any]) -> int:
    """Vector size: the local model gives its own 384; the APIs are asked for DIM."""
    if cfg.get("provider") == "local":
        from . import local_embed

        return local_embed.DIM
    return DIM


def model_tag(cfg: dict[str, Any]) -> str:
    return f"{cfg['provider']}:{cfg['model']}:{dim_of(cfg)}"[:120]


# ── calling the embedding API ────────────────────────────────────────────


def _unit(values: list[float]) -> list[float]:
    vec = [float(x) for x in values[:DIM]]
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


async def embed(db: Session, cfg: dict[str, Any], texts: list[str], query: bool = False, timeout: float = 60) -> list[list[float]]:
    """One unit vector per text. Raises EmbedError with the provider's message."""
    if cfg["provider"] == "local":  # on this server, in a thread (the CPU work must not stop the event loop)
        import asyncio

        from . import local_embed

        try:
            vectors = await asyncio.to_thread(local_embed.embed, [(t or " ")[:6000] for t in texts], query)
        except local_embed.LocalEmbedError as exc:
            raise EmbedError(str(exc)) from exc
        if len(vectors) != len(texts) or any(len(v) != local_embed.DIM for v in vectors):
            raise EmbedError("লোকাল মডেল ঠিক মাপের ভেক্টর দেয়নি")
        return vectors
    key, endpoint = credentials(db, cfg)
    if not key:
        raise EmbedError("Embedding API কী দেওয়া নেই")
    if not endpoint:
        raise EmbedError("Embedding API-এর ঠিকানা (endpoint) দেওয়া নেই")
    texts = [(t or " ")[:6000] for t in texts]
    provider = cfg["provider"]
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            if provider == "gemini":
                body = {"requests": [{
                    "model": f"models/{cfg['model']}", "content": {"parts": [{"text": t}]},
                    "outputDimensionality": DIM, "taskType": "RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT",
                } for t in texts]}
                r = await client.post(f"{endpoint}/models/{cfg['model']}:batchEmbedContents", params={"key": key}, json=body)
                data = r.json() if r.content else {}
                if r.status_code >= 400:
                    raise EmbedError(((data.get("error") or {}).get("message")) or f"HTTP {r.status_code}")
                vectors = [e.get("values") or [] for e in data.get("embeddings") or []]
            else:
                body: dict[str, Any] = {"model": cfg["model"], "input": texts}
                if provider == "voyage":
                    body.update(output_dimension=DIM, input_type="query" if query else "document")
                elif provider == "openai" or "text-embedding-3" in cfg["model"]:
                    body["dimensions"] = DIM
                r = await client.post(f"{endpoint}/embeddings", headers={"Authorization": f"Bearer {key}"}, json=body)
                data = r.json() if r.content else {}
                if r.status_code >= 400:
                    err = data.get("error")
                    raise EmbedError((err.get("message") if isinstance(err, dict) else err) or data.get("detail") or f"HTTP {r.status_code}")
                rows = sorted(data.get("data") or [], key=lambda d: d.get("index", 0))
                vectors = [d.get("embedding") or [] for d in rows]
    except httpx.RequestError as exc:
        raise EmbedError(f"Embedding API-তে পৌঁছানো যায়নি: {exc.__class__.__name__}") from exc
    except ValueError as exc:
        raise EmbedError("Embedding API-র উত্তর বোঝা যায়নি") from exc
    if len(vectors) != len(texts) or any(len(v) < DIM for v in vectors):
        raise EmbedError(f"Embedding API {DIM} মাপের ভেক্টর দেয়নি (মডেলটি ছোট ভেক্টর সমর্থন করে কি না দেখুন)")
    return [_unit(v) for v in vectors]


def _pack(vec: list[float]) -> bytes:
    return array.array("f", vec).tobytes()


def _unpack(blob: bytes) -> array.array:
    out = array.array("f")
    out.frombytes(blob)
    return out


# ── what is indexed ──────────────────────────────────────────────────────


def _documents(db: Session) -> dict[tuple[str, int], str]:
    """Every text the AI may answer from: usable Q&A entries (file chunks included) and enabled sheet rows."""
    from . import knowledge, social_rag

    docs: dict[tuple[str, int], str] = {}
    for q in knowledge.usable_filter(db.query(models.SocialQA), bd_now()).limit(20000).all():
        docs[("qa", q.id)] = f"{q.question}\n{q.keywords or ''}\n{(q.answer or '')[:1500]}".strip()
    rows = (db.query(models.KnowledgeSheetRow, models.KnowledgeSheet)
            .join(models.KnowledgeSheet, models.KnowledgeSheet.id == models.KnowledgeSheetRow.sheet_id)
            .filter(models.KnowledgeSheet.enabled.is_(True), models.KnowledgeSheet.deleted_at.is_(None),
                    models.KnowledgeSheetRow.deleted_at.is_(None),
                    # the website library (25,000 rows) has its own word search (site_library); embedding all of it
                    # would cost thousands of calls and push the team's own rows past the limit
                    models.KnowledgeSheet.slug != "qf_content",
                    # the team's website tabs (26,000 rows): Meilisearch searches them; embedding them would take hours
                    # of CPU and push the team's own rows past the limit
                    ~models.KnowledgeSheet.slug.like(social_rag.TAB_LIKE)).limit(20000).all())
    for row, sheet in rows:
        body = social_rag._row_text(sheet, row.data)
        if body:
            docs[("sheet", row.id)] = f"{sheet.name}: {body}"
    return docs


def _hash(text_: str) -> str:
    return hashlib.sha256(text_.encode("utf-8")).hexdigest()


def status(db: Session) -> dict[str, Any]:
    cfg = load(db)
    tag = model_tag(cfg)
    total = len(_documents(db))
    indexed = db.query(func.count(models.AiEmbedding.id)).filter(models.AiEmbedding.model == tag).scalar() or 0
    from . import local_embed

    key, _endpoint = credentials(db, cfg)
    local = cfg["provider"] == "local"
    return {"config": cfg, "providers": {k: {"label": v["label"], "model": v["model"]} for k, v in PROVIDERS.items()},
            "has_key": local or bool(key), "own_key": bool(_own_key(db)), "total": total, "indexed": min(indexed, total),
            "dim": dim_of(cfg), "local_ready": local_embed.available()}


def _own_key(db: Session) -> str:
    from .vault import reveal_setting

    return reveal_setting(db, SECRET_KEY)


async def sync_index(db: Session, budget: int = 512, batch: int = 64) -> dict[str, Any]:
    """Embed what is new or changed (at most `budget` texts per run) and drop vectors of removed texts."""
    cfg = load(db)
    tag = model_tag(cfg)
    docs = _documents(db)
    have = {(e.kind, e.ref_id): e for e in db.query(models.AiEmbedding).filter(models.AiEmbedding.model == tag).all()}
    gone = [e for ref, e in have.items() if ref not in docs]
    for e in gone:
        db.delete(e)
    # vectors of an older model / size are of no use any more
    db.query(models.AiEmbedding).filter(models.AiEmbedding.model != tag).delete(synchronize_session=False)
    pending = [(ref, body, _hash(body)) for ref, body in docs.items()
               if ref not in have or have[ref].content_hash != _hash(body)]
    todo = pending[:budget]
    done = 0
    error = ""
    for i in range(0, len(todo), batch):
        chunk = todo[i:i + batch]
        try:
            vectors = await embed(db, cfg, [body for _ref, body, _h in chunk])
        except EmbedError as exc:
            error = str(exc)
            break
        for (ref, _body, digest), vec in zip(chunk, vectors):
            row = have.get(ref)
            if row is None:
                row = models.AiEmbedding(kind=ref[0], ref_id=ref[1], model=tag)
                db.add(row)
            row.content_hash, row.dim, row.vector = digest, dim_of(cfg), _pack(vec)
            done += 1
        db.commit()
    db.commit()
    _note(db, last_error=error, last_indexed_at=bd_now().isoformat() if done or not error else load(db)["last_indexed_at"])
    if done or gone:
        _matrix.update(key=None)
    remaining = len(pending) - done
    return {"embedded": done, "removed": len(gone), "remaining": max(0, remaining), "error": error, "total": len(docs)}


_LOCK = 735_204


async def run_index() -> None:
    """Scheduled every 2 minutes: keep the vectors fresh while semantic search is on."""
    with SessionLocal() as db:
        if not load(db)["enabled"]:
            return
        from . import job_lock

        async with job_lock.only_one(_LOCK) as mine:
            if not mine:
                return
            try:
                await sync_index(db, budget=256)
            except Exception:  # noqa: BLE001 - a scheduled job must never crash the scheduler
                db.rollback()
                logger.exception("semantic index failed")


def _refresh() -> None:
    import asyncio

    from . import meili

    try:
        meili.run_index()
        asyncio.run(run_index())
    except Exception:  # noqa: BLE001 - the 2-minute jobs do it again
        logger.exception("search index after teaching")


def refresh_soon() -> None:
    """Something was just taught: index it now, in the background. The person tests it at once, and until the 2-minute job
    ran the inbox agent said "not sure" to what it had been taught (real-model test 30 Dec 2026: 0 of 6, then 3 of 3)."""
    import threading

    from .database import engine

    if engine.dialect.name == "postgresql":  # tests on SQLite index by themselves
        threading.Thread(target=_refresh, name="index-after-teaching", daemon=True).start()


# ── searching ────────────────────────────────────────────────────────────

_matrix: dict[str, Any] = {"key": None, "rows": []}
_query_cache: dict[str, tuple[float, list[float]]] = {}


def _rows(db: Session, tag: str) -> list[tuple[str, int, array.array]]:
    key = (tag,) + tuple(str(x) for x in db.query(func.count(models.AiEmbedding.id), func.max(models.AiEmbedding.updated_at))
                         .filter(models.AiEmbedding.model == tag).one())
    if _matrix["key"] == key:
        return _matrix["rows"]
    rows = [(e.kind, e.ref_id, _unpack(e.vector)) for e in db.query(models.AiEmbedding).filter(models.AiEmbedding.model == tag).all()]
    _matrix.update(key=key, rows=rows)
    return rows


async def search(db: Session, query: str, top_k: int = 5) -> dict[str, list[dict[str, Any]]]:
    """{"qa": [{id, score}], "sheet": [{id, score}]} by meaning; empty when off / not indexed / unreachable."""
    out: dict[str, list[dict[str, Any]]] = {"qa": [], "sheet": []}
    cfg = load(db)
    if not cfg["enabled"] or not (query or "").strip():
        return out
    tag = model_tag(cfg)
    rows = _rows(db, tag)
    if not rows:
        return out
    ckey = f"{tag}|{query.strip().lower()}"
    cached = _query_cache.get(ckey)
    if cached and time.monotonic() - cached[0] < 3600:
        qvec = cached[1]
    else:
        try:
            qvec = (await embed(db, cfg, [query], query=True, timeout=8))[0]
        except EmbedError as exc:
            logger.info("semantic search skipped: %s", exc)
            return out
        if len(_query_cache) > 2000:
            _query_cache.clear()
        _query_cache[ckey] = (time.monotonic(), qvec)
    q = array.array("f", qvec)
    scored = [(sum(a * b for a, b in zip(q, vec)), kind, ref) for kind, ref, vec in rows]
    scored.sort(reverse=True)
    if not scored:
        return out
    floor = max(cfg["min_similarity"], scored[0][0] - 0.15)  # only what is close to the best match
    if cfg["provider"] == "local":
        # the small local model scores almost everything 0.83-0.87 (measured on the live data 13 Dec 2026: ~1 in 10
        # of its hits was right): take only what STANDS OUT above the crowd, else nothing (the word search answers)
        crowd = sorted(sc for sc, _k, _r in scored[:LOCAL_CROWD])[len(scored[:LOCAL_CROWD]) // 2]
        floor = max(floor, crowd + LOCAL_STANDOUT)
    for score, kind, ref in scored:
        if score < floor:
            break
        bucket = out.get(kind)
        if bucket is not None and len(bucket) < top_k:
            bucket.append({"id": ref, "score": round(float(score), 3)})
    return out
