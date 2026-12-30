"""Leads: edit the lead form (any lead — program registration, manual, social, partner), edit a filled
follow-up form, and merge two leads of the same guest.

Who may do what
- Lead form (task list → লিড এডিট): the person who entered the lead, a Super Admin, or an admin of the lead's
  group ("tasks.assign" there). A program registration's "entered by" is the staff whose share link was used;
  a guest who registered themself has none, so only admins.
- Filled follow-up form (guest profile → history → সম্পাদনা): ONLY the person who filled it.
- Merge (guest profile → All Leads, drag one lead onto another): whoever may edit BOTH leads' forms.

A lead is either a Registration ("reg-<id>") or the root Task of a manual / social / partner lead ("task-<id>").
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from . import contact_keys, models, permissions, stages
from .models import BD_TZ

PROTECTED_KEYS = {"family_member_id", "family_relation", "family_reverse_relation", "source", "lead_source",
                  "source_platform", "manual_field_labels"}
STANDARD_LABELS = {
    "full_name": "নাম", "mobile": "মোবাইল নম্বর", "email": "ইমেইল", "location": "ঠিকানা / এলাকা",
    "profession": "পেশা", "age": "বয়স", "remarks": "মন্তব্য",
}
# same meaning, different words on different forms
_CANON = [
    ("name", re.compile(r"(^|[^a-z])(full[\s_]*)?name([^a-z]|$)|^নাম|পূর্ণ নাম", re.I)),
    ("mobile", re.compile(r"phone|mobile|ফোন|মোবাইল", re.I)),
    ("email", re.compile(r"e-?mail|ইমেইল", re.I)),
]
_NOT_NAME = re.compile(r"father|mother|spouse|guardian|পিতা|মাতা|বাবা|স্বামী|স্ত্রী", re.I)


# ── which lead ───────────────────────────────────────────────────────────────

def lead_of_task(db: Session, task: models.Task) -> tuple[str, Any]:
    """("reg", Registration) or ("task", root Task) of the lead this task belongs to."""
    if task.registration_id:
        reg = db.get(models.Registration, task.registration_id)
        if reg is not None:
            return "reg", reg
    root = task
    if task.root_task_id and task.root_task_id != task.id:
        root = db.get(models.Task, task.root_task_id) or task
    if root.manual_lead_data and not root.followup_id and not root.registration_id:
        return "task", root
    raise HTTPException(status_code=400, detail="এই করণীয়টি কোনো লিডের নয় — সম্পাদনার মতো লিড ফর্ম নেই")


def lead_key(kind: str, obj) -> str:
    return f"{kind}-{obj.id}"


def parse_lead(db: Session, customer_id: str, lead_id: str) -> tuple[str, Any]:
    match = re.fullmatch(r"(reg|task)-(\d+)", str(lead_id or ""))
    if not match:
        raise HTTPException(status_code=400, detail="লিড চেনা যায়নি")
    kind, num = match.group(1), int(match.group(2))
    if kind == "reg":
        obj = db.get(models.Registration, num)
        ok = obj is not None and obj.customer_id == customer_id
    else:
        obj = db.get(models.Task, num)
        ok = (obj is not None and obj.customer_id == customer_id and bool(obj.manual_lead_data)
              and not obj.followup_id and not obj.registration_id)
    if not ok:
        raise HTTPException(status_code=404, detail="লিড পাওয়া যায়নি")
    return kind, obj


def lead_tasks(db: Session, kind: str, obj) -> list[models.Task]:
    """Every task (the lead itself and its follow-ups) of a lead."""
    if kind == "reg":
        return db.query(models.Task).filter(models.Task.registration_id == obj.id).all()
    return db.query(models.Task).filter(or_(models.Task.id == obj.id, models.Task.root_task_id == obj.id)).all()


def _lead_group(db: Session, kind: str, obj) -> Optional[str]:
    from .routers.tasks import _task_group_id

    if kind == "reg":
        return db.query(models.Project.group_id).filter(models.Project.id == obj.project_id).scalar()
    return _task_group_id(db, obj)


def entered_by(kind: str, obj) -> Optional[str]:
    return obj.entered_by if kind == "reg" else obj.created_by


def can_edit_lead(db: Session, user: models.User, kind: str, obj) -> bool:
    """The person who entered the lead, a Super Admin, or an admin of the lead's group."""
    if user.is_super_admin or permissions.is_legacy_admin(user):
        return True
    if entered_by(kind, obj) == user.id:
        return True
    group_id = _lead_group(db, kind, obj)
    if group_id:
        return permissions.has_group_perm(db, user, group_id, "tasks.assign")
    return permissions.has_perm(db, user, "tasks.assign")  # a global lead: whoever may assign tasks


