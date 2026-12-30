"""Settings → ডেটা কমপ্রেশন → পুরোনো অতিথি-চ্যাট সারাংশ করা (user, 23 Dec 2026: the chat history must not fill the
database). OFF until a Super Admin switches it on.

A guest chat's old messages (older than `after_days` AND not among its last `keep_last`) become one summary written with
the user's own prompt (agent/chat_summary.COMPRESS). Order, per part of a chat: the model writes the summary → it is
checked → the originals are appended to a gzip file outside the database → summary saved and rows deleted in ONE
transaction. Any failure = nothing deleted. Pinned and unread messages always stay; staff / group chats are never touched.
The guest AI (social_ai.known_details) and the inbox show the summary; the history import never brings the old ones back.
"""
from __future__ import annotations

import asyncio
import gzip
import json
import logging
import os
import re
from datetime import timedelta
from typing import Any, Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from . import job_lock, models
from .agent import chat_summary
from .config import settings as app_settings
from .models import SocialContact as C, SocialMessage as M, bd_now

logger = logging.getLogger(__name__)

KEY = "chat_compact"
LOCK = 735_229
MIN_MESSAGES = 20  # fewer old messages wait: not worth a model call
CALLS = 40  # model calls per hourly run
INPUT_CHARS = 24_000
MAX_SUMMARY = 8000  # the prompt asks for under 500 words
_LAST_SECTION = re.compile(r"handoff|^\W*[7৭]\s*[.)।:]", re.I | re.M)  # missing = the answer was cut off


def _load(db: Session) -> dict[str, Any]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == KEY).first()
    try:
        data = json.loads(row.value) if row and row.value else {}
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def _save(db: Session, data: dict[str, Any]) -> None:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == KEY).first()
    if row is None:
        row = models.AppSetting(key=KEY, label="পুরোনো চ্যাট সারাংশ", category="system")
        db.add(row)
    row.value = json.dumps(data, ensure_ascii=False)
    db.commit()


def get_settings(db: Session) -> dict[str, Any]:
    data = _load(db)
    return {"enabled": bool(data.get("enabled")), "after_days": int(data.get("after_days") or 90),
            "keep_last": int(data.get("keep_last") or 30)}


def save_settings(db: Session, **changes: Any) -> None:
    data = _load(db)
    if "enabled" in changes:
        data["enabled"] = bool(changes["enabled"])
    for key, low, high in (("after_days", 30, 3650), ("keep_last", 20, 500)):
        if key in changes:
            data[key] = max(low, min(high, int(changes[key])))
    _save(db, data)


def _old(db: Session, cfg: dict[str, Any]):
    """Subquery: the messages that may be replaced by a summary."""
    ranked = db.query(M.id, M.contact_id, M.created_at, func.row_number().over(
        partition_by=M.contact_id, order_by=(M.created_at.desc(), M.id.desc())).label("rn")).subquery()
    return (db.query(M.id, M.contact_id).join(ranked, ranked.c.id == M.id).join(C, C.id == M.contact_id)
            .filter(ranked.c.rn > cfg["keep_last"], M.created_at < bd_now() - timedelta(days=cfg["after_days"]),
                    M.pinned_at.is_(None), or_(M.direction != "in", M.read_at.isnot(None)),
                    ~C.external_id.like("aitest-%")).subquery())


def _waiting(db: Session, cfg: dict[str, Any]) -> list[tuple[int, int]]:
    old = _old(db, cfg)
    n = func.count(old.c.id)
    return [(cid, int(k)) for cid, k in
            db.query(old.c.contact_id, n).group_by(old.c.contact_id).having(n >= MIN_MESSAGES).order_by(n.desc()).all()]


def status(db: Session) -> dict[str, Any]:
    cfg = get_settings(db)
    waiting = _waiting(db, cfg)
    chats, messages = db.query(func.count(models.SocialChatSummary.contact_id),
                               func.sum(models.SocialChatSummary.messages)).one()
    return {**cfg, "waiting": {"chats": len(waiting), "messages": sum(k for _, k in waiting)},
            "done": {"chats": int(chats or 0), "messages": int(messages or 0)}, "last_run": _load(db).get("last_run")}


def covered_until(db: Session, contact_id: int):
    """Up to when this chat's messages were replaced (the history import must not fetch them again)."""
    row = db.get(models.SocialChatSummary, contact_id)
    return row.upto if row else None


def _line(m: models.SocialMessage) -> str:
    who = "User" if m.direction == "in" else "Staff" if m.sender == "agent" else "Assistant"
    seen = " ".join(f"[{a.get('type')}] {str(a.get('transcript') or a.get('description') or '')[:300]}".strip()
                    for a in (m.attachments or []) if isinstance(a, dict))
    return f"{m.created_at:%Y-%m-%d} {who}: {(m.body or '')[:1500]} {seen}".strip()


