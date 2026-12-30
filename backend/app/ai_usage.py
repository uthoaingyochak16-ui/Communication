"""Who used which AI model, how much, when (user, 20 Dec 2026: "kon user kon model use korcha koto tuku, kokhon koto ...
graph akare").

Every model call (routers/agent provider calls, ai_audio) → `record(config, usage)` adds to an in-memory total per
(hour, person, provider, model, work); `flush()` writes them to `ai_model_usage` (one row per key, added to on
conflict) — every 30 s from the cpu_meter sampler, and before a report is read. Person = whoever the request is for
(`set_user`, called by auth.get_current_user); a guest reply / job = "" (system). Work = the cpu_meter label.
Never stores what was asked or answered — only counts.
"""
from __future__ import annotations

import logging
import threading
from contextvars import ContextVar
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import text

from .models import BD_TZ

logger = logging.getLogger(__name__)

# a holder, not the id itself: auth.get_current_user runs in a worker thread (FastAPI sync dependency) and a context
# variable SET there never reaches the endpoint — but a change INSIDE the holder that the request started with does
_user: ContextVar[Optional[dict]] = ContextVar("qf_ai_usage_user", default=None)
_lock = threading.Lock()
_pending: dict[tuple, list[int]] = {}  # (hour, user, provider, model, feature, task) → [calls, failed, in, out, cr, cw]


def begin() -> None:
    """A new request / job / reply: nobody yet (cpu_meter.Middleware calls it before anything else runs)."""
    _user.set({"id": ""})


def set_user(user_id: Optional[str]) -> None:
    holder = _user.get()
    if holder is None:
        _user.set({"id": str(user_id or "")[:40]})
    else:
        holder["id"] = str(user_id or "")[:40]


def user_now() -> str:
    holder = _user.get()
    return holder["id"] if holder else ""


def _key(config: dict[str, Any]) -> tuple:
    from . import cpu_meter

    feature, task = cpu_meter.current()
    hour = datetime.now(BD_TZ).strftime("%Y-%m-%dT%H")
    return (hour, user_now(), str(config.get("provider") or "")[:30], str(config.get("model") or "")[:120],
            feature or "other", task or "other")


def record(config: Optional[dict[str, Any]], usage: Optional[dict[str, int]] = None, failed: bool = False) -> None:
    """One model call (usage = llm_usage.parse shape). Never raises."""
    if not isinstance(config, dict):
        return
    try:
        k = _key(config)
        u = usage or {}
        with _lock:
            slot = _pending.setdefault(k, [0, 0, 0, 0, 0, 0])
            slot[0] += 1
            slot[1] += 1 if failed else 0
            slot[2] += int(u.get("input") or 0)
            slot[3] += int(u.get("output") or 0)
            slot[4] += int(u.get("cache_read") or 0)
            slot[5] += int(u.get("cache_write") or 0)
    except Exception:  # noqa: BLE001 - counting must never break a call
        pass


SQL = text(
    "INSERT INTO ai_model_usage (k, hour, user_id, provider, model, feature, task, calls, failed, input_tokens, "
    "output_tokens, cache_read, cache_write, updated_at) VALUES (:k, :hour, :user_id, :provider, :model, :feature, :task, "
    ":calls, :failed, :inp, :out, :cr, :cw, :at) ON CONFLICT (k) DO UPDATE SET calls = ai_model_usage.calls + excluded.calls, "
    "failed = ai_model_usage.failed + excluded.failed, input_tokens = ai_model_usage.input_tokens + excluded.input_tokens, "
    "output_tokens = ai_model_usage.output_tokens + excluded.output_tokens, cache_read = ai_model_usage.cache_read + "
    "excluded.cache_read, cache_write = ai_model_usage.cache_write + excluded.cache_write, updated_at = excluded.updated_at")


def flush() -> int:
    """Write what was counted since the last write. Returns how many rows were touched."""
    from .database import SessionLocal

    with _lock:
        pending = dict(_pending)
        _pending.clear()
    if not pending:
        return 0
    now = datetime.now(BD_TZ).replace(tzinfo=None)
    try:
        with SessionLocal() as db:
            for (hour, user, provider, model, feature, task), v in pending.items():
                db.execute(SQL, {"k": "|".join((hour, user, provider, model, task))[:250], "hour": hour, "user_id": user,
                                 "provider": provider, "model": model, "feature": feature[:16], "task": task[:20],
                                 "calls": v[0], "failed": v[1], "inp": v[2], "out": v[3], "cr": v[4], "cw": v[5], "at": now})
            db.commit()
    except Exception:  # noqa: BLE001 - table missing (before the migration) / DB busy: put the counts back
        logger.warning("AI usage could not be written", exc_info=True)
        with _lock:
            for k, v in pending.items():
                slot = _pending.setdefault(k, [0, 0, 0, 0, 0, 0])
                for i, n in enumerate(v):
                    slot[i] += n
        return 0
    return len(pending)
