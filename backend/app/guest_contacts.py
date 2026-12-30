"""A guest's extra phone numbers / e-mails, and automatic profile enrichment.

* The main number / e-mail stay on the customer row (customers.mobile/email).
  More of them live in `customer_contacts`. A number or e-mail belongs to ONE
  guest only (main or extra) — so a registration / lead with any of them finds
  the same profile instead of creating a duplicate (lead_routing.find_guest).
* `enrich()` copies what a program form / lead source told us about a guest
  into the profile: a new phone / e-mail becomes an extra contact, other
  answers go into the profile's extra information. Nothing already on the
  profile is overwritten.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from . import contact_keys, models

MAX_EXTRA_KEYS = 80
MAX_VALUE = 2000


def _norm(text: Any) -> str:
    return "".join(ch for ch in str(text or "").lower() if ch.isalnum())


def key_for(kind: str, value: str) -> str:
    return contact_keys.phone_key(value) if kind == "phone" else contact_keys.email_key(value)


def owner_of(db: Session, kind: str, value: str) -> Optional[models.Customer]:
    """The guest who already has this phone / e-mail (main or extra)."""
    key = key_for(kind, value)
    if not key:
        return None
    column = models.Customer.mobile_key if kind == "phone" else models.Customer.email_key
    found = db.query(models.Customer).filter(column == key).order_by(models.Customer.created_at).first()
    if found is not None:
        return found
    row = db.query(models.CustomerContact).filter(models.CustomerContact.kind == kind, models.CustomerContact.key == key).first()
    return db.get(models.Customer, row.customer_id) if row else None


def contacts_of(customer: models.Customer, db: Session) -> dict[str, list[dict]]:
    extra = db.query(models.CustomerContact).filter(models.CustomerContact.customer_id == customer.id).order_by(models.CustomerContact.created_at).all()
    out = {"phones": [], "emails": []}
    if customer.mobile:
        out["phones"].append({"value": customer.mobile, "primary": True})
    if customer.email:
        out["emails"].append({"value": customer.email, "primary": True})
    for row in extra:
        out["phones" if row.kind == "phone" else "emails"].append({"value": row.value, "primary": False})
    return out


def split_values(text: str) -> list[str]:
    """ "01711…, 01811…" → ["01711…", "01811…"] (comma / ; / newline / ।)."""
    import re

    return [part.strip() for part in re.split(r"[,;\n،।]+", text or "") if part.strip()]


def set_all(db: Session, customer: models.Customer, kind: str, values: list[str], user_id: Optional[str] = None) -> None:
    """The guest's numbers / e-mails become exactly `values` (first = main).
    Each must be valid and not belong to another guest; a phone list may not
    be empty."""
    seen, clean = set(), []
    for value in values:
        value = value.strip().lower() if kind == "email" else value.strip()
        ok = contact_keys.valid_phone(value) if kind == "phone" else contact_keys.valid_email(value)
        if not ok:
            hint = contact_keys.PHONE_HINT if kind == "phone" else contact_keys.EMAIL_HINT
            raise HTTPException(status_code=400, detail=f'"{value}" — {hint}')
        key = key_for(kind, value)
        if key in seen:
            continue
        seen.add(key)
        owner = owner_of(db, kind, value)
        if owner is not None and owner.id != customer.id:
            raise HTTPException(status_code=409, detail=f'"{value}" — এই {"নম্বর" if kind == "phone" else "ইমেইল"} অন্য একজন অতিথির প্রোফাইলে আছে')
        clean.append(value)
    if kind == "phone" and not clean:
        raise HTTPException(status_code=400, detail="অন্তত একটি মোবাইল নম্বর থাকতে হবে")
    db.query(models.CustomerContact).filter(models.CustomerContact.customer_id == customer.id,
                                            models.CustomerContact.kind == kind).delete(synchronize_session=False)
    db.flush()
    if kind == "phone":
        customer.mobile = clean[0]
    else:
        customer.email = clean[0] if clean else ""
    for value in clean[1:]:
        db.add(models.CustomerContact(customer_id=customer.id, kind=kind, value=value, key=key_for(kind, value), created_by=user_id))
    db.flush()


def all_values(db: Session, customer: models.Customer) -> tuple[list[str], list[str]]:
    """(phones, emails) of the guest, main one first."""
    data = contacts_of(customer, db)
    return [p["value"] for p in data["phones"]], [e["value"] for e in data["emails"]]


def add_contact(db: Session, customer: models.Customer, kind: str, value: str, user_id: Optional[str] = None,
                quiet: bool = False) -> bool:
    """Add a phone / e-mail to the guest. quiet=True (automatic enrichment)
    skips silently when it is invalid or already someone else's."""
    value = (value or "").strip()
    if kind == "email":
        value = value.lower()
    valid = contact_keys.valid_phone(value) if kind == "phone" else contact_keys.valid_email(value)
    if not valid:
        if quiet:
            return False
        raise HTTPException(status_code=400, detail=contact_keys.PHONE_HINT if kind == "phone" else contact_keys.EMAIL_HINT)
    owner = owner_of(db, kind, value)
    if owner is not None:
        if owner.id == customer.id or quiet:
            return False
        raise HTTPException(status_code=409, detail={
            "code": "contact_in_use",
            "message": f"এই {'নম্বর' if kind == 'phone' else 'ইমেইল'} অন্য একজন অতিথির প্রোফাইলে আছে",
            "customer_id": owner.id,
        })
    main = customer.mobile if kind == "phone" else customer.email
    if not main:
        if kind == "phone":
            customer.mobile = value
        else:
            customer.email = value
    else:
        db.add(models.CustomerContact(customer_id=customer.id, kind=kind, value=value, key=key_for(kind, value), created_by=user_id))
    db.flush()
    return True


