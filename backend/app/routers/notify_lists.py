"""Social Inbox → জানানোর তালিকা (notify_lists.py): guests waiting to be told later, one list per topic.

GET    /api/social/notify/settings                 the switches (social.view)
PUT    /api/social/notify/settings                 change them (social.manage)
GET    /api/social/notify/topics?status=open|done  topics with their counts (only guests this person may see)
POST   /api/social/notify/topics                   new topic by hand (social.reply)
PATCH  /api/social/notify/topics/{id}              title / words / update text / auto share / close / reopen (social.reply)
GET    /api/social/notify/topics/{id}/requests     the guests on the list (visibility rule of the inbox)
POST   /api/social/notify/topics/{id}/requests     put a guest on the list by hand (social.reply)
POST   /api/social/notify/topics/{id}/check        look for an update now (social.reply)
POST   /api/social/notify/topics/{id}/share        send the update to the waiting guests (social.reply)
POST   /api/social/notify/requests/{id}/done       সম্পন্ন (social.reply)
POST   /api/social/notify/requests/{id}/reopen     back to waiting (social.reply)
POST   /api/social/notify/requests/{id}/cancel     take off the list (social.reply)
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models, notify_lists, social_access
from ..database import get_db
from ..models import bd_now
from ..permissions import require_perm

router = APIRouter(prefix="/api/social/notify", tags=["social-notify"])


def _visible_requests(db: Session, me: models.User):
    q = db.query(models.NotifyRequest).join(models.SocialContact, models.SocialContact.id == models.NotifyRequest.contact_id)
    visible = social_access.visible_clause(db, me)
    return q.filter(visible) if visible is not None else q


def _topic(db: Session, topic_id: int) -> models.NotifyTopic:
    topic = db.get(models.NotifyTopic, topic_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="তালিকা পাওয়া যায়নি")
    return topic


def _request(db: Session, me: models.User, request_id: int) -> models.NotifyRequest:
    req = db.get(models.NotifyRequest, request_id)
    contact = db.get(models.SocialContact, req.contact_id) if req else None
    if req is None or contact is None:
        raise HTTPException(status_code=404, detail="অতিথি পাওয়া যায়নি")
    social_access.check_contact(db, me, contact)
    return req


# ── settings ─────────────────────────────────────────────────────────────


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    return {**notify_lists.settings(db), "can_manage": social_access.can(db, me, "social.manage")}


class SettingsIn(BaseModel):
    ai_add: Optional[bool] = None
    auto_check: Optional[bool] = None
    auto_share: Optional[bool] = None
    check_minutes: Optional[int] = Field(default=None, ge=10, le=1440)


@router.put("/settings")
def put_settings(body: SettingsIn, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    return notify_lists.save_settings(db, body.model_dump(exclude_none=True))


# ── the guest's news permission (opt-in; app/social_optin.py) ────────────────


@router.get("/optin")
def get_optin(db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    from .. import social_optin

    return {**social_optin.load(db), "counts": social_optin.counts(db), "can_manage": social_access.can(db, me, "social.manage")}


class OptinIn(BaseModel):
    enabled: Optional[bool] = None
    months: Optional[int] = Field(default=None, ge=1, le=24)
    retry_days: Optional[int] = Field(default=None, ge=7, le=365)
    channels: Optional[dict[str, bool]] = None
    ask_text: Optional[str] = Field(default=None, max_length=900)
    why_text: Optional[str] = Field(default=None, max_length=900)


@router.put("/optin")
def put_optin(body: OptinIn, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    from .. import social_optin

    try:
        return social_optin.save(db, body.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/optin/contact/{contact_id}")
def contact_optin(contact_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    """One guest's permission, for the badge beside the chat (only a guest this person may see)."""
    from .. import social_optin

    contact = db.get(models.SocialContact, contact_id)
    if contact is None:
        raise HTTPException(status_code=404, detail="অতিথি পাওয়া যায়নি")
    social_access.check_contact(db, me, contact)
    # the settings' question, shown (and changeable) in the pop-card before a staff member asks
    return {**social_optin.public(social_optin.row_for(db, contact)), "ask_text": social_optin.load(db)["ask_text"]}