# ── the lead form ────────────────────────────────────────────────────────────

def lead_form(db: Session, kind: str, obj) -> dict:
    """Fields (key, label, type, options, required) and current values of a lead's form."""
    if kind == "reg":
        project = obj.project
        data = dict(obj.data or {})
        fields = []
        known = set()
        for f in (project.form_fields if project else []):
            known.add(f.key)
            fields.append({"key": f.key, "label": f.label, "type": f.type or "text",
                           "options": list(f.options or []), "required": bool(f.required or f.type == "tel")})
        for key in data:
            if key not in known and not str(key).startswith("_"):
                fields.append({"key": key, "label": key, "type": "text", "options": [], "required": False})
        values = {f["key"]: "" if data.get(f["key"]) is None else data.get(f["key"]) for f in fields}
        return {"kind": "registration", "lead_id": lead_key(kind, obj),
                "title": project.name if project else "প্রোগ্রাম রেজিস্ট্রেশন", "fields": fields, "data": values}
    data = dict(obj.manual_lead_data or {})
    labels = dict(data.get("manual_field_labels") or {})
    fields = []
    for key in ("full_name", "mobile", "email", "location", "profession", "age", "remarks"):
        fields.append({"key": key, "label": labels.get(key) or STANDARD_LABELS[key],
                       "type": {"mobile": "tel", "email": "email", "age": "number", "remarks": "textarea"}.get(key, "text"),
                       "options": [], "required": key in ("full_name", "mobile")})
    for key in data:
        if key in STANDARD_LABELS or key in PROTECTED_KEYS or str(key).startswith("_"):
            continue
        fields.append({"key": key, "label": labels.get(key) or key, "type": "text", "options": [], "required": False})
    values = {f["key"]: "" if data.get(f["key"]) is None else data.get(f["key"]) for f in fields}
    source = str(data.get("source") or "")
    title = f"Social ({source})" if source in ("Messenger", "WhatsApp") else (
        "Partner API" if obj.title.startswith("Partner lead") else "ম্যানুয়াল লিড")
    return {"kind": "manual", "lead_id": lead_key(kind, obj), "title": title, "fields": fields, "data": values}


MAX_VALUE = 4000


def save_registration_form(db: Session, reg: models.Registration, values: dict) -> None:
    """Same rules as Programs → Registrations edit: answers only; Reg ID, date and payment stay."""
    project = reg.project
    field_types = {f.key: f.type for f in (project.form_fields if project else [])}
    data = dict(reg.data or {})
    for raw_key, value in values.items():
        key = str(raw_key).strip()
        if not key or len(key) > 80 or key.startswith("_"):
            continue
        if isinstance(value, (dict, list)):
            raise HTTPException(status_code=400, detail="শুধু লেখা বা সংখ্যা রাখা যাবে")
        text = "" if value is None else str(value).strip()
        if len(text) > MAX_VALUE:
            raise HTTPException(status_code=400, detail=f"একটি ঘরে সর্বোচ্চ {MAX_VALUE} অক্ষর")
        kind = field_types.get(key, "")
        if text and (kind == "tel" or key == "mobile") and not contact_keys.valid_phone(text):
            raise HTTPException(status_code=400, detail=contact_keys.PHONE_HINT)
        if text and (kind == "email" or key == "email") and not contact_keys.valid_email(text):
            raise HTTPException(status_code=400, detail=contact_keys.EMAIL_HINT)
        if not text and kind == "tel":
            raise HTTPException(status_code=400, detail="মোবাইল নম্বর খালি রাখা যাবে না")
        data[key] = text
    reg.data = data  # reassign so SQLAlchemy notices the JSON change
    if reg.customer_id:
        customer = db.get(models.Customer, reg.customer_id)
        if customer is not None:
            for key in ("full_name", "email", "location", "profession"):
                if str(values.get(key) or "").strip():
                    setattr(customer, key, str(values[key]).strip())


