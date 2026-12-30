"""Social Inbox: a guest's details ("তথ্য") and the lead list ("লিড" button → অতিথি লিড tab).

* তথ্য: the guest's profile (social_guests.py) — shared by all their platforms. What the platform (Meta API) and
  the conversation gave us is filled in automatically; staff complete it and may add their own fields.
* লিড: one entry per guest per day, its basic data loaded from the profile; the mobile number is required (it
  identifies the guest and finds duplicates). A second entry the same day is refused with the existing one (to edit
  instead). Who made the entry — a staff member, the AI agent, or automatically from the conversation — and who
  last changed it is kept. Which fields make a lead "complete" is set by an admin (social_lead_rules.py).
  Entries go to the Task list one by one or many at once.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from .. import models, social_access, social_ai, social_bot, social_channels, social_config, social_demo, social_guests, social_lead_rules as rules
from ..auth import require_admin
from ..permissions import require_super_admin
from ..database import get_db
from ..models import bd_now
from ..permissions import require_perm
from .social import create_lead_task

router = APIRouter(prefix="/api/social", tags=["social-leads"])

PROFILE_FIELDS = social_guests.PROFILE_KEYS  # kept on the guest besides name / phone / email / details
LEAD_FIELDS = ("email",) + PROFILE_FIELDS + ("details", "program", "note")
MAX_EXTRA = 30


def _clean_extra(items: Any) -> list[dict[str, str]]:
    out = []
    for item in (items if isinstance(items, list) else [])[:MAX_EXTRA]:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()[:60]
        value = str(item.get("value") or "").strip()[:1000]
        if label:
            out.append({"label": label, "value": value})
    return out


def _clean_fields(data: Any, keys: tuple[str, ...]) -> dict[str, str]:
    data = data if isinstance(data, dict) else {}
    return {k: str(data.get(k) or "").strip()[:4000 if k in ("details", "note") else 300] for k in keys if str(data.get(k) or "").strip()}


def _phone(raw: str, required: bool = False) -> str:
    raw = (raw or "").strip()
    if not raw:
        if required:
            raise HTTPException(status_code=400, detail="মোবাইল নম্বর দিন — এটি দিয়েই অতিথিকে চেনা ও ডুপ্লিকেট ধরা হয়")
        return ""
    phone = social_bot.normalize_phone(raw)
    if not phone:
        raise HTTPException(status_code=400, detail="মোবাইল নম্বরটি সঠিক নয়")
    return phone


def _contact(db: Session, contact_id: int, me: Optional[models.User] = None) -> models.SocialContact:
    contact = db.query(models.SocialContact).filter(models.SocialContact.id == contact_id).first()
    if contact is None:
        raise HTTPException(status_code=404, detail="কন্টাক্ট পাওয়া যায়নি")
    return social_access.check_contact(db, me, contact)


def _leads_allowed(db: Session, me: models.User) -> None:
    social_access.require(db, me, "social.leads", "অতিথি লিডের অনুমতি আপনার নেই")


def _user_name(user: Optional[models.User]) -> str:
    return (user.name or user.username or "") if user else ""


def platform_row(contact: models.SocialContact) -> dict[str, Any]:
    return {
        "contact_id": contact.id, "channel": contact.channel, "channel_label": social_channels.label_for(contact.channel),
        "channel_name": contact.social_channel.display_name if contact.social_channel else "",
        "profile_name": contact.profile_name or "", "profile_pic": contact.profile_pic or "",
        "last_message_at": contact.last_message_at, "profile_url": social_bot.profile_url(contact),
    }


# ── তথ্য: the guest's profile ────────────────────────────────────────────


def _info(db: Session, contact: models.SocialContact) -> dict[str, Any]:
    guest = social_guests.ensure_guest(db, contact)
    first, count = db.query(func.min(models.SocialMessage.created_at), func.count(models.SocialMessage.id)).filter(
        models.SocialMessage.contact_id == contact.id).one()
    labels = {s["key"]: s["label"] for s in social_ai.active_steps(social_ai.load_config(db))}
    profile = guest.profile or {}
    username = contact.profile_name if (contact.profile_name or "").startswith("@") else ""
    others = [c for c in guest.contacts if c.id != contact.id and not c.external_id.startswith("aitest-")]
    dupes = social_guests.duplicate_ids(db).get(guest.id, [])
    return {
        "id": contact.id, "guest_id": guest.id,
        # this conversation's platform (Meta API) — read only
        "platform": {
            "channel": contact.channel, "channel_label": social_channels.label_for(contact.channel),
            "channel_name": contact.social_channel.display_name if contact.social_channel else "",
            "profile_name": contact.profile_name or "", "username": username, "profile_pic": contact.profile_pic or "",
            "platform_id": contact.external_id if contact.channel == "whatsapp" else "",
            "source": contact.source or {},
            "first_message_at": first, "last_inbound_at": contact.last_inbound_at, "messages": count,
            "info": contact.platform_info or {},  # every field the platform's profile API returned
            "profile_url": social_bot.profile_url(contact),
        },
        "other_platforms": [platform_row(c) for c in others],
        # the profile (shared by all platforms): from the conversations, completed by staff
        "name": guest.name or contact.name or "", "phone": guest.phone or contact.phone or "",
        "email": guest.email or "", "details": guest.details or "",
        "workflow_answers": social_ai.workflow_answers(contact, labels),
        "profile": {k: str(profile.get(k) or "") for k in PROFILE_FIELDS},
        "extra": _clean_extra(guest.extra),
        "duplicates": dupes,
        # what the AI agent keeps about this guest (the same as in অতিথির প্রোফাইল)
        "ai": {"note": str(profile.get("ai_note") or ""),
               "memory": [{"contact_id": c.id, "channel": c.channel, "text": str((c.bot_state or {}).get("memory") or "")}
                          for c in guest.contacts
                          if not c.external_id.startswith("aitest-") and str((c.bot_state or {}).get("memory") or "").strip()]},
    }


@router.get("/contacts/{contact_id}/info")
def contact_info(contact_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    out = _info(db, _contact(db, contact_id, _me))
    db.commit()  # a profile may have been made just now
    return out


class InfoIn(BaseModel):
    name: Optional[str] = Field(default=None, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=30)
    email: Optional[str] = Field(default=None, max_length=200)
    details: Optional[str] = Field(default=None, max_length=4000)
    profile: dict[str, Any] = Field(default_factory=dict)
    extra: list[dict[str, Any]] = Field(default_factory=list)


def apply_guest_info(db: Session, guest: models.SocialGuest, payload: InfoIn) -> None:
    if payload.name is not None:
        guest.name = payload.name.strip()
    if payload.phone is not None:
        guest.phone = _phone(payload.phone)
    if payload.email is not None:
        guest.email = social_guests.clean_email(payload.email)
    if payload.details is not None:
        guest.details = payload.details.strip()
    ai_note = (guest.profile or {}).get("ai_note")  # the team's note for the AI is saved on its own (not part of this form)
    guest.profile = _clean_fields(payload.profile, PROFILE_FIELDS)
    if ai_note:
        guest.profile = {**guest.profile, "ai_note": ai_note}
    guest.extra = _clean_extra(payload.extra)
    guest.updated_at = bd_now()


@router.put("/contacts/{contact_id}/info")
def save_contact_info(contact_id: int, payload: InfoIn, db: Session = Depends(get_db),
                      _me: models.User = Depends(require_perm("social.view"))):
    contact = _contact(db, contact_id, _me)
    guest = social_guests.ensure_guest(db, contact)
    apply_guest_info(db, guest, payload)
    # the conversation shows the same name / number as the profile
    contact.name, contact.phone = guest.name or contact.name, guest.phone or contact.phone
    # same number / e-mail as another profile: this chat joins it when it is this profile's only chat
    social_guests.sync_contact(db, contact)
    db.commit()
    social_bot._publish(contact.id)
    return _info(db, _contact(db, contact_id))


@router.post("/contacts/{contact_id}/refresh-profile")
async def refresh_profile(contact_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    """Ask the platform again for everything it shares about the guest (name, picture, gender, username …)."""
    contact = _contact(db, contact_id, _me)
    await social_bot._update_profile(contact, {}, force=True)
    db.commit()
    social_bot._publish(contact.id)
    return _info(db, contact)


@router.get("/contacts/{contact_id}/meta-link")
async def meta_link(contact_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    """Where this chat opens in Meta's own app (the Business Suite button)."""
    contact = _contact(db, contact_id, _me)
    channel = social_config.get_channel(db, contact.channel_id) if contact.channel_id else None
    return {"url": await social_bot.meta_chat_url(contact, channel)}


