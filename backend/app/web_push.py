"""Phone / desktop notifications that arrive even when the app is closed
(Web Push, through the browser's push service).

* VAPID keys are made once and kept in app_settings ("webpush_vapid").
* A browser subscribes (POST /api/notifications/push/subscribe); one row per
  device in push_subscriptions, tied to whoever is logged in on it.
* notify() queues the message on the DB session; after the commit it is sent
  in the background to every device of that user. A device the push service
  says is gone (404 / 410) is removed.
"""
from __future__ import annotations

import base64
import json
import logging
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import event
from sqlalchemy.orm import Session

from . import models

logger = logging.getLogger(__name__)
SETTING_KEY = "webpush_vapid"
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="web-push")
_keys_cache: dict | None = None


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def vapid_keys(db: Session) -> dict:
    """{"private_pem": …, "public_key": …} — made on first use."""
    global _keys_cache
    if _keys_cache:
        return _keys_cache
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    if row and row.value:
        try:
            _keys_cache = json.loads(row.value)
            return _keys_cache
        except ValueError:
            pass
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    keys = {
        "private_pem": key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()).decode(),
        "public_key": _b64url(key.public_key().public_bytes(serialization.Encoding.X962,
                                                            serialization.PublicFormat.UncompressedPoint)),
    }
    if row is None:
        db.add(models.AppSetting(key=SETTING_KEY, label="Web Push keys", category="other", is_secret=True,
                                 value=json.dumps(keys)))
    else:
        row.value = json.dumps(keys)
    db.commit()
    _keys_cache = keys
    return keys


def queue(db: Session, user_id: str, body: str, url: str | None, kind: str = "general") -> None:
    """Called by notify(): sent once the surrounding transaction commits."""
    db.info.setdefault("qf_push", []).append({"user_id": user_id, "body": body, "url": url or "/admin", "kind": kind})


def _send_all(items: list[dict]) -> None:
    from pywebpush import WebPushException, webpush
    from py_vapid import Vapid01

    from .database import SessionLocal
    from .site_url import site_base

    db = SessionLocal()
    try:
        keys = vapid_keys(db)
        vapid = Vapid01.from_pem(keys["private_pem"].encode())
        base = site_base() or ""
        claims = {"sub": base if base.startswith("https://") else "mailto:no-reply@quantumfoundation.app"}
        user_ids = {i["user_id"] for i in items}
        subs = db.query(models.PushSubscription).filter(models.PushSubscription.user_id.in_(user_ids)).all()
        by_user: dict[str, list] = {}
        for s in subs:
            by_user.setdefault(s.user_id, []).append(s)
        gone = []
        for item in items:
            payload = json.dumps({"title": "Quantum Foundation", "body": item["body"], "url": item["url"], "tag": item["kind"]},
                                 ensure_ascii=False)
            for s in by_user.get(item["user_id"], []):
                try:
                    webpush(subscription_info={"endpoint": s.endpoint, "keys": {"p256dh": s.p256dh, "auth": s.auth}},
                            data=payload, vapid_private_key=vapid, vapid_claims=dict(claims), ttl=24 * 3600, timeout=10)
                except WebPushException as exc:
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    if status in (404, 410):
                        gone.append(s.id)
                    else:
                        logger.warning("web push failed (%s): %s", status, exc)
                except Exception:  # network etc. — never break the app
                    logger.exception("web push error")
        if gone:
            db.query(models.PushSubscription).filter(models.PushSubscription.id.in_(gone)).delete(synchronize_session=False)
            db.commit()
    finally:
        db.close()


@event.listens_for(Session, "after_commit")
def _flush_push(session: Session) -> None:
    items = session.info.pop("qf_push", None)
    if items:
        _pool.submit(_send_all, items)


@event.listens_for(Session, "after_rollback")
def _drop_push(session: Session) -> None:
    session.info.pop("qf_push", None)
