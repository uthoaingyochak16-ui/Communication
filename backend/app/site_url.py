"""The address the software is running on — used for every link the server
writes (password reset, e-mails, registration / verify links, payment return,
workflow e-mails …), so they all point where the app actually runs instead of
a fixed address from .env (or localhost).

Per request, a small middleware (main.py) remembers the site the browser is
on: its Origin, or the Host the request came in on (the frontend proxy keeps
the visitor's Host and adds X-Forwarded-Proto). The last trusted address is
also kept in the database for work that runs without a request (background
e-mails, scheduled jobs).

Order:  this request's site → FRONTEND_BASE_URL (set on purpose) →
        last site seen → PUBLIC_BASE_URL → first CORS origin.

The password-reset link always uses the address the reset was asked from (the user's rule, 2026-11-22) —
also a Cloudflare tunnel link (*.trycloudflare.com) — as long as ALLOWED_HOSTS lets that address in and the app is not
in use on a real domain (reset_base).

A local address (localhost, 127.0.0.1, the containers' own names) is never remembered for work without a
request (reported 2026-11-22: links went to http://127.0.0.1:8000 because the health check came in on it).
"""
from __future__ import annotations

import re
import threading
import time
from contextvars import ContextVar

from .config import settings

LAST_SITE_KEY = "site_base_url_seen"
_BASE_RE = re.compile(r"^https?://[A-Za-z0-9.-]+(:\d+)?$")

# (base, exact_host) for the request being handled
_current: ContextVar[tuple[str, bool] | None] = ContextVar("qf_site_base", default=None)
_last_saved = {"value": "", "at": 0.0}
_lock = threading.Lock()


def clean(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    return url if _BASE_RE.match(url) else ""


def _host(url: str) -> str:
    return re.sub(r"^https?://", "", url).split("/")[0].split(":")[0].lower()


def _exact_hosts() -> set[str]:
    hosts = {h.strip().lower() for h in settings.allowed_host_list if h.strip() and "*" not in h}
    hosts |= {_host(o) for o in settings.cors_origin_list if clean(o)}
    return hosts | {"localhost", "127.0.0.1"}


_LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "backend", "frontend"}


def is_local(base: str) -> bool:
    """An address only this computer / the containers can open — never put it in an e-mail."""
    return _host(base) in _LOCAL_HOSTS


def _wildcard_ok(host: str) -> bool:
    for pattern in settings.allowed_host_list:
        pattern = pattern.strip().lower()
        if pattern == "*" or (pattern.startswith("*.") and host.endswith(pattern[1:])):
            return True
    return False


def base_from_request(headers, url_scheme: str) -> tuple[str, bool] | None:
    """(base, exact) for one request, or None when the address is not trusted."""
    host_header = (headers.get("host") or "").strip()
    host = host_header.split(":")[0].lower()
    exact = _exact_hosts()
    origin = clean(headers.get("origin", ""))
    if origin:
        o_host = _host(origin)
        if o_host in exact:
            return origin, True
        if o_host == host and _wildcard_ok(host):
            return origin, False
    if not host_header or not re.match(r"^[A-Za-z0-9.-]+(:\d+)?$", host_header):
        return None
    proto = (headers.get("x-forwarded-proto") or url_scheme or "http").split(",")[0].strip().lower()
    if proto not in ("http", "https"):
        proto = "http"
    base = f"{proto}://{host_header}"
    if host in exact:
        # the backend's own container name / port is not an address a person can open
        if host in ("backend", "frontend"):
            return None
        return base, True
    if _wildcard_ok(host):
        return base, False
    return None


def set_current(value: tuple[str, bool] | None):
    return _current.set(value)


def reset_current(token) -> None:
    _current.reset(token)


def _public_host() -> str:
    return _host(clean(settings.public_link_base_url))


def _on_public_domain(value: tuple[str, bool] | None) -> bool:
    """The request came in on the program-link domain (which has no control panel)."""
    public = _public_host()
    return bool(value and public and _host(value[0]) == public and clean(settings.admin_base_url))


def remember(db_factory) -> None:
    """Keep the current trusted site in the database (at most every 10 min,
    only when it changed) for links written without a request. A local address never counts."""
    value = _current.get()
    if not value or not value[1] or _on_public_domain(value) or is_local(value[0]):
        return
    base = value[0]
    with _lock:
        if _last_saved["value"] == base and time.time() - _last_saved["at"] < 600:
            return
        _last_saved.update(value=base, at=time.time())
    from . import models

    db = db_factory()
    try:
        row = db.query(models.AppSetting).filter(models.AppSetting.key == LAST_SITE_KEY).first()
        if row is None:
            db.add(models.AppSetting(key=LAST_SITE_KEY, label="Site address (auto)", category="internal", is_secret=False, value=base))
        elif row.value != base:
            row.value = base
        else:
            return
        db.commit()
    except Exception:  # noqa: BLE001 — never break a request over this
        db.rollback()
    finally:
        db.close()


def _last_seen() -> str:
    if _last_saved["value"]:
        return _last_saved["value"]
    try:
        from . import models
        from .database import SessionLocal

        db = SessionLocal()
        try:
            row = db.query(models.AppSetting).filter(models.AppSetting.key == LAST_SITE_KEY).first()
            value = clean(row.value) if row else ""
            return "" if is_local(value) else value
        finally:
            db.close()
    except Exception:  # noqa: BLE001
        return ""


def current_base() -> str:
    """The address this request came in on (its Origin, else Host) — "" outside a request / when not allowed."""
    current = _current.get()
    return current[0] if current else ""


def reset_base() -> str:
    """The address for a password-reset link: the one the reset was asked from. A wildcard address (tunnel) counts
    only while the app has no real domain in use: anyone can write such a Host and get a victim's link sent to it."""
    current = _current.get()
    if current and not current[1]:
        seen = _last_seen()
        if seen and _host(seen) in _exact_hosts():
            return seen
    return current_base() or site_base()


def site_base() -> str:
    """The web address links should use (no trailing slash; "" if unknown). With split domains this is the
    control panel's address, also while a visitor is on the program-link domain."""
    current = _current.get()
    if current and not _on_public_domain(current):
        return current[0]
    fallback = ""
    for candidate in (settings.admin_base_url, settings.frontend_base_url, _last_seen(), settings.public_base_url,
                      settings.cors_origin_list[0] if settings.cors_origin_list else ""):
        base = clean(candidate)
        if base and not is_local(base):
            return base
        fallback = fallback or base
    return fallback


def public_base() -> str:
    """Where program / registration / verify / short links point: PUBLIC_LINK_BASE_URL when set (no control panel
    there), otherwise the site itself."""
    return clean(settings.public_link_base_url) or site_base()
