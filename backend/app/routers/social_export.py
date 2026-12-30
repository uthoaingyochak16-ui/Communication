"""Social Inbox → download chats: one guest's conversation, every guest of one Page / account, or every guest of
every Page — filtered by platform, dates, who wrote and words, with the columns staff pick — as CSV (opens in Excel),
a readable text transcript, JSON, or a ZIP with one transcript per guest (a folder per Page).

One guest's chat needs `social.export_chats`; anything wider is a bulk export and needs `social.export_all`
(or `social.manage`). Before a bulk download the page can bring every guest's earlier chats from Meta (see
/export/history-targets + /contacts/{id}/import-history)."""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import datetime, time as dtime
from typing import Iterator, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from .. import models, social_access, social_channels, social_demo, social_history
from ..chat_compression import contains_text
from ..database import get_db
from ..models import bd_now
from ..permissions import has_perm, require_perm

router = APIRouter(prefix="/api/social", tags=["social-export"])

# column key → header (the order here is the order in the file)
COLUMNS = {
    "date": "তারিখ",
    "time": "সময়",
    "platform": "প্ল্যাটফর্ম",
    "page": "Page / অ্যাকাউন্ট",
    "guest_name": "অতিথির নাম",
    "phone": "মোবাইল",
    "email": "ইমেইল",
    "direction": "দিক",
    "sender": "কে লিখেছে",
    "message": "মেসেজ",
    "attachments": "ফাইল",
    "guest_id": "প্রোফাইল ID",
    "platform_user_id": "প্ল্যাটফর্ম ইউজার ID",
}
DEFAULT_COLUMNS = ["date", "time", "platform", "page", "guest_name", "phone", "sender", "message"]
MAX_ROWS = 200_000
SENT_BY = {"customer": "অতিথি", "ai": "অটো-মেসেজ", "user": "স্টাফ"}


def _day(value: Optional[str], end: bool = False) -> Optional[datetime]:
    if not value:
        return None
    try:
        day = datetime.strptime(value[:10], "%Y-%m-%d").date()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="তারিখ YYYY-MM-DD আকারে দিন") from exc
    return datetime.combine(day, dtime.max if end else dtime.min)


