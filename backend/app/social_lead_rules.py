"""Lead rules of the Social Inbox: which fields make a lead "complete" (set by an admin), one lead per guest per
day, and the lead made automatically from a conversation once the guest's name and number are known."""
from __future__ import annotations

import json
from datetime import date
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import models, social_guests
from .models import bd_now

KEY = "social_lead_requirements"
# every field a lead can have, and its label (the form, the list and the settings use the same keys)
FIELDS: dict[str, str] = {
    "name": "নাম", "phone": "মোবাইল নম্বর", "note": "মন্তব্য (রিমার্কস)", "program": "আগ্রহের প্রোগ্রাম",
    "details": "বিস্তারিত / সমস্যা", "email": "ইমেইল", "district": "জেলা", "address": "ঠিকানা", "age": "বয়স",
    "gender": "লিঙ্গ", "profession": "পেশা",
}
DEFAULT = {"required": ["name", "phone", "note"], "auto_create": True}


def load(db: Session) -> dict[str, Any]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == KEY).first()
    try:
        stored = json.loads(row.value) if row and row.value else {}
    except ValueError:
        stored = {}
    required = [k for k in stored.get("required", DEFAULT["required"]) if k in FIELDS]
    if "phone" not in required:
        required.insert(0, "phone")  # the number identifies the guest: always needed
    return {"required": required, "auto_create": bool(stored.get("auto_create", DEFAULT["auto_create"]))}


def save(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    clean = {
        "required": [k for k in dict.fromkeys(data.get("required") or []) if k in FIELDS],
        "auto_create": bool(data.get("auto_create", True)),
    }
    row = db.query(models.AppSetting).filter(models.AppSetting.key == KEY).first()
    value = json.dumps(clean, ensure_ascii=False)
    if row is None:
        db.add(models.AppSetting(key=KEY, label="Social lead requirements", category="social", is_secret=False, value=value))
    else:
        row.value = value
    db.commit()
    return load(db)


def value_of(lead: models.SocialLead, key: str) -> str:
    if key in ("name", "phone"):
        return str(getattr(lead, key) or "").strip()
    return str((lead.data or {}).get(key) or "").strip()


def missing(lead: models.SocialLead, rules: dict[str, Any]) -> list[str]:
    """The required fields this lead still lacks (empty = a complete lead)."""
    return [k for k in rules["required"] if not value_of(lead, k)]


def today() -> date:
    return bd_now().date()


def today_lead(db: Session, guest_id: Optional[int], contact_id: int) -> Optional[models.SocialLead]:
    """Today's lead of this guest (any of their platforms) — at most one per guest per day."""
    query = db.query(models.SocialLead).filter(models.SocialLead.lead_date == today())
    if guest_id:
        contact_ids = [c for (c,) in db.query(models.SocialContact.id).filter(models.SocialContact.guest_id == guest_id)]
        query = query.filter((models.SocialLead.guest_id == guest_id) | models.SocialLead.contact_id.in_(contact_ids or [contact_id]))
    else:
        query = query.filter(models.SocialLead.contact_id == contact_id)
    return query.first()


def auto_create(db: Session, contact: models.SocialContact, via: str = "auto") -> Optional[models.SocialLead]:
    """The conversation gave the guest's name and number: make today's lead (if there is none yet and the
    admin left automatic leads on). `via`: "ai" when the AI agent talked, otherwise "auto". Flushed, not committed.
    An automatic lead inside the gap that no person has edited gets what the guest told us since: its empty fields, and
    the newest problem / want."""
    if not (contact.name and contact.phone) or contact.external_id.startswith("aitest-"):
        return None
    if not load(db)["auto_create"]:
        return None
    guest = social_guests.ensure_guest(db, contact)
    from . import entry_limits

    # today's, or one inside the Super Admin's gap between two entries of one guest
    lead = today_lead(db, guest.id, contact.id) or entry_limits.recent_social_lead(db, guest.id, contact.id)
    if lead is not None:
        refresh(lead, contact, guest)
        return None
    data = _lead_data(contact, guest)
    lead = models.SocialLead(
        contact_id=contact.id, guest_id=guest.id, lead_date=today(), name=contact.name, phone=contact.phone,
        channel=contact.channel, channel_id=contact.channel_id,
        channel_name=contact.social_channel.display_name if contact.social_channel else "",
        source=contact.source or {}, data=data, extra=list(guest.extra or []), created_via=via,
        created_at=bd_now(),
    )
    db.add(lead)
    db.flush()
    return lead


def refresh(lead: models.SocialLead, contact: models.SocialContact, guest: models.SocialGuest) -> None:
    """An automatic lead no person has edited gets what the profile knows by now: its empty fields, the newest problem /
    want. A lead a person made or edited is theirs."""
    if lead.created_via not in ("ai", "auto") or lead.updated_by:
        return
    new = _lead_data(contact, guest)
    data = {**new, **{k: v for k, v in (lead.data or {}).items() if v}, **{k: new[k] for k in ("details", "note") if k in new}}
    if data != (lead.data or {}):
        lead.data = data


def _lead_data(contact: models.SocialContact, guest: models.SocialGuest) -> dict[str, str]:
    profile = guest.profile or {}
    district = str(profile.get("district") or (contact.workflow_data or {}).get("district") or "")
    from . import program_focus

    # why this lead / what to talk about: the program the chat was about + a remark (AI's note on the
    # guest, else what they wanted) so the communicator knows the reason, not just name + number
    focus = program_focus.current(contact) or {}
    told = {**profile, **(contact.profile or {})}  # what the guest said in the chat (social_ai.save_guest_facts)
    problem, wants = str(told.get("problem") or ""), str(told.get("interest") or "")
    note = str(profile.get("ai_note") or "").strip() or (contact.details or "").strip() or wants or guest.details or problem
    details = "; ".join(dict.fromkeys(x for x in (guest.details, problem) if x))  # the staff's remark on the profile + the chat
    return {k: v for k, v in {
        "details": details, "email": guest.email or "", "district": district,
        "program": focus.get("title", "") or str(told.get("program") or ""), "note": note,
        **{k: str(profile.get(k) or "") for k in ("address", "age", "gender", "profession", "role")},
    }.items() if v}
