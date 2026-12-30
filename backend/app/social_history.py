"""A guest's earlier chats: the messages they exchanged with the Page / Instagram account BEFORE it was connected.

Only guests who write now get them (not every guest the Page ever talked to, which would fill the database with
old conversations nobody follows up): the first message a guest sends after connecting fetches their past
conversation in the background, and staff can fetch it again from the chat. Meta's Conversations API finds it
({account}/conversations?platform=...&user_id=<guest>). Messages keep their original time and are stored once (the
message id is the dedup key). Nothing is sent and no automatic reply is triggered. WhatsApp has no such API.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime
from typing import Any, Optional

import httpx
from sqlalchemy import func

from . import meta_quota, models, social_bot, social_config, social_guests
from .database import SessionLocal
from .models import BD_TZ, bd_now

logger = logging.getLogger(__name__)

PLATFORM = {"messenger": "messenger", "instagram": "instagram"}
MAX_MESSAGES = 5000


def supported(contact: models.SocialContact) -> bool:
    return contact.channel in PLATFORM and not str(contact.external_id or "").startswith(("demo-", "aitest"))


def _when(value: str) -> datetime:
    """Meta's "2026-11-04T15:38:16+0000" → Dhaka wall-clock time (how the app stores times)."""
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S%z").astimezone(BD_TZ).replace(tzinfo=None)
    except (TypeError, ValueError):
        return bd_now()


def _files(message: dict[str, Any]) -> list[dict[str, str]]:
    """What the message carries besides words: pictures / videos / files, and a SHARED POST / LINK as its card
    (Meta's generic_template on the attachment, or the `shares` edge: link, name, description, template) — bug
    18 Dec 2026: a guest's shared post showed as bare text, its card (page, poster, title) was dropped."""
    from . import social_media

    out: list[dict[str, Any]] = []
    for item in (message.get("attachments") or {}).get("data", []):
        tpl = item.get("generic_template") or {}
        cta = tpl.get("cta") if isinstance(tpl, dict) else None
        if isinstance(cta, list):  # Meta sends one button or a list of them (28 Dec 2026: a list stopped the whole import)
            tpl = {**tpl, "cta": next((c for c in cta if isinstance(c, dict) and c.get("url")), {})}
        if isinstance(tpl, dict) and (tpl.get("url") or (tpl.get("cta") or {}).get("url")):
            out.append(social_media.share_card({
                "type": "link", "url": str(tpl.get("url") or (tpl.get("cta") or {}).get("url")),
                "title": str(tpl.get("title") or item.get("name") or "")[:300],
                "description": str(tpl.get("subtitle") or "")[:300],
                "image_url": str(tpl.get("media_url") or tpl.get("medial_url") or (item.get("image_data") or {}).get("url") or "")}))
            continue
        url = ((item.get("image_data") or {}).get("url") or (item.get("video_data") or {}).get("url")
               or item.get("file_url") or "")
        if not url:
            continue
        mime = item.get("mime_type") or ""
        kind = "image" if item.get("image_data") or mime.startswith("image/") else "video" if item.get("video_data") else "file"
        out.append({"type": kind, "url": url, "name": item.get("name") or ""})
    have = {str(a.get("url")) for a in out if a.get("type") == "link"}
    for share in (message.get("shares") or {}).get("data", []):
        element = {}
        for el in ((share.get("template") or {}).get("payload") or {}).get("elements") or []:
            if isinstance(el, dict):
                element = el
                break
        link = str(share.get("link") or share.get("url") or element.get("url") or "")
        if not link or link in have:
            continue
        have.add(link)
        out.append(social_media.share_card({
            "type": "link", "url": link, "title": str(share.get("name") or element.get("title") or element.get("name") or "")[:300],
            "description": str(share.get("description") or element.get("subtitle") or "")[:300],
            "image_url": str(element.get("image_url") or "")}))
    return out


