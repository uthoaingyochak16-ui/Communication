"""AI agent tools the chat (and its cards) call directly:

* POST /api/agent-tools/filter          — a filtered table from any module (spec)
* POST /api/agent-tools/sheets/read     — read a Google Sheet (URL)
* POST /api/agent-tools/sheets/create   — new Google Sheet from a table
* POST /api/agent-tools/sheets/update   — replace / append / new tab in a sheet
* GET|PUT /api/agent-tools/sheets/config — the service account (admins)
* POST /api/agent-tools/import/preview  — sheet rows → module, checked, nothing saved
* POST /api/agent-tools/import/commit   — write the confirmed rows
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import google_sheets, models, permissions
from ..agent import bulk_import, data_filter
from ..auth import get_current_user
from ..database import get_db

router = APIRouter(prefix="/api/agent-tools", tags=["agent-tools"])


def _require_widget(db: Session, user: models.User) -> None:
    if not (user.is_super_admin or permissions.has_perm(db, user, "ai_widget.use")):
        raise HTTPException(status_code=403, detail="AI এজেন্ট ব্যবহারের অনুমতি নেই")


def _can_export(db: Session, user: models.User) -> bool:
    return permissions.is_legacy_admin(user) or permissions.has_perm(db, user, "sheets.export")


def _ai_access(db: Session, user: models.User) -> dict[str, bool]:
    from .agent import _settings_map, _user_ai_access

    return _user_ai_access(db, user, _settings_map(db))


class FilterIn(BaseModel):
    spec: dict[str, Any]


class SheetReadIn(BaseModel):
    url: str = Field(min_length=10, max_length=2000)


class SheetCreateIn(BaseModel):
    title: str = Field(default="", max_length=150)
    columns: list[Any] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    spec: Optional[dict[str, Any]] = None  # instead of columns/rows: data straight from the software


class SheetUpdateIn(SheetCreateIn):
    url: str = Field(min_length=10, max_length=2000)
    mode: str = "replace"  # replace | append | new_tab
    tab_title: str = Field(default="", max_length=90)


class ServiceAccountIn(BaseModel):
    json_key: str = Field(default="", max_length=20000)


class ImportIn(BaseModel):
    url: str = ""
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    target: str = "manual_leads"
    project_id: Optional[str] = None
    mapping: dict[str, str] = Field(default_factory=dict)


class ImportCommitIn(ImportIn):
    indexes: list[int] = Field(default_factory=list)
    allow_duplicates: bool = False
    confirm: bool = False


def _table_from_spec(db: Session, user: models.User, spec: dict) -> dict:
    modules = data_filter.allowed_modules(db, user, _ai_access(db, user))
    clean = data_filter.validate(spec, modules)
    if clean is None:
        raise HTTPException(status_code=403, detail="এই ডেটা দেখার অনুমতি নেই বা অনুরোধটি বোঝা যায়নি")
    return data_filter.run(db, user, clean)


@router.post("/filter")
def filter_table(payload: FilterIn, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    _require_widget(db, current_user)
    return _table_from_spec(db, current_user, payload.spec)


def _sheet_error(exc: google_sheets.SheetError):
    return HTTPException(status_code=400, detail=str(exc))


@router.post("/sheets/read")
async def sheets_read(payload: SheetReadIn, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    _require_widget(db, current_user)
    try:
        return await run_in_threadpool(google_sheets.read_sheet, db, payload.url)
    except google_sheets.SheetError as exc:
        raise _sheet_error(exc) from exc


def _resolve_table(db: Session, user: models.User, payload: SheetCreateIn) -> tuple[str, list, list]:
    if payload.spec:
        block = _table_from_spec(db, user, payload.spec)
        return payload.title or block["title"], block["columns"], block["rows"]
    if not payload.columns:
        raise HTTPException(status_code=400, detail="sheet-এ লেখার মতো কোনো ডেটা নেই")
    return payload.title, payload.columns, payload.rows


@router.post("/sheets/create")
async def sheets_create(payload: SheetCreateIn, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    _require_widget(db, current_user)
    if not _can_export(db, current_user):
        raise HTTPException(status_code=403, detail="ডেটা Google Sheet-এ পাঠানোর অনুমতি নেই (শিট এক্সপোর্ট)")
    title, columns, rows = _resolve_table(db, current_user, payload)
    try:
        return await run_in_threadpool(google_sheets.create_sheet, db, title, columns, rows, current_user.email or "")
    except google_sheets.SheetError as exc:
        raise _sheet_error(exc) from exc


@router.post("/sheets/update")
async def sheets_update(payload: SheetUpdateIn, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    _require_widget(db, current_user)
    if not _can_export(db, current_user):
        raise HTTPException(status_code=403, detail="Google Sheet সম্পাদনার অনুমতি নেই (শিট এক্সপোর্ট)")
    if payload.mode not in ("replace", "append", "new_tab"):
        raise HTTPException(status_code=400, detail="mode হবে replace / append / new_tab")
    _title, columns, rows = _resolve_table(db, current_user, payload)
    try:
        return await run_in_threadpool(google_sheets.update_sheet, db, payload.url, columns, rows, payload.mode, payload.tab_title)
    except google_sheets.SheetError as exc:
        raise _sheet_error(exc) from exc


def _is_sheet_admin(user: models.User) -> bool:
    return permissions.is_legacy_admin(user)


@router.get("/sheets/config")
def sheets_config(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    _require_widget(db, current_user)
    return {"configured": bool(google_sheets.service_account_email(db)),
            "service_account_email": google_sheets.service_account_email(db),
            "can_manage": _is_sheet_admin(current_user), "can_export": _can_export(db, current_user)}


@router.put("/sheets/config")
def save_sheets_config(payload: ServiceAccountIn, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    if not _is_sheet_admin(current_user):
        raise HTTPException(status_code=403, detail="শুধু এডমিন Google Sheets সংযোগ সেট করতে পারবেন")
    try:
        email = google_sheets.save_service_account(db, payload.json_key)
    except google_sheets.SheetError as exc:
        raise _sheet_error(exc) from exc
    return {"configured": bool(email), "service_account_email": email, "can_manage": True}


def _import_source(db: Session, payload: ImportIn) -> tuple[list[str], list[list[Any]], dict]:
    if payload.url:
        try:
            sheet = google_sheets.read_sheet(db, payload.url, limit=bulk_import.MAX_IMPORT_ROWS)
        except google_sheets.SheetError as exc:
            raise _sheet_error(exc) from exc
        return sheet["columns"], sheet["rows"], {"title": sheet.get("title", ""), "url": sheet.get("url", ""), "total_rows": sheet["total_rows"]}
    if not payload.columns:
        raise HTTPException(status_code=400, detail="ইমপোর্টের জন্য sheet-এর লিংক বা ডেটা দিন")
    return payload.columns, payload.rows, {"title": "", "url": "", "total_rows": len(payload.rows)}


@router.post("/import/preview")
async def import_preview(payload: ImportIn, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    _require_widget(db, current_user)

    def work():
        columns, rows, source = _import_source(db, payload)
        out = bulk_import.preview(db, current_user, columns, rows, payload.target, payload.project_id, payload.mapping or None)
        return {**out, "source": source}

    return await run_in_threadpool(work)


@router.post("/import/commit")
async def import_commit(payload: ImportCommitIn, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    _require_widget(db, current_user)
    if not payload.confirm:
        raise HTTPException(status_code=400, detail="এন্ট্রি দেওয়ার আগে নিশ্চিত করুন")
    if not payload.indexes:
        raise HTTPException(status_code=400, detail="অন্তত একটি সারি বাছাই করুন")

    def work():
        columns, rows, _source = _import_source(db, payload)
        return bulk_import.commit(db, current_user, columns, rows, payload.target, payload.project_id,
                                  payload.mapping, payload.indexes, payload.allow_duplicates)

    return await run_in_threadpool(work)
