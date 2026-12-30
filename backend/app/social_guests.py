"""Guest profiles: one person across Messenger, Instagram and WhatsApp.

Every conversation (SocialContact) belongs to a profile (SocialGuest). Mobile number and e-mail identify the
person: a new conversation whose number / e-mail is already known joins that profile, and a profile that only
held this one conversation is folded into the matching one automatically. When two profiles of the same person
both have their own history (e.g. a number typed differently), they are listed as possible duplicates and staff
merge them (`merge`).
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from . import models
from .models import bd_now

PROFILE_KEYS = ("district", "address", "age", "gender", "profession", "role")  # role = who they are in Quantum (পরিচয়)


def clean_email(value: str) -> str:
    return (value or "").strip().lower()[:200]


def _find(db: Session, phone: str, email: str, exclude: Optional[int] = None) -> Optional[models.SocialGuest]:
    conds = ([models.SocialGuest.phone == phone] if phone else []) + ([models.SocialGuest.email == email] if email else [])
    if not conds:
        return None
    query = db.query(models.SocialGuest).filter(or_(*conds))
    if exclude:
        query = query.filter(models.SocialGuest.id != exclude)
    return query.order_by(models.SocialGuest.id).first()


def ensure_guest(db: Session, contact: models.SocialContact) -> models.SocialGuest:
    """The contact's profile: its own, the one with the same number / e-mail, or a new one."""
    if contact.guest_id:
        guest = db.get(models.SocialGuest, contact.guest_id)
        if guest is not None:
            return guest
    guest = _find(db, contact.phone or "", "")
    if guest is None:
        guest = models.SocialGuest(name=contact.name or "", phone=contact.phone or "", details="",
                                   profile={}, extra=[], created_at=bd_now())
        db.add(guest)
        db.flush()
    contact.guest_id = guest.id
    contact.guest = guest
    return guest


def _fill(guest: models.SocialGuest, *, name: str = "", phone: str = "", email: str = "", details: str = "") -> None:
    guest.name = guest.name or name
    guest.phone = guest.phone or phone
    guest.email = guest.email or clean_email(email)
    if details and details.lower() not in (guest.details or "").lower():
        guest.details = f"{guest.details}\n{details}".strip() if guest.details else details


def _name_key(name: str) -> str:
    return " ".join((name or "").lower().replace(".", " ").split())


def _is_platform_name(contact: models.SocialContact, name: str) -> bool:
    info = contact.platform_info or {}
    full = " ".join(x for x in (info.get("first_name"), info.get("last_name")) if x)
    return _name_key(name) in {_name_key(n) for n in (contact.profile_name, info.get("name"), full) if n}


def fill_from_chat(db: Session, contact: models.SocialContact) -> bool:
    """The conversation gets the name / number its profile or its own messages already hold (bug 29 Dec 2026: the
    inbox header said "নম্বর নেই" for a number in the profile, or in an earlier chat that was imported). Returns
    whether anything changed. Not committed."""
    from . import social_bot
    from .guest_understanding import _clean, _sentence_about_self, understand

    guest = contact.guest
    before = (contact.name or "", contact.phone or "", guest and guest.name, guest and guest.phone, guest and guest.profile)
    if guest is not None:
        kept = guest.profile or {}
        if kept.get("area") and not kept.get("address"):  # saved before 29 Dec 2026 where the profile page never showed it
            guest.profile = {**kept, "address": kept["area"]}
        contact.phone = contact.phone or guest.phone or ""
        if not contact.name and guest.name and not _is_platform_name(contact, guest.name) and not _sentence_about_self(guest.name):
            contact.name = guest.name
    wrong = (contact.name or "") if _sentence_about_self(contact.name or "") else ""
    if (wrong or not contact.phone or not contact.name) and social_bot.load_automation(db)["auto_extract"]:
        # shortcut: the latest 300 messages, raise it if older numbers are missed
        rows = (db.query(models.SocialMessage.direction, models.SocialMessage.body)
                .filter(models.SocialMessage.contact_id == contact.id)
                .order_by(models.SocialMessage.created_at.desc(), models.SocialMessage.id.desc()).limit(300).all())
        ours: set[str] = set()
        found = said = ""
        for direction, body in reversed(rows):
            phone = social_bot.find_phone(body or "")[0]
            if direction != "in":
                ours.add(phone or "")
                continue
            if phone and phone not in ours:  # a number WE wrote first (our office) is not the guest's
                found = phone
            if said and social_bot.denies_name(body or "", said):
                said = ""
            # the name too (bug 30 Dec 2026: only the number was taken from an imported chat): one they call their name, or
            # the first line above their number
            if not contact.name and (phone or social_bot.NAME_WORD.search(body or "")):
                told = understand(db, body or "", ["name"])
                first = social_bot.join_title(_clean((body or "").strip().split("\n")[0]))
                if told["name"] and (told["name_sure"] or phone and "\n" in (body or "").strip() and told["name"].lower() == first.lower()):
                    said = told["name"]
            if wrong and _name_key(wrong) in _name_key(body or ""):
                # their own sentence was taken for the name; a name staff typed is in no message and stays
                contact.name = ""
                if guest is not None and _name_key(guest.name) == _name_key(wrong):
                    guest.name = ""
        contact.phone = contact.phone or found
        contact.name = contact.name or said
    if guest is not None:
        # the platform's name ("Cute Angel") only stands in until the guest tells us their own
        if contact.name and guest.name and _is_platform_name(contact, guest.name):
            guest.name = contact.name
        _fill(guest, name=contact.name or "", phone=contact.phone or "")
    return before != (contact.name or "", contact.phone or "", guest and guest.name, guest and guest.phone, guest and guest.profile)


