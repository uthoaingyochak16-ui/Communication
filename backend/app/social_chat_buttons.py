"""Social Inbox → পেজ টুলস → চ্যাট শুরুর বাটন ও মেনু: what a guest sees when they open a chat with the Page —
Meta's "Messenger Profile" (Get Started button, greeting text, ice breakers = ready questions, persistent menu).

Kept per channel (Messenger Page / Instagram account) in AppSetting `social_chat_buttons` and sent to Meta only when
a manager presses "Meta-তে পাঠান" (POST me/messenger_profile; Instagram with platform=instagram). "সরান" deletes them
on Meta. A tapped ice breaker / menu button arrives as a postback whose title the inbox already treats as the guest's
own words (social_bot.parse_meta_payload), so the AI agent answers it like a typed question.

Limits (Meta): ice breakers max 4 (question 80 chars), menu max 20 buttons at the top level (title 30 chars), greeting
160 chars (Messenger only; Instagram has no greeting / Get Started). Permission: social.manage.
"""
from __future__ import annotations

import json
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import models, social_bot, social_comments
from .models import bd_now

KEY = "social_chat_buttons"
PLATFORMS = ("messenger", "instagram")
MAX_ICE, MAX_MENU = 4, 20


def _all(db: Session) -> dict[str, Any]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == KEY).first()
    try:
        return json.loads(row.value) if row and row.value else {}
    except ValueError:
        return {}


def clean(data: dict[str, Any], platform: str) -> dict[str, Any]:
    data = data if isinstance(data, dict) else {}
    ice = []
    for item in data.get("ice_breakers") or []:
        q = " ".join(str((item or {}).get("question") if isinstance(item, dict) else item or "").split())[:80]
        if q:
            ice.append({"question": q})
    menu = []
    for item in data.get("menu") or []:
        if not isinstance(item, dict):
            continue
        title = " ".join(str(item.get("title") or "").split())[:30]
        kind = "link" if item.get("kind") == "link" else "reply"
        value = str(item.get("value") or "").strip()[:1000]
        if not title or (kind == "link" and not value.startswith("https://")):
            continue
        menu.append({"title": title, "kind": kind, "value": value if kind == "link" else (value or title)[:900]})
    out = {"ice_breakers": ice[:MAX_ICE], "menu": menu[:MAX_MENU]}
    if platform == "messenger":
        out["greeting"] = str(data.get("greeting") or "").strip()[:160]
        out["get_started"] = bool(data.get("get_started", True))
    return out


def get(db: Session, channel: dict) -> dict[str, Any]:
    stored = _all(db).get(channel["id"]) or {}
    return {**clean(stored, channel["channel"]), "pushed_at": stored.get("pushed_at"), "error": stored.get("error", ""),
            "on_meta": stored.get("on_meta"), "dropped": stored.get("dropped") or [], "checked_at": stored.get("checked_at")}


FIELD_LABEL = {"get_started": "Get Started বাটন", "greeting": "স্বাগত লেখা", "ice_breakers": "শুরুর প্রশ্ন",
               "persistent_menu": "মেনু"}


async def read_back(channel: dict) -> dict[str, Any]:
    """What Meta really keeps for the account now: {field: count / text / True}. Raises SocialSendError."""
    body = await social_comments._call(channel, "GET", "me/messenger_profile",
                                       params={**_params(channel), "fields": ",".join(FIELDS[channel["channel"]])})
    data = (body.get("data") or [{}])[0] if isinstance(body.get("data"), list) else {}
    out: dict[str, Any] = {}
    for field in FIELDS[channel["channel"]]:
        value = data.get(field)
        if not value:
            continue
        if field == "ice_breakers":  # [{call_to_actions: [...], locale}] (new) or [{question, payload}] (old)
            items = [q for block in value for q in (block.get("call_to_actions") or [block])]
            out[field] = len(items)
        elif field == "persistent_menu":
            out[field] = sum(len(m.get("call_to_actions") or []) for m in value)
        elif field == "greeting":
            out[field] = next((g.get("text") for g in value if g.get("text")), "") or True
        else:
            out[field] = True
    return out