# the message fields asked for; `shares` brings a shared post's card. A Graph version that refuses the shares
# sub-fields gets the old list (the chat still comes, without cards) — never a failed import.
FIELDS = "id,message,from,created_time,attachments,shares{link,name,description,template}"
FIELDS_PLAIN = "id,message,from,created_time,attachments"


async def _messages(client: httpx.AsyncClient, url: str) -> list[dict[str, Any]]:
    try:
        return [m async for m in _pages(client, url, {"fields": FIELDS, "limit": 100}, MAX_MESSAGES)]
    except social_bot.SocialSendError as exc:
        if str(exc) == DROPPED:
            raise
        logger.warning("messages with shares refused (%s) — asked again without them", exc)
        return [m async for m in _pages(client, url, {"fields": FIELDS_PLAIN, "limit": 100}, MAX_MESSAGES)]


async def _cards(contact_id: int, messages: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """The attachments of the messages not stored yet, with our own copy of each card's picture."""
    from . import social_media

    with SessionLocal() as db:
        messages = _not_compacted(db, contact_id, messages)
        ids = [m["id"] for m in messages if m.get("id")]
        known = {mid for (mid,) in db.query(models.SocialMessage.provider_message_id).filter(
            models.SocialMessage.provider_message_id.in_(ids))} if ids else set()
    out: dict[str, list[dict[str, Any]]] = {}
    for m in messages:
        if m.get("id") and m["id"] not in known:
            files = _files(m)
            if any(f.get("image_url") for f in files):
                files = await social_media.keep_card_images(files, f"social-link-{contact_id}")
            out[m["id"]] = files
    return out


# Meta sometimes drops the connection in the middle of a big answer ("peer closed connection without sending
# complete message body") or answers 429 / 5xx for a moment: such a call is tried again (a few times, waiting a
# little longer each time, asking for fewer items per page), instead of stopping the whole import.
TRANSIENT = (httpx.RemoteProtocolError, httpx.ReadError, httpx.ReadTimeout, httpx.WriteError, httpx.ConnectError,
             httpx.ConnectTimeout, httpx.PoolTimeout)
RETRY_STATUS = {429, 500, 502, 503, 504}
ATTEMPTS = 4
MIN_PAGE = 25
_BACKOFF = 1.0  # seconds before the 2nd try (doubles each time); tests set it to 0
_transport: Optional[httpx.AsyncBaseTransport] = None  # tests put a fake Meta here

DROPPED = ("Meta-র সার্ভার মাঝপথে সংযোগ কেটে দিয়েছে (কয়েকবার চেষ্টার পরেও)। একটু পরে \"আবার চেষ্টা\" চাপুন — "
           "এ পর্যন্ত আনা চ্যাট থেকে গেছে, আবার আনলে শুধু বাকিগুলো আসবে।")


def _client(token: str) -> httpx.AsyncClient:
    """No kept-alive connections: Meta closes idle ones, and a reused closed one breaks the next answer midway."""
    return httpx.AsyncClient(event_hooks={"response": [meta_quota.note]}, timeout=60, headers={"Authorization": f"Bearer {token}"},
                             limits=httpx.Limits(max_keepalive_connections=0), transport=_transport)


def _smaller(url: str, params: Optional[dict[str, Any]]) -> tuple[str, Optional[dict[str, Any]]]:
    """The same request asking for half as many items (not below MIN_PAGE): a smaller answer breaks less often."""
    if params and isinstance(params.get("limit"), int):
        return url, {**params, "limit": max(MIN_PAGE, params["limit"] // 2)}
    match = re.search(r"([?&]limit=)(\d+)", url or "")
    if match:
        url = url[:match.start(2)] + str(max(MIN_PAGE, int(match.group(2)) // 2)) + url[match.end(2):]
    return url, params


async def _get(client: httpx.AsyncClient, url: str, params: Optional[dict[str, Any]]):
    """One Graph API call, tried again when Meta drops the connection or is briefly busy."""
    delay = _BACKOFF
    for attempt in range(ATTEMPTS):
        try:
            response = await client.get(url, params=params)
            if response.status_code not in RETRY_STATUS or attempt == ATTEMPTS - 1:
                return response
            logger.warning("Meta answered %s, trying again (%s)", response.status_code, attempt + 1)
        except TRANSIENT as exc:
            if attempt == ATTEMPTS - 1:
                logger.warning("Meta dropped the connection (%s) %s times — giving up", type(exc).__name__, ATTEMPTS)
                raise social_bot.SocialSendError(DROPPED) from exc
            logger.warning("Meta dropped the connection (%s), trying again (%s)", type(exc).__name__, attempt + 1)
        url, params = _smaller(url, params)
        if delay:
            await asyncio.sleep(delay)
        delay *= 2
    raise social_bot.SocialSendError(DROPPED)


async def _pages(client: httpx.AsyncClient, url: str, params: Optional[dict[str, Any]], limit: int):
    """Follow Meta's paging until `limit` items or the end."""
    seen = 0
    while url and seen < limit:
        response = await _get(client, url, params)
        params = None  # the `next` link already carries them (an empty dict would wipe its cursor)
        if response.status_code != 200:
            raise social_bot.SocialSendError(social_bot._graph_error(response))
        body = response.json() or {}
        for item in body.get("data", []):
            yield item
            seen += 1
            if seen >= limit:
                return
        url = (body.get("paging") or {}).get("next")


async def import_contact(contact_id: int) -> int:
    """Fetch and store one guest's earlier chats. Returns how many messages were new.
    Raises social_bot.SocialSendError with Meta's message when the lookup fails."""
    with SessionLocal() as db:
        contact = db.get(models.SocialContact, contact_id)
        if contact is None or not supported(contact):
            raise social_bot.SocialSendError("এই প্ল্যাটফর্মের পুরোনো মেসেজ আনা যায় না (শুধু Messenger ও Instagram)")
        channel = social_config.get_channel(db, contact.channel_id) if contact.channel_id else None
        guest_external_id = contact.external_id
        contact.history_synced_at = bd_now()
        db.commit()
    if not channel or not channel["access_token"]:
        raise social_bot.SocialSendError("এই Page/অ্যাকাউন্টের Access Token সেট করা নেই")
    account = channel["external_id"]
    async with _client(channel["access_token"]) as client:
        conversations = [c async for c in _pages(
            client, social_bot.graph_for(channel, social_bot.account_path(channel, "conversations")),
            {"platform": PLATFORM[channel["channel"]], "user_id": guest_external_id, "fields": "id"}, 5)]
        messages: list[dict[str, Any]] = []
        for conv in conversations:
            messages += await _messages(client, social_bot.graph_for(channel, f"{conv['id']}/messages"))
    new = _store(contact_id, account, messages, await _cards(contact_id, messages))
    social_bot._publish(contact_id)
    return new


def _not_compacted(db, contact_id: int, messages: list[dict]) -> list[dict]:
    """Without the messages a summary already replaced (chat_compact.py): an import must not bring them back."""
    from .chat_compact import covered_until

    upto = covered_until(db, contact_id)
    return [m for m in messages if upto is None or _when(m.get("created_time")) > upto]


def _store(contact_id: int, account: str, messages: list[dict],
           cards: Optional[dict[str, list[dict[str, Any]]]] = None) -> int:
    with SessionLocal() as db:
        messages = _not_compacted(db, contact_id, messages)
        ids = [m["id"] for m in messages if m.get("id")]
        # message ids are unique across the inbox (live webhook messages carry the same ids)
        known = {mid for (mid,) in db.query(models.SocialMessage.provider_message_id).filter(
            models.SocialMessage.provider_message_id.in_(ids))} if ids else set()
        new = 0
        last_in: Optional[datetime] = None
        for m in sorted(messages, key=lambda x: x.get("created_time") or ""):
            when = _when(m.get("created_time"))
            inbound = str((m.get("from") or {}).get("id") or "") != account
            if inbound:
                last_in = max(last_in, when) if last_in else when
            if m.get("id") in known:
                continue
            files = (cards or {}).get(m.get("id")) if cards and m.get("id") in cards else _files(m)
            files = [{k: v for k, v in f.items() if k != "image_url"} for f in files]  # never Meta's expiring link
            links = [f["url"] for f in files if f.get("type") == "link"]
            body = (m.get("message") or "").strip() or ("\n".join(links) if links else f"[{files[0]['type']}]" if files else "")
            if not body:
                continue
            db.add(models.SocialMessage(
                contact_id=contact_id, direction="in" if inbound else "out", sender="customer" if inbound else "agent",
                body=body[:4000], provider_message_id=m.get("id"), status="received" if inbound else "sent",
                sent_by="customer" if inbound else "user", created_at=when, read_at=when, attachments=files or None,
            ))
            known.add(m.get("id"))
            new += 1
        db.flush()
        contact = db.get(models.SocialContact, contact_id)
        latest = db.query(func.max(models.SocialMessage.created_at)).filter(
            models.SocialMessage.contact_id == contact_id).scalar()
        if latest:
            contact.last_message_at = latest
        if last_in and (not contact.last_inbound_at or last_in > contact.last_inbound_at):
            contact.last_inbound_at = last_in
        social_guests.fill_from_chat(db, contact)  # a number written in the earlier chats
        db.commit()
        return new


async def import_in_background(contact_id: int) -> None:
    """The first message of a guest after connecting: bring their earlier chats along (errors are only logged).
    Only when the Page's "সব পুরোনো চ্যাট আনা" switch is on — off, the inbox keeps only what came after setup."""
    with SessionLocal() as db:
        contact = db.get(models.SocialContact, contact_id)
        if contact is None or not history_all(db, contact.channel_id):
            return
    try:
        new = await import_contact(contact_id)
        logger.info("earlier chats of contact %s: %s messages added", contact_id, new)
    except social_bot.SocialSendError as exc:
        logger.warning("earlier chats of contact %s not fetched: %s", contact_id, exc)
    except Exception:  # noqa: BLE001
        logger.exception("earlier chats of contact %s not fetched", contact_id)


# ── the whole Page: "সব পুরোনো চ্যাট আনা" (Social Inbox → সেটআপ → Page) ──────────────
#
# On:  every conversation the Page / Instagram account ever had (old and new) is loaded into the app, once now in
#      the background, and a guest who writes later brings their earlier chats along (import_in_background).
# Off (default): the inbox keeps only the chats that started after the Page was set up; nothing old is fetched.
#      Turning it off deletes nothing that was already loaded.

_SETTING = "social_history_all:"
_JOB = "social_history_job:"
MAX_CONVERSATIONS = 5000
_running: set[str] = set()


def _setting(db, key: str) -> Optional[models.AppSetting]:
    return db.query(models.AppSetting).filter(models.AppSetting.key == key).first()


def _put(db, key: str, label: str, value: str) -> None:
    row = _setting(db, key)
    if row is None:
        db.add(models.AppSetting(key=key, label=label, category="social", is_secret=False, value=value))
    else:
        row.value = value


def history_all(db, channel_id: Optional[str]) -> bool:
    if not channel_id:
        return False
    row = _setting(db, _SETTING + channel_id)
    return bool(row and row.value == "1")


def job_status(db, channel_id: str) -> dict[str, Any]:
    import json

    row = _setting(db, _JOB + channel_id)
    try:
        status = json.loads(row.value) if row and row.value else {}
    except ValueError:
        status = {}
    status["running"] = channel_id in _running
    return status


def _save_job(channel_id: str, **status: Any) -> None:
    import json

    with SessionLocal() as db:
        _put(db, _JOB + channel_id, "Social history import", json.dumps(status, ensure_ascii=False, default=str))
        db.commit()


def set_history_all(db, channel_id: str, on: bool) -> None:
    _put(db, _SETTING + channel_id, "Social Inbox: load the Page's old chats", "1" if on else "")
    db.commit()


async def import_page(channel_id: str) -> dict[str, Any]:
    """Load every conversation of one Page / Instagram account (each guest's messages, original times, stored once).
    New guests get a conversation in the inbox; no message is sent and no automatic reply runs."""
    with SessionLocal() as db:
        channel = social_config.get_channel(db, channel_id)
    if channel is None or channel["channel"] not in PLATFORM:
        raise social_bot.SocialSendError("শুধু Messenger ও Instagram-এর পুরোনো চ্যাট আনা যায়")
    if not channel["access_token"]:
        raise social_bot.SocialSendError("এই Page/অ্যাকাউন্টের Access Token সেট করা নেই")
    account = str(channel["external_id"] or "")
    started = bd_now()
    done = new_messages = new_guests = skipped = 0
    error = ""
    _save_job(channel_id, started_at=started, done=0, new_messages=0, new_guests=0, skipped=0, finished_at=None, error="")
    try:
        async with _client(channel["access_token"]) as client:
            async for conv in _pages(
                client, social_bot.graph_for(channel, social_bot.account_path(channel, "conversations")),
                {"platform": PLATFORM[channel["channel"]], "fields": "id,participants,updated_time", "limit": 50},
                MAX_CONVERSATIONS,
            ):
                guest = next((p for p in (conv.get("participants") or {}).get("data", [])
                              if str(p.get("id") or "") and str(p.get("id")) != account), None)
                if guest is None:
                    continue
                with SessionLocal() as db:
                    before = db.query(models.SocialContact.id).filter(
                        models.SocialContact.channel_id == channel_id, models.SocialContact.channel == channel["channel"],
                        models.SocialContact.external_id == str(guest["id"])).first()
                    contact = social_bot.get_or_create_contact(db, {
                        "channel_id": channel_id, "channel": channel["channel"], "external_id": str(guest["id"]),
                        "profile_name": guest.get("name") or (f"@{guest['username']}" if guest.get("username") else ""),
                    })
                    contact.history_synced_at = bd_now()
                    db.commit()
                    contact_id = contact.id
                new_guests += before is None
                try:
                    messages = await _messages(client, social_bot.graph_for(channel, f"{conv['id']}/messages"))
                except social_bot.SocialSendError as exc:
                    # one guest's chat could not be read: the others go on (try again later for the missing ones)
                    skipped += 1
                    logger.warning("old chat %s of channel %s skipped: %s", conv.get("id"), channel_id, exc)
                    continue
                new_messages += _store(contact_id, account, messages, await _cards(contact_id, messages))
                done += 1
                if done % 20 == 0:
                    _save_job(channel_id, started_at=started, done=done, new_messages=new_messages, new_guests=new_guests,
                              skipped=skipped, finished_at=None, error="")
    except social_bot.SocialSendError as exc:
        # the list of conversations itself broke off: keep what was loaded, say how far it got
        error = str(exc)[:500]
    result = {"started_at": started, "done": done, "new_messages": new_messages, "new_guests": new_guests,
              "skipped": skipped, "finished_at": bd_now(), "error": error}
    _save_job(channel_id, **result)
    social_bot._publish(0)
    return result


async def import_page_in_background(channel_id: str) -> None:
    if channel_id in _running:
        return
    _running.add(channel_id)
    try:
        result = await import_page(channel_id)
        logger.info("old chats of channel %s loaded: %s", channel_id, result)
    except social_bot.SocialSendError as exc:
        logger.warning("old chats of channel %s not loaded: %s", channel_id, exc)
        _save_job(channel_id, finished_at=bd_now(), error=str(exc)[:500])
    except TRANSIENT as exc:
        logger.warning("old chats of channel %s not loaded: %s", channel_id, exc)
        _save_job(channel_id, finished_at=bd_now(), error=DROPPED)
    except Exception as exc:  # noqa: BLE001
        logger.exception("old chats of channel %s not loaded", channel_id)
        _save_job(channel_id, finished_at=bd_now(), error=str(exc)[:500])
    finally:
        _running.discard(channel_id)
