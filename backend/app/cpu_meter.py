"""Which work uses the server's CPU, per feature and per task (Settings → Resource ব্যবহার).

Every request, scheduled job and AI reply says what it is while it runs (`track(feature, task)`). A sampler thread
reads this process's CPU time once a second and shares the CPU used in that second equally among the work running
at that moment; CPU used while nothing was registered goes to ("other", "system"). The totals are written to the
table feature_cpu_usage every 30 seconds, one row per day + feature + task (key "YYYY-MM-DD|feature|task").

Approximate by design: two pieces of work running at the same second share it equally. Each server worker process
measures itself and adds to the same rows, so the totals cover all workers. AI model calls themselves run on the
provider's servers: our CPU is only the preparation (search, checks) — see the token figures for the model's share.
"""
from __future__ import annotations

import asyncio
import functools
import itertools
import logging
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from typing import Any, Callable, Iterator, Optional

from sqlalchemy import text

from .models import BD_TZ

logger = logging.getLogger(__name__)

SAMPLE_SECONDS = 1.0
FLUSH_SECONDS = 30.0

_lock = threading.Lock()
_active: dict[int, tuple[str, str, int]] = {}  # token -> (feature, task, owner)
_totals: dict[tuple[str, str], list[float]] = {}  # (feature, task) -> [cpu seconds, calls] not yet written
_tokens = itertools.count(1)
_current: ContextVar[Optional[int]] = ContextVar("qf_cpu_work", default=None)
_started = False


def _owner() -> int:
    try:
        task = asyncio.current_task()
    except RuntimeError:
        task = None
    return id(task) if task is not None else threading.get_ident()


@contextmanager
def track(feature: str, task: str) -> Iterator[None]:
    """Count the CPU used while this block runs under (feature, task). Nested blocks of the same request / job take
    over from the outer one until they end (an AI reply inside an incoming message counts as the AI reply)."""
    token = next(_tokens)
    owner = _owner()
    outer = _current.get()
    paused = None
    with _lock:
        if outer is not None and outer in _active and _active[outer][2] == owner:
            paused = _active.pop(outer)
        _active[token] = (feature[:16], task[:20], owner)
    reset = _current.set(token)
    try:
        yield
    finally:
        _current.reset(reset)
        with _lock:
            _active.pop(token, None)
            slot = _totals.setdefault((feature[:16], task[:20]), [0.0, 0])
            slot[1] += 1
            if paused is not None:
                _active[outer] = paused


def current() -> tuple[str, str]:
    """(feature, task) of the work running in this request / job / reply ("", "" outside any)."""
    token = _current.get()
    if token is None:
        return "", ""
    with _lock:
        item = _active.get(token)
    return (item[0], item[1]) if item else ("", "")


def tracked(feature: str, task: str) -> Callable:
    """Decorator form of `track` for sync and async functions."""
    def wrap(fn: Callable) -> Callable:
        if asyncio.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def run_async(*args: Any, **kwargs: Any) -> Any:
                with track(feature, task):
                    return await fn(*args, **kwargs)
            return run_async

        @functools.wraps(fn)
        def run_sync(*args: Any, **kwargs: Any) -> Any:
            with track(feature, task):
                return fn(*args, **kwargs)
        return run_sync
    return wrap


# ── what an HTTP request is ───────────────────────────────────────────────

# longest prefix first; anything not listed: the first path segment decides (see FEATURE_OF)
ROUTES: list[tuple[str, str, str]] = sorted([
    ("/api/social/ai/trainer", "ai", "trainer_chat"),
    ("/api/activity", "reports", "activity_journal"),
    ("/api/insights", "reports", "insights"),
    ("/api/public/feedback", "reports", "insights"),
    ("/api/admin/data-compression", "other", "data_compression"),
    ("/api/social/ai/test-chat", "ai", "test_chat"),
    ("/api/social/ai/semantic", "ai", "semantic_search"),
    ("/api/social/ai/builtin", "ai", "builtin_data"),
    ("/api/social/ai", "ai", "ai_pages"),
    ("/api/social/suggest", "ai", "reply_suggestions"),
    ("/api/suggest", "ai", "reply_suggestions"),
    ("/api/knowledge", "ai", "knowledge"),
    ("/api/agent-actions", "ai", "ai_chat"),
    ("/api/agent-tools", "ai", "ai_chat"),
    ("/api/agent", "ai", "ai_chat"),
    ("/api/workflows", "ai", "workflows"),
    ("/api/omni", "ai", "omni"),
    ("/api/hermes", "ai", "hermes"),
    ("/api/social/omni", "ai", "omni"),
    ("/api/claude", "ai", "claude_connect"),
    ("/api/social/telegram", "social", "telegram_setup"),
    ("/api/social/notify", "social", "notify_lists"),
    ("/api/social/webhook", "social", "webhook"),
    ("/api/social/comments", "social", "comments"),
    ("/api/social/posts", "social", "posts"),
    ("/api/social/page-insights", "social", "page_insights"),
    ("/api/social/reviews", "social", "reviews"),
    ("/api/social/lead-ads", "social", "lead_ads"),
    ("/api/social/labels", "social", "labels"),
    ("/api/social/chat-buttons", "social", "chat_buttons"),
    ("/api/social/comment-filter", "social", "comment_filter"),
    ("/api/social/leads", "social", "leads"),
    ("/api/social/guests", "social", "guest_profiles"),
    ("/api/social/export", "social", "export"),
    ("/api/social", "social", "inbox"),
], key=lambda r: -len(r[0]))
FEATURE_OF = {
    "users": "users", "groups": "users", "roles": "users", "auth": "users", "user-fields": "users", "super-admins": "users",
    "access-grants": "users", "directory": "users", "nav": "users",
    "customers": "guest_profiles", "customer-fields": "guest_profiles", "followups": "guest_profiles",
    "tasks": "tasks", "call-logs": "tasks", "calls": "tasks", "performance": "tasks", "stages": "tasks",
    "reports": "reports", "dashboard": "reports", "sheets": "reports", "program-sheets": "programs",
    "projects": "programs", "registrations": "programs", "public": "programs",
    "chat": "chat", "feed": "chat", "notifications": "chat", "banners": "chat",
}


