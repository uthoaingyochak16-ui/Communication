"""Stale-while-revalidate cache for heavy aggregates (dashboard, leaderboard,
workload, tab counts).

With billions of rows a COUNT/GROUP BY over a whole table can take minutes,
so no user request may wait for one:

* the value lives in memory **and** in the ``stats_cache`` table, so every
  worker / server shares it and it survives restarts;
* a request always gets the last value immediately; when it is older than
  ``max_age`` ONE background refresh runs (a PostgreSQL advisory lock stops
  other workers from recomputing the same key at the same time);
* only the very first computation of a key ever runs inline.

Values must be JSON-serialisable (dicts / lists / numbers / strings).
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from datetime import datetime
from typing import Any, Callable
from .models import bd_now

logger = logging.getLogger(__name__)

_mem: dict[str, tuple[float, Any]] = {}
_running: set[str] = set()
_dirty: set[str] = set()  # keys whose data changed since they were computed
_lock = threading.Lock()
_bg_slots = threading.BoundedSemaphore(3)  # at most 3 refreshes at once per process


def _session():
    from .database import SessionLocal

    return SessionLocal()


def _lock_id(key: str) -> int:
    return int.from_bytes(hashlib.sha1(key.encode()).digest()[:8], "big", signed=True)


def _load_db(key: str) -> tuple[float, Any] | None:
    from . import models

    db = _session()
    try:
        row = db.get(models.StatsCache, key)
        if row is None:
            return None
        # computed_at is Dhaka wall-clock time (bd_now) — read it as such, not as server-local time
        return (row.computed_at.replace(tzinfo=models.BD_TZ).timestamp(), json.loads(row.value))
    except Exception:  # table missing on very old DBs → memory only
        return None
    finally:
        db.close()


def _store(key: str, value: Any) -> None:
    from . import models

    now = bd_now()
    with _lock:
        _mem[key] = (time.time(), value)
    db = _session()
    try:
        row = db.get(models.StatsCache, key)
        payload = json.dumps(value, default=str)
        if row is None:
            db.add(models.StatsCache(key=key, value=payload, computed_at=now))
        else:
            row.value, row.computed_at = payload, now
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def _compute(key: str, fn: Callable[[Any], Any]) -> Any:
    from . import job_lock

    db = _session()
    try:
        with job_lock.hold(_lock_id(key)) as mine:  # the lock on its own connection (12 Dec 2026)
            if not mine:
                return None  # another worker is refreshing it right now
            value = _jsonable(fn(db))
            _store(key, value)
            return value
    finally:
        db.close()
        with _lock:
            _running.discard(key)


def _jsonable(value: Any) -> Any:
    try:
        from pydantic import BaseModel
    except Exception:  # pragma: no cover
        BaseModel = ()  # type: ignore
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    return value


def _background(key: str, fn) -> None:
    if not _bg_slots.acquire(blocking=False):
        with _lock:
            _running.discard(key)  # busy: try again on a later request
        return
    try:
        _compute(key, fn)
    except Exception:  # pragma: no cover
        logger.exception("stats refresh failed: %s", key)
    finally:
        _bg_slots.release()


def cached(key: str, fn: Callable[[Any], Any], max_age: float = 300) -> Any:
    if max_age <= 0:  # tests / tiny installs: always fresh
        db = _session()
        try:
            return _jsonable(fn(db))
        finally:
            db.close()
    with _lock:
        dirty = key in _dirty
        _dirty.discard(key)
    if dirty:  # the data changed: answer with a fresh value
        value = _compute(key, fn)
        if value is not None:
            return value
    with _lock:
        hit = _mem.get(key)
    if hit is None:  # only a cold process asks the shared table (1 extra query)
        db_hit = _load_db(key)
        if db_hit and (hit is None or db_hit[0] > hit[0]):
            hit = db_hit
            with _lock:
                _mem[key] = hit
    if hit is None:
        value = None
        for _ in range(3):
            value = _compute(key, fn)
            if value is not None:
                return value
            time.sleep(0.5)  # someone else is computing → pick up their result
            db_hit = _load_db(key)
            if db_hit:
                return db_hit[1]
        db = _session()
        try:
            return _jsonable(fn(db))
        finally:
            db.close()
    if time.time() - hit[0] > max_age:
        with _lock:
            start = key not in _running
            _running.add(key)
        if start:
            threading.Thread(target=_background, args=(key, fn), daemon=True).start()
    return hit[1]


def invalidate(prefix: str = "") -> None:
    """The data behind these keys changed: the next read of each computes a
    fresh value at once (not the stale one + background refresh)."""
    with _lock:
        for k in _mem:
            if k.startswith(prefix):
                _dirty.add(k)


def invalidate_for_tables(tables) -> None:
    """Called after a commit (realtime.py): which cached aggregates read these tables."""
    if set(tables) & DATA_TABLES:
        for prefix in ("dashboard:", "tasks:", "leaderboard:", "points:"):
            invalidate(prefix)


# tables the cached overview / workload / leaderboard numbers are built from
# (not heartbeat-only tables like executive_sessions — they change every minute)
DATA_TABLES = {"tasks", "registrations", "customers", "customer_followups", "call_logs", "daily_reports",
               "projects", "group_members"}
