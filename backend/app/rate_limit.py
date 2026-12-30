from __future__ import annotations

from collections import defaultdict, deque
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request, status

from .config import settings


class InMemoryRateLimiter:
    """Small fixed-window limiter for a single-process API deployment."""

    def __init__(self) -> None:
        self._attempts: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def _key(self, request: Request, scope: str) -> str:
        # X-Forwarded-For is client-supplied and trivially spoofable, so it is only
        # honoured when this backend genuinely sits behind a trusted reverse proxy
        # that sets it itself (TRUST_PROXY_HEADERS=true) — otherwise anyone could send
        # a random value there to dodge the rate limit entirely.
        if settings.trust_proxy_headers:
            forwarded = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
        else:
            forwarded = ""
        address = forwarded or (request.client.host if request.client else "unknown")
        return f"{scope}:{address}"

    def check(
        self, request: Request, *, scope: str, limit: int, window_seconds: int, record: bool = True
    ) -> None:
        self.check_key(self._key(request, scope), limit=limit, window_seconds=window_seconds, record=record)

    def check_key(self, key: str, *, limit: int, window_seconds: int, record: bool = True) -> None:
        now = monotonic()
        cutoff = now - window_seconds

        with self._lock:
            attempts = self._attempts[key]
            while attempts and attempts[0] <= cutoff:
                attempts.popleft()
            if len(attempts) >= limit:
                retry_after = max(1, int(window_seconds - (now - attempts[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="অনেক বেশি অনুরোধ এসেছে। কিছুক্ষণ পর আবার চেষ্টা করুন।",
                    headers={"Retry-After": str(retry_after)},
                )
            if record:
                attempts.append(now)

    def reset(self, request: Request, *, scope: str) -> None:
        self.reset_key(self._key(request, scope))

    def reset_key(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)

    def cleanup(self, max_age_seconds: int = 3600) -> int:
        """Drop empty/stale entries so the dict doesn't grow unbounded across a long
        uptime (many distinct IPs/scopes over time). Safe to call periodically from a
        background job — this is a stand-in for a proper shared store (e.g. Redis) in
        a multi-worker deployment, where this process-local dict wouldn't be
        consistent across workers anyway."""
        now = monotonic()
        cutoff = now - max_age_seconds
        removed = 0
        with self._lock:
            for key in list(self._attempts.keys()):
                attempts = self._attempts[key]
                while attempts and attempts[0] <= cutoff:
                    attempts.popleft()
                if not attempts:
                    del self._attempts[key]
                    removed += 1
        return removed


class SharedRateLimiter(InMemoryRateLimiter):
    """Same limits, but the counters live in PostgreSQL (table rate_limit_hits),
    so every worker and every API container counts together. Sliding window
    estimate: this window's hits + the previous window's hits weighted by how
    much of it still overlaps. If the database cannot be reached the limiter
    falls back to the in-process counters instead of blocking logins."""

    def _windows(self, window_seconds: int) -> tuple[int, int, float]:
        import time as _time

        now = _time.time()
        index = int(now // window_seconds)
        overlap = 1.0 - (now - index * window_seconds) / window_seconds
        # stored as the window's start time (epoch seconds)
        return index * window_seconds, (index - 1) * window_seconds, overlap

    def check_key(self, key: str, *, limit: int, window_seconds: int, record: bool = True) -> None:
        from sqlalchemy import text

        from .database import SessionLocal

        current, previous, overlap = self._windows(window_seconds)
        db = SessionLocal()
        try:
            if record:
                cur = db.execute(text(
                    "INSERT INTO rate_limit_hits (key, window_start, count) VALUES (:k, :w, 1) "
                    "ON CONFLICT (key, window_start) DO UPDATE SET count = rate_limit_hits.count + 1 "
                    "RETURNING count"), {"k": key, "w": current}).scalar() - 1
            else:
                cur = db.execute(text("SELECT count FROM rate_limit_hits WHERE key = :k AND window_start = :w"),
                                 {"k": key, "w": current}).scalar() or 0
            prev = db.execute(text("SELECT count FROM rate_limit_hits WHERE key = :k AND window_start = :w"),
                              {"k": key, "w": previous}).scalar() or 0
            db.commit()
        except Exception:
            db.rollback()
            return super().check_key(key, limit=limit, window_seconds=window_seconds, record=record)
        finally:
            db.close()
        if cur + prev * overlap >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="অনেক বেশি অনুরোধ এসেছে। কিছুক্ষণ পর আবার চেষ্টা করুন।",
                headers={"Retry-After": str(max(1, int(window_seconds * overlap)))},
            )

    def reset_key(self, key: str) -> None:
        from sqlalchemy import text

        from .database import SessionLocal

        super().reset_key(key)
        db = SessionLocal()
        try:
            db.execute(text("DELETE FROM rate_limit_hits WHERE key = :k"), {"k": key})
            db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()

    def cleanup(self, max_age_seconds: int = 3600) -> int:
        from sqlalchemy import text

        from .database import SessionLocal

        removed = super().cleanup(max_age_seconds)
        db = SessionLocal()
        try:
            import time as _time  # no limit window is longer than a day
            res = db.execute(text("DELETE FROM rate_limit_hits WHERE window_start < :cut"),
                             {"cut": int(_time.time()) - 2 * 86400})
            db.commit()
            removed += res.rowcount or 0
        except Exception:
            db.rollback()
        finally:
            db.close()
        return removed


def _choose() -> InMemoryRateLimiter:
    backend = (settings.rate_limit_backend or "auto").lower()
    if backend == "database" or (backend == "auto" and settings.database_url.startswith("postgresql")):
        return SharedRateLimiter()
    return InMemoryRateLimiter()


rate_limiter = _choose()