def archive_dir() -> str:
    path = os.path.join(app_settings.call_recordings_dir, "chat_archive")  # private, never served, not in the database
    os.makedirs(path, exist_ok=True)
    return path


def _archive(rows: list[models.SocialMessage]) -> None:
    text = "".join(json.dumps({c.key: getattr(m, c.key) for c in M.__table__.columns}, ensure_ascii=False, default=str) + "\n"
                   for m in rows)
    with open(os.path.join(archive_dir(), f"guest_chats_{bd_now():%Y-%m}.jsonl.gz"), "ab") as fh:
        fh.write(gzip.compress(text.encode("utf-8")))  # gzip members may follow each other in one file
        fh.flush()
        os.fsync(fh.fileno())


async def compact_part(contact_id: int) -> int:
    """One part (one model call) of one chat. Returns how many messages were replaced; 0 = nothing changed."""
    from .database import SessionLocal
    from .guest_agent import mask_secrets
    from .routers.agent import _call_llm, _resolved_config
    from .social_ai import load_config, mask_contacts, office_digits

    with SessionLocal() as db:
        old = _old(db, get_settings(db))
        rows = (db.query(M).join(old, old.c.id == M.id).filter(M.contact_id == contact_id)
                .order_by(M.created_at, M.id).limit(400).all())
        hide, ours = load_config(db)["privacy"]["mask_contacts"], office_digits(db)
        ids, lines, size = [], [], 0
        for m in rows:
            line = mask_secrets(mask_contacts(_line(m), ours) if hide else _line(m))[0]
            if ids and size + len(line) > INPUT_CHARS:
                break
            ids.append(m.id)
            lines.append(line)
            size += len(line)
        if not ids:
            return 0
        before = db.get(models.SocialChatSummary, contact_id)
        config, prompt = dict(_resolved_config(db)), chat_summary.compress_input(before.text if before else "", "\n".join(lines))
    raw = await asyncio.wait_for(_call_llm({**config, "max_tokens": 6000}, prompt, chat_summary.COMPRESS, []), timeout=120)
    text = mask_secrets(str(raw or "").strip())[0]
    if len(text) > MAX_SUMMARY or not _LAST_SECTION.search(text):
        raise ValueError(f"unusable summary ({len(text)} characters)")
    with SessionLocal() as db:
        rows = db.query(M).filter(M.id.in_(ids), M.pinned_at.is_(None)).order_by(M.created_at, M.id).all()
        if not rows or db.get(C, contact_id) is None:
            return 0
        _archive(rows)
        item = db.get(models.SocialChatSummary, contact_id)
        if item is None:
            item = models.SocialChatSummary(contact_id=contact_id, messages=0, since=rows[0].created_at)
            db.add(item)
        item.text, item.messages, item.upto = text, item.messages + len(rows), rows[-1].created_at
        gone = [m.id for m in rows]
        db.query(M).filter(M.reply_to_id.in_(gone)).update({"reply_to_id": None}, synchronize_session=False)
        db.query(M).filter(M.id.in_(gone)).delete(synchronize_session=False)
        db.commit()
        return len(gone)


async def run(db: Session) -> dict[str, Any]:
    waiting = _waiting(db, get_settings(db))
    db.commit()  # no transaction stays open while the model writes
    calls = messages = chats = failed = 0
    error = ""
    for contact_id, left in waiting:
        done = 0
        while left - done >= MIN_MESSAGES and calls < CALLS and failed < 3:
            calls += 1
            try:
                n = await compact_part(contact_id)
            except Exception as exc:  # noqa: BLE001 - this chat stays as it is; the next one may work
                logger.warning("chat %s was not compacted: %s", contact_id, exc)
                failed, error = failed + 1, "AI সারাংশ লিখতে পারেনি — ওই চ্যাটের কিছু মোছা হয়নি"
                break
            if not n:
                break
            done += n
        messages, chats = messages + done, chats + bool(done)
    result = {"at": bd_now().isoformat(), "messages": messages, "chats": chats, "failed": failed, "error": error}
    _save(db, {**_load(db), "last_run": result})
    return result


@job_lock.single(LOCK)
def scheduled() -> None:
    """Every hour, only while switched on."""
    from .database import SessionLocal

    try:
        with SessionLocal() as db:
            if get_settings(db)["enabled"]:
                asyncio.run(run(db))
    except Exception:  # noqa: BLE001
        logger.exception("chat compact job")


def summary_of(db: Session, contact_id: int) -> Optional[dict[str, Any]]:
    row = db.get(models.SocialChatSummary, contact_id)
    return None if row is None else {"text": row.text, "messages": row.messages, "since": row.since, "upto": row.upto}