# ── the filled follow-up form ────────────────────────────────────────────────

def filled_by(db: Session, task: models.Task) -> Optional[str]:
    """Who filled this completed task's follow-up form (older rows: the call log's person, else the assignee)."""
    if task.completed_by:
        return task.completed_by
    logged = (db.query(models.CallLog.executive_id)
              .filter(models.CallLog.task_id == task.id, models.CallLog.executive_id.is_not(None))
              .order_by(models.CallLog.id.asc()).first())
    return logged[0] if logged else task.assigned_to


def edit_followup_form(db: Session, user: models.User, task: models.Task, data: dict) -> None:
    if task.status != "completed":
        raise HTTPException(status_code=400, detail="ফলোআপ ফর্ম এখনো পূরণ হয়নি — সম্পন্ন করার পরে সম্পাদনা করা যায়")
    if filled_by(db, task) != user.id:
        raise HTTPException(status_code=403, detail="শুধু যিনি এই ফলোআপ ফর্ম পূরণ করেছেন, তিনিই সম্পাদনা করতে পারেন")
    if "stage" in data:
        new_stage = str(data["stage"] or "").strip()
        if not new_stage or not stages.is_valid(db, new_stage):
            raise HTTPException(status_code=400, detail="স্টেজ অবশ্যই তালিকাভুক্ত মানগুলোর একটি হতে হবে")
        if task.stage == stages.DROP_STAGE and new_stage != stages.DROP_STAGE:
            # un-dropping needs a new next follow-up date, which this form does not have
            raise HTTPException(status_code=400, detail="Dropped থেকে অন্য স্টেজে সম্পাদনায় ফেরানো যায় না; নতুন ফলোআপ দিন")
        data["stage"] = new_stage
    becomes_dropped = data.get("stage") == stages.DROP_STAGE and task.stage != stages.DROP_STAGE
    if becomes_dropped:  # user's rule 2026-12-03: Dropped can be chosen when the form is edited too
        if not str(data.get("drop_reason") or "").strip():
            raise HTTPException(status_code=400, detail="বাদ দেওয়ার কারণ (Drop reason) লিখুন")
        data["followup_reason"] = ""
        data.pop("next_following_date", None)
        task.next_following_date = None
    dropped = (data.get("stage") or task.stage) == stages.DROP_STAGE
    if dropped and "drop_reason" in data and not str(data["drop_reason"] or "").strip():
        raise HTTPException(status_code=400, detail="বাদ দেওয়ার কারণ (Drop reason) খালি রাখা যাবে না")
    if not dropped and "followup_reason" in data and not str(data["followup_reason"] or "").strip():
        raise HTTPException(status_code=400, detail="পরবর্তী ফলোআপের মন্তব্য খালি রাখা যাবে না")
    if "age" in data and data["age"] not in (None, ""):
        try:
            data["age"] = int(str(data["age"]).translate(contact_keys.BN_DIGITS))
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="বয়স পূর্ণ সংখ্যা হতে হবে") from None
        if not 0 <= data["age"] <= 130:
            raise HTTPException(status_code=400, detail="বয়স ০ থেকে ১৩০ এর মধ্যে দিন")
    elif "age" in data:
        data["age"] = None

    call_received = data.pop("call_received", None)
    call_seconds = data.pop("call_seconds", None)
    old_reason = task.followup_reason or ""
    for field in ("stage", "customer_problem", "executive_remarks", "followup_reason", "drop_reason",
                  "full_name_update", "location", "profession", "age"):
        if field in data:
            value = data[field]
            setattr(task, field, value.strip() if isinstance(value, str) else value)
    if "followup_extra_data" in data and isinstance(data["followup_extra_data"], dict):
        task.followup_extra_data = {str(k)[:120]: ("" if v is None else str(v))[:MAX_VALUE]
                                    for k, v in data["followup_extra_data"].items() if str(k).strip()}

    if call_received is None and "executive_remarks" in data:
        # the call log keeps the form's remarks too — never the old text (bug 2026-12-03)
        log = (db.query(models.CallLog).filter(models.CallLog.task_id == task.id)
               .order_by(models.CallLog.id.asc()).first())
        if log is not None:
            log.notes = task.executive_remarks or ""
    if call_received is not None:
        log = (db.query(models.CallLog).filter(models.CallLog.task_id == task.id)
               .order_by(models.CallLog.id.asc()).first())
        seconds = max(0, int(call_seconds or 0)) if call_received else 0
        if log is None:
            db.add(models.CallLog(task_id=task.id, customer_id=task.customer_id, executive_id=user.id,
                                  phone_number=(task.customer.mobile if task.customer else "") or "",
                                  received=call_received, duration_seconds=seconds, notes=task.executive_remarks or ""))
        else:
            log.received = call_received
            log.duration_seconds = seconds
            log.notes = task.executive_remarks or ""

    # the next follow-up this form scheduled shows its remarks: keep them in step
    if not becomes_dropped and "followup_reason" in data and (task.followup_reason or "") != old_reason and task.completed_at:
        root_id = task.root_task_id or task.id
        nxt = (db.query(models.Task)
               .filter(or_(models.Task.root_task_id == root_id, models.Task.id == root_id),
                       models.Task.followup_id.is_not(None), models.Task.status == "pending",
                       models.Task.id != task.id, models.Task.created_at >= task.completed_at)
               .order_by(models.Task.created_at.asc()).first())
        if nxt is not None:
            nxt.description = task.followup_reason
            followup = db.get(models.CustomerFollowUp, nxt.followup_id)
            if followup is not None and not followup.completed:
                followup.note = task.followup_reason

    # the guest profile follows the newest contact only
    if task.customer_id:
        newest = (db.query(models.Task.id)
                  .filter(models.Task.customer_id == task.customer_id, models.Task.status == "completed")
                  .order_by(models.Task.completed_at.desc()).first())
        if newest and newest[0] == task.id:
            from .routers.tasks import _apply_followup_cycle, _sync_task_to_customer

            _sync_task_to_customer(db, task)
            if becomes_dropped:  # the newest contact dropped: the cycle ends, open reminders closed (as on completing)
                _apply_followup_cycle(db, task)


