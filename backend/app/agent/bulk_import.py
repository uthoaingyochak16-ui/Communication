"""Bulk import: several rows of a (Google) sheet → entries in the software.

Two steps, so nothing is written without a human confirming:

1. ``preview`` maps the sheet columns to the target module's fields (by
   header name, Bangla or English), checks every row (required fields, phone
   / e-mail format, duplicates in the software and inside the sheet) and
   says where the data will go.
2. ``commit`` (only with confirm=true) writes the chosen rows into that
   module — through the same rules as the normal forms:

   * ``manual_leads``  → Tasks → manual lead (tasks.manual_entry)
   * ``guests``        → Guest profiles (guests.manage)
   * ``registrations`` → one program's registration list (events.registrations_edit
                          in that program's group); each becomes a lead like a
                          form submission, attributed to the importer.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import contact_keys, models, permissions

MAX_IMPORT_ROWS = 500

TARGETS = {
    "manual_leads": {"label": "করণীয় → ম্যানুয়াল লিড", "route": "/admin/tasks?tab=data_entries"},
    "guests": {"label": "অতিথির প্রোফাইল", "route": "/admin/customers"},
    "registrations": {"label": "প্রোগ্রামের রেজিস্ট্রেশন", "route": "/admin/events"},
}

# target field → header aliases (compared without spaces / punctuation)
ALIASES: dict[str, tuple[str, ...]] = {
    "full_name": ("name", "fullname", "guestname", "নাম", "পুরোনাম", "অতিথিরনাম", "guest", "customer", "customername"),
    "mobile": ("mobile", "phone", "phonenumber", "mobilenumber", "contact", "contactnumber", "cell", "মোবাইল", "ফোন",
               "মোবাইলনম্বর", "ফোননম্বর", "নম্বর", "whatsapp"),
    "email": ("email", "emailaddress", "mail", "ইমেইল", "ইমেল"),
    "age": ("age", "বয়স", "বয়স"),
    "date_of_birth": ("dob", "dateofbirth", "birthdate", "birthday", "জন্মতারিখ"),
    "profession": ("profession", "occupation", "job", "পেশা"),
    "location": ("location", "address", "area", "district", "city", "thana", "upazila", "এলাকা", "ঠিকানা", "জেলা", "থানা"),
    "remarks": ("remarks", "remark", "note", "notes", "comment", "comments", "problem", "মন্তব্য", "সমস্যা", "নোট"),
    "father_name": ("fathername", "father", "পিতারনাম", "বাবারনাম"),
    "mother_name": ("mothername", "mother", "মাতারনাম", "মায়েরনাম"),
}
LEAD_FIELDS = ["full_name", "mobile", "email", "age", "date_of_birth", "profession", "location", "remarks"]
GUEST_FIELDS = ["full_name", "mobile", "email", "age", "profession", "location", "father_name", "mother_name"]
FIELD_LABELS = {
    "full_name": "নাম", "mobile": "মোবাইল", "email": "ইমেইল", "age": "বয়স", "date_of_birth": "জন্ম তারিখ",
    "profession": "পেশা", "location": "এলাকা", "remarks": "মন্তব্য", "father_name": "পিতার নাম", "mother_name": "মাতার নাম",
}


def _norm(text: Any) -> str:
    return "".join(ch for ch in str(text or "").lower() if ch.isalnum())


def target_fields(db: Session, target: str, project: Optional[models.Project]) -> list[dict]:
    """[{key, label, required}] the columns can be mapped to."""
    if target == "registrations" and project is not None:
        return [{"key": f.key, "label": f.label, "required": bool(f.required) or f.key == "mobile" or f.type == "tel"}
                for f in sorted(project.form_fields, key=lambda f: f.position or 0)]
    keys = GUEST_FIELDS if target == "guests" else LEAD_FIELDS
    return [{"key": k, "label": FIELD_LABELS[k], "required": k in ("full_name", "mobile")} for k in keys]


def auto_map(columns: list[str], fields: list[dict]) -> dict[str, str]:
    """{column index (str): field key} — exact key/label match first, then aliases."""
    mapping: dict[str, str] = {}
    used: set[str] = set()
    norm_cols = [_norm(c) for c in columns]
    alias_norm = {k: {_norm(a) for a in v} for k, v in ALIASES.items()}
    for field in fields:
        candidates = {_norm(field["key"]), _norm(field["label"])} | alias_norm.get(field["key"], set())
        # a form field whose label is e.g. "মোবাইল নম্বর" also accepts the mobile aliases
        for generic, aliases in alias_norm.items():
            if _norm(field["label"]) in aliases or _norm(field["key"]) in aliases:
                candidates |= aliases | {generic}
        for i, col in enumerate(norm_cols):
            if str(i) in mapping or field["key"] in used or not col:
                continue
            if col in candidates:
                mapping[str(i)] = field["key"]
                used.add(field["key"])
    return mapping


def guess_target(message: str, db: Session, user) -> tuple[str, Optional[str]]:
    text = (message or "").lower()
    for project in permissions.scope_projects(db.query(models.Project), db, user).order_by(models.Project.created_at.desc()).limit(300):
        if project.name and project.name.lower() in text:
            return "registrations", project.id
    if any(w in text for w in ("registration", "রেজিস্ট্রেশন", "নিবন্ধন")):
        return "registrations", None
    if any(w in text for w in ("guest", "অতিথি", "প্রোফাইল", "profile")):
        return "guests", None
    return "manual_leads", None


def _check_access(db: Session, user, target: str, project: Optional[models.Project]) -> None:
    if target == "manual_leads" and not permissions.has_perm(db, user, "tasks.manual_entry"):
        raise HTTPException(status_code=403, detail="ম্যানুয়াল লিড এন্ট্রির অনুমতি নেই")
    if target == "guests" and not (permissions.is_legacy_admin(user) or permissions.has_perm(db, user, "guests.manage")):
        raise HTTPException(status_code=403, detail="অতিথির প্রোফাইল তৈরির অনুমতি নেই")
    if target == "registrations":
        if project is None:
            raise HTTPException(status_code=400, detail="কোন প্রোগ্রামে রেজিস্ট্রেশন যাবে তা বাছাই করুন")
        if not permissions.project_visible(db, user, project) or not permissions.can_edit_registrations(db, user, project):
            raise HTTPException(status_code=403, detail="এই প্রোগ্রামে রেজিস্ট্রেশন যোগ করার অনুমতি নেই")


def _row_values(row: list[Any], columns: list[str], mapping: dict[str, str]) -> tuple[dict, dict]:
    """(mapped {field: value}, unmapped {column label: value})"""
    mapped, extra = {}, {}
    for i, col in enumerate(columns):
        value = str(row[i] if i < len(row) and row[i] is not None else "").strip()
        if not value:
            continue
        key = mapping.get(str(i))
        if key:
            mapped[key] = value
        elif col:
            extra[str(col)[:80]] = value[:2000]
    return mapped, extra


def _validate_row(db: Session, user, target: str, project, fields: list[dict], values: dict,
                  seen_phones: set, seen_emails: set) -> tuple[str, str]:
    """(status, message): ok | duplicate | exists | error"""
    for field in fields:
        if field["required"] and not values.get(field["key"]):
            return "error", f'"{field["label"]}" খালি'
    mobile = values.get("mobile", "")
    email = values.get("email", "")
    if mobile and not contact_keys.valid_phone(mobile):
        return "error", "মোবাইল নম্বর সঠিক নয়"
    if email and not contact_keys.valid_email(email):
        return "error", "ইমেইল সঠিক নয়"
    phone_key = contact_keys.phone_key(mobile) if mobile else ""
    email_key = contact_keys.email_key(email) if email else ""
    if (phone_key and phone_key in seen_phones) or (email_key and email_key in seen_emails):
        return "duplicate", "এই sheet-এ একই নম্বর / ইমেইল আগেও আছে"
    if phone_key:
        seen_phones.add(phone_key)
    if email_key:
        seen_emails.add(email_key)
    if target == "registrations" and project is not None:
        conds = []
        if phone_key:
            conds.append(models.Registration.mobile_key == phone_key)
        if email_key:
            conds.append(models.Registration.email_key == email_key)
        if conds:
            from sqlalchemy import or_
            if db.query(models.Registration.id).filter(models.Registration.project_id == project.id, or_(*conds)).first():
                return "exists", "এই প্রোগ্রামে আগেই রেজিস্ট্রেশন আছে"
        return "ok", ""
    if phone_key or email_key:
        from ..routers.tasks import _duplicate_lead_matches
        matches = _duplicate_lead_matches(db, user, mobile, email)
        if matches:
            who = matches[0].get("full_name") or "একজন অতিথি"
            return ("exists" if target == "guests" else "duplicate"), f"আগেই আছে: {who}"
    return "ok", ""


def preview(db: Session, user, columns: list[str], rows: list[list[Any]], target: str,
            project_id: Optional[str] = None, mapping: Optional[dict[str, str]] = None) -> dict:
    if target not in TARGETS:
        raise HTTPException(status_code=400, detail="কোন module-এ এন্ট্রি যাবে তা ঠিক নয়")
    project = db.get(models.Project, project_id) if project_id else None
    if target != "registrations" or project is not None:
        _check_access(db, user, target, project)
    fields = target_fields(db, target, project)
    field_keys = {f["key"] for f in fields}
    if mapping:
        mapping = {str(k): v for k, v in mapping.items() if v in field_keys}
    else:
        mapping = auto_map(columns, fields)
    out_rows, seen_p, seen_e = [], set(), set()
    counts = {"ok": 0, "duplicate": 0, "exists": 0, "error": 0}
    for index, row in enumerate(rows[:MAX_IMPORT_ROWS]):
        values, extra = _row_values(row, columns, mapping)
        if not values and not extra:
            continue
        status, message = ("error", "প্রোগ্রাম বাছাই করুন") if target == "registrations" and project is None else \
            _validate_row(db, user, target, project, fields, values, seen_p, seen_e)
        counts[status] += 1
        out_rows.append({"index": index, "values": values, "extra": extra, "status": status, "message": message})
    projects = [
        {"id": p.id, "name": p.name}
        for p in permissions.scope_projects(db.query(models.Project), db, user).order_by(models.Project.created_at.desc()).limit(200)
        if permissions.can_edit_registrations(db, user, p)
    ]
    return {
        "target": target, "target_label": TARGETS[target]["label"], "project_id": project.id if project else None,
        "project_name": project.name if project else "", "fields": fields, "mapping": mapping, "columns": columns,
        "rows": out_rows, "counts": counts, "too_many": len(rows) > MAX_IMPORT_ROWS, "projects": projects,
        "targets": [{"key": k, "label": v["label"]} for k, v in TARGETS.items()],
    }


def commit(db: Session, user, columns: list[str], rows: list[list[Any]], target: str, project_id: Optional[str],
           mapping: dict[str, str], indexes: list[int], allow_duplicates: bool = False) -> dict:
    project = db.get(models.Project, project_id) if project_id else None
    _check_access(db, user, target, project)
    fields = target_fields(db, target, project)
    field_keys = {f["key"] for f in fields}
    mapping = {str(k): v for k, v in (mapping or {}).items() if v in field_keys} or auto_map(columns, fields)
    wanted = set(indexes or [])
    results = {"created": 0, "skipped": 0, "failed": 0, "details": []}
    seen_p, seen_e = set(), set()
    for index, row in enumerate(rows[:MAX_IMPORT_ROWS]):
        if index not in wanted:
            continue
        values, extra = _row_values(row, columns, mapping)
        status, message = _validate_row(db, user, target, project, fields, values, seen_p, seen_e)
        if status == "error" or (status in ("duplicate", "exists") and not allow_duplicates) or (status == "exists" and target != "manual_leads"):
            results["skipped"] += 1
            results["details"].append({"index": index, "status": "skipped", "message": message or "বাদ"})
            continue
        try:
            if target == "manual_leads":
                _create_lead(db, user, values, extra)
            elif target == "guests":
                _create_guest(db, user, values, extra)
            else:
                _create_registration(db, user, project, values, extra)
            results["created"] += 1
            results["details"].append({"index": index, "status": "created", "message": ""})
        except HTTPException as exc:
            db.rollback()
            results["failed"] += 1
            results["details"].append({"index": index, "status": "failed", "message": str(exc.detail)})
        except Exception as exc:  # noqa: BLE001 — one bad row must not stop the rest
            db.rollback()
            results["failed"] += 1
            results["details"].append({"index": index, "status": "failed", "message": str(exc)[:200]})
    results["route"] = TARGETS[target]["route"] if target != "registrations" or project is None else f"/admin/projects/{project.id}?tab=registrations"
    return results


# ── writers (the same rules as the normal forms) ──────────────────────────


def _create_lead(db: Session, user, values: dict, extra: dict) -> None:
    from .. import schemas
    from ..routers.tasks import create_manual_lead

    data = {k: v for k, v in values.items()}
    labels = {}
    for label, value in extra.items():
        key = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_") or f"field_{len(labels) + 1}"
        while key in data:
            key += "_x"
        data[key] = value
        labels[key] = label
    if labels:
        data["manual_field_labels"] = labels
    data["source"] = "Sheet import"
    create_manual_lead(schemas.ManualLeadCreate(data=data, allow_duplicate=True), db=db, current_user=user)


def _create_guest(db: Session, user, values: dict, extra: dict) -> None:
    from ..routers.public import _find_or_create_customer

    customer = _find_or_create_customer(db, values)
    if customer is None:
        raise HTTPException(status_code=400, detail="মোবাইল বা ইমেইল লাগবে")
    for key in ("father_name", "mother_name"):
        if values.get(key) and not getattr(customer, key, ""):
            setattr(customer, key, values[key])
    if extra:
        merged = dict(customer.extra_data or {})
        for label, value in extra.items():
            merged.setdefault(label, value)
        customer.extra_data = merged
    permissions.link_customer(db, customer.id, permissions.actor_group_id(db, user))
    db.commit()


def _create_registration(db: Session, user, project: models.Project, values: dict, extra: dict) -> None:
    from datetime import datetime

    from .. import counters
    from ..models import BD_TZ
    from ..routers.public import _find_or_create_customer, _promote_to_lead

    data = dict(values)
    for label, value in extra.items():  # columns without a form field are kept too
        data.setdefault(label, value)
    if not counters.take_seat(db, project.id):
        raise HTTPException(status_code=400, detail="প্রোগ্রামের রেজিস্ট্রেশন সংখ্যা পূর্ণ")
    customer = _find_or_create_customer(db, data, {f.key: f.label for f in project.form_fields})
    if customer is not None:
        permissions.link_customer(db, customer.id, project.group_id)
    registration = models.Registration(
        project_id=project.id, data=data, customer_id=customer.id if customer else None,
        program_date=project.event_date, entered_by=user.id, created_at=datetime.now(BD_TZ),
    )
    db.add(registration)
    db.flush()
    _promote_to_lead(db, project, registration, customer)
    db.commit()
