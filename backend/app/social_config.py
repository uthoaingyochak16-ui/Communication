"""Messenger / WhatsApp credentials, editable from the web app (Settings → Social Inbox).

Values live in the `app_settings` table. Environment variables (META_*, MESSENGER_PAGE_TOKEN,
WHATSAPP_*) are still honoured as a fallback so older deployments keep working, but nothing
has to be set in .env any more.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import threading
import time
from typing import Optional

from .config import settings
from .database import SessionLocal
from . import models, social_channels, vault

# field -> (label, is_secret, env fallback attribute)
FIELDS: dict[str, tuple[str, bool, str]] = {
    "messenger_page_token": ("Messenger Page Access Token", True, "messenger_page_token"),
    "whatsapp_token": ("WhatsApp Access Token", True, "whatsapp_token"),
    "whatsapp_phone_number_id": ("WhatsApp Phone Number ID", False, "whatsapp_phone_number_id"),
    "meta_verify_token": ("Meta Webhook Verify Token", True, "meta_verify_token"),
    "meta_app_secret": ("Meta App Secret", True, "meta_app_secret"),
    "meta_graph_version": ("Meta Graph API version", False, "meta_graph_version"),
}
_GRAPH_VERSION = re.compile(r"^v\d{1,2}\.\d{1,2}$")
_TTL = 20.0
_lock = threading.Lock()
_cache: dict = {"at": 0.0, "values": {}}


def _key(field: str) -> str:
    return f"social_{field}"


def _load_from_db() -> dict[str, str]:
    db = SessionLocal()
    try:
        rows = db.query(models.AppSetting).filter(models.AppSetting.key.in_([_key(f) for f in FIELDS])).all()
        return {r.key[len("social_"):]: (r.value or "") for r in rows}
    finally:
        db.close()


def invalidate() -> None:
    with _lock:
        _cache["at"] = 0.0


def get() -> dict[str, str]:
    """Effective values: what was saved in Settings wins, .env is the fallback."""
    with _lock:
        if time.monotonic() - _cache["at"] < _TTL:
            return dict(_cache["values"])
    stored = _load_from_db()
    values = {}
    for field, (_label, _secret, env_attr) in FIELDS.items():
        values[field] = (stored.get(field) or "").strip() or str(getattr(settings, env_attr, "") or "")
    if not values["meta_graph_version"]:
        values["meta_graph_version"] = "v21.0"
    with _lock:
        _cache.update(at=time.monotonic(), values=values)
    return dict(values)


def messenger_ready(cfg: Optional[dict] = None) -> bool:
    cfg = cfg or get()
    return bool(cfg["messenger_page_token"])


def whatsapp_ready(cfg: Optional[dict] = None) -> bool:
    cfg = cfg or get()
    return bool(cfg["whatsapp_token"] and cfg["whatsapp_phone_number_id"])


def mask(value: str) -> str:
    return "" if not value else ("•" * 8 + value[-4:] if len(value) > 8 else "•" * len(value))


def describe(db) -> dict:
    """What the Settings screen shows. Secrets are never sent back, only a hint."""
    invalidate()
    cfg = get()
    stored = {r.key[len("social_"):]: (r.value or "") for r in db.query(models.AppSetting).filter(
        models.AppSetting.key.in_([_key(f) for f in FIELDS])).all()}
    out = {}
    for field, (label, secret, _env) in FIELDS.items():
        value = cfg[field]
        out[field] = {
            "label": label,
            "secret": secret,
            "is_set": bool(value),
            "from_env": field != "meta_graph_version" and bool(value) and not (stored.get(field) or "").strip(),
            "hint": mask(value) if secret else None,
            "value": None if secret else value,
        }
    return out


def save(db, changes: dict, clear: list[str]) -> None:
    """changes: field -> new value (only provided fields are touched). clear: fields to empty."""
    unknown = (set(changes) | set(clear)) - set(FIELDS)
    if unknown:
        raise ValueError(f"অজানা ফিল্ড: {', '.join(sorted(unknown))}")
    for field, raw in changes.items():
        value = ("" if raw is None else str(raw)).strip()
        if not value:
            continue  # blank = keep what is saved
        if field == "meta_graph_version" and not _GRAPH_VERSION.match(value):
            raise ValueError("Graph API version এভাবে দিন: v21.0")
        if field == "whatsapp_phone_number_id" and not value.isdigit():
            raise ValueError("Phone Number ID শুধু সংখ্যা হবে")
        _upsert(db, field, value)
    for field in clear:
        _upsert(db, field, "")
    db.commit()
    invalidate()
    _sync_legacy_channel_rows(db, set(changes) | set(clear))


def _upsert(db, field: str, value: str) -> None:
    label, secret, _env = FIELDS[field]
    row = db.query(models.AppSetting).filter(models.AppSetting.key == _key(field)).first()
    if row is None:
        db.add(models.AppSetting(key=_key(field), label=label, category="social", is_secret=secret, value=value))
    else:
        row.value = value
        row.is_secret = secret


def _sync_legacy_channel_rows(db, touched: set[str]) -> None:
    """Keep the retired credentials API useful after migration 0026.

    New UI writes SocialChannel directly, but older clients and single-channel
    installs may still write /credentials. Only migration-created legacy rows
    are mirrored; once a row is edited in the channel UI it is no longer legacy.
    """
    rows = db.query(models.SocialChannel).filter(models.SocialChannel.legacy.is_(True)).all()
    if not rows or not touched:
        return
    cfg = get()
    common = {
        "meta_verify_token": "verify_token",
        "meta_app_secret": "app_secret",
        "meta_graph_version": "graph_version",
    }
    for row in rows:
        for old_field, new_field in common.items():
            if old_field in touched:
                value = cfg.get(old_field, "")
                setattr(row, new_field, vault.encrypt(value) if new_field != "graph_version" else value)
        if row.channel == "messenger" and "messenger_page_token" in touched:
            row.access_token = vault.encrypt(cfg.get("messenger_page_token", ""))
            row.active = bool(cfg.get("messenger_page_token"))
        elif row.channel == "whatsapp":
            if "whatsapp_token" in touched:
                row.access_token = vault.encrypt(cfg.get("whatsapp_token", ""))
            if "whatsapp_phone_number_id" in touched:
                row.external_id = cfg.get("whatsapp_phone_number_id", "") or None
            if {"whatsapp_token", "whatsapp_phone_number_id"} & touched:
                row.active = bool(cfg.get("whatsapp_token") and cfg.get("whatsapp_phone_number_id"))
    db.commit()


CHANNEL_SECRET_FIELDS = {"access_token", "verify_token", "app_secret"}


def _channel_values(row: models.SocialChannel) -> dict:
    """A Page / number's credentials: its own, else its platform's shared ones (social_platforms.py)."""
    from . import social_platforms

    def own_or_shared(field: str) -> str:
        own = vault.decrypt(getattr(row, field) or "")
        return own or social_platforms.fallback(row.channel, field)

    return {
        "id": row.id,
        "channel": row.channel,
        "external_id": row.external_id or "",
        "display_name": row.display_name or "",
        "access_token": own_or_shared("access_token"),
        "verify_token": own_or_shared("verify_token"),
        "app_secret": own_or_shared("app_secret"),
        "graph_version": row.graph_version or social_platforms.fallback(row.channel, "graph_version") or "v21.0",
        # which values are the Page's own (the rest come from the platform's shared setup)
        "own": {f: bool(getattr(row, f)) for f in CHANNEL_SECRET_FIELDS},
        "active": bool(row.active),
        "legacy": bool(row.legacy),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _legacy_channels() -> list[dict]:
    cfg = get()
    common = {
        "verify_token": cfg.get("meta_verify_token", ""),
        "app_secret": cfg.get("meta_app_secret", ""),
        "graph_version": cfg.get("meta_graph_version", "") or "v21.0",
        "active": True,
        "legacy": True,
    }
    channels = []
    if cfg.get("messenger_page_token") or common["verify_token"] or common["app_secret"]:
        channels.append({
            "id": None, "channel": "messenger", "external_id": "",
            "display_name": "Legacy Messenger (Page ID not set)",
            "access_token": cfg.get("messenger_page_token", ""), **common,
        })
    if cfg.get("whatsapp_token") or cfg.get("whatsapp_phone_number_id"):
        channels.append({
            "id": None, "channel": "whatsapp", "external_id": cfg.get("whatsapp_phone_number_id", ""),
            "display_name": "Legacy WhatsApp", "access_token": cfg.get("whatsapp_token", ""), **common,
        })
    return channels


def list_channels(db, *, active_only: bool = False) -> list[dict]:
    query = db.query(models.SocialChannel)
    if active_only:
        query = query.filter(models.SocialChannel.active.is_(True))
    rows = query.order_by(models.SocialChannel.channel, models.SocialChannel.display_name, models.SocialChannel.id).all()
    configured = [_channel_values(row) for row in rows]
    # the demo accounts (social_demo.py) must not hide an .env-only setup
    if any(not (row.display_name or "").startswith("[ডেমো]") for row in rows):
        return configured
    return configured + [row for row in _legacy_channels() if not active_only or row["active"]]


def get_channel(db, channel_id: str) -> Optional[dict]:
    row = db.query(models.SocialChannel).filter(models.SocialChannel.id == channel_id).first()
    return _channel_values(row) if row else None


def resolve_channel(db, channel: str, external_id: str, allowed_ids: set[str | None] | None = None) -> Optional[dict]:
    candidates = [item for item in list_channels(db, active_only=True) if item["channel"] == channel]
    if allowed_ids is not None:
        candidates = [item for item in candidates if item["id"] in allowed_ids]
    exact = [item for item in candidates if item["external_id"] and item["external_id"] == str(external_id or "")]
    if len(exact) == 1:
        return exact[0]
    if exact:
        return None
    legacy = [item for item in candidates if item["legacy"] and not item["external_id"]]
    return legacy[0] if len(candidates) == 1 and len(legacy) == 1 else None


def channels_matching_signature(db, raw_body: bytes, signature: str) -> list[dict]:
    if not signature:
        return []
    matches = []
    for channel in list_channels(db, active_only=True):
        secret = channel["app_secret"]
        if not secret:
            continue
        expected = "sha256=" + hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
        if hmac.compare_digest(expected, signature):
            matches.append(channel)
    return matches


def _cred_group(channel: dict) -> str:
    """One card per Meta app and platform: the App Secret identifies the app (a different Verify Token on one Page
    of the same app does not make it another account)."""
    raw = f"{channel.get('channel')}|{channel.get('app_secret') or ''}"
    return hmac.new((settings.jwt_secret or "").encode(), raw.encode(), hashlib.sha256).hexdigest()[:12]


def _app_name(group: str) -> str:
    from . import social_platforms

    try:
        return social_platforms.app_names().get(group, "")
    except Exception:  # noqa: BLE001
        return ""


def describe_channel(channel: dict) -> dict:
    return {
        "id": channel["id"],
        "channel": channel["channel"],
        "external_id": channel["external_id"],
        "display_name": channel["display_name"],
        "graph_version": channel["graph_version"],
        "active": channel["active"],
        "legacy": channel["legacy"],
        "access_token_set": bool(channel["access_token"]),
        "access_token_hint": mask(channel["access_token"]),
        "verify_token_set": bool(channel["verify_token"]),
        "verify_token_hint": mask(channel["verify_token"]),
        "app_secret_set": bool(channel["app_secret"]),
        "app_secret_hint": mask(channel["app_secret"]),
        # True = the Page's own value; False (while *_set) = taken from the platform's shared setup
        "own": channel.get("own") or {},
        # Pages set up with the same Meta app (same App Secret + Verify Token) share one card / one form.
        # A keyed one-way fingerprint: says "same app or not", reveals nothing about the secrets.
        "cred_group": _cred_group(channel),
        "app_name": _app_name(_cred_group(channel)),
        "uses_shared": not ((channel.get("own") or {}).get("app_secret") or (channel.get("own") or {}).get("verify_token")),
        "created_at": channel.get("created_at"),  # when the Page / number was set up
        "updated_at": channel.get("updated_at"),  # last change of its settings
    }


def save_channel(
    db, values: dict, *, row: models.SocialChannel | None = None, clear: list[str] | None = None,
) -> models.SocialChannel:
    channel_type = str(values.get("channel", row.channel if row else "")).strip().lower()
    if channel_type not in social_channels.CHANNEL_SPECS:
        names = ", ".join(spec.label for spec in social_channels.CHANNEL_SPECS.values())
        raise ValueError(f"চ্যানেলের ধরন হতে হবে: {names}")
    id_label = social_channels.spec_for(channel_type).id_label
    external_id = str(values.get("external_id", row.external_id if row else "") or "").strip()
    if not external_id:
        raise ValueError(f"{id_label} আবশ্যক")
    if not external_id.isdigit():
        raise ValueError(f"{id_label} শুধু সংখ্যা হবে")
    version = str(values.get("graph_version", row.graph_version if row else "v21.0") or "v21.0").strip()
    if not _GRAPH_VERSION.match(version):
        raise ValueError("Graph API version এভাবে দিন: v21.0")
    clear = clear or []
    unknown_clear = set(clear) - CHANNEL_SECRET_FIELDS
    if unknown_clear:
        raise ValueError(f"অজানা গোপন ফিল্ড: {', '.join(sorted(unknown_clear))}")
    target = row or models.SocialChannel(channel=channel_type, external_id=external_id)
    target.channel = channel_type
    target.external_id = external_id
    target.display_name = str(values.get("display_name", target.display_name) or "").strip()[:160]
    target.graph_version = version
    target.active = bool(values.get("active", target.active if row else True))
    for name in CHANNEL_SECRET_FIELDS:
        if name in clear:
            setattr(target, name, "")
            continue
        if name not in values:
            continue
        value = str(values[name] or "").strip()
        if value:
            setattr(target, name, vault.encrypt(value))
    target.legacy = False
    if row is None:
        db.add(target)
    db.flush()
    return target
