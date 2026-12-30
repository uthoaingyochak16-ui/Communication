"""Messenger / WhatsApp / Instagram: Meta webhook + inbox / leads / automation API."""
from __future__ import annotations

import asyncio
import hmac
import json
from datetime import datetime, timedelta
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import PlainTextResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

import httpx

from .. import handoff_text, lead_routing, models, social_access, social_ai, social_bot, social_channels, social_comments, social_config, social_demo, social_history, stages
from .. import social_block, social_labels, social_lead_ads, social_reviews
from ..chat_compression import contains_text
from ..config import settings
from ..database import get_db
from ..permissions import has_perm, require_perm
from .notifications import notify, task_url
from ..models import bd_now
from ..realtime import broker

webhook_router = APIRouter(tags=["social-webhook"])
router = APIRouter(prefix="/api/social", tags=["social"])

WINDOW = timedelta(hours=24)  # Meta only allows free-form replies within 24h of the customer's last message


# ── Meta webhook (no login: authenticated by verify token / HMAC signature) ──


@webhook_router.get("/api/webhooks/meta")
def verify_webhook(
    mode: Optional[str] = Query(None, alias="hub.mode"),
    token: Optional[str] = Query(None, alias="hub.verify_token"),
    challenge: Optional[str] = Query(None, alias="hub.challenge"),
    db: Session = Depends(get_db),
):
    from .. import social_platforms

    configured = social_config.list_channels(db, active_only=True)
    # a platform's shared Verify Token works too — Meta verifies the webhook before any Page is added
    tokens = [channel["verify_token"] for channel in configured] + [
        social_platforms.fallback(key, "verify_token") for key in social_channels.CHANNEL_SPECS]
    valid = any(t and hmac.compare_digest(token or "", t) for t in tokens)
    if mode == "subscribe" and valid:
        return PlainTextResponse(challenge or "")
    raise HTTPException(status_code=403, detail="Verification failed")