def label_for(path: str) -> tuple[str, str]:
    for prefix, feature, task in ROUTES:
        if path == prefix or path.startswith(prefix + "/"):
            return feature, task
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 2 and parts[0] == "api":
        return FEATURE_OF.get(parts[1], "other"), parts[1][:20]
    if path.startswith("/uploads"):
        return "other", "files"
    return "other", "pages"


class Middleware:
    """ASGI middleware: every HTTP request is tracked under its feature / task (websockets are left out)."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        feature, task = label_for(scope.get("path") or "")
        from . import ai_usage

        ai_usage.begin()  # whose AI calls these are (auth fills it in)
        with track(feature, task):
            return await self.app(scope, receive, send)


# ── scheduled jobs ───────────────────────────────────────────────────────

JOBS: dict[str, tuple[str, str]] = {
    "check_due_reminders": ("tasks", "reminders"),
    "daily_report_reminders": ("reports", "report_reminders"),
    "workflow_runs": ("ai", "workflow_runs"),
    "activity_journal": ("reports", "activity_journal"),
    "insights_sla": ("reports", "insights_sla"),
    "insights_weekly": ("reports", "insights"),
    "guest_progress_reminders": ("reports", "guest_progress"),
    "publish_container_cpu_usage": ("other", "system"),
    "email_outbox": ("other", "email"),
    "payment_followup": ("programs", "payment_followup"),
    "social_reply_overdue": ("social", "auto_reply"),
    "social_comment_poll": ("social", "comment_poll"),
    "social_post_sync": ("social", "post_sync"),
    "social_page_insights": ("social", "page_insights"),
    "social_reviews": ("social", "reviews"),
    "social_lead_ads": ("social", "lead_ads"),
    "program_sheet_sync": ("ai", "data_refresh"),
    "program_sheet_tidy": ("ai", "data_refresh"),
    "builtin_data_sync": ("ai", "data_refresh"),
    "ai_semantic_index": ("ai", "semantic_index"),
    "social_post_ai": ("ai", "comment_agent"),
    "hermes_daily_report": ("ai", "hermes"),
    "hermes_morning_brief": ("ai", "hermes"),
    "knowledge_builder": ("ai", "knowledge_builder"),
    "chat_compact": ("ai", "chat_compact"),
    "topic_docs": ("ai", "topic_docs"),
    "video_library": ("ai", "video_library"),
    "notify_lists_check": ("social", "notify_lists"),
    "social_optin_renew": ("social", "optin"),
    "hermes_commands_poll": ("ai", "hermes_commands"),
    "data_compression": ("other", "data_compression"),
}


def wrap_scheduler(scheduler: Any) -> None:
    """Track every job added to the scheduler (before it starts)."""
    for job in scheduler.get_jobs():
        feature, task = JOBS.get(job.id, ("other", job.id[:20]))
        job.modify(func=tracked(feature, task)(job.func))


# ── sampling and writing ─────────────────────────────────────────────────


def _sample_forever() -> None:
    last = time.process_time()
    last_flush = time.monotonic()
    while True:
        time.sleep(SAMPLE_SECONDS)
        now = time.process_time()
        used, last = max(0.0, now - last), now
        with _lock:
            running = [(f, t) for f, t, _o in _active.values()] or [("other", "system")]
            share = used / len(running)
            for key in running:
                _totals.setdefault(key, [0.0, 0])[0] += share
        if time.monotonic() - last_flush >= FLUSH_SECONDS:
            last_flush = time.monotonic()
            try:
                flush()
            except Exception:  # noqa: BLE001 - measuring must never hurt the app
                logger.warning("CPU usage could not be written", exc_info=True)
            from . import ai_usage

            ai_usage.flush()  # who used which AI model (never raises)


def flush() -> int:
    """Write what was measured since the last write. Returns how many rows were touched."""
    from .database import SessionLocal

    with _lock:
        pending = {k: v for k, v in _totals.items() if v[0] > 0 or v[1] > 0}
        _totals.clear()
    if not pending:
        return 0
    day = datetime.now(BD_TZ).date().isoformat()
    now = datetime.now(BD_TZ).replace(tzinfo=None)
    sql = text(
        "INSERT INTO feature_cpu_usage (feature, cpu_seconds, request_count, updated_at) VALUES (:k, :cpu, :n, :at) "
        "ON CONFLICT (feature) DO UPDATE SET cpu_seconds = feature_cpu_usage.cpu_seconds + excluded.cpu_seconds, "
        "request_count = feature_cpu_usage.request_count + excluded.request_count, updated_at = excluded.updated_at")
    with SessionLocal() as db:
        for (feature, task), (cpu, calls) in pending.items():
            db.execute(sql, {"k": f"{day}|{feature}|{task}"[:40], "cpu": float(cpu), "n": int(calls), "at": now})
        db.commit()
    return len(pending)


def start() -> None:
    """Start the sampler once per process."""
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_sample_forever, name="cpu-meter", daemon=True).start()


def add(feature: str, task: str, cpu_seconds: float, calls: int = 0) -> None:
    """Add a measured amount directly (tests, or work measured elsewhere)."""
    with _lock:
        slot = _totals.setdefault((feature[:16], task[:20]), [0.0, 0])
        slot[0] += cpu_seconds
        slot[1] += calls
