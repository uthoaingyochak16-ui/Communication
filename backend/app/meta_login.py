"""Facebook Login for the Messenger setup (সেটিংস → সোশ্যাল প্ল্যাটফর্ম সংযোগ → Facebook দিয়ে সংযোগ).

The Page owner signs in on Facebook and grants the permissions; Meta sends the browser back with a code, the server
turns it into a long-lived user token (encrypted, `login_token`). The "Meta থেকে Page আনুন" list then uses it, and
nobody copies a token by hand. Meta's App Review asks for this flow. The Meta app may differ from the shared setup's:
its Pages then keep their own App Secret and the other Pages stay untouched.
Same one-time `state` pattern as youtube_inbox.py.
"""
from __future__ import annotations

import json
import secrets
import time
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx
from sqlalchemy.orm import Session

from . import models, social_bot, social_platforms
from .youtube_inbox import _json, _put

CHANNEL = "messenger"
CALLBACK_PATH = "/api/social/platforms/messenger/login/callback"
STATE = "meta_login_state"  # {state: {redirect, user, at}}, pending sign-ins
STATE_TTL = 600
# every Page feature of the app: inbox + webhook, comments (read / reply), insights, Lead Ads leads, publishing
SCOPES = ("pages_show_list,pages_read_engagement,pages_messaging,pages_manage_metadata,pages_read_user_content,"
          "pages_manage_engagement,read_insights,leads_retrieval,pages_manage_ads,pages_manage_posts")


class MetaLoginError(ValueError):
    pass


def _redirect_for(origin: str) -> str:
    parsed = urlparse((origin or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.path not in ("", "/"):
        raise MetaLoginError("ঠিকানা বোঝা যায়নি")
    if parsed.scheme == "http" and parsed.hostname != "localhost":  # Meta takes http for localhost only
        raise MetaLoginError("Facebook দিয়ে সংযোগের জন্য https ঠিকানা লাগে (বা কম্পিউটারে http://localhost থেকে খুলুন)")
    return f"{parsed.scheme}://{parsed.netloc}{CALLBACK_PATH}"


async def _call(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    version = social_platforms.get(CHANNEL).get("graph_version") or "v21.0"
    try:
        async with httpx.AsyncClient(timeout=25) as client:
            response = await client.request(method, social_bot._graph(path, version), **kwargs)
        data = response.json()
    except (httpx.RequestError, ValueError) as exc:
        raise MetaLoginError("Meta-র সাথে যোগাযোগ করা যায়নি, আবার চেষ্টা করুন") from exc
    if response.status_code >= 400:
        raise MetaLoginError(f"Meta: {social_bot._graph_error(response)}")
    return data


async def login_url(db: Session, user: models.User, origin: str, app_id: str = "", app_secret: str = "") -> dict[str, str]:
    """`app_id` + `app_secret`: the Meta app to sign in to (kept for the next time; the secret is checked first)."""
    redirect = _redirect_for(origin)
    app_id, app_secret = app_id.strip(), app_secret.strip()
    if app_id and app_secret:
        await _call("POST", "oauth/access_token", data={
            "client_id": app_id, "client_secret": app_secret, "grant_type": "client_credentials"})
        social_platforms.save(db, CHANNEL, {"app_id": app_id, "login_secret": app_secret}, clear=["login_token"])
        db.commit()  # get() below reads with its own session
        social_platforms.invalidate()
    saved = social_platforms.get(CHANNEL)
    app_id = saved.get("app_id") or ""
    if not app_id or not saved.get("login_secret"):
        raise MetaLoginError("Meta App ID ও App Secret দিন")
    pending = {k: v for k, v in (_json(db, STATE, {}) or {}).items() if time.time() - v.get("at", 0) < STATE_TTL}
    state = secrets.token_urlsafe(24)
    pending[state] = {"redirect": redirect, "user": user.id, "at": time.time()}
    _put(db, STATE, json.dumps(dict(list(pending.items())[-20:])), "Facebook login pending")
    version = social_platforms.get(CHANNEL).get("graph_version") or "v21.0"
    query = urlencode({"client_id": app_id, "redirect_uri": redirect, "state": state, "response_type": "code",
                       "scope": SCOPES, "auth_type": "rerequest"})
    return {"url": f"https://www.facebook.com/{version}/dialog/oauth?{query}"}


def take_state(db: Session, state: str) -> str:
    """The redirect URI of this sign-in ("" = unknown, used or expired). A state works once."""
    pending = _json(db, STATE, {}) or {}
    item = pending.pop(state or "", None)
    _put(db, STATE, json.dumps(pending), "Facebook login pending")
    return item["redirect"] if item and time.time() - item.get("at", 0) < STATE_TTL else ""


async def finish(db: Session, redirect: str, code: str) -> None:
    shared = social_platforms.get(CHANNEL)
    app = {"client_id": shared["app_id"], "client_secret": shared["login_secret"]}
    # POST: the secret stays out of the URL, so it never reaches a log
    short = await _call("POST", "oauth/access_token", data={**app, "redirect_uri": redirect, "code": code})
    long = await _call("POST", "oauth/access_token", data={
        **app, "grant_type": "fb_exchange_token", "fb_exchange_token": short.get("access_token") or ""})
    if not long.get("access_token"):
        raise MetaLoginError("Meta টোকেন দেয়নি, আবার চেষ্টা করুন")
    social_platforms.save(db, CHANNEL, {"login_token": long["access_token"]})