@webhook_router.post("/api/webhooks/meta")
async def receive_webhook(
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    raw = await request.body()
    matching_channels = social_config.channels_matching_signature(
        db, raw, request.headers.get("X-Hub-Signature-256", ""),
    )
    if not matching_channels:
        raise HTTPException(status_code=403, detail="Invalid signature")
    try:
        payload = json.loads(raw)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid JSON")
    # Answer Meta immediately (it retries slow webhooks); process in the background.
    allowed = {channel["id"] for channel in matching_channels}
    background.add_task(social_bot.handle_meta_payload, payload, allowed)
    background.add_task(social_comments.handle_payload, payload, allowed)  # post comments (feed / comments fields)
    background.add_task(social_lead_ads.handle_webhook, payload, allowed)  # Facebook Lead Ads (field leadgen)
    background.add_task(social_reviews.handle_webhook, payload, allowed)  # Page reviews (field ratings)
    return {"status": "ok"}


# ── schemas ──────────────────────────────────────────────────────────────


class ContactOut(BaseModel):
    id: int
    channel_id: Optional[str] = None
    channel: str
    channel_name: str = ""
    profile_name: str
    profile_pic: str = ""  # /uploads/... copy of the platform picture ("" = none)
    source: dict[str, Any] = {}  # where they came from most recently (ad / post / link), see social_bot._meta_source
    name: str
    phone: str
    details: str
    status: str
    bot_paused: bool
    ai_enabled: bool = True  # False = a human took over / the AI was switched off for this conversation
    ai_busy: bool = False  # the AI is writing a reply right now (staff: do not step in, or press "AI থামান")
    handoff_by: str = ""  # who asked for a person: "ai" / "omni_agent" / "" (rules)
    ai_resume_at: Optional[str] = None  # "AI থামান" without a staff message since: when the AI comes back on
    needs_agent: bool
    handoff_reason: str = ""
    handoff: dict[str, Any] = {}  # why a person is needed, in Bangla: {kind, title, icon, text, ref, details, by, at}
    workflow_step: str = ""
    workflow_step_label: str = ""
    workflow_failed_attempts: int = 0
    workflow_completed: bool = False
    workflow_bypassed: bool = False
    workflow_answers: list[dict[str, str]] = []  # answers to custom steps (district, call time, ...)
    customer_id: Optional[str]
    task_id: Optional[int]
    last_message: str
    last_message_at: Optional[datetime]
    last_inbound_at: Optional[datetime]
    completed_at: Optional[datetime]
    created_at: Optional[datetime]
    unread_count: int
    last_direction: str = ""  # in | out: who wrote the latest message
    last_by_ai: bool = False  # the latest message is an automatic reply, not a staff member's
    last_read_by: str = ""  # staff who read the guest's latest message ("" = unread / not known)
    last_read_at: Optional[datetime] = None
    last_guest_read: bool = False  # the guest saw our latest message
    last_delivered: bool = False  # our latest message reached the guest's device
    last_status: str = ""  # sent | failed | ... of the latest message
    guest_id: Optional[int] = None  # the guest profile (all platforms of this person)
    assigned_to: Optional[str] = None  # the staff member an admin assigned this guest to
    assigned_name: str = ""
    profile_url: str = ""  # the guest on their platform (Business Suite conversation / Instagram profile / wa.me)
    meta_inbox_url: str = ""  # this conversation in Meta Business Suite (user's request, 12 Dec 2026)
    pinned_at: Optional[datetime] = None  # pinned to the top of the inbox list (for everyone)
    labels: list[dict[str, Any]] = []  # team labels on this conversation (social_labels.py): [{id, name, color}]
    window_open: bool


class MessageOut(BaseModel):
    id: int
    direction: str
    sender: str
    body: str
    status: str
    error: str
    created_at: Optional[datetime]
    sent_by: Optional[str] = None  # ai | user | customer
    sender_user_id: Optional[str] = None
    sender_label: str = ""  # "AI", or the username of the staff member who sent it ("" for guests)
    edited_at: Optional[datetime] = None
    source: Optional[dict[str, Any]] = None  # the ad / post / link this message was sent from
    attachments: list[dict[str, Any]] = []  # [{type, url, name}] images / files (copies in /uploads)
    reaction: Optional[str] = None  # our reaction to the guest's message
    guest_reaction: Optional[str] = None  # the guest's reaction to our message
    read_at: Optional[datetime] = None  # guest message: when staff first read it
    read_by_name: str = ""  # guest message: who first read it
    delivered_at: Optional[datetime] = None  # our message: when it reached the guest's device
    guest_read_at: Optional[datetime] = None  # our message: when the guest saw it
    can_react: bool = False  # the platform accepts a reaction to this message
    can_edit: bool = False
    can_delete: bool = False
    reply_to: Optional[dict[str, Any]] = None  # {id, body, direction, sender_label, has_files} of the quoted message
    forwarded: bool = False
    pinned_at: Optional[datetime] = None
    pinned_by_name: str = ""


def _may_change(me: Optional[models.User], manager: bool, message: models.SocialMessage, *, deleting: bool) -> bool:
    """Staff may fix / remove their OWN messages; a social manager any outgoing message (and, to clean up, any
    guest message). The guest's own words are never editable."""
    if me is None:
        return False
    outgoing = message.direction == "out"
    if message.direction == "in":
        return manager and deleting
    if manager:
        return outgoing
    return outgoing and message.sent_by == "user" and message.sender_user_id == me.id


def _quote(message: Optional[models.SocialMessage], labels: dict[str, str]) -> Optional[dict[str, Any]]:
    """The short preview of a quoted message shown above a reply."""
    if message is None:
        return None
    if message.direction == "in":
        who = "অতিথি"
    elif message.sent_by == "ai":
        who = "অটো-উত্তর"
    else:
        who = labels.get(message.sender_user_id or "", "") or "স্টাফ"
    return {"id": message.id, "body": (message.body or "")[:200], "direction": message.direction, "sender_label": who,
            "has_files": bool(message.attachments)}


def _quotes(db: Session, messages: list[models.SocialMessage]) -> dict[int, models.SocialMessage]:
    ids = {m.reply_to_id for m in messages if m.reply_to_id}
    if not ids:
        return {}
    return {m.id: m for m in db.query(models.SocialMessage).filter(models.SocialMessage.id.in_(ids)).all()}


def _message_out(
    message: models.SocialMessage, labels: dict[str, str], me: Optional[models.User] = None, manager: bool = False,
    quoted: Optional[dict[int, models.SocialMessage]] = None,
) -> MessageOut:
    if message.sent_by == "ai":
        label = "Omni AI" if (message.source or {}).get("via") == "omni_agent" else "AI"
    elif message.sent_by == "page":
        label = "Business Suite"  # written in the Page inbox / Messenger app, not here
    elif message.sent_by == "user":
        label = labels.get(message.sender_user_id or "", "") or "স্টাফ"
    else:
        label = ""
    return MessageOut(
        id=message.id, direction=message.direction, sender=message.sender, body=message.body, status=message.status,
        error=message.error or "", created_at=message.created_at, sent_by=message.sent_by,
        sender_user_id=message.sender_user_id, sender_label=label, edited_at=message.edited_at, source=message.source,
        attachments=message.attachments or [], reaction=message.reaction, guest_reaction=message.guest_reaction,
        read_at=message.read_at if message.direction == "in" else None,
        read_by_name=labels.get(message.read_by or "", "") if message.direction == "in" else "",
        guest_read_at=message.guest_read_at, delivered_at=message.delivered_at,
        can_react=bool(message.direction == "in" and message.provider_message_id),
        can_edit=_may_change(me, manager, message, deleting=False),
        can_delete=_may_change(me, manager, message, deleting=True),
        reply_to=(_quote((quoted or {}).get(message.reply_to_id), labels)
                  or {"id": message.reply_to_id, "body": "", "direction": "", "sender_label": "", "deleted": True})
        if message.reply_to_id else None,
        forwarded=bool(message.forwarded), pinned_at=message.pinned_at,
        pinned_by_name=labels.get(message.pinned_by or "", "") if message.pinned_at else "",
    )


def _sender_labels(db: Session, messages: list[models.SocialMessage]) -> dict[str, str]:
    ids = ({m.sender_user_id for m in messages if m.sender_user_id} | {m.read_by for m in messages if m.read_by}
           | {m.pinned_by for m in messages if m.pinned_by})
    if not ids:
        return {}
    return {u.id: (u.username or u.name or "") for u in db.query(models.User).filter(models.User.id.in_(ids)).all()}


class ReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    reply_to_id: Optional[int] = None  # answer to this message of the same conversation (quoted)


class ContactPatch(BaseModel):
    name: Optional[str] = Field(default=None, max_length=80)
    phone: Optional[str] = Field(default=None, max_length=30)
    details: Optional[str] = Field(default=None, max_length=4000)
    status: Optional[str] = None
    bot_paused: Optional[bool] = None
    ai_enabled: Optional[bool] = None  # the same switch, the other way round
    reset_workflow: Optional[bool] = None  # start the AI workflow for this guest again
    clear_handoff: Optional[bool] = None  # a human dealt with the flagged conversation
    handoff_done: Optional[str] = Field(default=None, max_length=16)  # one reason of the list dealt with (its id)


def _lead_text(db: Session, contact: models.SocialContact) -> str:
    """The need the guest described plus their custom answers (district, best call time...)."""
    labels = {s["key"]: s["label"] for s in social_ai.active_steps(social_ai.load_config(db))}
    extra = "; ".join(f"{a['label']}: {a['value']}" for a in social_ai.workflow_answers(contact, labels))
    return "\n".join(part for part in (contact.details or "", extra) if part)


def _apply_district(customer: models.Customer, contact: models.SocialContact) -> None:
    district = str((contact.workflow_data or {}).get("district") or "").strip()
    if district and not customer.location:
        customer.location = district[:200]


def _contact(db: Session, contact_id: int, me: Optional[models.User] = None) -> models.SocialContact:
    """The conversation; with `me`, only when this person may open it (social.view_all or assigned / unassigned)."""
    contact = db.query(models.SocialContact).filter(models.SocialContact.id == contact_id).first()
    if contact is None:
        raise HTTPException(status_code=404, detail="কন্টাক্ট পাওয়া যায়নি")
    return social_access.check_contact(db, me, contact)


def _not_demo(contact: models.SocialContact) -> None:
    """Demo leads stay inside the Social Inbox: they must not create real guests or tasks."""
    if social_demo.is_demo(contact.external_id):
        raise HTTPException(status_code=400, detail="এটি ডেমো লিড; আসল লিড হলে এখান থেকে অতিথি তালিকা / করণীয়তে পাঠানো যাবে")


def _window_open(contact: models.SocialContact) -> bool:
    if contact.channel in social_channels.EXTRA_CHANNELS:  # Telegram has no 24-hour reply window
        return True
    return bool(contact.last_inbound_at and bd_now() - contact.last_inbound_at < WINDOW)


def _contacts_out(db: Session, contacts: list[models.SocialContact]) -> list[ContactOut]:
    ids = [c.id for c in contacts]
    guest_rows = (db.query(models.SocialGuest.id, models.SocialGuest.assigned_to, models.SocialGuest.phone)
                  .filter(models.SocialGuest.id.in_({c.guest_id for c in contacts if c.guest_id} or {0})).all())
    assigned = {gid: uid for gid, uid, _ in guest_rows if uid}
    guest_phones = {gid: phone for gid, _, phone in guest_rows if phone}
    names = {u.id: (u.name or u.username or "") for u in db.query(models.User).filter(
        models.User.id.in_(set(assigned.values()) or {""})).all()}
    unread: dict[int, int] = {}
    last: dict[int, str] = {}
    last_msg: dict[int, models.SocialMessage] = {}
    readers: dict[str, str] = {}
    if ids:
        unread = dict(
            db.query(models.SocialMessage.contact_id, func.count(models.SocialMessage.id))
            .filter(models.SocialMessage.contact_id.in_(ids), models.SocialMessage.direction == "in", models.SocialMessage.read_at.is_(None))
            .group_by(models.SocialMessage.contact_id)
            .all()
        )
        # the latest message by time (earlier chats fetched later have newer ids than their time)
        latest = (db.query(models.SocialMessage.contact_id, func.max(models.SocialMessage.created_at).label("at"))
                  .filter(models.SocialMessage.contact_id.in_(ids)).group_by(models.SocialMessage.contact_id).subquery())
        for m in (db.query(models.SocialMessage).join(latest, (models.SocialMessage.contact_id == latest.c.contact_id)
                                                      & (models.SocialMessage.created_at == latest.c.at))
                  .order_by(models.SocialMessage.id).all()):
            last_msg[m.contact_id] = m
        last = {cid: m.body for cid, m in last_msg.items()}
        readers = {u.id: (u.username or u.name or "") for u in db.query(models.User).filter(
            models.User.id.in_({m.read_by for m in last_msg.values() if m.read_by} or {""})).all()}
    step_labels = {s["key"]: s["label"] for s in social_ai.active_steps(social_ai.load_config(db))}
    answers = {c.id: social_ai.workflow_answers(c, step_labels) for c in contacts}
    labels = social_labels.labels_for(db, ids)
    return [
        ContactOut(
            id=c.id, channel_id=c.channel_id, channel=c.channel,
            channel_name=(c.social_channel.display_name if c.social_channel else "") or "",
            profile_name=c.profile_name or "", profile_pic=c.profile_pic or "", source=c.source or {},
            name=c.name or "", phone=c.phone or guest_phones.get(c.guest_id, ""),
            details=c.details or "", status=c.status or "collecting", bot_paused=bool(c.bot_paused),
            ai_enabled=not c.bot_paused, handoff_reason=str((c.bot_state or {}).get("handoff_reason") or ""),
            handoff=handoff_text.describe(c.bot_state or {}),
            ai_busy=social_bot.is_ai_busy(c), handoff_by=str((c.bot_state or {}).get("handoff_by") or ""),
            ai_resume_at=social_bot.ai_resume_at(c),
            workflow_step=c.workflow_step or "", workflow_step_label=step_labels.get(c.workflow_step or "", ""),
            workflow_failed_attempts=int(c.workflow_failed_attempts or 0),
            workflow_completed=bool(c.workflow_completed), workflow_bypassed=bool(c.workflow_bypassed),
            workflow_answers=answers[c.id],
            needs_agent=bool((c.bot_state or {}).get("needs_agent")), customer_id=c.customer_id, task_id=c.task_id,
            last_message=(last.get(c.id, "") or "")[:120], last_message_at=c.last_message_at,
            last_inbound_at=c.last_inbound_at, completed_at=c.completed_at, created_at=c.created_at,
            unread_count=unread.get(c.id, 0),
            last_direction=last_msg[c.id].direction if c.id in last_msg else "",
            last_by_ai=c.id in last_msg and last_msg[c.id].direction == "out" and (last_msg[c.id].sent_by == "ai" or last_msg[c.id].sender == "bot"),
            last_read_by=readers.get(last_msg[c.id].read_by or "", "") if c.id in last_msg else "",
            last_read_at=last_msg[c.id].read_at if c.id in last_msg and last_msg[c.id].direction == "in" else None,
            last_guest_read=bool(c.id in last_msg and last_msg[c.id].guest_read_at),
            last_delivered=bool(c.id in last_msg and (last_msg[c.id].delivered_at or last_msg[c.id].guest_read_at)),
            last_status=last_msg[c.id].status or "" if c.id in last_msg else "",
            window_open=_window_open(c), guest_id=c.guest_id, profile_url=social_bot.profile_url(c), meta_inbox_url=social_bot.business_suite_url(c),
            assigned_to=assigned.get(c.guest_id), assigned_name=names.get(assigned.get(c.guest_id), ""),
            pinned_at=c.pinned_at, labels=labels.get(c.id, []),
        )
        for c in contacts
    ]


# ── contacts / leads ─────────────────────────────────────────────────────


@router.get("/contacts", response_model=list[ContactOut])
def list_contacts(
    channel: Optional[str] = None,
    channel_id: Optional[str] = None,
    status: Optional[str] = None,
    q: Optional[str] = None,
    from_ad: bool = False,  # only people who came from an ad
    limit: int = Query(300, ge=1, le=1000),
    offset: int = Query(0, ge=0),  # the full-list download walks the pages
    pinned: bool = False,  # only the pinned conversations
    label_id: Optional[int] = None,  # only the conversations with this label
    customer_id: Optional[str] = None,  # only this CRM guest's conversations
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("social.view")),
):
    query = (db.query(models.SocialContact).options(selectinload(models.SocialContact.social_channel))
             .filter(~models.SocialContact.external_id.like("aitest-%"))  # staff's private AI test chats
             .filter(~models.SocialContact.external_id.like(f"{social_lead_ads.PREFIX}%"))  # Lead Ads forms: no chat
             .filter(models.SocialContact.blocked_at.is_(None)))  # those are in the block list
    if label_id:
        query = query.filter(models.SocialContact.id.in_(
            db.query(models.SocialContactLabel.contact_id).filter(models.SocialContactLabel.label_id == label_id)))
    if customer_id:
        query = query.filter(models.SocialContact.customer_id == customer_id)
    visible = social_access.visible_clause(db, me)
    if visible is not None:
        query = query.filter(visible)
    if pinned:
        query = query.filter(models.SocialContact.pinned_at.isnot(None))
    if channel_id:
        query = query.filter(models.SocialContact.channel_id == channel_id)
    if channel in social_bot.CHANNELS:
        query = query.filter(models.SocialContact.channel == channel)
    if status == "incomplete":
        query = query.filter(models.SocialContact.status == "collecting")
    elif status in ("collecting", "complete", "converted"):
        query = query.filter(models.SocialContact.status == status)
    if q and q.strip():
        term = q.strip()
        like = f"%{term}%"
        platforms = [key for key in social_channels.INBOX_CHANNELS
                     if term.lower() in social_channels.label_for(key).lower() or term.lower() == key]
        searchable_contacts = query.with_entities(models.SocialContact.id).order_by(None).subquery()
        message_matches = {
            contact_id
            for contact_id, body in db.query(models.SocialMessage.contact_id, models.SocialMessage.body)
            .filter(models.SocialMessage.contact_id.in_(searchable_contacts))
            .yield_per(500)
            if contains_text(body, term)
        }
        search_terms = [
            models.SocialContact.name.ilike(like), models.SocialContact.phone.ilike(like),
            models.SocialContact.profile_name.ilike(like), models.SocialContact.details.ilike(like),
            models.SocialContact.channel.in_(platforms or [""]),
            models.SocialContact.old_chat.has(models.SocialChatSummary.text.ilike(like)),
            models.SocialContact.guest_id.in_(db.query(models.SocialGuest.id).filter(or_(
                models.SocialGuest.email.ilike(like), models.SocialGuest.name.ilike(like), models.SocialGuest.phone.ilike(like)))),
            models.SocialContact.channel_id.in_(db.query(models.SocialChannel.id).filter(models.SocialChannel.display_name.ilike(like))),
        ]
        if message_matches:
            search_terms.append(models.SocialContact.id.in_(message_matches))
        query = query.filter(or_(*search_terms))
    # pinned conversations first (newest pin on top), then by the latest message
    contacts = query.order_by(models.SocialContact.pinned_at.is_(None), models.SocialContact.pinned_at.desc(),
                              models.SocialContact.last_message_at.desc(), models.SocialContact.id.desc()).offset(offset).limit(limit).all()
    if from_ad:
        contacts = [c for c in contacts if _came_from_ad(db, c)]
    return _contacts_out(db, contacts)


def _came_from_ad(db: Session, contact: models.SocialContact) -> bool:
    """The person (re)opened the chat from an ad at some point (contact source or any message's source)."""
    if (contact.source or {}).get("kind") == "ad":
        return True
    rows = db.query(models.SocialMessage.source).filter(
        models.SocialMessage.contact_id == contact.id, models.SocialMessage.source.isnot(None)).all()
    return any((row[0] or {}).get("kind") == "ad" for row in rows)


