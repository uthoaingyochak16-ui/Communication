"""Reply cache for repeated guest questions (user, 29 Dec 2026): guests ask the same thing again and again, so a safe
answer is kept for a short time and served without another model call — a faster reply and fewer tokens.

Only for a chat's FIRST message from a guest we know nothing about (`standalone`): in the middle of a chat the same
words mean something else ("venue kothay hobe?" got the venue of another guest's program, bug 29 Dec 2026).

In memory, per worker process (clears on restart, never written to disk). ONLY a generic knowledge answer is cached
(see `cacheable`): never a program date / fee, a handoff, an action, a {{variable}} answer or a program card — those
change or are tied to one guest. The per-guest name / number ask and office invite still run on every hit, because the
hit still goes through `social_ai._finish`. A short TTL bounds how stale a cached answer can be; an entry keeps its
first timestamp, so even a popular question is re-generated every TTL.
"""
from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from typing import Any, Optional

TTL_SECONDS = 600       # a cached answer is served for at most 10 minutes, then re-generated from current data
MAX_ENTRIES = 1000      # oldest entry dropped past this (one process; a simple bound)
MIN_QUESTION_CHARS = 8  # too-short messages ("ok", "hmm") are never cached

_WS = re.compile(r"\s+")
_lock = threading.Lock()
_store: "OrderedDict[str, dict[str, Any]]" = OrderedDict()  # key -> {"reply", "hits", "used_ids", "at"}


def standalone(db: Any, contact: Any, text: str, extracted: Optional[dict[str, Any]] = None) -> bool:
    """Does the answer depend on these words alone? Not after other messages, not for a guest whose name, place, notes …
    the model reads, not with a link to open."""
    from . import social_ai, social_links

    return not (len(social_ai._history(db, contact, 2)) > 1 or social_ai.known_details(contact)
                or any((extracted or {}).values()) or social_links.find_links(text))


def _key(cfg: dict[str, Any], text: str, channel: str = "") -> Optional[str]:
    from .social_ai import _nukta

    norm = _WS.sub(" ", _nukta((text or "").lower())).strip()
    if len(norm) < MIN_QUESTION_CHARS:
        return None
    # the answer depends on the persona prompt: a prompt / knowledge-config change must not serve the old answer
    return f"{hash(cfg.get('prompt', ''))}|{channel}|{norm}"


def get(cfg: dict[str, Any], text: str, channel: str = "") -> Optional[dict[str, Any]]:
    """The cached answer for this question, or None. Expired / absent → None."""
    key = _key(cfg, text, channel)
    if key is None:
        return None
    now = time.monotonic()
    with _lock:
        entry = _store.get(key)
        if entry is None:
            return None
        if now - entry["at"] > TTL_SECONDS:
            _store.pop(key, None)
            return None
        _store.move_to_end(key)
        return {"reply": entry["reply"], "hits": list(entry["hits"]), "used_ids": list(entry["used_ids"])}


def cacheable(outcome: Any) -> bool:
    """True only for a generic knowledge answer that is safe to reuse for any guest."""
    return (outcome.mode == "rag" and outcome.intent == "question"
            and not outcome.handoff and not outcome.action
            and not outcome.variables       # {{fresh_minutes}} etc. change over time
            and not outcome.share_events     # program cards: volatile dates
            and not outcome.error and bool(outcome.hits) and bool((outcome.reply or "").strip()))


def maybe_put(outcome: Any, reply: str) -> None:
    """Store `reply` (the core answer, before the per-guest name/office tails) when it is safe to reuse."""
    if not cacheable(outcome):
        return
    cfg = (outcome.ctx or {}).get("cfg") or {}
    key = _key(cfg, (outcome.ctx or {}).get("cache_text") or "", (outcome.ctx or {}).get("channel") or "")
    if key is None:
        return
    with _lock:
        if key in _store:  # keep the first timestamp so a popular question still expires every TTL
            return
        _store[key] = {"reply": reply, "hits": list(outcome.hits), "used_ids": list(outcome.used_ids),
                       "at": time.monotonic()}
        while len(_store) > MAX_ENTRIES:
            _store.popitem(last=False)


def clear() -> None:
    """Drop everything (tests, or after a knowledge import)."""
    with _lock:
        _store.clear()
