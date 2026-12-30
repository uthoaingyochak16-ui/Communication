"""One run at a time for a scheduled job, whichever server worker's scheduler fires it.

Every uvicorn worker runs the same APScheduler jobs, so without a lock two workers fetch the same Meta data at the same
moment and the second insert fails on a unique key. PostgreSQL: a session advisory lock held on a connection of its
own (so the lock and its release always use the same connection, whatever the job's Session does with its own).
SQLite (tests / one process): always runs.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, contextmanager
from functools import wraps
from typing import AsyncIterator, Iterator

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .database import engine

logger = logging.getLogger(__name__)

# keys in use elsewhere: 735_201 … 735_208 (social_comments, social_posts, social_bot, social_post_ai, social_semantic,
# program_sheet, builtin_data)
PAGE_INSIGHTS = 735_211
REVIEWS = 735_212
LEAD_ADS = 735_213
# 735_214 topic_docs, 735_215 social_posts sync
NOTIFY_LISTS = 735_222
OPTIN_RENEW = 735_223
HERMES_REPORT = 735_224
INSIGHTS_SLA = 735_225
INSIGHTS_WEEKLY = 735_226
GUEST_PROGRESS = 735_227
KNOWLEDGE_BUILDER = 735_228
PAYMENT_FOLLOWUP = 735_241


@contextmanager
def hold(key: int, wait: bool = False) -> Iterator[bool]:
    """Same as only_one, for code that is not async; wait=True waits for the other worker (pg_advisory_lock).
    Live bug (12 Dec 2026): jobs took the lock with their own Session and released it after a commit — on ANOTHER
    pooled connection — so the lock stayed held for ever and the post sync / comment check silently stopped."""
    if engine.dialect.name != "postgresql":
        yield True
        return
    conn = engine.connect()
    try:
        sql = "SELECT pg_advisory_lock(:k)" if wait else "SELECT pg_try_advisory_lock(:k)"
        got = True if wait else bool(conn.execute(text(sql), {"k": key}).scalar())
        if wait:
            conn.execute(text(sql), {"k": key})
        conn.commit()
        try:
            yield got
        finally:
            if got:
                conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": key})
                conn.commit()
    finally:
        conn.close()


@asynccontextmanager
async def only_one(key: int) -> AsyncIterator[bool]:
    """`async with only_one(KEY) as mine:` — mine is False when another worker is already running the job."""
    if engine.dialect.name != "postgresql":
        yield True
        return
    conn = engine.connect()
    try:
        got = bool(conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": key}).scalar())
        conn.commit()
        try:
            yield got
        finally:
            if got:
                conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": key})
                conn.commit()
    finally:
        conn.close()


GUEST_WAIT_SECONDS = 180  # longer than one AI reply; then the message is handled anyway, never lost
_guest_conn = None  # one connection a worker for every guest lock (event-loop thread only), not one a guest


def _guest_sql(fn: str, name: str) -> bool:
    global _guest_conn
    if _guest_conn is None:
        _guest_conn = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
    try:
        return bool(_guest_conn.execute(text(f"SELECT {fn}(hashtextextended(:n, 0))"), {"n": name}).scalar())
    except Exception:
        _guest_conn.invalidate()  # a dead connection held its locks no more
        _guest_conn.close()
        _guest_conn = None
        raise


@asynccontextmanager
async def guest(name: str) -> AsyncIterator[None]:
    """One message of a guest at a time over ALL server workers (the caller's asyncio lock covers its own worker)."""
    got = False
    if engine.dialect.name == "postgresql":
        deadline = asyncio.get_running_loop().time() + GUEST_WAIT_SECONDS
        try:
            while not (got := _guest_sql("pg_try_advisory_lock", name)):
                if asyncio.get_running_loop().time() > deadline:
                    logger.warning("guest lock not free after %ss: handled without it", GUEST_WAIT_SECONDS)
                    break
                await asyncio.sleep(0.3)
        except SQLAlchemyError:  # no lock is better than a lost message
            logger.exception("guest lock could not be taken")
    try:
        yield
    finally:
        if got:
            try:
                _guest_sql("pg_advisory_unlock", name)
            except SQLAlchemyError:
                logger.exception("guest lock: connection lost (the lock went with it)")


def single(key: int):
    """`@single(KEY)` on a scheduled job (async or not): a worker that finds it running elsewhere does nothing."""
    def wrap(fn):
        if asyncio.iscoroutinefunction(fn):
            @wraps(fn)
            async def run(*args, **kwargs):
                async with only_one(key) as mine:
                    return await fn(*args, **kwargs) if mine else None
        else:
            @wraps(fn)
            def run(*args, **kwargs):
                with hold(key) as mine:
                    return fn(*args, **kwargs) if mine else None
        return run
    return wrap
