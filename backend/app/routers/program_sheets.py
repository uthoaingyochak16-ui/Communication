"""Program-type sheets (প্রোগ্রাম → শিট → "প্রোগ্রামের ধরন অনুযায়ী"): ONE sheet per program type, one sub-tab each.

User's rules (2026-12-09):
* every type of the পরামর্শ (Suggestion) list has a sheet, empty or not;
* removing a type from the list never deletes its sheet (guests.program_type_sheet_types);
* the rows are what was filled in the guest profile's Programs tab (no copy: the same guest_program_entries rows),
  plus the registrations of an app program that was saved under this type — so a save / registration / উপস্থিত
  tick in the profile shows here at once, and an edit here shows in the profile;
* columns ক্রম, তারিখ, নাম, প্রোগ্রাম, সেশন নং, ফি, উপস্থিত, নোট — editable here (a profile row; a registration
  row only উপস্থিত).

View: `sheets.view`. Edit a cell: `guests.programs_edit`. উপস্থিত: `guests.attendance` or `guests.manage`.
Rows follow the guest scope (permissions.customer_scope_clause) and the group rule of hand-added programs
(guests.scope_program_entries): a group never sees or edits another group's guests here.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from .. import models, permissions
from ..auth import get_current_user, require_customer_access
from ..database import get_db
from .guests import _apply_attendance, program_type_sheet_types, same_program_name, saved_program_names, scope_program_entries

router = APIRouter(prefix="/api/program-sheets", tags=["program-sheets"])

GPE = models.GuestProgramEntry
REG = models.Registration
MAX_ROWS = 5000


def _require_view(db: Session, user: models.User) -> None:
    if not permissions.has_perm(db, user, "sheets.view"):
        raise HTTPException(status_code=403, detail="শিট দেখার অনুমতি আপনার নেই")


def _can_mark(db: Session, user: models.User) -> bool:
    return permissions.has_perm(db, user, "guests.attendance") or permissions.has_perm(db, user, "guests.manage")


def _can_edit(db: Session, user: models.User) -> bool:
    return permissions.has_perm(db, user, "guests.programs_edit")


def _entries(db: Session, user: models.User):
    q = scope_program_entries(db, user, db.query(GPE).filter(GPE.program_type != ""))
    clause = permissions.customer_scope_clause(db, user, GPE.customer_id)
    return q.filter(clause) if clause is not None else q


def _registrations(db: Session, user: models.User, query):
    q = query.filter(REG.status != "cancelled", REG.customer_id.is_not(None))
    hidden = permissions.hidden_project_ids_subquery(db, user)
    if hidden is not None:
        q = q.filter(REG.project_id.not_in(hidden))
    clause = permissions.customer_scope_clause(db, user, REG.customer_id)
    return q.filter(clause) if clause is not None else q


def _project_types(db: Session, user: models.User) -> dict[str, str]:
    """App program → the type it was last saved under in a guest profile (its registrations go to that sheet)."""
    out: dict[str, tuple] = {}
    rows = (_entries(db, user).filter(GPE.project_id.is_not(None))
            .with_entities(GPE.project_id, GPE.program_type, func.coalesce(GPE.program_date, GPE.created_at), GPE.id).all())
    for project_id, program_type, when, entry_id in rows:
        key = (when or datetime.min, entry_id)
        if project_id not in out or key > out[project_id][1]:
            out[project_id] = (program_type, key)
    return {pid: t for pid, (t, _) in out.items()}


def _paid_amount(project: Optional[models.Project], reg_complete: bool) -> Optional[int]:
    if project is not None and project.enable_payment and reg_complete and project.payment_amount:
        return int(project.payment_amount)
    return None


@router.get("/program-names")
def program_names(db: Session = Depends(get_db), me: models.User = Depends(require_customer_access)):
    """The guest profile's program dropdown: names typed under "অন্যান্য (Other)" before (guests.view)."""
    return {"names": saved_program_names(db, me)}


