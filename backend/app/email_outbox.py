"""Durable delivery of registration / payment emails (v15).

enqueue() stores the email in `email_outbox` inside the caller's transaction
and, after commit, tries it at once in a worker thread (so the guest still
gets it within seconds). If the process restarts or SMTP fails, the scheduler
job `process_due()` picks it up again: up to MAX_ATTEMPTS tries, waiting
1, 5, 15, 60 minutes between them. The registration's email_status follows
the outcome (pending → sent / failed).
"""
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from sqlalchemy import or_

from . import models
from .database import SessionLocal
from .models import bd_now

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
BACKOFF_MINUTES = [1, 5, 15, 60]
STALE_LOCK = timedelta(minutes=10)  # a "sending" row this old was cut off by a restart

executor = ThreadPoolExecutor(max_workers=5, thread_name_prefix="email-outbox")


def _now() -> datetime:
    return bd_now()


def enqueue(db, registration_id, to: str, subject: str, html: str, cc: list[str] | None,
            attachments: list[dict] | None = None) -> int:
    row = models.EmailOutbox(registration_id=registration_id, to=to, subject=subject, html=html,
                             cc=list(cc or []), attachments=list(attachments or []),
                             status="pending", next_attempt_at=_now())
    db.add(row)
    db.flush()
    return row.id


def kick(outbox_id: int) -> None:
    """Try one email now, in the background (after the caller committed)."""
    from .routers import public
    public.email_executor.submit(deliver, outbox_id)


def _claim(db, outbox_id: int) -> bool:
    now = _now()
    return bool(
        db.query(models.EmailOutbox)
        .filter(
            models.EmailOutbox.id == outbox_id,
            or_(
                models.EmailOutbox.status == "pending",
                (models.EmailOutbox.status == "sending") & (models.EmailOutbox.locked_at < now - STALE_LOCK),
            ),
        )
        .update({models.EmailOutbox.status: "sending", models.EmailOutbox.locked_at: now}, synchronize_session=False)
    )


def deliver(outbox_id: int) -> None:
    from .routers.public import _send_email_detailed

    db = SessionLocal()
    try:
        if not _claim(db, outbox_id):
            db.commit()
            return  # someone else is sending it, or it is done
        db.commit()
        row = db.get(models.EmailOutbox, outbox_id)
        try:
            attachments = []
            if row.attachments:
                from .routers import chat as chat_router

                for item in row.attachments:
                    url = chat_router._checked_attachment(item.get("url"))
                    path = chat_router._attachment_path(url)
                    if not path:
                        raise ValueError("সংযুক্তি পাওয়া যায়নি")
                    from .upload_compression import read_upload

                    attachments.append({"path": path, "content": read_upload(path),
                                        "name": item.get("name") or os.path.basename(path),
                                        "mime": item.get("mime") or "application/octet-stream"})
            sent, error = _send_email_detailed(row.to, row.subject, row.html, list(row.cc or []), attachments)
        except Exception as exc:  # never leave the row stuck in "sending"
            sent, error = False, str(exc)
        row.attempts = (row.attempts or 0) + 1
        final = sent or row.attempts >= MAX_ATTEMPTS
        if sent:
            row.status, row.sent_at, row.last_error = "sent", _now(), ""
        elif final:
            row.status, row.last_error = "failed", (error or "")[:1000]
        else:
            row.status, row.last_error = "pending", (error or "")[:1000]
            row.next_attempt_at = _now() + timedelta(minutes=BACKOFF_MINUTES[min(row.attempts - 1, len(BACKOFF_MINUTES) - 1)])
        row.locked_at = None
        if row.registration_id:
            reg = db.get(models.Registration, row.registration_id)
            if reg is not None:
                reg.email_status = "sent" if sent else ("failed" if final else "pending")
                reg.email_error = "" if sent else (error or "")[:1000]
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Email outbox delivery %s failed", outbox_id)
    finally:
        db.close()


def process_due(limit: int = 50) -> int:
    """Scheduler job: send what is due (new after a restart, retries, stale locks)."""
    db = SessionLocal()
    try:
        now = _now()
        ids = [
            i for (i,) in db.query(models.EmailOutbox.id).filter(
                or_(
                    (models.EmailOutbox.status == "pending") & (models.EmailOutbox.next_attempt_at <= now),
                    (models.EmailOutbox.status == "sending") & (models.EmailOutbox.locked_at < now - STALE_LOCK),
                )
            ).order_by(models.EmailOutbox.id).limit(limit).all()
        ]
    finally:
        db.close()
    for outbox_id in ids:
        deliver(outbox_id)
    return len(ids)
