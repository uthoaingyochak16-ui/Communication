"""Who replied — shown on the guest's platform too (user's rule, 2026-12-08).

A staff reply sent from this app reaches Meta through the API, so Meta Business Suite cannot tell which person wrote
it (only replies typed in Business Suite itself carry the person). To keep one picture in both places:

* Messenger: each staff member gets a Messenger **persona** on the Page (their name + picture; Meta Persona API,
  `POST /me/personas`, made the first time they reply, kept in AppSetting `social_personas`). Their replies carry the
  `persona_id`: the guest and the Page inbox (Business Suite) show that person's name and picture.
* WhatsApp has no persona in its API: the staff member's name goes on the first line of the message (`*নাম*`).
  The copy kept in this app stays without that line (the app already shows who sent it).

Switches: AppSetting `social_staff_identity` {"messenger_persona", "whatsapp_name"} (Social Inbox settings,
permission social.manage). AI / bot replies never carry a person. A persona that cannot be made or used (missing
permission, deleted on the Page) never stops a reply: it goes out as the Page, and the next try is in an hour.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import models, social_bot
from .models import bd_now

logger = logging.getLogger(__name__)

SETTINGS_KEY = "social_staff_identity"
CACHE_KEY = "social_personas"
DEFAULTS: dict[str, bool] = {"messenger_persona": True, "whatsapp_name": True}
RETRY_AFTER = timedelta(hours=1)


# ── settings ─────────────────────────────────────────────────────────────


def _read(db: Session, key: str) -> dict[str, Any]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    try:
        return json.loads(row.value) if row and row.value else {}
    except ValueError:
        return {}


def _write(db: Session, key: str, label: str, data: dict[str, Any]) -> None:
    payload = json.dumps(data, ensure_ascii=False, default=str)
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    if row is None:
        db.add(models.AppSetting(key=key, label=label, category="social", is_secret=False, value=payload))
    else:
        row.value = payload
    db.flush()


def load(db: Session) -> dict[str, bool]:
    stored = _read(db, SETTINGS_KEY)
    return {k: bool(stored.get(k, v)) for k, v in DEFAULTS.items()}


def save(db: Session, data: dict[str, Any]) -> dict[str, bool]:
    merged = {**load(db), **{k: bool(v) for k, v in (data or {}).items() if k in DEFAULTS}}
    _write(db, SETTINGS_KEY, "Social Inbox: who replied (persona / name)", merged)
    db.commit()
    return load(db)


# ── who the staff member is ──────────────────────────────────────────────


def staff_name(user: Optional[models.User]) -> str:
    if user is None:
        return ""
    return ((user.name or "").strip() or (user.username or "").strip())[:60]


def with_name(db: Session, contact: models.SocialContact, user: Optional[models.User], text: str) -> str:
    """The text as it goes to the guest: on WhatsApp the staff member's name on the first line (when switched on)."""
    name = staff_name(user)
    if contact.channel != "whatsapp" or not name or not (text or "").strip() or not load(db)["whatsapp_name"]:
        return text
    return f"*{name}*\n{text}"


def _picture(user: models.User, page_id: str) -> str:
    """A picture Meta can download: the staff member's own photo when this app is reachable from the internet,
    otherwise the Page's picture."""
    from .site_url import is_local, site_base

    own = (user.profile_image_url or "").strip()
    if own.startswith("https://"):
        return own
    base = site_base()
    if own.startswith("/") and base and not is_local(base):
        return f"{base}{own}"
    return f"https://graph.facebook.com/{page_id}/picture?type=large" if page_id else ""


def _slot(contact: models.SocialContact, user: models.User) -> str:
    return f"{contact.channel_id or 'legacy'}|{user.id}"


async def _page_id(cfg: dict[str, Any]) -> str:
    if cfg.get("external_id"):
        return str(cfg["external_id"])
    try:  # the old single-Page setup has no Page ID stored: ask Meta whose token this is
        response = await social_bot.graph_client().get(social_bot.graph_for(cfg, "me"), params={"fields": "id"},
                                                       headers={"Authorization": f"Bearer {cfg['access_token']}"}, timeout=15)
        return str((response.json() or {}).get("id") or "") if response.status_code < 400 else ""
    except Exception:  # noqa: BLE001 - no picture → no persona; the reply still goes
        return ""