async def check(db: Session, channel: dict, sent: Optional[list[str]] = None) -> dict[str, Any]:
    """Read Meta's copy and keep it beside the saved buttons; `dropped` = what we sent that Meta does not show
    (e.g. Meta drops the greeting when ice breakers are set)."""
    stored = _all(db).get(channel["id"]) or {}
    if sent is None:
        sent = list(profile_body(clean(stored, channel["channel"]), channel["channel"])) if stored.get("pushed_at") else []
    try:
        on_meta = await read_back(channel)
    except social_bot.SocialSendError as exc:
        _store(db, channel["id"], {**stored, "error": f"Meta থেকে মিলিয়ে দেখা যায়নি: {exc}"})
        return get(db, channel)
    dropped = [f for f in sent if f not in on_meta]
    _store(db, channel["id"], {**stored, "on_meta": on_meta, "dropped": dropped, "checked_at": bd_now().isoformat()})
    return get(db, channel)


def _store(db: Session, channel_id: str, value: dict[str, Any]) -> None:
    every = _all(db)
    every[channel_id] = value
    payload = json.dumps(every, ensure_ascii=False, default=str)
    row = db.query(models.AppSetting).filter(models.AppSetting.key == KEY).first()
    if row is None:
        db.add(models.AppSetting(key=KEY, label="Messenger / Instagram chat buttons", category="social", is_secret=False, value=payload))
    else:
        row.value = payload
    db.commit()


def save(db: Session, channel: dict, data: dict[str, Any]) -> dict[str, Any]:
    old = _all(db).get(channel["id"]) or {}
    _store(db, channel["id"], {**clean(data, channel["channel"]), "pushed_at": old.get("pushed_at"), "error": old.get("error", "")})
    return get(db, channel)


def profile_body(cfg: dict[str, Any], platform: str) -> dict[str, Any]:
    """The messenger_profile request body for this config (what Meta gets)."""
    body: dict[str, Any] = {}
    if platform == "messenger" and (cfg.get("get_started") or cfg["menu"]):
        body["get_started"] = {"payload": "GET_STARTED"}  # Meta needs it before a menu
    if platform == "messenger" and cfg.get("greeting"):
        body["greeting"] = [{"locale": "default", "text": cfg["greeting"]}]
    if cfg["ice_breakers"]:
        body["ice_breakers"] = [{"locale": "default", "call_to_actions": [
            {"question": i["question"], "payload": i["question"]} for i in cfg["ice_breakers"]]}]
    if cfg["menu"]:
        body["persistent_menu"] = [{"locale": "default", "composer_input_disabled": False, "call_to_actions": [
            {"type": "web_url", "title": m["title"], "url": m["value"]} if m["kind"] == "link"
            else {"type": "postback", "title": m["title"], "payload": m["value"]} for m in cfg["menu"]]}]
    return body


FIELDS = {"messenger": ["get_started", "greeting", "ice_breakers", "persistent_menu"],
          "instagram": ["ice_breakers", "persistent_menu"]}


def _params(channel: dict) -> dict[str, str]:
    return {"platform": "instagram"} if channel["channel"] == "instagram" else {}


async def push(db: Session, channel: dict) -> dict[str, Any]:
    """Send the saved buttons to Meta. What is empty is removed there."""
    cfg = get(db, channel)
    body = profile_body(cfg, channel["channel"])
    empty = [f for f in FIELDS[channel["channel"]] if f not in body]
    error = ""
    try:
        if body:
            await social_comments._call(channel, "POST", "me/messenger_profile", params=_params(channel), json=body)
        if empty:
            await social_comments._call(channel, "DELETE", "me/messenger_profile", params=_params(channel), json={"fields": empty})
    except social_bot.SocialSendError as exc:
        error = str(exc)
    stored = _all(db).get(channel["id"]) or {}
    _store(db, channel["id"], {**stored, **clean(stored, channel["channel"]),
                               "pushed_at": stored.get("pushed_at") if error else bd_now().isoformat(), "error": error})
    if error:
        return get(db, channel)
    return await check(db, channel, list(body))  # what Meta really kept


async def remove(db: Session, channel: dict) -> dict[str, Any]:
    """Take every button off Meta (the saved list here stays, to send again later)."""
    error = ""
    try:
        await social_comments._call(channel, "DELETE", "me/messenger_profile", params=_params(channel),
                                    json={"fields": FIELDS[channel["channel"]]})
    except social_bot.SocialSendError as exc:
        error = str(exc)
    stored = _all(db).get(channel["id"]) or {}
    _store(db, channel["id"], {**stored, "pushed_at": None if not error else stored.get("pushed_at"), "error": error,
                               **({} if error else {"on_meta": {}, "dropped": [], "checked_at": bd_now().isoformat()})})
    return get(db, channel)