@router.get("/accounts")
def list_accounts(db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    """Every connected Page / Instagram account / WhatsApp number with its conversation and unread counts, for
    the inbox's account switcher (no credentials here: /channels is the manager's setup API)."""
    visible = social_access.visible_clause(db, me)
    totals_q = (db.query(models.SocialContact.channel_id, func.count(models.SocialContact.id))
                .filter(~models.SocialContact.external_id.like("aitest-%"))
                .filter(~models.SocialContact.external_id.like(f"{social_lead_ads.PREFIX}%"))
                .filter(models.SocialContact.blocked_at.is_(None)))
    unread_q = (db.query(models.SocialContact.channel_id, func.count(models.SocialMessage.id))
                .join(models.SocialMessage, models.SocialMessage.contact_id == models.SocialContact.id)
                .filter(models.SocialMessage.direction == "in", models.SocialMessage.read_at.is_(None),
                        models.SocialContact.blocked_at.is_(None)))
    if visible is not None:
        totals_q, unread_q = totals_q.filter(visible), unread_q.filter(visible)
    totals = dict(totals_q.group_by(models.SocialContact.channel_id).all())
    unread = dict(unread_q.group_by(models.SocialContact.channel_id).all())
    rows = db.query(models.SocialChannel).order_by(models.SocialChannel.channel, models.SocialChannel.display_name).all()
    return [
        {"id": row.id, "channel": row.channel, "name": row.display_name or row.external_id or "", "active": bool(row.active),
         "conversations": totals.get(row.id, 0), "unread": unread.get(row.id, 0)}
        for row in rows
    ]


@router.get("/unread-count")
def unread_count(db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    query = (db.query(func.count(models.SocialMessage.id))
             .join(models.SocialContact, models.SocialContact.id == models.SocialMessage.contact_id)
             .filter(models.SocialMessage.direction == "in", models.SocialMessage.read_at.is_(None),
                     models.SocialContact.blocked_at.is_(None)))
    visible = social_access.visible_clause(db, me)
    if visible is not None:
        query = query.filter(visible)
    return {"count": query.scalar() or 0}


@router.get("/contacts/{contact_id}/ai-log")
def contact_ai_log(contact_id: int, limit: int = Query(15, ge=1, le=50), db: Session = Depends(get_db),
                   me: models.User = Depends(require_perm("social.view"))):
    """The AI's working log for one conversation (newest first): what it read, what it matched in the knowledge,
    which model wrote, what the checks found, what it decided. Read from the saved logs — no model call."""
    from .. import social_ai

    _contact(db, contact_id, me)
    rows = (db.query(models.SocialAiLog).filter(models.SocialAiLog.contact_id == contact_id)
            .order_by(models.SocialAiLog.id.desc()).limit(limit).all())
    out = []
    for r in rows:
        src = r.sources or []
        qa = [s for s in src if s.get("type") == "qa"]
        sheets = [s for s in src if s.get("type") == "sheet"]
        variables = [s for s in src if s.get("type") == "variable"]
        intent = next((s.get("title") for s in src if s.get("type") == "intent"), "")
        steps = [{"icon": "ti-message-2", "text": f"অতিথির মেসেজ: “{(r.guest_text or '')[:160]}”"}]
        if intent:
            steps.append({"icon": "ti-target-arrow", "text": f"বুঝেছে অতিথি চান: {intent}"})
        if r.workflow_step:
            steps.append({"icon": "ti-forms", "text": f"তথ্য সংগ্রহের ধাপ: {r.workflow_step}"})
        if r.mode not in ("smalltalk", "workflow", "action", "records") or qa or sheets:
            steps.append({"icon": "ti-search", "text": f"নলেজে খোঁজা: {len(qa)}টি প্রশ্ন-উত্তর, {len(sheets)}টি শিট-সারি মিলেছে"
                          if qa or sheets else "নলেজে খোঁজা: কোনো মিল পাওয়া যায়নি", "state": "run" if qa or sheets else "warn"})
        for s in qa[:5]:
            steps.append({"icon": "ti-check" if s.get("used") else "ti-point", "sub": True,
                          "text": f"#{s.get('id')} {s.get('title', '')[:90]} · মিল {float(s.get('score') or 0):.2f}"
                                  + (" · ব্যবহার করেছে" if s.get("used") else "")})
        for s in sheets[:3]:
            steps.append({"icon": "ti-table", "sub": True, "text": str(s.get("title", ""))[:120]})
        for s in variables[:4]:
            steps.append({"icon": "ti-variable", "sub": True, "text": f"{{{{{s.get('key')}}}}} = {str(s.get('value', ''))[:60]}"})
        if r.model:
            steps.append({"icon": "ti-sparkles", "text": f"AI মডেল লিখেছে: {r.model}"})
        if r.usage:
            u = r.usage
            steps.append({"icon": "ti-coins", "sub": True,
                          "text": f"টোকেন: ইনপুট {u.get('input', 0):,} · আউটপুট {u.get('output', 0):,} · ক্যাশ {u.get('cache_read', 0):,}"
                                  + (f" (+ক্যাশে লেখা {u['cache_write']:,})" if u.get("cache_write") else "")
                                  + f" · {u.get('calls', 0)}টি কল"})
        if r.violations:
            steps.append({"icon": "ti-shield-x", "state": "warn",
                          "text": "যাচাইয়ে ধরা পড়েছে: " + ", ".join(str(v) for v in r.violations[:4])
                                  + (" → আবার লিখিয়েছে" if r.regenerated else "")})
        elif r.model:
            steps.append({"icon": "ti-shield-check", "text": "যাচাই: নিয়ম ভাঙেনি, তথ্য নলেজে আছে"})
        if r.handoff:
            steps.append({"icon": "ti-user-exclamation", "state": "warn", "text": "স্টাফকে ডেকেছে"})
        if r.error:
            steps.append({"icon": "ti-alert-triangle", "state": "warn", "text": f"কারণ: {r.error[:200]}"})
        steps.append({"icon": "ti-circle-check", "state": "warn" if r.mode in ("fallback", "error", "cancelled") else "done",
                      "text": f"সিদ্ধান্ত: {social_ai.MODE_LABELS.get(r.mode, r.mode)}" + (f" · {r.latency_ms / 1000:.1f}s" if r.latency_ms else "")})
        out.append({"id": r.id, "mode": r.mode, "at": r.created_at, "reply": r.reply or "", "steps": steps,
                    "usage": r.usage or None})
    return out


@router.get("/contacts/{contact_id}/messages", response_model=list[MessageOut])
def list_messages(contact_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    _contact(db, contact_id, me)
    # the latest messages, oldest first (by when they were written: imported history has newer ids than its time)
    rows = (
        db.query(models.SocialMessage)
        .filter(models.SocialMessage.contact_id == contact_id)
        .order_by(models.SocialMessage.created_at.desc(), models.SocialMessage.id.desc())
        .limit(1000)
        .all()
    )[::-1]
    quoted = _quotes(db, rows)
    labels = _sender_labels(db, rows + list(quoted.values()))
    manager = has_perm(db, me, "social.manage")
    return [_message_out(row, labels, me, manager, quoted) for row in rows]


@router.get("/contacts/{contact_id}/old-summary")
def old_summary(contact_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    """The summary that replaced this chat's old messages; null when nothing was compacted."""
    from .. import chat_compact

    _contact(db, contact_id, me)
    return chat_compact.summary_of(db, contact_id)


@router.post("/contacts/{contact_id}/read")
async def mark_read(contact_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    """Opening the chat reads the guest's new messages; the first reader is kept, and the guest sees "Seen"."""
    contact = _contact(db, contact_id, me)
    changed = db.query(models.SocialMessage).filter(
        models.SocialMessage.contact_id == contact_id, models.SocialMessage.direction == "in", models.SocialMessage.read_at.is_(None)
    ).update({"read_at": bd_now(), "read_by": me.id}, synchronize_session=False)
    social_access.mark_seen(db, contact_id)  # the "new message" notifications of this chat are done
    db.commit()
    if changed:
        social_bot._publish(contact_id)
        if _window_open(contact):
            asyncio.get_running_loop().create_task(social_bot.send_seen(contact_id))
    return {"ok": True}


class TypingIn(BaseModel):
    on: bool = True


@router.post("/contacts/{contact_id}/typing")
async def typing(contact_id: int, payload: TypingIn, db: Session = Depends(get_db),
                 me: models.User = Depends(require_perm("social.view"))):
    """Staff are writing a reply: colleagues see "… লিখছেন" in the chat, and the guest sees the platform's
    typing bubble (while the 24-hour window is open)."""
    contact = _contact(db, contact_id, me)
    broker.publish_from_sync({"type": "social_typing", "contact_id": contact_id, "user_id": me.id,
                              "name": me.username or me.name or "", "on": payload.on})
    if payload.on and _window_open(contact):
        asyncio.get_running_loop().create_task(social_bot.send_typing(contact_id))
    return {"ok": True}


@router.post("/contacts/{contact_id}/messages", response_model=MessageOut)
async def send_reply(
    contact_id: int, payload: ReplyIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view")),
):
    social_access.require(db, me, "social.reply", "অতিথিকে রিপ্লাই পাঠানোর অনুমতি আপনার নেই")
    contact = _contact(db, contact_id, me)
    if not _window_open(contact):
        raise HTTPException(status_code=400, detail="২৪ ঘণ্টার সময়সীমা শেষ। অতিথি নতুন মেসেজ দিলে তবেই রিপ্লাই করা যাবে।")
    body = payload.body.strip()
    quoted = _reply_target(db, contact, payload.reply_to_id)
    message = await _deliver_text(db, contact, body, me, quoted)
    db.commit()
    db.refresh(message)
    social_bot._publish(contact.id)
    return _out_one(db, message, me)


def _reply_target(db: Session, contact: models.SocialContact, reply_to_id: Optional[int]) -> Optional[models.SocialMessage]:
    if not reply_to_id:
        return None
    quoted = db.query(models.SocialMessage).filter(
        models.SocialMessage.id == reply_to_id, models.SocialMessage.contact_id == contact.id).first()
    if quoted is None:
        raise HTTPException(status_code=400, detail="যে মেসেজের উত্তর দিচ্ছেন সেটি এই কথোপকথনে নেই")
    return quoted


async def _deliver_text(
    db: Session, contact: models.SocialContact, body: str, me: models.User,
    quoted: Optional[models.SocialMessage] = None, forwarded: bool = False,
) -> models.SocialMessage:
    """Send a staff text to the guest on their platform and store it (not committed). A WhatsApp reply carries the
    quoted message as its context, so the guest sees the quote too; the other platforms show it here only."""
    from .. import ai_learning

    if ai_learning.is_teaching_command(body):  # it would go to the guest, and teach nothing
        raise HTTPException(status_code=400, detail="এটি AI শেখানোর কমান্ড — অতিথিকে পাঠানো হয়নি। AI চ্যাটে লিখুন: /social /shikho …, "
                                                    "বা AI এজেন্ট → AI-কে শেখানো পাতা থেকে শেখান।")
    try:
        from .. import social_persona  # who replied: Messenger persona / WhatsApp name line

        provider_id = None if social_demo.is_demo(contact.external_id) else await social_persona.send_text_as(
            db, contact, me, body, reply_to=quoted.provider_message_id if quoted is not None else None,
        )  # a demo conversation keeps the reply here only
    except social_bot.SocialSendError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    message = social_bot.store_message(
        db, contact, direction="out", sender="agent", body=body, provider_id=provider_id, status="sent", user_id=me.id,
    )
    message.reply_to_id = quoted.id if quoted is not None else None
    message.forwarded = forwarded
    _human_took_over(contact)
    if not forwarded:  # the agent's memory: how a person answered this guest's question
        from .. import ai_learning

        db.flush()
        ai_learning.learn_from_staff(db, contact, message)
    return message


def _human_took_over(contact: models.SocialContact) -> None:
    # A staff message does NOT switch the AI off any more: only "AI থামান" does (the user's rule). If the AI was
    # stopped with that button, the staff message keeps it off (no automatic switch-on after 2 minutes).
    state = dict(contact.bot_state or {})
    if contact.bot_paused:
        state.pop("ai_stopped_at", None)
    contact.bot_state = state


def _out_one(db: Session, message: models.SocialMessage, me: models.User) -> MessageOut:
    quoted = _quotes(db, [message])
    labels = _sender_labels(db, [message, *quoted.values()])
    labels.setdefault(me.id, me.username or me.name or "")
    return _message_out(message, labels, me, has_perm(db, me, "social.manage"), quoted)


MAX_SEND_BYTES = 25 * 1024 * 1024


@router.post("/contacts/{contact_id}/files", response_model=MessageOut)
async def send_file(
    contact_id: int, file: UploadFile = File(...), caption: str = Form(""), reply_to_id: Optional[int] = Form(None),
    db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view")),
):
    """An image / video / audio / document to the guest on their platform (a copy stays in the chat)."""
    social_access.require(db, me, "social.reply", "অতিথিকে ফাইল পাঠানোর অনুমতি আপনার নেই")
    contact = _contact(db, contact_id, me)
    quoted = _reply_target(db, contact, reply_to_id)
    if not _window_open(contact):
        raise HTTPException(status_code=400, detail="২৪ ঘণ্টার সময়সীমা শেষ। অতিথি নতুন মেসেজ দিলে তবেই পাঠানো যাবে।")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="ফাইলটি খালি")
    if len(content) > MAX_SEND_BYTES:
        raise HTTPException(status_code=413, detail="ফাইল ২৫ MB-এর বেশি বড়")
    mime = (file.content_type or "application/octet-stream").split(";")[0].lower()
    name = (file.filename or "file").replace("/", "_")[:120]
    kind = social_bot.file_kind(mime)
    path = social_bot.store_upload(content, mime, name, f"social-out-{contact.id}")
    try:
        from .. import social_persona

        provider_id = None if social_demo.is_demo(contact.external_id) else await social_persona.send_file_as(
            db, contact, me, content=content, mime=mime, name=name, kind=kind,
            caption=caption.strip()[:1000], public_path=path,
        )
    except social_bot.SocialSendError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    message = social_bot.store_message(
        db, contact, direction="out", sender="agent", body=caption.strip() or f"[{kind}]", provider_id=provider_id,
        status="sent", user_id=me.id,
    )
    message.attachments = [{"type": kind, "url": path, "name": name}]
    message.reply_to_id = quoted.id if quoted is not None else None
    _human_took_over(contact)
    db.commit()
    db.refresh(message)
    social_bot._publish(contact.id)
    return _out_one(db, message, me)


class ReactIn(BaseModel):
    emoji: str = Field(default="", max_length=16)  # "" takes our reaction back


@router.post("/messages/{message_id}/react", response_model=MessageOut)
async def react_to_message(message_id: int, payload: ReactIn, db: Session = Depends(get_db),
                           me: models.User = Depends(require_perm("social.view"))):
    """React to the guest's message; the reaction reaches them on their platform."""
    social_access.require(db, me, "social.reply", "রিঅ্যাকশন দেওয়ার অনুমতি আপনার নেই")
    message = _message_or_404(db, message_id, me)
    if message.direction != "in" or not message.provider_message_id:
        raise HTTPException(status_code=400, detail="শুধু অতিথির মেসেজে রিঅ্যাক্ট করা যায়")
    contact = message.contact
    emoji = payload.emoji.strip() or None
    try:
        if not social_demo.is_demo(contact.external_id):
            await social_bot.send_reaction(contact.channel, contact.external_id, message.provider_message_id, emoji,
                                           channel_id=contact.channel_id)
    except social_bot.SocialSendError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    message.reaction = emoji
    db.commit()
    db.refresh(message)
    social_bot._publish(contact.id)
    return _out_one(db, message, me)


class MessageEdit(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    notify_guest: bool = True  # an outgoing message: the correction also goes to the guest


CORRECTION_PREFIX = "✏️ সংশোধন: "
DELETE_NOTICE = "আগের মেসেজটি ভুলবশত পাঠানো হয়েছিল, অনুগ্রহ করে উপেক্ষা করুন।"


def _reached_guest(message: models.SocialMessage) -> bool:
    """An outgoing message that really went to the guest's platform (not a demo copy, not a failed send)."""
    return (message.direction == "out" and message.status == "sent" and bool(message.provider_message_id)
            and not social_demo.is_demo(message.contact.external_id))


async def _tell_guest(db: Session, message: models.SocialMessage, body: str, me: models.User) -> dict[str, Any]:
    """Meta has no way to change or unsend a delivered message (Messenger, Instagram, WhatsApp — user's question,
    12 Dec 2026), so the closest is a new message to the guest, as a reply to the old one: the correction, or a
    notice that it was sent by mistake (user's choice). A send failure (e.g. outside Meta's 24-hour window) never
    undoes the change here; the staff member is told."""
    try:
        # forwarded=True only keeps it out of the agent's learning from staff replies; it is not shown as forwarded
        sent = await _deliver_text(db, message.contact, body, me, quoted=message, forwarded=True)
        sent.forwarded = False
        db.flush()
        return {"sent": True, "message_id": sent.id}
    except HTTPException as exc:
        return {"sent": False, "error": str(exc.detail)[:300]}


def _message_or_404(db: Session, message_id: int, me: Optional[models.User] = None) -> models.SocialMessage:
    message = db.query(models.SocialMessage).filter(models.SocialMessage.id == message_id).first()
    if message is None:
        raise HTTPException(status_code=404, detail="মেসেজ পাওয়া যায়নি")
    if me is not None:
        social_access.check_contact(db, me, message.contact)
    return message


@router.patch("/messages/{message_id}", response_model=MessageOut)
async def edit_message(
    message_id: int, payload: MessageEdit, response: Response, db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("social.view")),
):
    """Corrects the text kept here and (notify_guest, default on) sends the guest "✏️ সংশোধন: <new text>" as a
    reply to the original — Meta gives no way to change a message that was already delivered."""
    message = _message_or_404(db, message_id, me)
    manager = has_perm(db, me, "social.manage")
    if not _may_change(me, manager, message, deleting=False):
        raise HTTPException(status_code=403, detail="এই মেসেজ সম্পাদনার অনুমতি নেই")
    body = payload.body.strip()
    if not body:
        raise HTTPException(status_code=400, detail="মেসেজ ফাঁকা রাখা যাবে না")
    if body != message.body:
        message.body = body
        message.edited_at = bd_now()
        if payload.notify_guest and _reached_guest(message):
            told = await _tell_guest(db, message, CORRECTION_PREFIX + body, me)
            response.headers["X-Guest-Notice"] = "sent" if told["sent"] else "failed"
        db.commit()
        db.refresh(message)
        social_bot._publish(message.contact_id)
    return _out_one(db, message, me)


@router.delete("/messages/{message_id}")
async def delete_message(message_id: int, notify_guest: bool = True, db: Session = Depends(get_db),
                         me: models.User = Depends(require_perm("social.view"))):
    """Removes the message here. The guest's copy cannot be unsent (Meta has no API for it), so with notify_guest
    (default on) an outgoing message that reached the guest gets a notice as a reply: sent by mistake, please ignore."""
    message = _message_or_404(db, message_id, me)
    if not _may_change(me, has_perm(db, me, "social.manage"), message, deleting=True):
        raise HTTPException(status_code=403, detail="এই মেসেজ মোছার অনুমতি নেই")
    contact_id = message.contact_id
    guest = None
    if notify_guest and _reached_guest(message):
        guest = await _tell_guest(db, message, DELETE_NOTICE, me)
        if guest["sent"]:  # the notice quoted the deleted message: it now stands alone
            notice = db.get(models.SocialMessage, guest["message_id"])
            notice.reply_to_id = None
    for quoting in db.query(models.SocialMessage).filter(models.SocialMessage.reply_to_id == message.id).all():
        quoting.reply_to_id = None
    db.delete(message)
    db.commit()
    social_bot._publish(contact_id)
    return {"ok": True, "guest_notice": None if guest is None else ("sent" if guest["sent"] else "failed"),
            "guest_error": (guest or {}).get("error", "")}


class PinIn(BaseModel):
    pinned: bool = True


@router.post("/messages/{message_id}/pin", response_model=MessageOut)
def pin_message(message_id: int, payload: PinIn, db: Session = Depends(get_db),
                me: models.User = Depends(require_perm("social.view"))):
    """Pin a message to the top of its conversation (everyone sees it), or take the pin off."""
    social_access.require(db, me, "social.pin", "মেসেজ পিন করার অনুমতি আপনার নেই")
    message = _message_or_404(db, message_id, me)
    message.pinned_at, message.pinned_by = (bd_now(), me.id) if payload.pinned else (None, None)
    db.commit()
    db.refresh(message)
    social_bot._publish(message.contact_id)
    return _out_one(db, message, me)


@router.post("/contacts/{contact_id}/pin", response_model=ContactOut)
def pin_contact(contact_id: int, payload: PinIn, db: Session = Depends(get_db),
                me: models.User = Depends(require_perm("social.view"))):
    """Keep a conversation at the top of the inbox list (for the whole team), or unpin it."""
    social_access.require(db, me, "social.pin", "কথোপকথন পিন করার অনুমতি আপনার নেই")
    contact = _contact(db, contact_id, me)
    contact.pinned_at, contact.pinned_by = (bd_now(), me.id) if payload.pinned else (None, None)
    db.commit()
    social_bot._publish(contact.id)
    return _contacts_out(db, [contact])[0]


class BlockIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.get("/blocked")
def list_blocked(db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    """The block list: who, why, when and by whom (only the conversations this person may open), newest first."""
    query = db.query(models.SocialContact).filter(models.SocialContact.blocked_at.isnot(None))
    visible = social_access.visible_clause(db, me)
    if visible is not None:
        query = query.filter(visible)
    # shortcut: the newest 500, add paging when the list grows past that
    rows = query.order_by(models.SocialContact.blocked_at.desc()).limit(500).all()
    names = {u.id: u.name or u.username or "" for u in db.query(models.User).filter(
        models.User.id.in_({c.blocked_by for c in rows if c.blocked_by} or {""})).all()}
    return [{"id": c.id, "channel": c.channel, "channel_name": (c.social_channel.display_name if c.social_channel else "") or "",
             "name": c.name or "", "profile_name": c.profile_name or "", "profile_pic": c.profile_pic or "",
             "phone": c.phone or "", "reason": c.block_reason or "", "blocked_at": c.blocked_at,
             "by_ai": c.blocked_by == social_block.AI, "blocked_by": names.get(c.blocked_by, ""),
             "last_inbound_at": c.last_inbound_at} for c in rows]


@router.post("/contacts/{contact_id}/block")
def block_contact(contact_id: int, payload: BlockIn, db: Session = Depends(get_db),
                  me: models.User = Depends(require_perm("social.view"))):
    social_access.require(db, me, "social.reply", "অতিথিকে ব্লক করার অনুমতি আপনার নেই")
    contact = _contact(db, contact_id, me)
    reason = payload.reason.strip()
    if not reason:
        raise HTTPException(status_code=400, detail="কেন ব্লক করছেন লিখুন")
    if contact.blocked_at is None:
        social_block.block(contact, reason, me.id)
        db.commit()
        social_bot._publish(contact.id)
    return {"ok": True}


@router.post("/contacts/{contact_id}/unblock")
def unblock_contact(contact_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    social_access.require(db, me, "social.reply", "ব্লক তুলে নেওয়ার অনুমতি আপনার নেই")
    contact = _contact(db, contact_id, me)
    social_block.unblock(contact)
    db.commit()
    social_bot._publish(contact.id)
    return {"ok": True}


class ForwardIn(BaseModel):
    contact_ids: list[int] = Field(min_length=1, max_length=20)
    note: str = Field(default="", max_length=500)  # optional words sent before the forwarded text


@router.post("/messages/{message_id}/forward")
async def forward_message(message_id: int, payload: ForwardIn, db: Session = Depends(get_db),
                          me: models.User = Depends(require_perm("social.view"))):
    """Send the text of a message to other guests (each on their own platform). Each target succeeds or is reported
    on its own; a conversation whose 24-hour window is closed is skipped."""
    social_access.require(db, me, "social.reply", "মেসেজ ফরোয়ার্ড করার অনুমতি আপনার নেই")
    source = _message_or_404(db, message_id, me)
    body = (source.body or "").strip()
    if not body or (source.attachments and body.startswith("[") and body.endswith("]")):
        raise HTTPException(status_code=400, detail="শুধু লেখা আছে এমন মেসেজ অতিথিকে ফরোয়ার্ড করা যায়")
    text = f"{payload.note.strip()}\n\n{body}" if payload.note.strip() else body
    sent, failed = [], []
    for contact_id in dict.fromkeys(payload.contact_ids):
        try:
            contact = _contact(db, contact_id, me)
            if not _window_open(contact):
                raise HTTPException(status_code=400, detail="২৪ ঘণ্টার সময়সীমা শেষ")
            await _deliver_text(db, contact, text[:2000], me, forwarded=True)
            db.commit()
            social_bot._publish(contact.id)
            sent.append(contact_id)
        except HTTPException as exc:
            db.rollback()
            failed.append({"id": contact_id, "reason": exc.detail if isinstance(exc.detail, str) else "পাঠানো যায়নি"})
    return {"sent": sent, "failed": failed}


@router.patch("/contacts/{contact_id}", response_model=ContactOut)
def update_contact(
    contact_id: int, payload: ContactPatch, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view")),
):
    contact = _contact(db, contact_id, _me)
    data = payload.model_dump(exclude_unset=True)
    if "phone" in data:
        raw = (data["phone"] or "").strip()
        if raw:
            phone = social_bot.normalize_phone(raw)
            if not phone:
                raise HTTPException(status_code=400, detail="মোবাইল নম্বরটি সঠিক নয়")
            contact.phone = phone
        else:
            contact.phone = ""
    if "name" in data:
        contact.name = (data["name"] or "").strip()
    if "details" in data:
        contact.details = (data["details"] or "").strip()
    if "bot_paused" in data and data["bot_paused"] is not None:
        contact.bot_paused = data["bot_paused"]
    if data.get("ai_enabled") is not None:
        contact.bot_paused = not data["ai_enabled"]
        state = dict(contact.bot_state or {})
        if not data["ai_enabled"]:  # "AI থামান": a reply being written now is dropped (social_bot.process_inbound)
            state.pop("ai_busy_at", None)
            # no staff message within AI_RESUME_SECONDS → the AI comes back on by itself (social_bot.resume_ai)
            state["ai_stopped_at"] = bd_now().isoformat(timespec="seconds")
            state["ai_stopped_by"] = _me.id
            contact.bot_state = state
            broker.publish_from_sync({"type": "social_typing", "contact_id": contact.id, "user_id": "ai", "on": False, "ai": True})
        else:
            state.pop("ai_stopped_at", None)
            state.pop("ai_stopped_by", None)
            contact.bot_state = state
    if data.get("reset_workflow"):
        social_ai.reset_workflow(contact)
    if data.get("handoff_done"):  # one reason on the "স্টাফ দরকার" list dealt with ("✓ শেষ" next to it)
        contact.bot_state = handoff_text.done(dict(contact.bot_state or {}), str(data["handoff_done"]))
    if data.get("clear_handoff"):  # "কাজ শেষ": the person the AI called for has dealt with it
        state = dict(contact.bot_state or {})
        for key in handoff_text.CLEAR_KEYS:
            state.pop(key, None)
        state["handoff_done_by"] = _me.id
        state["handoff_done_at"] = bd_now().isoformat(timespec="seconds")
        contact.bot_state = state
    if data.get("status") in ("collecting", "complete"):
        contact.status = data["status"]
        contact.completed_at = bd_now() if data["status"] == "complete" else None
    # (an old rule here dropped "স্টাফ দরকার" on ANY change once name + phone were known — so pressing "AI থামান"
    # silently removed a callback / complaint from the list. The mark now goes only with "✓ শেষ" / "কাজ শেষ".)
    db.commit()
    social_bot._publish(contact.id)
    return _contacts_out(db, [contact])[0]


@router.post("/contacts/{contact_id}/continue")
async def continue_contact_ai(
    contact_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view")),
):
    social_access.require(db, me, "social.reply", "AI চালিয়ে যাওয়ার অনুমতি আপনার নেই")
    contact = _contact(db, contact_id, me)
    state = dict(contact.bot_state or {})
    state.pop("ai_stopped_at", None)
    state.pop("ai_stopped_by", None)
    state.pop("pending_reply", None)
    contact.bot_state = state
    contact.bot_paused = False

    last_in = (db.query(models.SocialMessage)
               .filter(models.SocialMessage.contact_id == contact.id, models.SocialMessage.direction == "in")
               .order_by(models.SocialMessage.id.desc()).first())
    unanswered = last_in is not None and not social_bot.inbound_has_sent_reply(db, contact.id, last_in.id)
    db.commit()

    if unanswered and last_in is not None:
        await social_bot.process_inbound(
            db, contact, (last_in.body or "")[:social_bot.MAX_TEXT], inbound_message_id=last_in.id, overdue=True,
        )
    social_bot._publish(contact.id)
    return {"ok": True, "replied": unanswered}


@router.post("/contacts/{contact_id}/to-guest")
def convert_to_guest(
    contact_id: int, db: Session = Depends(get_db),
    _view: models.User = Depends(require_perm("social.view")), _guests: models.User = Depends(require_perm("guests.manage")),
):
    contact = _contact(db, contact_id, _view)
    _not_demo(contact)
    if not contact.name or not contact.phone:
        raise HTTPException(status_code=400, detail="অতিথি বানাতে নাম ও মোবাইল নম্বর দুটোই লাগবে")
    customer = lead_routing.find_guest(db, contact.phone)
    created = customer is None
    if customer is None:
        customer = models.Customer(full_name=contact.name, mobile=contact.phone, customer_problem=_lead_text(db, contact),
                                   stage=stages.NEW_STAGE)
        db.add(customer)
        db.flush()
    elif _lead_text(db, contact) and _lead_text(db, contact) not in (customer.customer_problem or ""):
        customer.customer_problem = f"{customer.customer_problem}\n{_lead_text(db, contact)}".strip()
    _apply_district(customer, contact)
    from .. import permissions as _perms
    _perms.link_customer(db, customer.id, _perms.actor_group_id(db, _guests))
    contact.customer_id = customer.id
    contact.status = "converted"
    db.commit()
    social_bot._publish(contact.id)
    return {"customer_id": customer.id, "created": created}


def create_lead_task(
    db: Session, me: models.User, *, name: str, phone: str, lead_text: str, channel: str, district: str = "",
    social_guest_id: Optional[int] = None, personal: Optional[dict] = None,
) -> models.Task:
    """A new manual lead task for a social guest; the guest record is found by mobile number or created.
    Flushed, not committed.

    The shared lead router considers both Social Inbox guest assignments and earlier Task assignments, so social
    leads follow the same ownership rule as every other source."""
    from .public import _find_or_create_customer

    cleaned = {"full_name": name, "mobile": phone}
    customer = _find_or_create_customer(db, cleaned)
    if customer is None:
        customer = models.Customer(full_name=name, mobile=phone)
        db.add(customer)
        db.flush()
    if lead_text and lead_text not in (customer.customer_problem or ""):
        customer.customer_problem = f"{customer.customer_problem}\n{lead_text}".strip()
    if district.strip() and not customer.location:
        customer.location = district.strip()[:200]

    from .. import permissions as _perms
    owner_group = _perms.actor_group_id(db, me)
    _perms.link_customer(db, customer.id, owner_group)
    personal = {k: str(v).strip() for k, v in (personal or {}).items() if str(v or "").strip()}
    if personal.get("profession") and not customer.profession:
        customer.profession = personal["profession"][:200]
    if personal.get("age") and not customer.age:
        try:
            customer.age = int(personal["age"])
        except (TypeError, ValueError):
            pass
    personal_data = {
        **({"profession": personal["profession"]} if personal.get("profession") else {}),
        **({"age": personal["age"]} if personal.get("age") else {}),
        **({"address": personal["address"]} if personal.get("address") else {}),
        **({"gender": personal["gender"]} if personal.get("gender") else {}),
        **({"district": personal["district"]} if personal.get("district") else {}),
    }
    personal_labels = {k: v for k, v in {"address": "ঠিকানা", "gender": "লিঙ্গ", "district": "জেলা"}.items()
                       if k in personal_data}
    channel_label = social_channels.label_for(channel)
    task = models.Task(
        group_id=owner_group,
        title=f"Social lead ({channel_label}) — {name}",
        description=lead_text,
        assigned_to=None,
        created_by=me.id,
        customer_id=customer.id,
        manual_lead_data={
            **cleaned, "source": channel_label, "details": lead_text,
            **({"location": customer.location} if customer.location else {}),
            **personal_data,
            **({"manual_field_labels": personal_labels} if personal_labels else {}),
        },
        status="pending",
    )
    db.add(task)
    db.flush()
    task.root_task_id = task.id
    auto_assignee = lead_routing.route_new_lead(
        db, task, customer=customer, mobile=phone, group_id=owner_group, social_guest_id=social_guest_id,
    )
    if auto_assignee is not None:
        message = (
            f'আপনার এসাইন করা সোশ্যাল অতিথির লিড করণীয়তে এসেছে: "{task.title}"'
            if task.auto_assign_source == "সোশ্যাল ইনবক্সের এসাইন"
            else f'নতুন করণীয় স্বয়ংক্রিয়ভাবে এসাইন হয়েছে: "{task.title}"'
        )
        notify(db, auto_assignee.id, message, "task_assigned", task_url(task))
    return task


@router.post("/contacts/{contact_id}/to-task")
def convert_to_task(
    contact_id: int, db: Session = Depends(get_db),
    _view: models.User = Depends(require_perm("social.view")),
    me: models.User = Depends(require_perm("tasks.manual_entry")),
):
    """Push a social lead into the Task list as a new manual lead task (straight to the guest's assigned
    communicator when there is one)."""
    contact = _contact(db, contact_id, me)
    _not_demo(contact)
    if not contact.name or not contact.phone:
        raise HTTPException(status_code=400, detail="করণীয় বানাতে নাম ও মোবাইল নম্বর দুটোই লাগবে")
    if contact.task_id:
        raise HTTPException(status_code=400, detail="এই লিডটি ইতিমধ্যে করণীয় তালিকায় পাঠানো হয়েছে")

    task = create_lead_task(
        db, me, name=contact.name, phone=contact.phone, lead_text=_lead_text(db, contact), channel=contact.channel,
        district=str((contact.workflow_data or {}).get("district") or ""), social_guest_id=contact.guest_id,
    )
    contact.task_id = task.id
    db.commit()
    db.refresh(task)
    social_bot._publish(contact.id)
    return {"task_id": task.id, "assigned_to": task.assigned_to, "auto_assigned": bool(task.auto_assigned)}


@router.delete("/contacts/{contact_id}")
def delete_contact(contact_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    """Remove the conversation with all its messages (and its leads). The guest's profile stays while another
    platform's conversation still belongs to it."""
    contact = _contact(db, contact_id)
    guest_id = contact.guest_id
    db.delete(contact)
    db.flush()
    if guest_id and not db.query(models.SocialContact.id).filter(models.SocialContact.guest_id == guest_id).first():
        db.query(models.SocialLead).filter(models.SocialLead.guest_id == guest_id).update(
            {models.SocialLead.guest_id: None}, synchronize_session=False)
        db.query(models.SocialGuest).filter(models.SocialGuest.id == guest_id).delete(synchronize_session=False)
    db.commit()
    social_bot._publish(contact_id)
    return {"ok": True}


# ── automation settings & setup info ─────────────────────────────────────


class AutoMessagesIn(BaseModel):
    enabled: bool


@router.get("/auto-messages")
def get_auto_messages(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    """The one inbox-wide switch: the AI agent (and its auto-messages) on / off."""
    return {"enabled": bool(social_bot.load_automation(db)["auto_reply"])}


@router.put("/auto-messages")
def set_auto_messages(payload: AutoMessagesIn, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    """On / off for every conversation at once (also those a human had paused by replying). Switched on: guests who
    wrote in the last 24 hours and got no answer are answered (social_bot.mark_waiting)."""
    config = social_bot.load_automation(db)
    config["auto_reply"] = payload.enabled
    social_bot.save_automation(db, config)
    db.query(models.SocialContact).update({models.SocialContact.bot_paused: not payload.enabled}, synchronize_session=False)
    db.commit()
    social_bot._publish(0)
    return {"enabled": payload.enabled}


@router.get("/automation")
def get_automation(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    return social_bot.load_automation(db)


@router.put("/automation")
def put_automation(payload: dict[str, Any], db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    return social_bot.save_automation(db, payload)


@router.get("/staff-identity")
def get_staff_identity(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    """Who replied, shown on the platform too: Messenger persona / WhatsApp name line (social_persona.py)."""
    from .. import social_persona

    return social_persona.load(db)


@router.put("/staff-identity")
def put_staff_identity(payload: dict[str, Any], db: Session = Depends(get_db),
                       _me: models.User = Depends(require_perm("social.manage"))):
    from .. import social_persona

    return social_persona.save(db, payload)


def _webhook_url(request: Request) -> str:
    host = (request.url.hostname or "").lower()
    tunnel_host = host.endswith((".ngrok.app", ".ngrok-free.app", ".trycloudflare.com"))
    if tunnel_host:
        base = f"https://{host}"
    else:
        from .. import site_url
        base = site_url.site_base() or str(request.base_url)
    return f"{base.rstrip('/')}/api/webhooks/meta"


@router.get("/setup")
def setup_info(request: Request, _me: models.User = Depends(require_perm("social.setup"))):
    cfg = social_config.get()
    return {
        "webhook_url": _webhook_url(request),
        "verify_token_set": bool(cfg["meta_verify_token"]),
        "app_secret_set": bool(cfg["meta_app_secret"]),
        "messenger_ready": social_config.messenger_ready(cfg),
        "whatsapp_ready": social_config.whatsapp_ready(cfg),
    }


# ── credentials, set from the web app (Settings → Social Inbox) ──


class CredentialsUpdate(BaseModel):
    values: dict[str, Optional[str]] = Field(default_factory=dict)  # blank / missing = keep as is
    clear: list[str] = Field(default_factory=list)  # fields to empty


class SocialChannelUpdate(BaseModel):
    channel: Optional[str] = None
    external_id: Optional[str] = None
    display_name: Optional[str] = None
    access_token: Optional[str] = None
    verify_token: Optional[str] = None
    app_secret: Optional[str] = None
    graph_version: Optional[str] = None
    active: Optional[bool] = None
    clear: list[str] = Field(default_factory=list)


def _channel_or_404(db: Session, channel_id: str) -> dict:
    channel = social_config.get_channel(db, channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="সোশ্যাল চ্যানেল পাওয়া যায়নি")
    return channel


@router.get("/channels")
def list_social_channels(
    request: Request,
    db: Session = Depends(get_db),
    _me: models.User = Depends(require_perm("social.setup")),
):
    return {
        "webhook_url": _webhook_url(request),
        "channels": [{**social_config.describe_channel(channel),
                      "history_all": social_history.history_all(db, channel["id"]),
                      "history_supported": channel["channel"] in social_history.PLATFORM}
                     for channel in social_config.list_channels(db)],
        "channel_types": [
            {"key": spec.key, "label": spec.label, "id_label": spec.id_label, "can_subscribe": bool(spec.subscribe_fields)}
            for spec in social_channels.CHANNEL_SPECS.values()
        ],
    }


@router.post("/channels")
def create_social_channel(
    payload: SocialChannelUpdate,
    db: Session = Depends(get_db),
    _me: models.User = Depends(require_perm("social.setup")),
):
    try:
        channel = social_config.save_channel(db, payload.model_dump(exclude_unset=True), clear=payload.clear)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="এই Page/Phone Number ID আগেই যোগ করা আছে") from exc
    db.refresh(channel)
    saved = social_config.get_channel(db, channel.id)
    if saved is None:
        raise HTTPException(status_code=404, detail="সোশ্যাল চ্যানেল পাওয়া যায়নি")
    return social_config.describe_channel(saved)


@router.patch("/channels/{channel_id}")
def update_social_channel(
    channel_id: str,
    payload: SocialChannelUpdate,
    db: Session = Depends(get_db),
    _me: models.User = Depends(require_perm("social.setup")),
):
    channel = db.query(models.SocialChannel).filter(models.SocialChannel.id == channel_id).first()
    if channel is None:
        raise HTTPException(status_code=404, detail="সোশ্যাল চ্যানেল পাওয়া যায়নি")
    try:
        social_config.save_channel(
            db, payload.model_dump(exclude_unset=True), row=channel, clear=payload.clear,
        )
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="এই Page/Phone Number ID আগেই যোগ করা আছে") from exc
    db.refresh(channel)
    saved = social_config.get_channel(db, channel.id)
    if saved is None:
        raise HTTPException(status_code=404, detail="সোশ্যাল চ্যানেল পাওয়া যায়নি")
    return social_config.describe_channel(saved)


@router.delete("/channels/{channel_id}")
def delete_social_channel(
    channel_id: str,
    db: Session = Depends(get_db),
    _me: models.User = Depends(require_perm("social.setup")),
):
    channel = db.query(models.SocialChannel).filter(models.SocialChannel.id == channel_id).first()
    if channel is None:
        raise HTTPException(status_code=404, detail="সোশ্যাল চ্যানেল পাওয়া যায়নি")
    if channel.legacy:
        raise HTTPException(status_code=409, detail="পুরনো চ্যানেল মুছবেন না; নতুন Page/নম্বর যোগ করে তারপর এটি নিষ্ক্রিয় করুন")
    if db.query(models.SocialContact.id).filter(models.SocialContact.channel_id == channel.id).first():
        raise HTTPException(status_code=409, detail="এই চ্যানেলে কথোপকথন আছে। ইতিহাস রাখতে চ্যানেলটি নিষ্ক্রিয় করুন")
    db.delete(channel)
    db.commit()
    return {"ok": True}


# ── one setup per platform: shared App Secret / Verify Token / token + many Pages / numbers at once ──


class PlatformItemIn(BaseModel):
    id: Optional[str] = None
    external_id: str = Field(default="", max_length=120)
    display_name: str = Field(default="", max_length=160)
    access_token: str = Field(default="", max_length=4000)  # only when this Page has its own token
    active: bool = True


class PlatformIn(BaseModel):
    shared: dict[str, Any] = Field(default_factory=dict)
    clear: list[str] = Field(default_factory=list)
    items: list[PlatformItemIn] = Field(default_factory=list, max_length=200)
    # where the App Secret / Verify Token / token go:
    #   shared — the platform's shared setup (the Pages that use it)
    #   own    — onto each listed Page (a second Meta app of the same platform; the shared setup is not touched)
    #   new    — a brand-new setup: shared when the platform has none yet (or it is the same app), otherwise own
    target: str = Field(default="shared", pattern="^(shared|own|new)$")
    app_name: Optional[str] = Field(default=None, max_length=80)  # the Meta app's name on its card (None = unchanged)


def _name_app(db: Session, channel: str, payload: PlatformIn) -> None:
    """Remember the card title of the setup these Pages now belong to."""
    from .. import social_platforms

    if payload.app_name is None:
        return
    ext = next((i.external_id.strip() for i in payload.items if i.external_id.strip()), "")
    row = db.query(models.SocialChannel).filter(models.SocialChannel.channel == channel,
                                                models.SocialChannel.external_id == ext).first() if ext else None
    values = social_config.get_channel(db, row.id) if row else None
    if values:
        social_platforms.set_app_name(db, social_config._cred_group(values), payload.app_name)
        db.commit()


def _platform_out(db: Session, channel: str, request: Request) -> dict[str, Any]:
    from .. import social_platforms

    rows = [c for c in social_config.list_channels(db) if c["channel"] == channel and c["id"]]
    return {"webhook_url": _webhook_url(request), "shared": social_platforms.describe(db, channel),
            "items": [social_config.describe_channel(c) for c in rows],
            "id_label": social_channels.spec_for(channel).id_label}


def _platform_or_400(channel: str) -> str:
    if channel not in social_channels.CHANNEL_SPECS:
        raise HTTPException(status_code=400, detail="অজানা প্ল্যাটফর্ম")
    return channel


@router.get("/platforms/{channel}")
def get_platform(channel: str, request: Request, db: Session = Depends(get_db),
                 _me: models.User = Depends(require_perm("social.setup"))):
    """A platform's shared setup (secrets masked) and its Pages / numbers."""
    return _platform_out(db, _platform_or_400(channel), request)


@router.put("/platforms/{channel}")
def put_platform(channel: str, payload: PlatformIn, request: Request, db: Session = Depends(get_db),
                 _me: models.User = Depends(require_perm("social.setup"))):
    """Save the shared credentials and every Page / number of the form in one go (new rows are added, existing ones
    updated). A Page leaves its secrets empty → it uses the shared ones."""
    from .. import social_platforms

    _platform_or_400(channel)
    seen: set[str] = set()
    for item in payload.items:
        ext = item.external_id.strip()
        if ext in seen:
            raise HTTPException(status_code=400, detail=f"একই ID দুবার দেওয়া হয়েছে: {ext}")
        seen.add(ext)
    target = payload.target
    given = {k: str(payload.shared.get(k) or "").strip() for k in ("app_secret", "verify_token", "access_token")}
    if target == "new":
        if not given["app_secret"] or not given["verify_token"]:
            raise HTTPException(status_code=400, detail="নতুন সেটআপে Meta App Secret ও Verify Token দিন")
        current = social_platforms.get(channel)
        empty = not (current.get("app_secret") or current.get("verify_token"))
        same_app = current.get("app_secret") == given["app_secret"] and current.get("verify_token") == given["verify_token"]
        target = "shared" if empty or same_app else "own"
    if target == "own":
        return _save_own_group(db, channel, payload, given, request)
    try:
        social_platforms.save(db, channel, payload.shared, payload.clear)
        version = social_platforms.get(channel).get("graph_version") or "v21.0"
        for item in payload.items:
            row = None
            if item.id:
                row = db.query(models.SocialChannel).filter(models.SocialChannel.id == item.id,
                                                            models.SocialChannel.channel == channel).first()
            if row is None:  # the same Page added again: update it, never a duplicate
                row = db.query(models.SocialChannel).filter(models.SocialChannel.channel == channel,
                                                            models.SocialChannel.external_id == item.external_id.strip()).first()
            values = {"channel": channel, "external_id": item.external_id, "display_name": item.display_name,
                      "active": item.active, "graph_version": version}
            if item.access_token.strip():
                values["access_token"] = item.access_token
            # a new App Secret / Verify Token typed in this card applies to ALL its Pages: a Page's own old value
            # is dropped so the shared one is used
            drop = [k for k in ("app_secret", "verify_token") if given[k]]
            social_config.save_channel(db, values, row=row, clear=drop)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="এই Page/Phone Number ID আগেই যোগ করা আছে") from exc
    social_platforms.invalidate()
    _name_app(db, channel, payload)
    return {**_platform_out(db, channel, request), "target": "shared"}


def _save_own_group(db: Session, channel: str, payload: PlatformIn, given: dict[str, str], request: Request):
    """A second Meta app of a platform: its App Secret / Verify Token (and token) are kept on its own Pages, so
    the Pages of the shared setup keep working untouched. An empty value = keep what the Page has."""
    version = str(payload.shared.get("graph_version") or "v21.0").strip() or "v21.0"
    try:
        for item in payload.items:
            row = None
            if item.id:
                row = db.query(models.SocialChannel).filter(models.SocialChannel.id == item.id,
                                                            models.SocialChannel.channel == channel).first()
            if row is None:
                row = db.query(models.SocialChannel).filter(models.SocialChannel.channel == channel,
                                                            models.SocialChannel.external_id == item.external_id.strip()).first()
            if row is None and not (given["app_secret"] and given["verify_token"]):
                raise ValueError("নতুন Page-এর জন্য Meta App Secret ও Verify Token দিন")
            values = {"channel": channel, "external_id": item.external_id, "display_name": item.display_name,
                      "active": item.active, "graph_version": version}
            for key in ("app_secret", "verify_token"):
                if given[key]:
                    values[key] = given[key]
            token = item.access_token.strip() or given["access_token"]
            if token:
                values["access_token"] = token
            social_config.save_channel(db, values, row=row)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="এই Page/Phone Number ID আগেই যোগ করা আছে") from exc
    _name_app(db, channel, payload)
    return {**_platform_out(db, channel, request), "target": "own"}


@router.post("/platforms/{channel}/discover")
async def discover_platform(channel: str, db: Session = Depends(get_db),
                            _me: models.User = Depends(require_perm("social.setup"))):
    """The Pages / Instagram accounts / WhatsApp numbers the shared token reaches (tokens are not sent back)."""
    from .. import social_platforms

    _platform_or_400(channel)
    try:
        found = await social_platforms.discover(channel)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    shared_secret = _login_or_shared_secret(channel)
    have = {
        c["external_id"]: c
        for c in social_config.list_channels(db)
        if c["channel"] == channel and c["id"]
    }
    return {"items": [{"external_id": f["external_id"], "display_name": f["display_name"], "detail": f["detail"],
                       "added": f["external_id"] in have,
                       "belongs_to_this_app": f["external_id"] not in have
                       or have[f["external_id"]]["app_secret"] == shared_secret} for f in found]}


class MetaLoginIn(BaseModel):
    origin: str  # the address the admin has the app open at (window.location.origin)
    app_id: str = ""  # with app_secret: the Meta app to sign in to; empty = the saved one
    app_secret: str = ""


def _login_or_shared_secret(channel: str) -> str:
    """The App Secret of the Meta app whose token lists the Pages (social_platforms.discover)."""
    from .. import social_platforms

    shared = social_platforms.get(channel)
    return (shared.get("login_secret") if shared.get("login_token") else shared.get("app_secret")) or ""


@router.post("/platforms/messenger/login")
async def start_meta_login(payload: MetaLoginIn, db: Session = Depends(get_db),
                           me: models.User = Depends(require_perm("social.setup"))):
    """Facebook's sign-in page for connecting Pages (meta_login.py)."""
    from .. import meta_login

    try:
        out = await meta_login.login_url(db, me, payload.origin, payload.app_id, payload.app_secret)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return out


@router.get("/platforms/messenger/login/callback")
async def meta_login_callback(state: str = "", code: str = "", db: Session = Depends(get_db)):
    """Facebook sends the browser here: no login header, trusted only through the one-time state."""
    from urllib.parse import quote

    from .. import meta_login

    redirect = meta_login.take_state(db, state)
    db.commit()  # the used state stays used
    base = redirect.removesuffix(meta_login.CALLBACK_PATH) + "/admin/settings?open=social&meta="
    note = "" if redirect else "সংযোগের অনুরোধের মেয়াদ শেষ, আবার চেষ্টা করুন"
    if redirect and not code:
        note = "Facebook-এ অনুমতি দেওয়া হয়নি"
    if not note:
        try:
            await meta_login.finish(db, redirect, code)
            db.commit()
        except ValueError as exc:
            db.rollback()
            note = str(exc)[:200]
    return RedirectResponse(f"{base}fail&note={quote(note)}" if note else f"{base}ok", status_code=302)


class PlatformImportIn(BaseModel):
    external_ids: list[str] = Field(min_length=1, max_length=200)
    move: bool = False  # also take over the chosen Pages that run on another Meta app now


@router.post("/platforms/{channel}/import")
async def import_platform(channel: str, payload: PlatformImportIn, request: Request, db: Session = Depends(get_db),
                          _me: models.User = Depends(require_perm("social.setup"))):
    """Add the chosen Pages / numbers in one go; each Facebook Page gets its own Page token from Meta (saved on the
    server — it never reaches the browser)."""
    from .. import social_platforms

    _platform_or_400(channel)
    try:
        found = {f["external_id"]: f for f in await social_platforms.discover(channel)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    version = social_platforms.get(channel).get("graph_version") or "v21.0"
    added = 0
    updated = 0
    skipped = 0
    shared_secret = _login_or_shared_secret(channel)
    for ext in dict.fromkeys(payload.external_ids):
        item = found.get(ext)
        if item is None:
            continue
        row = db.query(models.SocialChannel).filter(models.SocialChannel.channel == channel,
                                                    models.SocialChannel.external_id == ext).first()
        if row and not payload.move and social_config.get_channel(db, row.id)["app_secret"] != shared_secret:
            skipped += 1
            continue
        values = {"channel": channel, "external_id": ext, "display_name": item["display_name"],
                  "active": row.active if row else True,
                  "graph_version": version}
        if shared_secret != social_platforms.get(channel).get("app_secret"):
            values["app_secret"] = shared_secret  # a second Meta app: the Page keeps that app's secret itself
        if item.get("token"):
            values["access_token"] = item["token"]
        social_config.save_channel(db, values, row=row, clear=[] if "app_secret" in values else ["app_secret"])
        if row:
            updated += 1
        else:
            added += 1
    db.commit()
    return {**_platform_out(db, channel, request), "added": added, "updated": updated, "skipped": skipped}


class HistoryAllIn(BaseModel):
    on: bool


@router.get("/channels/{channel_id}/history-all")
def get_channel_history_all(channel_id: str, db: Session = Depends(get_db),
                            _me: models.User = Depends(require_perm("social.setup"))):
    """The Page's "সব পুরোনো চ্যাট আনা" switch and how far the loading got."""
    _channel_or_404(db, channel_id)
    return {"on": social_history.history_all(db, channel_id), "job": social_history.job_status(db, channel_id)}


@router.put("/channels/{channel_id}/history-all")
async def put_channel_history_all(channel_id: str, payload: HistoryAllIn, db: Session = Depends(get_db),
                                  _me: models.User = Depends(require_perm("social.setup"))):
    """On: every conversation of the Page (old and new) is loaded into the app now, in the background, and each
    guest who writes later brings their earlier chats along. Off: only the chats that started after setup stay
    in use; nothing old is fetched any more (what was already loaded is not deleted)."""
    channel = _channel_or_404(db, channel_id)
    if payload.on and channel["channel"] not in social_history.PLATFORM:
        raise HTTPException(status_code=400, detail="WhatsApp-এর পুরোনো চ্যাট Meta দেয় না; শুধু Messenger ও Instagram-এর আনা যায়")
    if payload.on and not channel["access_token"]:
        raise HTTPException(status_code=400, detail="আগে এই Page-এর Access Token দিন")
    social_history.set_history_all(db, channel_id, payload.on)
    if payload.on:
        asyncio.get_running_loop().create_task(social_history.import_page_in_background(channel_id))
    return {"on": payload.on, "job": social_history.job_status(db, channel_id),
            "message": "পুরোনো সব চ্যাট আনা শুরু হয়েছে — ব্যাকগ্রাউন্ডে চলবে" if payload.on
                       else "বন্ধ: এখন থেকে শুধু সেটআপের পরের চ্যাট আসবে (আগে আনা চ্যাট মোছা হয়নি)"}


@router.post("/channels/{channel_id}/history-all/retry")
async def retry_channel_history(channel_id: str, db: Session = Depends(get_db),
                                _me: models.User = Depends(require_perm("social.setup"))):
    """"আবার চেষ্টা": load the Page's old chats again — only what is still missing is added (messages are stored once)."""
    _channel_or_404(db, channel_id)
    if not social_history.history_all(db, channel_id):
        raise HTTPException(status_code=400, detail="আগে \"সব পুরোনো চ্যাট আনা\" চালু করুন")
    asyncio.get_running_loop().create_task(social_history.import_page_in_background(channel_id))
    return {"on": True, "job": {**social_history.job_status(db, channel_id), "running": True},
            "message": "আবার আনা শুরু হয়েছে — শুধু বাকি চ্যাটগুলো যোগ হবে"}


@router.post("/channels/{channel_id}/test")
async def test_social_channel(
    channel_id: str,
    db: Session = Depends(get_db),
    _me: models.User = Depends(require_perm("social.setup")),
):
    channel = _channel_or_404(db, channel_id)
    if not channel["active"]:
        raise HTTPException(status_code=400, detail="আগে চ্যানেল চালু করুন")
    if not channel["access_token"]:
        return {"ok": False, "message": "Access token সেট করা নেই"}
    fields = social_channels.spec_for(channel["channel"]).test_fields
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            response = await client.get(
                social_bot.graph_for(channel, channel["external_id"]),
                params={"fields": fields},
                headers={"Authorization": f"Bearer {channel['access_token']}"},
            )
    except httpx.RequestError:
        return {"ok": False, "message": "Meta-র সঙ্গে সংযোগ করা যায়নি"}
    if response.status_code >= 400:
        return {"ok": False, "message": social_bot._graph_error(response)}
    body = response.json()
    name = (
        body.get("name") or body.get("verified_name") or body.get("display_phone_number")
        or (f"@{body['username']}" if body.get("username") else "") or body.get("id") or "সংযুক্ত"
    )
    return {"ok": True, "message": str(name)}


# what the Meta app itself must send for each kind of channel (App Dashboard → Webhooks); without
# "message_reactions" there, Meta never delivers a guest's reaction, whatever the Page is subscribed to
APP_WEBHOOK_FIELDS = {
    "messenger": ("page", {"messages", "messaging_postbacks", "message_reactions", "message_reads",
                           "message_deliveries", "message_echoes", "feed"}),
    "instagram": ("instagram", {"messages", "messaging_postbacks", "message_reactions", "messaging_seen", "comments"}),
}


# asked for too, but optional: Lead Ads (leads_retrieval) and Page reviews need permissions not every app has
APP_WEBHOOK_EXTRA = {"messenger": {"leadgen", "ratings"}}
PAGE_EXTRA_FIELDS = {"messenger": "leadgen,ratings"}


async def ensure_app_webhook(channel: dict, callback_url: str) -> str:
    """Make the Meta app send this channel's events (messages, reactions, comments) to `callback_url`, keeping
    every field already ticked. Returns a note for the setup screen ("" = done)."""
    wanted = APP_WEBHOOK_FIELDS.get(channel["channel"])
    if not wanted:
        return ""
    if not callback_url.startswith("https://"):
        return "অ্যাপের webhook বদলানো হয়নি: সফটওয়্যারটি https ঠিকানায় (যেমন Cloudflare) খুলে আবার চাপুন"
    if not channel["app_secret"] or not channel["verify_token"]:
        return "অ্যাপের webhook বদলানো হয়নি: App Secret ও Verify Token দিন"
    obj, fields = wanted
    version = channel["graph_version"]
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            app = await client.get(social_bot._graph("app", version), params={"access_token": channel["access_token"]})
            app_id = (app.json() or {}).get("id") if app.status_code == 200 else None
            if not app_id:
                return f"Meta অ্যাপ চেনা যায়নি: {social_bot._graph_error(app)}"
            app_token = f"{app_id}|{channel['app_secret']}"
            current = await client.get(social_bot._graph(f"{app_id}/subscriptions", version), params={"access_token": app_token})
            existing: set[str] = set()
            for sub in (current.json() or {}).get("data", []) if current.status_code == 200 else []:
                if sub.get("object") == obj:
                    existing = {f.get("name") for f in sub.get("fields", []) if f.get("name")}
            async def post(wanted_fields: set[str]) -> httpx.Response:
                return await client.post(social_bot._graph(f"{app_id}/subscriptions", version), data={
                    "object": obj, "callback_url": callback_url, "verify_token": channel["verify_token"],
                    "fields": ",".join(sorted(existing | wanted_fields)), "include_values": "true", "access_token": app_token,
                })

            extra = APP_WEBHOOK_EXTRA.get(channel["channel"], set())
            response = await post(fields | extra)
            if response.status_code >= 400 and extra:
                response = await post(fields)
    except httpx.RequestError:
        return "Meta অ্যাপের webhook বদলানো যায়নি (সংযোগ হয়নি)"
    if response.status_code >= 400:
        return f"Meta অ্যাপের webhook বদলানো যায়নি: {social_bot._graph_error(response)}"
    return ""


@router.post("/channels/{channel_id}/subscribe")
async def subscribe_social_channel(
    channel_id: str,
    request: Request,
    db: Session = Depends(get_db),
    _me: models.User = Depends(require_perm("social.setup")),
):
    channel = _channel_or_404(db, channel_id)
    spec = social_channels.spec_for(channel["channel"])
    if not spec.subscribe_fields:
        raise HTTPException(status_code=400, detail=f"{spec.label} এখানে থেকে subscribe করা যায় না; Meta App Dashboard → Webhooks-এ করুন")
    if not channel["external_id"] or not channel["access_token"]:
        raise HTTPException(status_code=400, detail=f"{spec.id_label} ও Access Token দিন")

    async def subscribe(fields: str) -> httpx.Response:
        async with httpx.AsyncClient(timeout=15) as client:
            return await client.post(
                social_bot.graph_for(channel, social_bot.account_path(channel, "subscribed_apps")),
                params={"subscribed_fields": fields},
                headers={"Authorization": f"Bearer {channel['access_token']}"},
            )

    note = ""
    fields, comment_fields = spec.subscribe_fields, spec.comment_fields
    if channel["channel"] == "instagram" and not social_bot.instagram_login(channel):
        # Instagram through its Facebook Page: the Page is what subscribes, with the Page's field names
        page_spec = social_channels.spec_for("messenger")
        fields, comment_fields = page_spec.subscribe_fields, ""
    try:
        # messages + post comments (+ Lead Ads and reviews); a token without those permissions still gets messages
        extra = PAGE_EXTRA_FIELDS.get(channel["channel"], "")
        response = await subscribe(",".join(f for f in (fields, comment_fields, extra) if f)) if extra else None
        if response is not None and response.status_code >= 400:
            note = "Lead Ads / রিভিউ-এর webhook চালু হয়নি (টোকেনে leads_retrieval / pages_read_user_content নেই) — ৩০ মিনিট পরপর নিজে আনা হবে"
        if response is None or response.status_code >= 400:
            response = await subscribe(",".join(f for f in (fields, comment_fields) if f))
        if response.status_code >= 400 and comment_fields:
            note = f"কমেন্ট subscribe হয়নি ({social_bot._graph_error(response)}); শুধু মেসেজ চালু হলো"
            response = await subscribe(fields)
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail="Meta-র সঙ্গে সংযোগ করা যায়নি") from exc
    if response.status_code >= 400:
        raise HTTPException(status_code=400, detail=social_bot._graph_error(response))
    ok = bool(response.json().get("success", True))
    # the app side too: the fields Meta sends (reactions!) and the address it sends them to
    app_note = await ensure_app_webhook(channel, _webhook_url(request)) if ok else ""
    notes = [n for n in (note, app_note) if n]
    done = "মেসেজ, রিঅ্যাকশন ও কমেন্ট subscribe হয়েছে; Meta অ্যাপের webhook-ও ঠিক করা হয়েছে"
    return {"ok": ok, "message": " · ".join(notes) if notes else (done if ok else "Subscribe হয়নি")}


@router.post("/contacts/{contact_id}/import-history")
async def import_contact_history(
    contact_id: int,
    db: Session = Depends(get_db),
    _me: models.User = Depends(require_perm("social.view")),
):
    """This guest's earlier chats (from before the Page / account was connected). Fetched by itself when the guest
    first writes; staff can fetch again here."""
    contact = _contact(db, contact_id, _me)
    if not social_history.supported(contact):
        raise HTTPException(status_code=400, detail="WhatsApp-এর পুরোনো মেসেজ Meta দেয় না; শুধু Messenger ও Instagram-এর আনা যায়")
    try:
        new = await social_history.import_contact(contact_id)
    except social_bot.SocialSendError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "new_messages": new,
            "message": f"{new}টি পুরোনো মেসেজ যোগ হয়েছে" if new else "নতুন কোনো পুরোনো মেসেজ পাওয়া যায়নি — সব আগেই আছে"}


@router.get("/credentials")
def get_credentials(
    request: Request,
    db: Session = Depends(get_db),
    _me: models.User = Depends(require_perm("social.setup")),
):
    cfg = social_config.get()
    return {
        "fields": social_config.describe(db),
        "webhook_url": _webhook_url(request),
        "messenger_ready": social_config.messenger_ready(cfg),
        "whatsapp_ready": social_config.whatsapp_ready(cfg),
    }


@router.put("/credentials")
def put_credentials(
    payload: CredentialsUpdate,
    request: Request,
    db: Session = Depends(get_db),
    _me: models.User = Depends(require_perm("social.setup")),
):
    try:
        social_config.save(db, payload.values, payload.clear)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_credentials(request, db, _me)


@router.post("/credentials/test")
async def test_credentials(_me: models.User = Depends(require_perm("social.setup"))):
    """Ask Meta whether the saved tokens work (never returns the tokens)."""
    cfg = social_config.get()
    results: dict[str, dict] = {}

    async def probe(name: str, path: str, token: str, fields: str, pick: str):
        if not token:
            results[name] = {"ok": False, "message": "সেট করা নেই"}
            return
        try:
            async with httpx.AsyncClient(timeout=12) as client:
                response = await client.get(
                    social_bot._graph(path, cfg["meta_graph_version"]),
                    params={"fields": fields},
                    headers={"Authorization": f"Bearer {token}"},
                )
        except httpx.RequestError:
            results[name] = {"ok": False, "message": "Meta-র সঙ্গে সংযোগ করা যায়নি"}
            return
        if response.status_code >= 400:
            results[name] = {"ok": False, "message": social_bot._graph_error(response)}
            return
        results[name] = {"ok": True, "message": str(response.json().get(pick) or "সংযুক্ত")}

    await probe("messenger", "me", cfg["messenger_page_token"], "name", "name")
    if cfg["whatsapp_token"] and cfg["whatsapp_phone_number_id"]:
        await probe("whatsapp", cfg["whatsapp_phone_number_id"], cfg["whatsapp_token"], "display_phone_number", "display_phone_number")
    else:
        results["whatsapp"] = {"ok": False, "message": "Token বা Phone Number ID সেট করা নেই"}

    # Receiving messages needs BOTH the verify token (Meta's webhook check) and
    # the app secret (every event is HMAC-signed; unsigned events are rejected).
    missing = [label for key, label in (("meta_verify_token", "Verify token"), ("meta_app_secret", "App secret")) if not cfg[key]]
    results["webhook"] = (
        {"ok": True, "message": "Verify token ও App secret সেট করা আছে — Meta-তে Callback URL যোগ করুন"}
        if not missing
        else {"ok": False, "message": f"{' ও '.join(missing)} সেট করা নেই — মেসেজ গ্রহণ করা যাবে না"}
    )

    # Messenger only delivers messages to the webhook when the Page is subscribed to the app.
    if results.get("messenger", {}).get("ok"):
        results["messenger_subscription"] = await _messenger_subscription(cfg)
    return results


async def _messenger_subscription(cfg: dict) -> dict:
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            response = await client.get(
                social_bot._graph("me/subscribed_apps", cfg["meta_graph_version"]),
                headers={"Authorization": f"Bearer {cfg['messenger_page_token']}"},
            )
    except httpx.RequestError:
        return {"ok": False, "message": "Meta-র সঙ্গে সংযোগ করা যায়নি"}
    if response.status_code >= 400:
        return {"ok": False, "message": social_bot._graph_error(response)}
    apps = response.json().get("data") or []
    fields = {f for app in apps for f in (app.get("subscribed_fields") or [])}
    if apps and "messages" in fields:
        return {"ok": True, "message": "Page এই app-এ subscribed (messages)"}
    return {"ok": False, "message": "Page এখনও webhook-এ subscribed নয় — 'Page subscribe করুন' চাপুন", "can_subscribe": True}


@router.post("/credentials/subscribe-page")
async def subscribe_page(_me: models.User = Depends(require_perm("social.setup"))):
    """Subscribe the Facebook Page to this app so Messenger messages reach the webhook."""
    cfg = social_config.get()
    if not cfg["messenger_page_token"]:
        raise HTTPException(status_code=400, detail="আগে Messenger Page token দিন")
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                social_bot._graph("me/subscribed_apps", cfg["meta_graph_version"]),
                params={"subscribed_fields": "messages,messaging_postbacks"},
                headers={"Authorization": f"Bearer {cfg['messenger_page_token']}"},
            )
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail="Meta-র সঙ্গে সংযোগ করা যায়নি") from exc
    if response.status_code >= 400:
        raise HTTPException(status_code=400, detail=social_bot._graph_error(response))
    return {"ok": bool(response.json().get("success", True))}