async def persona_for(db: Session, contact: models.SocialContact, user: Optional[models.User]) -> Optional[str]:
    """The Messenger persona id of this staff member on the guest's Page (made on first use); None = send as the Page."""
    if user is None or contact.channel != "messenger" or not load(db)["messenger_persona"]:
        return None
    name = staff_name(user)
    if not name:
        return None
    cfg = social_bot._channel_config("messenger", contact.channel_id)
    if not cfg.get("access_token"):
        return None
    cache = _read(db, CACHE_KEY)
    slot = _slot(contact, user)
    entry = cache.get(slot) or {}
    if entry.get("id") and entry.get("name") == name:
        return str(entry["id"])
    if entry.get("failed_at") and entry.get("name") == name:
        try:
            if bd_now() - datetime.fromisoformat(str(entry["failed_at"])) < RETRY_AFTER:
                return None
        except ValueError:
            pass
    page_id = await _page_id(cfg)
    picture = _picture(user, page_id)
    if not picture:
        return None
    try:
        data = await social_bot._post(social_bot.graph_for(cfg, "me/personas"), cfg["access_token"],
                                      json={"name": name, "profile_picture_url": picture}, timeout=20)
    except social_bot.SocialSendError as exc:
        logger.warning("Messenger persona for user %s could not be made: %s", user.id, exc)
        cache[slot] = {"name": name, "failed_at": bd_now().isoformat(), "error": str(exc)[:200]}
        _write(db, CACHE_KEY, "Social Inbox: Messenger personas", cache)
        return None
    persona = str(data.get("id") or "")
    if not persona:
        return None
    cache[slot] = {"id": persona, "name": name, "picture": picture, "made_at": bd_now().isoformat()}
    _write(db, CACHE_KEY, "Social Inbox: Messenger personas", cache)
    return persona


def forget(db: Session, contact: models.SocialContact, user: models.User) -> None:
    """The persona was refused (deleted on the Page …): make it again next time, after the wait."""
    cache = _read(db, CACHE_KEY)
    slot = _slot(contact, user)
    cache[slot] = {"name": staff_name(user), "failed_at": bd_now().isoformat(), "error": "persona refused on send"}
    _write(db, CACHE_KEY, "Social Inbox: Messenger personas", cache)


# ── sending as a staff member ────────────────────────────────────────────


async def send_text_as(db: Session, contact: models.SocialContact, user: Optional[models.User], text: str,
                       reply_to: Optional[str] = None) -> Optional[str]:
    """A staff text to the guest, carrying who wrote it. Returns the provider message id."""
    persona = await persona_for(db, contact, user)
    body = with_name(db, contact, user, text)
    try:
        extra = {"persona_id": persona} if persona else {}
        return await social_bot.send_text(contact.channel, contact.external_id, body, channel_id=contact.channel_id,
                                          reply_to=reply_to, **extra)
    except social_bot.SocialSendError:
        if not persona:
            raise
        forget(db, contact, user)  # never lose a reply over the persona: send it as the Page
        return await social_bot.send_text(contact.channel, contact.external_id, body, channel_id=contact.channel_id,
                                          reply_to=reply_to)


async def send_file_as(db: Session, contact: models.SocialContact, user: Optional[models.User], **kw: Any) -> Optional[str]:
    """A staff file to the guest (same rules as send_text_as; a WhatsApp caption gets the name line)."""
    persona = await persona_for(db, contact, user)
    if kw.get("caption"):
        kw["caption"] = with_name(db, contact, user, kw["caption"])
    try:
        extra = {"persona_id": persona} if persona else {}
        return await social_bot.send_file(contact.channel, contact.external_id, channel_id=contact.channel_id,
                                          **extra, **kw)
    except social_bot.SocialSendError:
        if not persona:
            raise
        forget(db, contact, user)
        return await social_bot.send_file(contact.channel, contact.external_id, channel_id=contact.channel_id, **kw)