# ── merge two leads ──────────────────────────────────────────────────────────

def _canon(label: str) -> str:
    text = str(label or "")
    for name, pattern in _CANON:
        if pattern.search(text) and not (name == "name" and _NOT_NAME.search(text)):
            if name == "name" and _CANON[1][1].search(text):
                continue
            return name
    return "".join(ch for ch in text.lower() if ch.isalnum())


def _same(a: object, b: object, canon: str) -> bool:
    a, b = str(a or "").strip(), str(b or "").strip()
    if canon == "mobile":
        return bool(contact_keys.phone_key(a)) and contact_keys.phone_key(a) == contact_keys.phone_key(b)
    if canon == "email":
        return a.lower() == b.lower()
    return " ".join(a.lower().split()) == " ".join(b.lower().split())


def labelled(kind: str, obj) -> list[tuple[str, str, str]]:
    """[(key, label, value)] of a lead's form, empty values / internal keys left out."""
    out = []
    if kind == "reg":
        labels = {f.key: f.label for f in (obj.project.form_fields if obj.project else [])}
        for key, value in (obj.data or {}).items():
            if value in (None, "", False) or str(key).startswith("_"):
                continue
            out.append((key, labels.get(key, key), str(value)))
        return out
    data = dict(obj.manual_lead_data or {})
    labels = dict(data.get("manual_field_labels") or {})
    for key, value in data.items():
        if value in (None, "") or key in PROTECTED_KEYS or str(key).startswith("_"):
            continue
        out.append((key, labels.get(key) or STANDARD_LABELS.get(key, key), str(value)))
    return out