# ── lead requirements (which fields make a lead complete) ────────────────


@router.get("/lead-requirements")
def get_requirements(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    return {**rules.load(db), "fields": [{"key": k, "label": v} for k, v in rules.FIELDS.items()]}


class RequirementsIn(BaseModel):
    required: list[str] = Field(default_factory=list)
    auto_create: bool = True


@router.put("/lead-requirements")
def put_requirements(payload: RequirementsIn, db: Session = Depends(get_db), _me: models.User = Depends(require_admin)):
    """Super Admin / Admin only."""
    return {**rules.save(db, payload.model_dump()), "fields": [{"key": k, "label": v} for k, v in rules.FIELDS.items()]}


# ── leads ────────────────────────────────────────────────────────────────

VIA_LABEL = {"human": "", "ai": "AI এজেন্ট", "auto": "স্বয়ংক্রিয়", "lead_ad": "Facebook Lead Ads"}


def _lead_out(lead: models.SocialLead, req: dict[str, Any]) -> dict[str, Any]:
    contact = lead.contact
    lacking = rules.missing(lead, req)
    via = lead.created_via or "human"
    return {
        "id": lead.id, "contact_id": lead.contact_id, "guest_id": lead.guest_id,
        "lead_date": lead.lead_date.isoformat() if lead.lead_date else None,
        "name": lead.name or "", "phone": lead.phone or "", "channel": lead.channel or "", "channel_name": lead.channel_name or "",
        "source": lead.source or {}, "data": lead.data or {}, "extra": lead.extra or [],
        "profile_name": contact.profile_name if contact else "", "profile_pic": contact.profile_pic if contact else "",
        "task_id": lead.task_id,
        "created_via": via, "created_by_name": _user_name(lead.creator) or VIA_LABEL.get(via, ""), "created_at": lead.created_at,
        "updated_by_name": _user_name(lead.updater), "updated_at": lead.updated_at,
        "complete": not lacking, "missing": lacking,
        "is_demo": bool(contact and social_demo.is_demo(contact.external_id)),
    }


def _lead(db: Session, lead_id: int, me: Optional[models.User] = None) -> models.SocialLead:
    """The lead; with `me`, only when its conversation is one this person may open."""
    lead = (db.query(models.SocialLead).options(selectinload(models.SocialLead.contact))
            .filter(models.SocialLead.id == lead_id).first())
    if lead is None:
        raise HTTPException(status_code=404, detail="লিড পাওয়া যায়নি")
    if me is not None:
        social_access.check_lead_listed(db, me, lead)
    return lead


@router.get("/contacts/{contact_id}/lead-draft")
def lead_draft(contact_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    """What the লিড form starts with: today's entry if this guest has one (edit it instead), otherwise the basic
    data loaded from the profile (`auto` lists the fields that were filled in automatically)."""
    _leads_allowed(db, _me)
    contact = _contact(db, contact_id, _me)
    guest = social_guests.ensure_guest(db, contact)
    req = rules.load(db)
    existing = rules.today_lead(db, guest.id, contact.id)
    profile = guest.profile or {}
    district = str(profile.get("district") or (contact.workflow_data or {}).get("district") or "")
    data = {"email": guest.email or "", **{k: str(profile.get(k) or "") for k in PROFILE_FIELDS}, "district": district,
            **{k: v for k, v in rules._lead_data(contact, guest).items() if k in ("details", "program", "note")}}
    draft = {"name": guest.name or contact.name or (contact.profile_name or "").lstrip("@"),
             "phone": guest.phone or contact.phone or "", "data": data, "extra": _clean_extra(guest.extra)}
    auto = [k for k in ("name", "phone") if draft[k]] + [k for k, v in data.items() if v]
    db.commit()
    return {
        "existing": _lead_out(existing, req) if existing else None, "draft": draft, "auto": auto, "required": req["required"],
        "channel": contact.channel, "channel_name": contact.social_channel.display_name if contact.social_channel else "",
        "source": contact.source or {}, "previous": db.query(func.count(models.SocialLead.id)).filter(
            models.SocialLead.guest_id == guest.id).scalar() or 0,
    }


@router.get("/leads/check-phone")
def check_phone(phone: str, contact_id: Optional[int] = None, db: Session = Depends(get_db),
                _me: models.User = Depends(require_perm("social.view"))):
    """Is this number already known — another guest profile, earlier leads? (the form warns about duplicates)"""
    number = social_bot.normalize_phone(phone or "")
    if not number:
        return {"valid": False, "guests": [], "leads": []}
    own = None
    if contact_id:
        own = db.query(models.SocialContact.guest_id).filter(models.SocialContact.id == contact_id).scalar()
    # only what this person may see: another group's guest / lead is not revealed by its number
    guest_q = db.query(models.SocialGuest).filter(models.SocialGuest.phone == number)
    guest_clause = social_access.guest_visible_clause(db, _me)
    if guest_clause is not None:
        guest_q = guest_q.filter(guest_clause)
    guests = guest_q.all()
    lead_q = (db.query(models.SocialLead).options(selectinload(models.SocialLead.creator))
              .filter(models.SocialLead.phone == number))
    lead_clause = social_access.lead_visible_clause(db, _me)
    if lead_clause is not None:
        lead_q = lead_q.filter(lead_clause)
    leads = lead_q.order_by(models.SocialLead.id.desc()).limit(5).all()
    return {
        "valid": True, "phone": number,
        "guests": [{"id": g.id, "name": g.name or "", "same": g.id == own} for g in guests],
        "leads": [{"id": l.id, "name": l.name, "lead_date": l.lead_date.isoformat(), "by": _user_name(l.creator) or VIA_LABEL.get(l.created_via or "", ""),
                   "same_guest": bool(own and l.guest_id == own)} for l in leads],
    }


class LeadIn(BaseModel):
    contact_id: Optional[int] = None  # create only
    name: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=30)
    data: dict[str, Any] = Field(default_factory=dict)
    extra: list[dict[str, Any]] = Field(default_factory=list)


@router.post("/leads")
def create_lead(payload: LeadIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    _leads_allowed(db, me)
    if not payload.contact_id:
        raise HTTPException(status_code=400, detail="কোন কথোপকথনের লিড তা জানা নেই")
    contact = _contact(db, payload.contact_id, me)
    name, phone = payload.name.strip(), _phone(payload.phone, required=True)
    guest = social_guests.ensure_guest(db, contact)
    existing = rules.today_lead(db, guest.id, contact.id)
    if existing:
        raise HTTPException(status_code=409, detail={"message": "আজ এই অতিথির লিড এন্ট্রি হয়ে গেছে", "lead_id": existing.id})
    from .. import entry_limits

    recent = entry_limits.recent_social_lead(db, guest.id, contact.id)
    if recent:
        gap = entry_limits.load(db)["social_lead_gap_days"]
        raise HTTPException(status_code=409, detail={
            "message": f"এই অতিথির আগের লিড এন্ট্রির পর {gap} দিন না হলে নতুন এন্ট্রি দেওয়া যায় না "
                       f"(আগের এন্ট্রি: {recent.lead_date.strftime('%d/%m/%Y')}) — আগেরটি এডিট করুন",
            "lead_id": recent.id})
    data = _clean_fields(payload.data, LEAD_FIELDS)
    lead = models.SocialLead(
        contact_id=contact.id, guest_id=guest.id, lead_date=rules.today(), name=name, phone=phone, channel=contact.channel,
        channel_id=contact.channel_id, channel_name=contact.social_channel.display_name if contact.social_channel else "",
        source=contact.source or {}, data=data, extra=_clean_extra(payload.extra),
        created_via="human", created_by=me.id, created_at=bd_now(),
    )
    db.add(lead)
    # the lead's name / number / e-mail fill the guest's empty ones, never overwrite them
    contact.name = contact.name or name
    contact.phone = contact.phone or phone
    social_guests.sync_contact(db, contact, email=data.get("email", ""))
    lead.guest_id = contact.guest_id
    try:
        db.commit()
    except IntegrityError:  # two people pressed send at the same moment
        db.rollback()
        raise HTTPException(status_code=409, detail={"message": "আজ এই অতিথির লিড এন্ট্রি হয়ে গেছে"})
    social_bot._publish(contact.id)
    return _lead_out(_lead(db, lead.id), rules.load(db))


@router.patch("/leads/{lead_id}")
def update_lead(lead_id: int, payload: LeadIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    _leads_allowed(db, me)
    lead = _lead(db, lead_id, me)
    if not social_access.may_change_lead(db, me, lead):
        raise HTTPException(status_code=403, detail="এই লিড এডিট করতে পারেন যিনি এন্ট্রি দিয়েছেন, সুপার এডমিন বা এডমিন")
    lead.name, lead.phone = payload.name.strip(), _phone(payload.phone, required=True)
    lead.data = _clean_fields(payload.data, LEAD_FIELDS)
    lead.extra = _clean_extra(payload.extra)
    lead.updated_by, lead.updated_at = me.id, bd_now()
    db.commit()
    social_bot._publish(lead.contact_id)
    return _lead_out(_lead(db, lead.id), rules.load(db))


@router.delete("/leads/{lead_id}")
def delete_lead(lead_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    lead = _lead(db, lead_id)
    contact_id = lead.contact_id
    db.delete(lead)
    db.commit()
    social_bot._publish(contact_id)
    return {"ok": True}


@router.get("/leads")
def list_leads(
    q: Optional[str] = None, channel: Optional[str] = None, period: Optional[str] = None,
    task: Optional[str] = None, from_ad: bool = False, complete: Optional[str] = None, via: Optional[str] = None,
    guest_id: Optional[int] = None,
    limit: int = Query(300, ge=1, le=1000), offset: int = Query(0, ge=0),
    db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view")),
):
    """period: today | week | month; complete: yes | no; via: human | ai | auto.
    The list holds only leads NOT yet sent to Tasks (the user's rule: once in Tasks, the lead is worked there).
    task=sent / task=all still reach the sent ones (API, checks)."""
    _leads_allowed(db, _me)
    query = db.query(models.SocialLead).options(
        selectinload(models.SocialLead.contact), selectinload(models.SocialLead.creator), selectinload(models.SocialLead.updater))
    # everyone: their own group's leads (members' guests + global) and the ones they entered; Super Admin: all
    visible = social_access.lead_list_clause(db, _me)
    if visible is not None:
        query = query.filter(visible)
    if guest_id:
        query = query.filter(models.SocialLead.guest_id == guest_id)
    if channel in social_channels.INBOX_CHANNELS:
        query = query.filter(models.SocialLead.channel == channel)
    days = {"today": 0, "week": 6, "month": 29}.get(period or "")
    if days is not None:
        query = query.filter(models.SocialLead.lead_date >= rules.today() - timedelta(days=days))
    if task == "sent":
        query = query.filter(models.SocialLead.task_id.isnot(None))
    elif task != "all":
        query = query.filter(models.SocialLead.task_id.is_(None))
    if via in ("human", "ai", "auto"):
        query = query.filter(models.SocialLead.created_via == via)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(or_(models.SocialLead.name.ilike(like), models.SocialLead.phone.ilike(like),
                                 models.SocialLead.channel_name.ilike(like)))
    rows = query.order_by(models.SocialLead.task_id.isnot(None), models.SocialLead.lead_date.desc(),
                          models.SocialLead.id.desc()).offset(offset).limit(limit).all()
    if from_ad:
        rows = [r for r in rows if (r.source or {}).get("kind") == "ad"]
    req = rules.load(db)
    can_send = social_access.has_perm(db, _me, "tasks.manual_entry")
    out = []
    for r in rows:
        item = _lead_out(r, req)
        item["can_edit"] = social_access.may_change_lead(db, _me, r)
        item["can_send"] = can_send and item["can_edit"]  # only their own leads (admins: all)
        out.append(item)
    if complete in ("yes", "no"):
        out = [r for r in out if r["complete"] == (complete == "yes")]
    # stable: inside each part (not sent / sent) the newest stays on top
    out.sort(key=lambda r: bool(r["task_id"]))
    return out


def _to_task(db: Session, lead: models.SocialLead, me: models.User) -> models.Task:
    if not social_access.may_change_lead(db, me, lead):
        raise HTTPException(status_code=403, detail="শুধু নিজের এন্ট্রি করা লিড করণীয় তালিকায় পাঠানো যায় (এডমিন সব পারেন)")
    if lead.task_id:
        raise HTTPException(status_code=400, detail="এই লিডটি ইতিমধ্যে করণীয় তালিকায় পাঠানো হয়েছে")
    if not lead.name or not lead.phone:
        raise HTTPException(status_code=400, detail="করণীয় বানাতে নাম ও মোবাইল নম্বর দুটোই লাগবে")
    if lead.contact and lead.contact.guest:
        rules.refresh(lead, lead.contact, lead.contact.guest)  # what the guest told since the lead was made goes along
    data = lead.data or {}
    parts = [data.get("details", ""), f"আগ্রহ: {data['program']}" if data.get("program") else "",
             f"মন্তব্য: {data['note']}" if data.get("note") and data["note"] != data.get("details") else "",
             *[f"{x['label']}: {x['value']}" for x in (lead.extra or []) if x.get("value")]]
    guest_id = lead.guest_id or (lead.contact.guest_id if lead.contact else None)
    task = create_lead_task(db, me, name=lead.name, phone=lead.phone, lead_text="\n".join(p for p in parts if p),
                            channel=lead.channel, district=data.get("district", ""),
                            social_guest_id=guest_id,
                            # the personal data the lead form included (its switch on) goes with the lead
                            personal={k: data.get(k, "") for k in PROFILE_FIELDS})
    lead.task_id = task.id
    if lead.contact and not lead.contact.task_id:
        lead.contact.task_id = task.id
    return task


@router.post("/leads/{lead_id}/to-task")
def lead_to_task(lead_id: int, db: Session = Depends(get_db),
                 _view: models.User = Depends(require_perm("social.view")),
                 me: models.User = Depends(require_perm("tasks.manual_entry"))):
    lead = _lead(db, lead_id, me)
    task = _to_task(db, lead, me)
    db.commit()
    social_bot._publish(lead.contact_id)
    return {"task_id": task.id, "assigned_to": task.assigned_to}


class EntryLimitsIn(BaseModel):
    social_lead_gap_days: Optional[int] = Field(default=None, ge=1, le=365)
    reg_duplicate_days: Optional[int] = Field(default=None, ge=1, le=3650)
    reg_device_limit: Optional[int] = Field(default=None, ge=1, le=100)


@router.get("/entry-limits")
def get_entry_limits(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    """অতিথি লিড → এন্ট্রির সীমা (read by everyone with the Social Inbox; changed by the Super Admin only)."""
    from .. import entry_limits

    return {**entry_limits.load(db), "can_edit": bool(_me.is_super_admin)}


@router.put("/entry-limits")
def put_entry_limits(payload: EntryLimitsIn, db: Session = Depends(get_db), me: models.User = Depends(require_super_admin)):
    from .. import entry_limits

    values = entry_limits.save(db, payload.model_dump(exclude_none=True))
    db.commit()
    return {**values, "can_edit": True}


class BulkIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)


@router.post("/leads/to-task")
def leads_to_task(payload: BulkIn, db: Session = Depends(get_db),
                  _view: models.User = Depends(require_perm("social.view")),
                  me: models.User = Depends(require_perm("tasks.manual_entry"))):
    """Send many leads at once; each one succeeds or is reported on its own."""
    sent, failed = [], []
    for lead_id in dict.fromkeys(payload.ids):
        try:
            lead = _lead(db, lead_id, me)
            _to_task(db, lead, me)
            db.commit()
            sent.append(lead_id)
        except HTTPException as exc:
            db.rollback()
            failed.append({"id": lead_id, "reason": exc.detail if isinstance(exc.detail, str) else "পাঠানো যায়নি"})
    if sent:
        social_bot._publish(0)
    return {"sent": sent, "failed": failed}
