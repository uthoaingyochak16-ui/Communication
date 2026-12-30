"""One setup per platform (Social Inbox → সেটআপ → Page ও নম্বর).

One Meta developer app serves many Facebook Pages, Instagram accounts and WhatsApp numbers with ONE App Secret,
ONE webhook Verify Token and ONE callback URL. Typing them again for every Page was error-prone, so each platform
(messenger / instagram / whatsapp) has shared credentials:

    app_secret     the Meta app's secret (checks every webhook)
    verify_token   the webhook Verify Token
    access_token   optional: a token for all of them (WhatsApp system-user token; for Facebook a user / system-user
                   token, used to list the Pages and fetch each Page's own token)
    graph_version  e.g. v21.0
    business_id    WhatsApp only, optional: the WhatsApp Business Account ID (to list its numbers)
    app_id, login_secret, login_token   Facebook Login (meta_login.py): the Meta app it signs in to, which may be
                   another app than app_secret's, and the long-lived user token it gave

A Page / number (social_channels row) keeps only what is its own (its ID, name, and — for Facebook — its Page token).
Anything it leaves empty comes from its platform (social_config._channel_values asks `fallback`). A row that has
its own value keeps it, so the Pages set up before this keep working unchanged.

Stored in app_settings ("social_platform:<channel>", JSON; secrets encrypted with the vault). No table change.
"""
from __future__ import annotations

import json
import re
import threading
import time
from typing import Any, Optional

from . import models, social_channels, vault
from .database import SessionLocal

SECRET_FIELDS = ("app_secret", "verify_token", "access_token", "login_secret", "login_token")
PLAIN_FIELDS = ("graph_version", "business_id", "app_id")
_KEY = "social_platform:"
_TTL = 20.0
_lock = threading.Lock()
_cache: dict[str, Any] = {"at": 0.0, "values": {}}
_VERSION = re.compile(r"^v\d{1,2}\.\d{1,2}$")


def _row(db, channel: str) -> Optional[models.AppSetting]:
    return db.query(models.AppSetting).filter(models.AppSetting.key == _KEY + channel).first()


def _raw(db, channel: str) -> dict[str, str]:
    row = _row(db, channel)
    try:
        data = json.loads(row.value) if row and row.value else {}
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def _decoded(data: dict[str, str]) -> dict[str, str]:
    out = {k: vault.decrypt(str(data.get(k) or "")) if data.get(k) else "" for k in SECRET_FIELDS}
    out.update({k: str(data.get(k) or "") for k in PLAIN_FIELDS})
    return out


def invalidate() -> None:
    with _lock:
        _cache["at"] = 0.0


def get(channel: str) -> dict[str, str]:
    """The platform's shared credentials (decrypted), cached for a few seconds (every webhook reads them)."""
    with _lock:
        if time.monotonic() - _cache["at"] < _TTL:
            return dict(_cache["values"].get(channel, {}))
    values: dict[str, dict[str, str]] = {}
    db = SessionLocal()
    try:
        for key in social_channels.CHANNEL_SPECS:
            values[key] = _decoded(_raw(db, key))
    finally:
        db.close()
    with _lock:
        _cache.update(at=time.monotonic(), values=values)
    return dict(values.get(channel, {}))


def fallback(channel: str, field: str) -> str:
    """The shared value a Page / number uses when it has none of its own."""
    try:
        return get(channel).get(field, "") or ""
    except Exception:  # noqa: BLE001 - a missing table during the first migration must not break reading channels
        return ""


def mask(value: str) -> str:
    from .social_config import mask as _mask

    return _mask(value)


def describe(db, channel: str) -> dict[str, Any]:
    shared = _decoded(_raw(db, channel))
    return {
        "channel": channel,
        **{f"{k}_set": bool(shared[k]) for k in SECRET_FIELDS},
        **{f"{k}_hint": mask(shared[k]) for k in SECRET_FIELDS},
        # verify token is a user-chosen handshake string (also pasted into Meta's own dashboard), not a secret like
        # app_secret / access_token — return it in full so the same token can be reused / copied elsewhere.
        "verify_token_value": shared["verify_token"],
        "graph_version": shared["graph_version"] or "v21.0",
        "business_id": shared["business_id"],
        "app_id": shared["app_id"],
    }


def save(db, channel: str, values: dict[str, Any], clear: list[str] | None = None) -> None:
    if channel not in social_channels.CHANNEL_SPECS:
        raise ValueError("অজানা প্ল্যাটফর্ম")
    data = _raw(db, channel)
    for field in clear or []:
        if field in SECRET_FIELDS or field in PLAIN_FIELDS:
            data.pop(field, None)
    for field in SECRET_FIELDS:
        value = str(values.get(field) or "").strip()
        if value:  # empty = keep what is saved (secrets are never sent back to the browser)
            data[field] = vault.encrypt(value)
    if "graph_version" in values:
        version = str(values.get("graph_version") or "").strip() or "v21.0"
        if not _VERSION.match(version):
            raise ValueError("Graph API version এভাবে দিন: v21.0")
        data["graph_version"] = version
    if "business_id" in values:
        business = str(values.get("business_id") or "").strip()
        if business and not business.isdigit():
            raise ValueError("WhatsApp Business Account ID শুধু সংখ্যা হবে")
        data["business_id"] = business
    if values.get("app_id"):
        if not str(values["app_id"]).isdigit():
            raise ValueError("Meta App ID শুধু সংখ্যা হবে")
        data["app_id"] = str(values["app_id"])
    row = _row(db, channel)
    text = json.dumps(data)
    if row is None:
        db.add(models.AppSetting(key=_KEY + channel, label=f"Social Inbox: {channel} shared setup", category="social",
                                 is_secret=True, value=text))
    else:
        row.value = text
    db.flush()
    invalidate()