def sync_contact(db: Session, contact: models.SocialContact, email: str = "") -> models.SocialGuest:
    """After the conversation told us something (name, number, e-mail, need): fill the profile's empty fields and,
    when another profile has the same number / e-mail, join it (this profile is folded in if it only had this chat)."""
    guest = ensure_guest(db, contact)
    fill_from_chat(db, contact)
    # remarks / details are written by staff only (never filled from the conversation)
    _fill(guest, name=contact.name or "", phone=contact.phone or "", email=email)
    other = _find(db, guest.phone or "", guest.email or "", exclude=guest.id)
    if other is not None:
        alone = db.query(models.SocialContact.id).filter(models.SocialContact.guest_id == guest.id).count() <= 1
        # one phone, two different named people (a family number): never joined automatically — staff can merge
        named_apart = bool(guest.name and other.name and _name_key(guest.name) != _name_key(other.name))
        if alone and not named_apart:
            merge(db, other, guest)
            return other
    return guest


def merge(db: Session, target: models.SocialGuest, source: models.SocialGuest) -> models.SocialGuest:
    """Fold `source` into `target`: its conversations and leads move over, empty fields are filled, extra fields
    are joined; `source` is deleted."""
    if target.id == source.id:
        return target
    db.query(models.SocialContact).filter(models.SocialContact.guest_id == source.id).update(
        {models.SocialContact.guest_id: target.id}, synchronize_session=False)
    db.query(models.SocialLead).filter(models.SocialLead.guest_id == source.id).update(
        {models.SocialLead.guest_id: target.id}, synchronize_session=False)
    _fill(target, name=source.name or "", phone=source.phone or "", email=source.email or "", details=source.details or "")
    profile = dict(target.profile or {})
    for key, value in (source.profile or {}).items():
        if value and not profile.get(key):
            profile[key] = value
    target.profile = profile
    labels = {x.get("label") for x in (target.extra or [])}
    target.extra = list(target.extra or []) + [x for x in (source.extra or []) if x.get("label") not in labels]
    if source.created_at and (not target.created_at or source.created_at < target.created_at):
        target.created_at = source.created_at
    target.updated_at = bd_now()
    db.flush()
    # the conversations already moved in the database: forget the old in-memory list, or deleting `source`
    # would detach them again
    db.expire(source)
    db.expire(target)
    db.delete(source)
    db.flush()
    db.expire_all()
    return target


def duplicate_ids(db: Session) -> dict[int, list[int]]:
    """guest id → the other profiles with the same mobile number or e-mail."""
    out: dict[int, set[int]] = {}
    for column in (models.SocialGuest.phone, models.SocialGuest.email):
        rows = db.query(column, models.SocialGuest.id).filter(column.isnot(None), column != "").order_by(column).all()
        groups: dict[str, list[int]] = {}
        for value, guest_id in rows:
            groups.setdefault(value, []).append(guest_id)
        for ids in groups.values():
            if len(ids) > 1:
                for guest_id in ids:
                    out.setdefault(guest_id, set()).update(i for i in ids if i != guest_id)
    return {k: sorted(v) for k, v in out.items()}