class AskTextIn(BaseModel):
    text: str = Field(default="", max_length=1000)


@router.post("/optin/contact/{contact_id}/ask")
async def ask_contact_optin(contact_id: int, body: Optional[AskTextIn] = None, db: Session = Depends(get_db),
                            me: models.User = Depends(require_perm("social.view"))):
    """Social Inbox → chat → "অনুমতি চান": a staff member sends the opt-in question with its buttons now."""
    from .. import social_bot, social_optin

    # user (14 Dec 2026): everyone with inbox access may ask (no social.reply) — only on a guest they may see
    contact = db.get(models.SocialContact, contact_id)
    if contact is None:
        raise HTTPException(status_code=404, detail="অতিথি পাওয়া যায়নি")
    social_access.check_contact(db, me, contact)
    try:
        out = await social_optin.ask_manually(db, contact, (body.text if body else ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    social_bot._publish(contact.id)
    return out


def _lead_contact(db: Session, me: models.User, contact_id: int) -> models.SocialContact:
    # user (14 Dec 2026): everyone with inbox access may ask (no social.reply) — only on a guest they may see
    contact = db.get(models.SocialContact, contact_id)
    if contact is None:
        raise HTTPException(status_code=404, detail="অতিথি পাওয়া যায়নি")
    social_access.check_contact(db, me, contact)
    return contact


@router.get("/lead-ask/contact/{contact_id}")
def lead_ask_preview(contact_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    """Chat → request button → "নাম ও নম্বর চান": what will be sent (shown in the pop-card before sending)."""
    from .. import social_lead_ask

    return social_lead_ask.preview(db, _lead_contact(db, me, contact_id))


@router.post("/lead-ask/contact/{contact_id}")
async def lead_ask_send(contact_id: int, body: Optional[AskTextIn] = None, db: Session = Depends(get_db),
                        me: models.User = Depends(require_perm("social.view"))):
    """A staff member asks the guest for name + number now (social_lead_ask.py)."""
    from .. import social_bot, social_lead_ask

    contact = _lead_contact(db, me, contact_id)
    try:
        out = await social_lead_ask.ask_now(db, contact, me, (body.text if body else ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    social_bot._publish(contact.id)
    return out


# ── topics ───────────────────────────────────────────────────────────────


@router.get("/topics")
def list_topics(status: str = "open", db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    wanted = ("done",) if status == "done" else ("open", "update")
    topics = (db.query(models.NotifyTopic).filter(models.NotifyTopic.status.in_(wanted))
              .order_by(models.NotifyTopic.status.desc(), models.NotifyTopic.id.desc()).limit(500).all())
    counts: dict[int, dict[str, int]] = {}
    rows = (_visible_requests(db, me).filter(models.NotifyRequest.topic_id.in_([t.id for t in topics] or [-1]))
            .with_entities(models.NotifyRequest.topic_id, models.NotifyRequest.status, func.count(models.NotifyRequest.id))
            .group_by(models.NotifyRequest.topic_id, models.NotifyRequest.status).all())
    for topic_id, st, n in rows:
        counts.setdefault(topic_id, {})[st] = int(n)
    return {"items": [notify_lists.topic_out(db, t, counts.get(t.id, {})) for t in topics]}


class TopicIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    keywords: str = Field(default="", max_length=400)


@router.post("/topics")
def create_topic(body: TopicIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.reply"))):
    topic = models.NotifyTopic(title=" ".join(body.title.split()),
                               keywords=notify_lists.keywords_of(f"{body.title} {body.keywords}"), created_by=me.id)
    db.add(topic)
    db.commit()
    return notify_lists.topic_out(db, topic)


class TopicPatch(BaseModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=200)
    keywords: Optional[str] = Field(default=None, max_length=400)
    update_text: Optional[str] = Field(default=None, max_length=1800)
    auto_share: Optional[bool] = None
    status: Optional[str] = Field(default=None, pattern="^(open|done)$")


@router.patch("/topics/{topic_id}")
def patch_topic(topic_id: int, body: TopicPatch, db: Session = Depends(get_db),
                me: models.User = Depends(require_perm("social.reply"))):
    topic = _topic(db, topic_id)
    if body.title is not None:
        topic.title = " ".join(body.title.split())
    if body.keywords is not None or body.title is not None:
        topic.keywords = notify_lists.keywords_of(f"{topic.title} {body.keywords or ''}")
    if body.update_text is not None:
        topic.update_text = body.update_text.strip()
        if topic.update_text:
            topic.update_source, topic.update_at = {"kind": "staff", "id": None, "label": me.name}, bd_now()
            if topic.status == "open":
                topic.status = "update"
    if body.auto_share is not None:
        topic.auto_share = body.auto_share
    if body.status == "done":
        topic.status, topic.closed_at = "done", bd_now()
    elif body.status == "open" and topic.status == "done":
        topic.status, topic.closed_at = ("update" if topic.update_text else "open"), None
    db.commit()
    return notify_lists.topic_out(db, topic)


@router.get("/topics/{topic_id}/requests")
def topic_requests(topic_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    _topic(db, topic_id)
    rows = (_visible_requests(db, me).filter(models.NotifyRequest.topic_id == topic_id,
                                             models.NotifyRequest.status != "cancelled")
            .order_by(models.NotifyRequest.id.desc()).limit(1000).all())
    return {"items": [notify_lists.request_out(db, r) for r in rows]}


class RequestIn(BaseModel):
    contact_id: int
    question: str = Field(default="", max_length=1000)


@router.post("/topics/{topic_id}/requests")
def add_request(topic_id: int, body: RequestIn, db: Session = Depends(get_db),
                me: models.User = Depends(require_perm("social.reply"))):
    topic = _topic(db, topic_id)
    contact = db.get(models.SocialContact, body.contact_id)
    if contact is None:
        raise HTTPException(status_code=404, detail="কন্টাক্ট পাওয়া যায়নি")
    social_access.check_contact(db, me, contact)
    row, created = notify_lists.add_request(db, contact, topic, body.question.strip(), me)
    db.commit()
    return {"created": created, "item": notify_lists.request_out(db, row)}


@router.post("/topics/{topic_id}/check")
def check_now(topic_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.reply"))):
    topic = _topic(db, topic_id)
    found = notify_lists.check_topic(db, topic)
    db.commit()
    return {"found": found, "topic": notify_lists.topic_out(db, topic)}


class ShareIn(BaseModel):
    text: str = Field(min_length=2, max_length=1800)
    request_ids: Optional[list[int]] = None  # none = every waiting guest this person may see


@router.post("/topics/{topic_id}/share")
async def share_now(topic_id: int, body: ShareIn, db: Session = Depends(get_db),
                    me: models.User = Depends(require_perm("social.reply"))):
    topic = _topic(db, topic_id)
    q = _visible_requests(db, me).filter(models.NotifyRequest.topic_id == topic.id, models.NotifyRequest.status == "waiting")
    if body.request_ids:
        q = q.filter(models.NotifyRequest.id.in_(body.request_ids))
    result = await notify_lists.share(db, topic, body.text, q.all(), me)
    if not topic.update_text:
        topic.update_text = body.text.strip()
        topic.update_source, topic.update_at = {"kind": "staff", "id": None, "label": me.name}, bd_now()
        if topic.status == "open":
            topic.status = "update"
        db.commit()
    return result


# ── one guest ────────────────────────────────────────────────────────────


@router.post("/requests/{request_id}/done")
def mark_done(request_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.reply"))):
    req = _request(db, me, request_id)
    req.status, req.done_at, req.done_by = "done", bd_now(), me.id
    db.commit()
    return notify_lists.request_out(db, req)


@router.post("/requests/{request_id}/reopen")
def reopen(request_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.reply"))):
    req = _request(db, me, request_id)
    req.status, req.done_at, req.done_by, req.error = "waiting", None, None, ""
    db.commit()
    return notify_lists.request_out(db, req)


@router.post("/requests/{request_id}/cancel")
def cancel(request_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.reply"))):
    req = _request(db, me, request_id)
    req.status, req.done_at, req.done_by = "cancelled", bd_now(), me.id
    db.commit()
    return {"ok": True}