@router.get("/export")
def export_chats(
    contact_id: Optional[int] = None,
    guest_id: Optional[int] = None,
    channel: Optional[str] = None,
    channel_id: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    sent_by: Optional[str] = Query(default=None, pattern="^(customer|ai|user|staff)$"),
    q: Optional[str] = Query(default=None, max_length=100),
    columns: Optional[str] = None,
    format: str = Query(default="csv", pattern="^(csv|txt|json|zip)$"),
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("social.view")),
):
    if not (contact_id or guest_id):
        if not _bulk_allowed(db, me):
            raise HTTPException(status_code=403, detail="সব চ্যাট একসাথে ডাউনলোড করার অনুমতি আপনার নেই (সোশ্যাল ইনবক্স: সব চ্যাট ডাউনলোড)")
    elif not (has_perm(db, me, "social.export_chats") or _bulk_allowed(db, me)):
        raise HTTPException(status_code=403, detail="চ্যাট ডাউনলোডের অনুমতি আপনার নেই")
    if contact_id:
        contact = db.get(models.SocialContact, contact_id)
        if contact is None:
            raise HTTPException(status_code=404, detail="কন্টাক্ট পাওয়া যায়নি")
        social_access.check_contact(db, me, contact)
    if channel and channel not in social_channels.INBOX_CHANNELS:
        raise HTTPException(status_code=400, detail="অজানা প্ল্যাটফর্ম")
    cols = [c for c in (columns or "").split(",") if c in COLUMNS] or DEFAULT_COLUMNS
    cols = [c for c in COLUMNS if c in cols]  # file order

    Message, Contact = models.SocialMessage, models.SocialContact
    query = db.query(Message, Contact).join(Contact, Message.contact_id == Contact.id)
    if contact_id:
        query = query.filter(Contact.id == contact_id)
    if guest_id:
        query = query.filter(Contact.guest_id == guest_id)
    if channel:
        query = query.filter(Contact.channel == channel)
    if channel_id:
        query = query.filter(Contact.channel_id == channel_id)
    if date_from:
        query = query.filter(Message.created_at >= _day(date_from))
    if date_to:
        query = query.filter(Message.created_at <= _day(date_to, end=True))
    if sent_by == "staff":
        query = query.filter(Message.direction == "out")
    elif sent_by:
        query = query.filter(Message.sent_by == sent_by)
    visible = social_access.visible_clause(db, me)
    if visible is not None:
        query = query.filter(visible)
    # one Page after the other, inside it one guest after the other, oldest message first
    query = query.order_by(Contact.channel_id, Contact.id, Message.created_at, Message.id)
    # read now: the database session is closed while the file is being sent
    if q and q.strip():
        term = q.strip()
        data = []
        offset = 0
        while len(data) < MAX_ROWS:
            batch = query.offset(offset).limit(min(500, MAX_ROWS - len(data))).all()
            if not batch:
                break
            offset += len(batch)
            data.extend((message, contact) for message, contact in batch if contains_text(message.body, term))
    else:
        data = query.limit(MAX_ROWS).all()
    if not data:
        raise HTTPException(status_code=404, detail="এই ফিল্টারে কোনো মেসেজ নেই")

    pages = {c.id: c.display_name or c.external_id or "" for c in db.query(models.SocialChannel).all()}
    guest_ids = {c.guest_id for _, c in data if c.guest_id}
    guests = {g.id: g for g in db.query(models.SocialGuest).filter(models.SocialGuest.id.in_(guest_ids)).all()} if guest_ids else {}
    user_ids = {m.sender_user_id for m, _ in data if m.sender_user_id}
    staff = {u.id: (u.username or u.name or "") for u in db.query(models.User).filter(
        models.User.id.in_(user_ids)).all()} if user_ids else {}

    def row(m: models.SocialMessage, c: models.SocialContact) -> dict[str, str]:
        guest = guests.get(c.guest_id)
        name = (guest.name if guest else "") or c.name or c.profile_name or ""
        who = name or "অতিথি" if m.direction == "in" else (
            staff.get(m.sender_user_id) or SENT_BY.get(m.sent_by or "", "") or "স্টাফ")
        when = m.created_at or bd_now()
        values = {
            "date": when.strftime("%d/%m/%Y"),
            "time": when.strftime("%I:%M %p"),
            "platform": social_channels.label_for(c.channel),
            "page": pages.get(c.channel_id, ""),
            "guest_name": name,
            "phone": (guest.phone if guest else "") or c.phone or "",
            "email": (guest.email if guest else "") or "",
            "direction": "অতিথি → আমরা" if m.direction == "in" else "আমরা → অতিথি",
            "sender": who,
            "message": m.body or "",
            "attachments": " ".join(a.get("url", "") for a in (m.attachments or []) if isinstance(a, dict)),
            "guest_id": str(c.guest_id or ""),
            "platform_user_id": c.external_id or "",
        }
        return {k: values[k] for k in cols}

    def as_csv() -> Iterator[str]:
        yield "﻿"  # BOM: Excel then reads Bangla correctly
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([COLUMNS[k] for k in cols])
        for m, c in data:
            writer.writerow(list(row(m, c).values()))
            if buf.tell() > 64_000:
                yield buf.getvalue()
                buf.seek(0)
                buf.truncate()
        yield buf.getvalue()

    def as_txt() -> Iterator[str]:
        current, title = None, ""
        for m, c in data:
            r = row(m, c)
            if c.id != current:
                current = c.id
                guest = guests.get(c.guest_id)
                title = (guest.name if guest else "") or c.name or c.profile_name or "অতিথি"
                yield (f"\n==== {title} · {social_channels.label_for(c.channel)} · {pages.get(c.channel_id, '')} ====\n")
            when = (m.created_at or bd_now()).strftime("%d/%m/%Y %I:%M %p")
            sender = r.get("sender") or (title if m.direction == "in" else "স্টাফ")
            extra = [v for k, v in r.items() if k not in ("date", "time", "sender", "message") and v]
            meta = f" ({' · '.join(extra)})" if extra else ""
            yield f"[{when}] {sender}{meta}: {m.body or ''}\n"

    def as_json() -> Iterator[str]:
        yield "["
        first = True
        for m, c in data:
            yield ("" if first else ",") + json.dumps(row(m, c), ensure_ascii=False)
            first = False
        yield "]"

    def as_zip() -> bytes:
        """One transcript per guest conversation, in a folder per Page, plus everything in one CSV."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
            groups: dict[int, list] = {}
            for m, c in data:
                groups.setdefault(c.id, []).append((m, c))
            used: set[str] = set()
            for rows in groups.values():
                c = rows[0][1]
                guest = guests.get(c.guest_id)
                title = (guest.name if guest else "") or c.name or (c.profile_name or "").lstrip("@") or "অতিথি"
                folder = _safe(f"{social_channels.label_for(c.channel)} - {pages.get(c.channel_id, '') or 'Page'}")
                name = f"{folder}/{_safe(title)} ({c.id}).txt"
                while name in used:
                    name = name[:-4] + "_.txt"
                used.add(name)
                lines = [f"{title} · {social_channels.label_for(c.channel)} · {pages.get(c.channel_id, '')}",
                         f"মোবাইল: {(guest.phone if guest else '') or c.phone or '—'} · মোট মেসেজ: {len(rows)}", ""]
                for m, _c in rows:
                    r = row(m, c)
                    when = (m.created_at or bd_now()).strftime("%d/%m/%Y %I:%M %p")
                    sender = r.get("sender") or (title if m.direction == "in" else "স্টাফ")
                    files = " ".join(a.get("url", "") for a in (m.attachments or []) if isinstance(a, dict))
                    lines.append(f"[{when}] {sender}: {m.body or ''}" + (f"  (ফাইল: {files})" if files else ""))
                archive.writestr(name, "\ufeff" + "\n".join(lines) + "\n")
            archive.writestr("সব-চ্যাট.csv", "".join(as_csv()))
        return buf.getvalue()

    stamp = bd_now().strftime("%Y%m%d-%H%M")
    scope = (f"guest-{guest_id}" if guest_id else f"chat-{contact_id}" if contact_id
             else f"page-{channel_id}" if channel_id else f"{channel}-all" if channel else "all-pages")
    if format == "zip":
        payload = as_zip()
        return StreamingResponse(
            iter([payload]), media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="social-chat-{scope}-{stamp}.zip"'},
        )
    media = {"csv": "text/csv", "txt": "text/plain", "json": "application/json"}[format]
    body = {"csv": as_csv, "txt": as_txt, "json": as_json}[format]()
    return StreamingResponse(
        (part.encode("utf-8") for part in body), media_type=f"{media}; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="social-chat-{scope}-{stamp}.{format}"'},
    )


def _bulk_allowed(db: Session, me: models.User) -> bool:
    return has_perm(db, me, "social.export_all") or has_perm(db, me, "social.manage")


def _safe(name: str) -> str:
    """A file / folder name that works on Windows, macOS and phones."""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", name or "").strip(" .")
    return cleaned[:80] or "chat"


@router.get("/export/history-targets")
def history_targets(
    channel: Optional[str] = None,
    channel_id: Optional[str] = None,
    only_missing: bool = False,  # only guests whose earlier chats were never fetched
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("social.view")),
):
    """The conversations of one Page (or of every Page) whose earlier chats Meta can still give (Messenger /
    Instagram). The download page fetches them one by one before a bulk download, showing the progress."""
    if not _bulk_allowed(db, me):
        raise HTTPException(status_code=403, detail="সব চ্যাট একসাথে ডাউনলোড করার অনুমতি আপনার নেই")
    Contact = models.SocialContact
    query = db.query(Contact).filter(Contact.channel.in_(list(social_history.PLATFORM)),
                                     ~Contact.external_id.like("aitest-%"))
    if channel:
        query = query.filter(Contact.channel == channel)
    if channel_id:
        query = query.filter(Contact.channel_id == channel_id)
    if only_missing:
        query = query.filter(Contact.history_synced_at.is_(None))
    visible = social_access.visible_clause(db, me)
    if visible is not None:
        query = query.filter(visible)
    rows = [c for c in query.order_by(Contact.last_message_at.desc()).limit(5000).all()
            if social_history.supported(c) and not social_demo.is_demo(c.external_id)]
    return {"ids": [c.id for c in rows], "total": len(rows),
            "never_fetched": sum(1 for c in rows if c.history_synced_at is None)}