def merged_data(target: list[tuple[str, str, str]], source: list[tuple[str, str, str]]) -> tuple[dict, dict]:
    """(changes to the target's raw data {key: value}, labels of new keys {key: label}).
    Same data → once; an empty target field → filled; a different value → kept beside it (unique)."""
    by_canon: dict[str, tuple[str, str]] = {}
    for key, label, value in target:
        by_canon.setdefault(_canon(label), (key, value))
        by_canon.setdefault(_canon(key), (key, value))
    current = {key: value for key, _label, value in target}
    changes: dict[str, str] = {}
    new_labels: dict[str, str] = {}
    for skey, slabel, svalue in source:
        canon = _canon(slabel) or _canon(skey)
        hit = by_canon.get(canon)
        if hit is None:
            key = slabel if slabel not in current else f"{slabel} (মার্জ)"
            if key in current and _same(current[key], svalue, canon):
                continue
            current[key] = svalue
            changes[key] = svalue
            new_labels[key] = slabel
            by_canon[canon] = (key, svalue)
            continue
        tkey, _ = hit
        tvalue = current.get(tkey, "")
        parts = [p.strip() for p in str(tvalue).split(" / ") if p.strip()]
        if not str(tvalue).strip():
            current[tkey] = changes[tkey] = svalue
        elif any(_same(p, svalue, canon) for p in parts):
            continue  # same data: never twice
        elif canon in ("mobile", "email", "name"):
            # a second number / e-mail / name: its own field, the main one stays valid
            extra_key = f"{slabel} (মার্জ)"
            if extra_key in current and _same(current[extra_key], svalue, canon):
                continue
            n = 2
            while extra_key in current:
                extra_key = f"{slabel} (মার্জ {n})"
                n += 1
            current[extra_key] = changes[extra_key] = svalue
            new_labels[extra_key] = f"{slabel} (মার্জ)"
        else:
            current[tkey] = changes[tkey] = f"{tvalue} / {svalue}"
    return changes, new_labels


def merged_sources(db: Session, customer_id: str) -> dict[str, models.LeadMerge]:
    rows = db.query(models.LeadMerge).filter(models.LeadMerge.customer_id == customer_id).all()
    return {row.source_lead: row for row in rows}


def merge_leads(db: Session, user: models.User, customer_id: str, source_id: str, target_id: str) -> dict:
    if source_id == target_id:
        raise HTTPException(status_code=400, detail="একই লিড নিজের সাথে মার্জ করা যায় না")
    done = merged_sources(db, customer_id)
    if source_id in done or target_id in done:
        raise HTTPException(status_code=400, detail="এই লিড আগেই অন্য লিডে মার্জ হয়েছে")
    skind, source = parse_lead(db, customer_id, source_id)
    tkind, target = parse_lead(db, customer_id, target_id)
    if not (can_edit_lead(db, user, skind, source) and can_edit_lead(db, user, tkind, target)):
        raise HTTPException(status_code=403, detail="দুটি লিডই সম্পাদনার অনুমতি থাকলে তবেই মার্জ করা যায় "
                                                    "(যিনি এন্ট্রি দিয়েছেন, সুপার এডমিন বা এডমিন)")
    from .routers.tasks import _close_followup_of, _task_group_id

    source_rows = labelled(skind, source)
    target_before = dict(target.data or {}) if tkind == "reg" else dict(target.manual_lead_data or {})
    changes, new_labels = merged_data(labelled(tkind, target), source_rows)
    if tkind == "reg":
        target.data = {**(target.data or {}), **changes}
    else:
        data = {**(target.manual_lead_data or {}), **changes}
        if new_labels:
            data["manual_field_labels"] = {**(data.get("manual_field_labels") or {}), **new_labels}
        target.manual_lead_data = data

    # the target lead's main task (follow-ups of the merged lead continue under it)
    if tkind == "reg":
        main = (db.query(models.Task).filter(models.Task.registration_id == target.id, models.Task.followup_id.is_(None))
                .order_by(models.Task.id.asc()).first())
        target_group = db.query(models.Project.group_id).filter(models.Project.id == target.project_id).scalar()
    else:
        main = target
        target_group = _task_group_id(db, target)
    removed = moved = 0
    for task in lead_tasks(db, skind, source):
        if task.status != "completed":
            _close_followup_of(db, task)  # off the task list: the merged lead's open work is the target's now
            db.delete(task)
            removed += 1
            continue
        # a contact already made is history of the same guest: it stays, under the target lead
        if tkind == "reg":
            task.registration_id, task.project_id = target.id, target.project_id
        else:
            task.registration_id, task.project_id = None, None
            task.group_id = target_group
        task.root_task_id = main.id if main is not None else None
        if skind == "task" and task.id == source.id:
            task.manual_lead_data = {}  # its form lives in the target lead now
        moved += 1
    db.add(models.LeadMerge(customer_id=customer_id, source_lead=source_id, target_lead=target_id, merged_by=user.id,
                            merged_at=datetime.now(BD_TZ),
                            source_data={label: value for _key, label, value in source_rows},
                            target_data_before=target_before))
    return {"ok": True, "target": target_id, "added": len(changes), "removed_tasks": removed, "moved_history": moved}