def remove_contact(db: Session, customer: models.Customer, kind: str, value: str) -> None:
    """Remove a phone / e-mail. The last phone can never be removed; removing
    the main one makes the next one the main."""
    key = key_for(kind, value)
    extras = db.query(models.CustomerContact).filter(models.CustomerContact.customer_id == customer.id,
                                                     models.CustomerContact.kind == kind).order_by(models.CustomerContact.created_at).all()
    main_key = customer.mobile_key if kind == "phone" else customer.email_key
    main_key = main_key or key_for(kind, customer.mobile if kind == "phone" else customer.email)
    if key and key == main_key:
        if not extras:
            if kind == "phone":
                raise HTTPException(status_code=400, detail="অন্তত একটি মোবাইল নম্বর থাকতে হবে")
            customer.email = ""
        else:
            nxt = extras[0]
            if kind == "phone":
                customer.mobile = nxt.value
            else:
                customer.email = nxt.value
            db.delete(nxt)
    else:
        row = next((r for r in extras if r.key == key), None)
        if row is None:
            raise HTTPException(status_code=404, detail="এই নম্বর / ইমেইল প্রোফাইলে নেই")
        db.delete(row)
    db.flush()


def make_primary(db: Session, customer: models.Customer, kind: str, value: str) -> None:
    key = key_for(kind, value)
    row = db.query(models.CustomerContact).filter(models.CustomerContact.customer_id == customer.id,
                                                  models.CustomerContact.kind == kind, models.CustomerContact.key == key).first()
    if row is None:
        return  # already the main one (or not on this guest)
    old = customer.mobile if kind == "phone" else customer.email
    if kind == "phone":
        customer.mobile = row.value
    else:
        customer.email = row.value
    if old:
        row.value, row.key = old, key_for(kind, old)
    else:
        db.delete(row)
    db.flush()


# answers that already have their own place on the profile
_SKIP = {_norm(k) for k in (
    "full_name", "name", "fullname", "guest_name", "mobile", "phone", "phone_number", "mobile_number", "email",
    "manual_field_labels", "source", "location", "address", "present_address", "profession", "occupation",
    "age", "client_age", "date_of_birth", "dob", "birth_date", "father_name", "mother_name", "remarks",
    "নাম", "মোবাইল", "ফোন", "ইমেইল", "ঠিকানা", "পেশা", "জন্ম তারিখ",
)}
_PHONE_HINTS = ("phone", "mobile", "মোবাইল", "ফোন", "whatsapp", "number", "নম্বর")


def enrich(db: Session, customer: models.Customer, data: dict, labels: Optional[dict] = None) -> None:
    """Add what this form / lead told us to the guest's profile (never overwrite)."""
    if not customer or not isinstance(data, dict):
        return
    labels = dict(labels or {})
    if isinstance(data.get("manual_field_labels"), dict):
        labels.update(data["manual_field_labels"])
    # 1. another phone / e-mail of the same person → extra contact
    for key, value in data.items():
        text = str(value or "").strip()
        if not text or isinstance(value, (dict, list)):
            continue
        nk = _norm(key) + " " + _norm(labels.get(key, ""))
        if "email" in nk or "ইমেইল" in nk or ("@" in text and contact_keys.valid_email(text)):
            add_contact(db, customer, "email", text, quiet=True)
        elif any(h in nk for h in _PHONE_HINTS) and contact_keys.valid_phone(text):
            add_contact(db, customer, "phone", text, quiet=True)
    # 2. father / mother name columns
    for col in ("father_name", "mother_name"):
        if data.get(col) and not getattr(customer, col, ""):
            setattr(customer, col, str(data[col]).strip()[:200])
    # 3. every other answer → the profile's extra information (if not there yet)
    extra = dict(customer.extra_data or {})
    have = {_norm(k) for k, v in extra.items() if v not in (None, "")}
    # guest-profile fields (Settings): an answer with the same name is stored under that field's key
    field_key_by_name: dict[str, str] = {}
    for f in db.query(models.CustomerField.key, models.CustomerField.label).all():
        field_key_by_name[_norm(f.key)] = f.key
        field_key_by_name[_norm(f.label)] = f.key
    changed = False
    for key, value in data.items():
        if len(extra) >= MAX_EXTRA_KEYS:
            break
        if value in (None, "", False) or isinstance(value, (dict, list)):
            continue
        label = str(labels.get(key) or key).strip()[:120]
        nkey, nlabel = _norm(key), _norm(label)
        if not nkey or nkey in _SKIP or nlabel in _SKIP:
            continue
        if any(h in nkey or h in nlabel for h in ("email", "ইমেইল")) or (any(h in nkey or h in nlabel for h in _PHONE_HINTS) and contact_keys.valid_phone(value)):
            continue  # handled as a contact above
        store_key = field_key_by_name.get(nkey) or field_key_by_name.get(nlabel) or label
        if _norm(store_key) in have or nkey in have or nlabel in have:
            continue
        extra[store_key] = str(value).strip()[:MAX_VALUE]
        have.add(_norm(store_key))
        changed = True
    if changed:
        customer.extra_data = extra
