"""Omni Agent bridge — Social Inbox ar AI agent er sathe Omni Agent (alada AI agent app) jora.

Omni Agent main app e ekjon bot staff user hishebe login kore inbox pore (agei chilo). Ei bridge ja jog kore:
  * Notify: notun guest message / post comment ashlei Omni ke shathe shathe janano (Omni 1 second er moddhe uttor dey)
  * AI label: Omni er reply inbox e "AI" (sent_by = ai) hishebe dekhay, staff er reply hishebe na — tai conversation
    pause hoy na ar staff bujhe kon ta AI
  * Hand-off: Omni manush chaile inbox e "স্টাফ দরকার" flag (needs_agent) — built-in AI er motoi
  * Takeover: Omni chalu thakle built-in AI / auto-message reply dey na (duto AI ek guest ke duibar uttor dibe na).
    Lead extraction, notification, lead rule, guest profile — shob ager motoi chole.
    Omni `fallback_minutes` er beshi chup thakle (heartbeat nei) built-in AI nijei abar reply dey.

Settings: app_settings
  omni_agent            JSON (Omni URL, bot user, switch)
  omni_agent_token      Omni er notify token (is_secret -> vault e encrypt)
  omni_agent_heartbeat  Omni shesh kokhon jogajog korechhe (30s e ekbar lekha)
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from typing import Any, Optional
from urllib.parse import urlparse

import httpx
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import models
from .database import SessionLocal

logger = logging.getLogger(__name__)

KEY, TOKEN_KEY, BEAT_KEY, PASS_KEY = "omni_agent", "omni_agent_token", "omni_agent_heartbeat", "omni_agent_password"
CHANNELS = ("messenger", "instagram", "whatsapp")
DEFAULT: dict[str, Any] = {
    "enabled": False,          # puro bridge (notify + takeover)
    "omni_url": "",            # jemon http://127.0.0.1:8000 (Omni Agent backend)
    "bot_username": "",        # je main-app user diye Omni login kore
    "takeover": True,          # Omni chalu thakle built-in AI / auto-message reply dibe na
    "notify": True,            # notun message / comment e Omni ke shathe shathe janano
    "channels": {c: True for c in CHANNELS},
    "fallback_minutes": 2,     # Omni eto minute chup thakle built-in AI abar reply dey
    "omni_email": "",          # AI এজেন্ট section: main app ei Omni login diye Omni er page gulo dekhay
}
_CACHE_SECONDS = 10
_cache: dict[str, Any] = {"at": 0.0, "cfg": None, "token": "", "beat": None}
_cache_lock = threading.Lock()
_beat_written = 0.0
_tasks: set[asyncio.Task] = set()


# ── settings ─────────────────────────────────────────────────────────────


def _row(db: Session, key: str) -> Optional[models.AppSetting]:
    return db.query(models.AppSetting).filter(models.AppSetting.key == key).first()


def _json(row: Optional[models.AppSetting]) -> dict[str, Any]:
    if not row or not row.value:
        return {}
    try:
        value = json.loads(row.value)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def validate_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.netloc or u.username or u.password or u.query or u.fragment:
        raise ValueError("Omni URL হবে http(s)://host[:port] (যেমন http://127.0.0.1:8000)")
    return f"{u.scheme}://{u.netloc}{u.path.rstrip('/')}"


def sanitize(data: dict[str, Any], current: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    base = {**DEFAULT, **(current or {})}
    out: dict[str, Any] = {}
    for key in ("enabled", "takeover", "notify"):
        out[key] = bool(data.get(key, base[key]))
    out["omni_url"] = validate_url(str(data.get("omni_url", base["omni_url"]) or ""))
    out["bot_username"] = str(data.get("bot_username", base["bot_username"]) or "").strip()[:200]
    out["omni_email"] = str(data.get("omni_email", base["omni_email"]) or "").strip()[:200]
    channels = data.get("channels") if isinstance(data.get("channels"), dict) else base["channels"]
    out["channels"] = {c: bool((channels or {}).get(c, True)) for c in CHANNELS}
    try:
        out["fallback_minutes"] = max(1, min(int(data.get("fallback_minutes", base["fallback_minutes"])), 60))
    except (TypeError, ValueError):
        out["fallback_minutes"] = DEFAULT["fallback_minutes"]
    return out


def load_config(db: Session) -> dict[str, Any]:
    return sanitize(_json(_row(db, KEY)))


def _token(db: Session) -> str:
    row = _row(db, TOKEN_KEY)
    return (row.value or "") if row else ""


def _secret(db: Session, key: str, label: str, value: str) -> None:
    row = _row(db, key)
    if row is None:
        db.add(models.AppSetting(key=key, label=label, category="social", is_secret=True, value=value))
    else:
        row.value = value


def save_config(db: Session, data: dict[str, Any], token: Optional[str] = None, clear_token: bool = False,
                password: Optional[str] = None, clear_password: bool = False) -> dict[str, Any]:
    clean = sanitize(data, load_config(db))
    row = _row(db, KEY)
    payload = json.dumps(clean, ensure_ascii=False)
    if row is None:
        db.add(models.AppSetting(key=KEY, label="Omni Agent bridge", category="social", is_secret=False, value=payload))
    else:
        row.value = payload
    if token or clear_token:
        _secret(db, TOKEN_KEY, "Omni Agent notify token", "" if clear_token else token.strip()[:300])
    if password or clear_password:
        _secret(db, PASS_KEY, "Omni Agent login password", "" if clear_password else password[:300])
    db.commit()
    invalidate()
    _service["token"] = None          # login bodlale notun token
    return clean


def invalidate() -> None:
    with _cache_lock:
        _cache["at"] = 0.0


def cached(db: Optional[Session] = None) -> tuple[dict[str, Any], str, Optional[dict[str, Any]]]:
    """(config, token, heartbeat) — 10 second cache (inbox er protiti message e DB porte hoy na)."""
    with _cache_lock:
        if _cache["cfg"] is not None and time.monotonic() - _cache["at"] < _CACHE_SECONDS:
            return _cache["cfg"], _cache["token"], _cache["beat"]
    own = db is None
    session = SessionLocal() if own else db
    try:
        cfg, token, beat = load_config(session), _token(session), _json(_row(session, BEAT_KEY)) or None
    finally:
        if own:
            session.close()
    with _cache_lock:
        _cache.update(at=time.monotonic(), cfg=cfg, token=token, beat=beat)
    return cfg, token, beat


# ── who is Omni / is it alive ────────────────────────────────────────────


def is_bot(cfg: dict[str, Any], user: models.User) -> bool:
    name = (cfg.get("bot_username") or "").strip().lower()
    return bool(name) and name in {(user.username or "").strip().lower(), (user.email or "").strip().lower()}


def online(cfg: dict[str, Any], beat: Optional[dict[str, Any]]) -> bool:
    if not beat or not beat.get("at"):
        return False
    return time.time() - float(beat["at"]) < cfg["fallback_minutes"] * 60


def record_heartbeat(db: Session, user: models.User, stats: Optional[dict[str, Any]] = None) -> None:
    """Omni proti cycle e dake; DB te 30 second e ekbar (onno worker o dekhe)."""
    global _beat_written
    beat = {"at": time.time(), "user": user.username or user.email, "stats": {k: v for k, v in (stats or {}).items()
                                                                         if isinstance(v, (int, float, str, type(None)))}}
    with _cache_lock:
        if _cache["cfg"] is not None:
            _cache["beat"] = beat
    if time.time() - _beat_written < 30:
        return
    row = _row(db, BEAT_KEY)
    payload = json.dumps(beat, ensure_ascii=False)
    if row is None:
        db.add(models.AppSetting(key=BEAT_KEY, label="Omni Agent heartbeat", category="social", is_secret=False, value=payload))
    else:
        row.value = payload
    db.commit()
    _beat_written = time.time()


def takes_over(db: Session, contact: models.SocialContact) -> bool:
    """True = ei guest ke Omni uttor dibe; built-in AI / auto-message chup thakbe."""
    cfg, _token_value, beat = cached(db)
    return bool(cfg["enabled"] and cfg["takeover"] and cfg["channels"].get(contact.channel)
                and contact.channel in CHANNELS and online(cfg, beat))


# ── AI এজেন্ট section: main app -> Omni API (service login) ──────────────

_service: dict[str, Any] = {"token": None, "at": 0.0, "key": None}
_service_lock = asyncio.Lock()


class OmniUnavailable(Exception):
    """Omni bondho / setup kora nei / login bhul — main app e 502 hishebe dekhano hoy (401 na: main app logout korbe na)."""


def service_config(db: Session) -> tuple[str, str, str]:
    cfg = load_config(db)
    row = _row(db, PASS_KEY)
    return cfg["omni_url"], cfg["omni_email"], (row.value or "") if row else ""


async def service_token(url: str, email: str, password: str, force: bool = False) -> str:
    """Omni JWT (Omni er login), 6 ghonta cache; force = notun login."""
    if not (url and email and password):
        raise OmniUnavailable("Omni Agent সংযোগ সেট করা নেই — AI এজেন্ট → সংযোগ ও সেটআপ-এ Omni URL, ইমেইল ও পাসওয়ার্ড দিন")
    key = f"{url}|{email}|{hash(password)}"
    async with _service_lock:
        if not force and _service["token"] and _service["key"] == key and time.time() - _service["at"] < 6 * 3600:
            return _service["token"]
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.post(f"{url}/api/v1/auth/login", json={"email": email, "password": password})
        except httpx.HTTPError as exc:
            raise OmniUnavailable(f"Omni Agent-এ সংযোগ হচ্ছে না ({type(exc).__name__}) — Omni চালু আছে তো?") from exc
        if r.status_code != 200:
            raise OmniUnavailable("Omni Agent-এ লগইন হয়নি — AI এজেন্ট → সংযোগ ও সেটআপ-এ ইমেইল / পাসওয়ার্ড ঠিক করুন")
        data = r.json()
        _service.update(token=data["access_token"], at=time.time(), key=key, user=data.get("user") or {})
        return _service["token"]


# ── notify Omni ──────────────────────────────────────────────────────────


async def _post(url: str, token: str, body: dict[str, Any]) -> None:
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.post(f"{url}/api/v1/main-app/notify", json=body, headers={"X-Omni-Notify-Token": token})
        if r.status_code >= 400:
            logger.warning("omni notify answered %s", r.status_code)
    except httpx.HTTPError as exc:
        logger.info("omni notify failed (%s) — Omni will still pick it up on its next poll", type(exc).__name__)


def notify(kind: str, ref: Optional[int] = None, db: Optional[Session] = None) -> None:
    """Fire-and-forget (inbox kokhono Omni er jonno opekkha kore na). Bondho / token nei -> kichu na."""
    try:
        cfg, token, _beat = cached(db)
        if not (cfg["enabled"] and cfg["notify"] and cfg["omni_url"] and token):
            return
        body = {"kind": kind, "id": ref}
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            threading.Thread(target=lambda: asyncio.run(_post(cfg["omni_url"], token, body)), daemon=True).start()
            return
        task = loop.create_task(_post(cfg["omni_url"], token, body))
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)
    except Exception:  # noqa: BLE001 - the inbox must never break because of Omni
        logger.exception("omni notify skipped")


async def ping(db: Session) -> dict[str, Any]:
    """'Test' button: Omni URL + token thik ache ki na."""
    cfg, token = load_config(db), _token(db)
    if not cfg["omni_url"]:
        return {"ok": False, "error": "Omni URL দিন"}
    if not token:
        return {"ok": False, "error": "Omni notify token দিন (Omni ড্যাশবোর্ড → Channels → Main app থেকে)"}
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            r = await client.get(f"{cfg['omni_url']}/api/v1/main-app/notify", headers={"X-Omni-Notify-Token": token})
    except httpx.HTTPError as exc:
        return {"ok": False, "error": f"Omni-তে সংযোগ হচ্ছে না ({type(exc).__name__})"}
    if r.status_code == 401:
        return {"ok": False, "error": "Notify token ঠিক নয় — Omni ড্যাশবোর্ড → Channels → Main app থেকে নতুন token বানিয়ে এখানে দিন"}
    if r.status_code != 200:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = r.text[:200]
        return {"ok": False, "error": f"Omni উত্তর দিয়েছে {r.status_code}: {detail}"}
    data = r.json()
    return {"ok": True, "organization": data.get("organization"), "connector_enabled": data.get("connector_enabled")}


def status(db: Session) -> dict[str, Any]:
    cfg, token, beat = load_config(db), _token(db), _json(_row(db, BEAT_KEY)) or None
    with _cache_lock:  # this worker may know a newer heartbeat than the DB
        if _cache["beat"] and (not beat or _cache["beat"].get("at", 0) > beat.get("at", 0)):
            beat = _cache["beat"]
    bot = None
    if cfg["bot_username"]:
        name = cfg["bot_username"].lower()
        user = db.query(models.User).filter((func.lower(models.User.username) == name) | (func.lower(models.User.email) == name)).first()
        bot = {"found": user is not None, "name": (user.name if user else None)}
    is_online = online(cfg, beat)
    return {
        "config": cfg, "token_set": bool(token), "token_hint": ("…" + token[-4:]) if token else "",
        "online": is_online, "last_seen": beat.get("at") if beat else None, "stats": (beat or {}).get("stats") or {},
        "bot": bot, "active": bool(cfg["enabled"] and cfg["takeover"] and is_online),
        "login_set": bool(cfg["omni_email"] and _row(db, PASS_KEY) and _row(db, PASS_KEY).value),
    }
