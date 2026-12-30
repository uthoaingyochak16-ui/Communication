"""কল তালিকা (/admin/calls?tab=recents): the phone-dialer style call list — who called whom, when, how it ended.

Scope is call_center.scope_query (user's rule): a communicator sees only their own calls, a group admin their own
group's people, Super Admin everyone. Consecutive calls of one person with the same number on the same day are one
entry ("(3)"). Tags follow the same scope: a tag is seen by whoever may see its writer's calls.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session, joinedload

from .. import call_center, contact_keys, guest_contacts, models, permissions, schemas
from ..database import get_db
from .call_center import section_user

router = APIRouter(prefix="/api/calls", tags=["call_center"])

PAGE = 150        # calls read per page (entries are fewer: repeats are grouped)
HISTORY_MAX = 100
TAGS_PER_NUMBER = 10
C = models.CallRecord


def number_key(phone: Optional[str]) -> str:
    """The same number in any format → one key; a short extension / unknown number stays as it is."""
    key = contact_keys.phone_key(phone)
    return (key if len(key) >= 7 else str(phone or "").strip())[:40]


def kind_of(row: models.CallRecord, now: datetime) -> str:
    """incoming | missed | declined | outgoing | unanswered | failed | live (what the list's icon shows)."""
    status = call_center.status_of(row, now)
    if status in ("calling", "talking"):
        return "live"
    incoming = (row.direction or "out") == "in"
    if status == "answered":
        return "incoming" if incoming else "outgoing"
    if status == "missed":
        if incoming:
            return "declined" if row.end_cause == "Declined" else "missed"
        return "declined" if row.end_cause == "Rejected" else "unanswered"
    return "failed"


def _kind_clause(kind: str):
    if kind == "incoming":
        return and_(C.direction == "in", C.status == "answered")
    if kind == "outgoing":
        return C.direction == "out"
    if kind == "missed":
        return and_(C.direction == "in", C.status == "missed", C.end_cause != "Declined")
    if kind == "declined":
        return and_(C.status == "missed", or_(and_(C.direction == "in", C.end_cause == "Declined"),
                                              and_(C.direction == "out", C.end_cause == "Rejected")))
    raise HTTPException(status_code=400, detail="ফিল্টার সঠিক নয়")


def _number_clause(phone: str):
    key = contact_keys.phone_key(phone)
    return C.phone.ilike(f"%{key[-10:]}%") if len(key) >= 7 else C.phone == str(phone or "").strip()


def _calls_with(db: Session, user: models.User, phone: str) -> list[models.CallRecord]:
    """The calls with this number that this person may see, newest first."""
    rows = (call_center.scope_query(db.query(C), db, user).filter(_number_clause(phone))
            .options(joinedload(C.user), joinedload(C.customer)).order_by(C.started_at.desc(), C.id.desc()).limit(500).all())
    return [r for r in rows if number_key(r.phone) == number_key(phone)]


def _tag_query(db: Session, user: models.User):
    query = db.query(models.CallNumberTag)
    ids = {user.id} if not call_center.sees_team(db, user) else call_center.team_user_ids(db, user)
    return query if ids is None else query.filter(models.CallNumberTag.created_by.in_(ids))


def _tags_of(db: Session, user: models.User, keys: set[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    if keys:
        for tag in _tag_query(db, user).filter(models.CallNumberTag.phone_key.in_(keys)).order_by(models.CallNumberTag.id):
            labels = out.setdefault(tag.phone_key, [])
            if tag.label.casefold() not in {x.casefold() for x in labels}:
                labels.append(tag.label)
    return out


def _contacts_of(db: Session, user: models.User, rows: list[models.CallRecord]) -> tuple[dict[str, Any], dict[str, Any]]:
    """The guests behind these calls whose profile this person may open: by id, and by number (a number saved after
    the call). Another group's guest is never named."""
    ids = {r.customer_id for r in rows if r.customer_id}
    keys = {k for k in (contact_keys.phone_key(r.phone) for r in rows) if len(k) >= 6}
    if not ids and not keys:
        return {}, {}
    query = db.query(models.Customer)
    clause = permissions.customer_view_clause(db, user)
    if clause is not None:
        own = db.query(models.Task.customer_id).filter(
            models.Task.customer_id.is_not(None),
            or_(models.Task.assigned_to == user.id, models.Task.created_by == user.id)).scalar_subquery()
        query = query.filter(or_(clause, models.Customer.id.in_(own)))
    extra = dict(db.query(models.CustomerContact.key, models.CustomerContact.customer_id).filter(
        models.CustomerContact.kind == "phone", models.CustomerContact.key.in_(keys)).all()) if keys else {}
    found = query.filter(or_(models.Customer.id.in_(ids | set(extra.values())), models.Customer.mobile_key.in_(keys))).order_by(
        models.Customer.created_at.desc()).all()
    by_id = {c.id: {"id": c.id, "name": c.full_name or "", "image": c.profile_image_url or ""} for c in found}
    by_key = {key: by_id[cid] for key, cid in extra.items() if cid in by_id}
    by_key.update({c.mobile_key: by_id[c.id] for c in found if c.mobile_key})  # the oldest profile wins, like owner_of
    return by_id, by_key


def _line(row: models.CallRecord) -> dict[str, str]:
    """The SIM / line badge: "SIP 1001", or the mobile phone for an uploaded recording."""
    if row.provider == call_center.UPLOAD_PROVIDER:
        return {"type": "sim", "label": "মোবাইল সিম"}
    number = (row.sip_number or "").removeprefix("sip:").split("@")[0]
    return {"type": "sip", "label": f"SIP {number}" if number else (row.provider or "SIP")}


def _call_out(row: models.CallRecord, now: datetime) -> dict[str, Any]:
    return {"id": row.id, "kind": kind_of(row, now), "direction": row.direction or "out", "started_at": row.started_at,
            "duration_seconds": row.duration_seconds or 0, "user_id": row.user_id, "user_name": row.user.name if row.user else "",
            "line": _line(row), "note": row.note or "", "disposition": row.disposition or "",
            "recording_available": bool(row.recording_file),
            "message": bool(row.recording_file) and row.provider == call_center.MESSAGE_PROVIDER}


@router.get("/recents")
def recents(kind: str = "", q: str = "", user_id: str = "", tag: str = "", before: Optional[int] = None,
            db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    """One page of the call list, newest first. `before` = the last call id of the page before."""
    base = call_center.scope_query(db.query(C), db, user)
    if user_id:
        if not call_center.may_see_user(db, user, user_id):
            raise HTTPException(status_code=403, detail="এই কর্মীর কল দেখার অনুমতি নেই")
        base = base.filter(C.user_id == user_id)
    if kind:
        base = base.filter(_kind_clause(kind))
    if tag.strip():
        keys = [k for (k,) in _tag_query(db, user).filter(models.CallNumberTag.label == tag.strip())
                .with_entities(models.CallNumberTag.phone_key).distinct().limit(300)]
        base = base.filter(or_(*[_number_clause(k) for k in keys])) if keys else base.filter(C.id < 0)
    text = q.strip()[:80]
    if text:
        like = f"%{text}%"
        conds = [C.phone.ilike(like), C.note.ilike(like), C.sip_number.ilike(like),
                 C.customer.has(models.Customer.full_name.ilike(like)), C.user.has(models.User.name.ilike(like))]
        if len(contact_keys.phone_key(text)) >= 4:
            conds.append(C.phone.ilike(f"%{contact_keys.phone_key(text)[-10:]}%"))
        base = base.filter(or_(*conds))
    if before:
        # the cursor call is looked up inside the person's own scope
        last = call_center.scope_query(db.query(C), db, user).filter(C.id == before).first()
        if last is None:
            raise HTTPException(status_code=400, detail="তালিকা আবার লোড করুন")
        base = base.filter(or_(C.started_at < last.started_at, and_(C.started_at == last.started_at, C.id < last.id)))
    rows = (base.options(joinedload(C.user), joinedload(C.customer))
            .order_by(C.started_at.desc(), C.id.desc()).limit(PAGE + 1).all())
    more = len(rows) > PAGE
    rows = rows[:PAGE]

    groups: list[list[models.CallRecord]] = []
    signature = None
    for row in rows:
        mine = (row.started_at.date() if row.started_at else None, row.user_id, number_key(row.phone))
        if mine != signature:
            groups.append([])
            signature = mine
        groups[-1].append(row)
    if more and len(groups) > 1:
        groups.pop()  # this entry may continue on the next page: it comes there whole
    now = models.bd_now()
    shown = [row for group in groups for row in group]
    by_id, by_key = _contacts_of(db, user, shown)
    tags = _tags_of(db, user, {number_key(row.phone) for row in shown})
    items = []
    for group in groups:
        first = group[0]
        contact = by_id.get(first.customer_id) or by_key.get(contact_keys.phone_key(first.phone))
        items.append({
            "id": first.id, "day": first.started_at.date().isoformat() if first.started_at else "",
            "phone": first.phone or "", "contact": contact, "count": len(group),
            "name": contact["name"] if contact else "",
            "callable": len(contact_keys.phone_key(first.phone)) >= 3, "savable": contact_keys.valid_phone(first.phone),
            "tags": tags.get(number_key(first.phone), []),
            "user_id": first.user_id, "user_name": first.user.name if first.user else "",
            "line": _line(first), "calls": [_call_out(r, now) for r in group],
        })
    return {"items": items, "next": shown[-1].id if more and shown else None}


@router.get("/recents/history")
def number_history(phone: str, db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    """Every call with one number (that this person may see), with the counts per kind."""
    now = models.bd_now()
    calls = [_call_out(row, now) for row in _calls_with(db, user, phone[:40])]
    counts: dict[str, int] = {}
    for call in calls:
        counts[call["kind"]] = counts.get(call["kind"], 0) + 1
    return {"total": len(calls), "counts": counts, "talk_seconds": sum(c["duration_seconds"] for c in calls),
            "items": calls[:HISTORY_MAX]}


@router.get("/tags")
def tag_labels(db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    """The tags this person may use as a filter / pick again, most used first."""
    rows = (_tag_query(db, user).with_entities(models.CallNumberTag.label, func.count(models.CallNumberTag.id))
            .group_by(models.CallNumberTag.label).order_by(func.count(models.CallNumberTag.id).desc()).limit(50).all())
    return {"items": [{"label": label, "count": count} for label, count in rows]}


def _number_or_404(db: Session, user: models.User, phone: str) -> list[models.CallRecord]:
    rows = _calls_with(db, user, phone)
    if not rows or not number_key(phone):
        raise HTTPException(status_code=404, detail="এই নম্বরের কোনো কল আপনার তালিকায় নেই")
    return rows


def _add_tag(db: Session, user: models.User, phone: str, label: str) -> None:
    label = " ".join(label.split())
    if not label:
        raise HTTPException(status_code=400, detail="ট্যাগের নাম লিখুন")
    if len(label) > 40:
        raise HTTPException(status_code=400, detail="ট্যাগ সর্বোচ্চ ৪০ অক্ষর")
    key = number_key(phone)
    have = _tags_of(db, user, {key}).get(key, [])
    if label.casefold() in {x.casefold() for x in have}:
        return
    if len(have) >= TAGS_PER_NUMBER:
        raise HTTPException(status_code=400, detail="একটি নম্বরে সর্বোচ্চ ১০টি ট্যাগ দেওয়া যায়")
    db.add(models.CallNumberTag(phone_key=key, label=label, created_by=user.id))
    db.flush()


class TagIn(BaseModel):
    phone: str = Field(max_length=40)
    label: str = Field(max_length=120)


@router.post("/tags")
def add_tag(payload: TagIn, db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    _number_or_404(db, user, payload.phone)
    _add_tag(db, user, payload.phone, payload.label)
    db.commit()
    key = number_key(payload.phone)
    return {"tags": _tags_of(db, user, {key}).get(key, [])}


@router.delete("/tags")
def remove_tag(phone: str, label: str, db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    key = number_key(phone[:40])
    for tag in _tag_query(db, user).filter(models.CallNumberTag.phone_key == key).all():
        if tag.label.casefold() == label.strip().casefold():
            db.delete(tag)
    db.commit()
    return {"tags": _tags_of(db, user, {key}).get(key, [])}


class ContactIn(BaseModel):
    phone: str = Field(max_length=40)
    name: str = Field(min_length=1, max_length=120)
    tags: list[str] = Field(default_factory=list, max_length=TAGS_PER_NUMBER)


@router.post("/contacts")
def add_contact(payload: ContactIn, db: Session = Depends(get_db), user: models.User = Depends(section_user)):
    """কন্টাক্টে যোগ: a number of the list becomes a guest profile. With guests.manage → a guest of the person's group;
    with only tasks.manual_entry (communicator) → a manual lead assigned to them, so the guest is theirs to see."""
    rows = _number_or_404(db, user, payload.phone)
    name = " ".join(payload.name.split())
    if not name:
        raise HTTPException(status_code=400, detail="নাম লিখুন")
    phone = str(payload.phone).strip()
    if error := contact_keys.contact_error(phone=phone):
        raise HTTPException(status_code=400, detail=error)
    owner = guest_contacts.owner_of(db, "phone", phone)
    if owner is not None:
        if permissions.customer_visible(db, user, owner.id):
            raise HTTPException(status_code=409, detail=f"নম্বরটি আগেই “{owner.full_name or phone}” নামে সেভ আছে")
        raise HTTPException(status_code=409, detail="নম্বরটি আগেই অন্য কারও অতিথি হিসেবে সেভ আছে — এডমিনকে বলুন")
    if permissions.has_perm(db, user, "guests.manage"):
        customer = models.Customer(full_name=name, mobile=phone)
        db.add(customer)
        db.flush()
        permissions.link_customer(db, customer.id, permissions.actor_group_id(db, user))
        customer_id = customer.id
    elif permissions.has_perm(db, user, "tasks.manual_entry"):
        from .tasks import _create_manual_lead_record

        task, _assigned, _auto = _create_manual_lead_record(db, user, schemas.ManualLeadCreate(
            data={"full_name": name, "mobile": phone}, assigned_to=user.id, allow_duplicate=True))
        customer_id = task.customer_id
    else:
        raise HTTPException(status_code=403, detail="কন্টাক্টে যোগ করার অনুমতি নেই")
    db.flush()
    # link the earlier calls — a colleague's call only when that colleague may see the guest too
    may: dict[str, bool] = {}
    for row in rows:
        if row.customer_id or not row.user_id:
            continue
        if row.user_id not in may:
            may[row.user_id] = row.user_id == user.id or permissions.customer_visible(db, row.user, customer_id)
        if may[row.user_id]:
            row.customer_id = customer_id
    for label in payload.tags:
        if label.strip():
            _add_tag(db, user, phone, label)
    db.commit()
    key = number_key(phone)
    return {"contact": {"id": customer_id, "name": name, "image": ""}, "tags": _tags_of(db, user, {key}).get(key, [])}
