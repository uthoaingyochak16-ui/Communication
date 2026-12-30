"""Token counts of the AI calls made for one piece of work (e.g. one Social Inbox reply).

    with_usage = llm_usage.collect()        # start counting in this task
    ... every provider call adds to it (routers/agent.py → note()) ...
    with_usage == {"calls": 2, "input": 1840, "output": 212, "cache_read": 1200, "cache_write": 0}

* input       — prompt tokens that were NOT served from the provider's cache
* cache_read  — prompt tokens served from the cache (cheaper)
* cache_write — prompt tokens written into the cache (Anthropic only)
* output      — tokens the model wrote

A reply can need several calls (answer, rule check, rewrite, intent check); the numbers are their sum.
"""
from __future__ import annotations

from contextvars import ContextVar
from typing import Any, Callable, Optional

_current: ContextVar[Optional[dict[str, int]]] = ContextVar("qf_llm_usage", default=None)
_listener: ContextVar[Optional[Callable[[dict[str, int]], None]]] = ContextVar("qf_llm_usage_listener", default=None)

KEYS = ("calls", "input", "output", "cache_read", "cache_write")


def collect(on_change: Optional[Callable[[dict[str, int]], None]] = None) -> dict[str, int]:
    """Start counting for the current task (and the tasks it starts). Returns the live totals.
    `on_change(totals)` is called after every AI call — e.g. to show the running count live."""
    totals = {k: 0 for k in KEYS}
    _current.set(totals)
    _listener.set(on_change)
    return totals


def _int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def parse(provider: str, body: dict[str, Any]) -> dict[str, int]:
    """One provider response's usage, in the common shape (missing numbers = 0)."""
    body = body if isinstance(body, dict) else {}
    if provider == "anthropic":
        u = body.get("usage") or {}
        return {"input": _int(u.get("input_tokens")), "output": _int(u.get("output_tokens")),
                "cache_read": _int(u.get("cache_read_input_tokens")),
                "cache_write": _int(u.get("cache_creation_input_tokens"))}
    if provider == "gemini":
        u = body.get("usageMetadata") or {}
        cached = _int(u.get("cachedContentTokenCount"))
        return {"input": max(0, _int(u.get("promptTokenCount")) - cached),
                "output": _int(u.get("candidatesTokenCount")) + _int(u.get("thoughtsTokenCount")),
                "cache_read": cached, "cache_write": 0}
    u = body.get("usage") or {}  # OpenAI-compatible: cached tokens are counted inside prompt_tokens
    cached = _int((u.get("prompt_tokens_details") or {}).get("cached_tokens") or u.get("prompt_cache_hit_tokens"))
    return {"input": max(0, _int(u.get("prompt_tokens")) - cached), "output": _int(u.get("completion_tokens")),
            "cache_read": cached, "cache_write": 0}


def note(provider: str, body: dict[str, Any], config: Optional[dict[str, Any]] = None) -> None:
    """Add one call's usage to the running totals (no-op when nobody is counting) and, with the call's config, to the
    per-person / per-model ledger (ai_usage.py)."""
    try:
        part = parse(provider, body)
    except Exception:  # noqa: BLE001 - counting must never break a reply
        return
    if config is not None:
        from . import ai_usage

        ai_usage.record(config, part)
    totals = _current.get()
    if totals is None:
        return
    totals["calls"] += 1
    for key, value in part.items():
        totals[key] += value
    listener = _listener.get()
    if listener is not None:
        try:
            listener(dict(totals))
        except Exception:  # noqa: BLE001 - showing the count must never break a reply
            pass


def summary(totals: Optional[dict[str, int]]) -> Optional[dict[str, int]]:
    """What is stored in the log: None when no AI call was made."""
    if not totals or not totals.get("calls"):
        return None
    return {k: int(totals.get(k, 0)) for k in KEYS}