# ── the name of each Meta app (card title): "Main app", "Branch app" … ──────────
# Keyed by the setup's card group (social_config._cred_group: platform + App Secret + Verify Token).

_NAMES_KEY = "social_app_names"
_names_cache: dict[str, Any] = {"at": 0.0, "values": {}}


def app_names() -> dict[str, str]:
    with _lock:
        if time.monotonic() - _names_cache["at"] < _TTL:
            return dict(_names_cache["values"])
    db = SessionLocal()
    try:
        row = db.query(models.AppSetting).filter(models.AppSetting.key == _NAMES_KEY).first()
        try:
            values = json.loads(row.value) if row and row.value else {}
        except ValueError:
            values = {}
    except Exception:  # noqa: BLE001 - the table may not exist yet during the first migration
        values = {}
    finally:
        db.close()
    values = values if isinstance(values, dict) else {}
    with _lock:
        _names_cache.update(at=time.monotonic(), values=values)
    return dict(values)


def set_app_name(db, group: str, name: str) -> None:
    if not group:
        return
    row = db.query(models.AppSetting).filter(models.AppSetting.key == _NAMES_KEY).first()
    try:
        values = json.loads(row.value) if row and row.value else {}
    except ValueError:
        values = {}
    name = " ".join((name or "").split())[:80]
    if name:
        values[group] = name
    else:
        values.pop(group, None)
    text = json.dumps(values, ensure_ascii=False)
    if row is None:
        db.add(models.AppSetting(key=_NAMES_KEY, label="Social Inbox: Meta app names", category="social",
                                 is_secret=False, value=text))
    else:
        row.value = text
    db.flush()
    with _lock:
        _names_cache["at"] = 0.0


# ── listing the Pages / numbers of the shared token (to add them in one go) ──


async def discover(channel: str) -> list[dict[str, Any]]:
    """What the shared token can reach: Facebook Pages (with their own Page tokens), the Instagram accounts linked
    to them, or the WhatsApp Business Account's numbers. Raises ValueError with a readable reason."""
    import httpx

    invalidate()  # the login may have been saved by another worker a second ago
    shared = get(channel)
    token = shared.get("login_token") or shared.get("access_token") or ""
    if not token:
        raise ValueError("আগে উপরে এই প্ল্যাটফর্মের সাধারণ Access Token দিন")
    version = shared.get("graph_version") or "v21.0"
    base = f"https://graph.facebook.com/{version}"
    async with httpx.AsyncClient(timeout=20) as client:
        if channel == "whatsapp":
            business = shared.get("business_id") or ""
            if not business:
                raise ValueError("নম্বরগুলো আনতে WhatsApp Business Account ID দিন")
            url, params = f"{base}/{business}/phone_numbers", {"fields": "id,display_phone_number,verified_name", "limit": 100}
        else:
            fields = "id,name,access_token" + (",instagram_business_account{id,username,name}" if channel == "instagram" else "")
            url, params = f"{base}/me/accounts", {"fields": fields, "limit": 100}
        items: list[dict[str, Any]] = []
        while url and len(items) < 500:
            response = await client.get(url, params=params, headers={"Authorization": f"Bearer {token}"})
            params = None
            if response.status_code >= 400:
                try:
                    reason = (response.json().get("error") or {}).get("message") or response.text
                except ValueError:
                    reason = response.text
                raise ValueError(f"Meta: {str(reason)[:300]}")
            body = response.json() or {}
            items += body.get("data") or []
            url = (body.get("paging") or {}).get("next")
    out = []
    for item in items:
        if channel == "whatsapp":
            out.append({"external_id": str(item.get("id") or ""),
                        "display_name": item.get("verified_name") or item.get("display_phone_number") or "",
                        "detail": item.get("display_phone_number") or "", "token": ""})
        elif channel == "instagram":
            ig = item.get("instagram_business_account") or {}
            if ig.get("id"):
                out.append({"external_id": str(ig["id"]), "display_name": ig.get("username") and f"@{ig['username']}" or ig.get("name") or "",
                            "detail": f"Page: {item.get('name') or ''}", "token": item.get("access_token") or ""})
        else:
            out.append({"external_id": str(item.get("id") or ""), "display_name": item.get("name") or "",
                        "detail": "", "token": item.get("access_token") or ""})
    return [o for o in out if o["external_id"].isdigit()]