@router.get("")
def list_type_sheets(db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    """The sub-tabs: every type (list order, then removed ones) with its numbers."""
    _require_view(db, me)
    attended_sum = func.sum(case((GPE.attended.is_(True), 1), else_=0))
    stats: dict[str, dict] = {}
    for program_type, count, attended, fee in (_entries(db, me)
                                               .with_entities(GPE.program_type, func.count(GPE.id), attended_sum, func.sum(GPE.fee))
                                               .group_by(GPE.program_type).all()):
        stats[program_type] = {"rows": int(count or 0), "attended": int(attended or 0), "fee_total": int(fee or 0)}
    project_types = _project_types(db, me)
    if project_types:
        projects = {p.id: p for p in db.query(models.Project).filter(models.Project.id.in_(list(project_types)))}
        reg_attended = func.sum(case((REG.attended.is_(True), 1), else_=0))
        reg_paid = func.sum(case((REG.complete.is_(True), 1), else_=0))
        for project_id, count, attended, paid in (
            _registrations(db, me, db.query(REG.project_id, func.count(REG.id), reg_attended, reg_paid))
            .filter(REG.project_id.in_(list(project_types))).group_by(REG.project_id).all()
        ):
            s = stats.setdefault(project_types[project_id], {"rows": 0, "attended": 0, "fee_total": 0})
            s["rows"] += int(count or 0)
            s["attended"] += int(attended or 0)
            s["fee_total"] += (_paid_amount(projects.get(project_id), True) or 0) * int(paid or 0)
    items = []
    for program_type, in_list in program_type_sheet_types(db):
        s = stats.get(program_type, {"rows": 0, "attended": 0, "fee_total": 0})
        items.append({"program_type": program_type, "in_list": in_list, **s})
    return {"items": items, "can_mark": _can_mark(db, me), "can_edit": _can_edit(db, me)}


def _entry_row(entry: models.GuestProgramEntry, customer: Optional[models.Customer]) -> dict:
    return {
        "kind": "entry", "id": entry.id, "customer_id": entry.customer_id,
        "name": customer.full_name if customer else "", "mobile": customer.mobile if customer else "",
        "program": entry.program_name or (entry.project.name if entry.project else ""),
        "date": entry.program_date or entry.created_at, "fee": entry.fee, "session_no": entry.session_no,
        "attended": bool(entry.attended), "attend_count": int(entry.attend_count or 0), "note": entry.note or "",
        "source": "profile", "reg_id": "", "added_by": entry.creator.name if entry.creator else "",
    }


def _registration_row(reg: models.Registration, customer: Optional[models.Customer]) -> dict:
    data = reg.data or {}
    return {
        "kind": "registration", "id": reg.id, "customer_id": reg.customer_id,
        "name": (customer.full_name if customer else "") or str(data.get("full_name") or data.get("name") or ""),
        "mobile": (customer.mobile if customer else "") or str(data.get("mobile") or ""),
        "program": reg.project.name if reg.project else "",
        "date": reg.program_date or reg.created_at, "fee": _paid_amount(reg.project, reg.complete is not False),
        "session_no": None, "attended": bool(reg.attended), "attend_count": int(reg.attend_count or 0), "note": "",
        "source": "registration", "reg_id": reg.reg_id or "", "added_by": "",
    }


@router.get("/rows")
def type_sheet_rows(program_type: str = Query(..., min_length=1, max_length=80), db: Session = Depends(get_db),
                    me: models.User = Depends(get_current_user)):
    _require_view(db, me)
    known = {t for t, _ in program_type_sheet_types(db)}
    if program_type not in known:
        raise HTTPException(status_code=404, detail="এই ধরনের শিট নেই")
    entries = _entries(db, me).filter(GPE.program_type == program_type).order_by(GPE.id).limit(MAX_ROWS).all()
    project_ids = [pid for pid, t in _project_types(db, me).items() if t == program_type]
    regs = []
    if project_ids:
        regs = (_registrations(db, me, db.query(REG)).filter(REG.project_id.in_(project_ids))
                .order_by(REG.id).limit(MAX_ROWS).all())
    ids = {e.customer_id for e in entries} | {r.customer_id for r in regs if r.customer_id}
    customers = {c.id: c for c in db.query(models.Customer).filter(models.Customer.id.in_(ids))} if ids else {}
    rows = [_entry_row(e, customers.get(e.customer_id)) for e in entries]
    rows += [_registration_row(r, customers.get(r.customer_id)) for r in regs]
    rows.sort(key=lambda r: (r["date"] or datetime.min, r["kind"], r["id"]))
    return {
        "program_type": program_type, "rows": rows, "attended": sum(1 for r in rows if r["attended"]),
        "fee_total": sum(int(r["fee"] or 0) for r in rows),
        "truncated": len(entries) >= MAX_ROWS or len(regs) >= MAX_ROWS,
        "can_mark": _can_mark(db, me), "can_edit": _can_edit(db, me),
    }


class SheetAttendanceIn(BaseModel):
    kind: str  # entry | registration
    id: int
    attended: bool


@router.patch("/attendance")
def set_sheet_attendance(payload: SheetAttendanceIn, db: Session = Depends(get_db),
                         me: models.User = Depends(get_current_user)):
    """উপস্থিত / অনুপস্থিত from the sheet — the same field the guest profile's Programs tab shows."""
    _require_view(db, me)
    if not _can_mark(db, me):
        raise HTTPException(status_code=403, detail="উপস্থিতি পরিবর্তনের অনুমতি আপনার নেই")
    if payload.kind == "entry":
        entry = _entries(db, me).filter(GPE.id == payload.id).first()
        if entry is None:
            raise HTTPException(status_code=404, detail="সারি পাওয়া যায়নি")
        _apply_attendance(entry, payload.attended, None)
        db.commit()
        db.refresh(entry)
        return _entry_row(entry, db.get(models.Customer, entry.customer_id))
    if payload.kind == "registration":
        reg = _registrations(db, me, db.query(REG)).filter(REG.id == payload.id).first()
        if reg is None or not permissions.project_visible(db, me, reg.project):
            raise HTTPException(status_code=404, detail="সারি পাওয়া যায়নি")
        reg.attended = payload.attended
        reg.attend_count = max(1, int(reg.attend_count or 0)) if payload.attended else 0
        db.commit()
        db.refresh(reg)
        return _registration_row(reg, db.get(models.Customer, reg.customer_id))
    raise HTTPException(status_code=400, detail="সারির ধরন ভুল")


class SheetEntryEdit(BaseModel):
    program_name: Optional[str] = Field(default=None, max_length=200)
    program_date: Optional[datetime] = None
    fee: Optional[int] = Field(default=None, ge=0, le=10_000_000)
    session_no: Optional[int] = Field(default=None, ge=0, le=9999)
    note: Optional[str] = Field(default=None, max_length=2000)


@router.patch("/entries/{entry_id}")
def edit_sheet_entry(entry_id: int, payload: SheetEntryEdit, db: Session = Depends(get_db),
                     me: models.User = Depends(get_current_user)):
    """Edit one cell of a profile row (the guest's program entry itself — the profile shows the change)."""
    _require_view(db, me)
    if not _can_edit(db, me):
        raise HTTPException(status_code=403, detail="অতিথির প্রোগ্রাম তালিকা পরিবর্তনের অনুমতি আপনার নেই")
    entry = _entries(db, me).filter(GPE.id == entry_id).first()
    if entry is None:
        raise HTTPException(status_code=404, detail="সারি পাওয়া যায়নি")
    data = payload.model_dump(exclude_unset=True)
    if "program_name" in data:
        name = " ".join((data["program_name"] or "").split())
        if not name:
            raise HTTPException(status_code=400, detail="প্রোগ্রামের নাম দিন")
        entry.program_name = same_program_name(db, me, name) if entry.project_id is None else name
    if "program_date" in data:
        if data["program_date"] is None:
            raise HTTPException(status_code=400, detail="তারিখ দিন")
        entry.program_date = data["program_date"]
    if "fee" in data:
        entry.fee = data["fee"]
    if "session_no" in data:
        entry.session_no = data["session_no"]
    if "note" in data:
        entry.note = (data["note"] or "").strip()
    db.commit()
    db.refresh(entry)
    return _entry_row(entry, db.get(models.Customer, entry.customer_id))
