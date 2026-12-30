"""Sheets: registration tables and standalone imported spreadsheets.

- Registration sheets are read-only; registrations are edited from
  Programs → Registrations. Imported sheets can be edited by authorized admins.
- Edits change the registration's answers (registration.data) only; the
  original SI / Reg ID / date stay untouched. Payment status is shown read-only.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timedelta
from typing import Any, Optional
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import String, and_, cast as sql_cast, func, or_
from sqlalchemy.orm import Session

from .. import google_sheets, knowledge_io, models, schemas, social_ai_files
from ..auth import get_current_user
from ..database import get_db
from ..paging import keyset_page, set_total
from ..search_text import registration_search
from .. import counters, permissions, registration_device_review
from ..permissions import has_perm, require_perm


def _cell(value):
    """A guest can type "=HYPERLINK(...)" into a form; Excel / Sheets would run it
    when the CSV is opened. Such cells get a leading ' so they stay text.
    Plain numbers and phone numbers (+8801…, -5) are left as they are."""
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return value
    text = value if isinstance(value, str) else str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r") and not _NUMBERISH.match(text):
        return "'" + text
    return text


_NUMBERISH = re.compile(r"^[+-]?[0-9][0-9 ().-]*$")

router = APIRouter(prefix="/api/sheets", tags=["sheets"])

MAX_CELL = 4000
IMPORTED_MAX_COLUMNS = 40
IMPORTED_MAX_ROWS = 5000
MAX_IMPORTED_LEAD_SEND_ROWS = 500


class CellPatch(BaseModel):
    data: dict[str, Any] = Field(default_factory=dict)


class SheetAccessPatch(BaseModel):
    can_view: bool = True
    can_edit: bool = False


class ImportedLeadColumnMap(BaseModel):
    full_name: int
    mobile: Optional[int] = None
    email: Optional[int] = None
    remarks: Optional[int] = None  # the lead's মন্তব্য (manual lead field "remarks")


class ImportedLeadSend(BaseModel):
    row_indexes: list[int] = Field(min_length=1, max_length=MAX_IMPORTED_LEAD_SEND_ROWS)
    mapping: ImportedLeadColumnMap
    group_id: Optional[str] = None


class ImportedSheetRename(BaseModel):
    name: str = Field(min_length=2, max_length=160)


class ImportedColumnRename(BaseModel):
    column_index: int = Field(ge=0)
    name: str = Field(min_length=1, max_length=120)


class ImportedSheetCellPatch(BaseModel):
    row_index: int = Field(ge=0)
    column_index: int = Field(ge=0)
    value: str = Field(max_length=MAX_CELL)


def _project(db: Session, project_id: str, user: models.User | None = None) -> models.Project:
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if project is None or (user is not None and not _can_view_project(db, user, project)):
        raise HTTPException(status_code=404, detail="শিট পাওয়া যায়নি")
    return project


def _sheet_access(db: Session, user: models.User, project_id: str) -> models.SheetAccess | None:
    return db.query(models.SheetAccess).filter(
        models.SheetAccess.user_id == user.id,
        models.SheetAccess.project_id == project_id,
    ).first()


def _granted_sheet_projects(db: Session, user: models.User, perm: str = "sheets.view") -> set[str]:
    """Programs where this person was given `perm` for that program only."""
    return {
        row[0] for row in db.query(models.ProjectMemberPermission.project_id).filter(
            models.ProjectMemberPermission.user_id == user.id,
            models.ProjectMemberPermission.permission == perm,
        ).all()
    }


def _require_sheet_perm(db: Session, user: models.User, project_id: str, perm: str) -> None:
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if project is not None and permissions.has_project_perm(db, user, project, perm):
        return
    if has_perm(db, user, perm) and project is None:
        return  # _project() answers 404
    if has_perm(db, user, perm) and project is not None and _can_view_project(db, user, project):
        return
    raise HTTPException(status_code=403, detail="এই কাজের অনুমতি আপনার নেই")


def _project_permission(db: Session, user: models.User, project_id: str) -> models.ProjectPermission | None:
    return db.query(models.ProjectPermission).filter(
        models.ProjectPermission.user_id == user.id,
        models.ProjectPermission.project_id == project_id,
    ).first()


def _can_manage_access(db: Session, user: models.User, project: models.Project) -> bool:
    return bool(
        user.is_super_admin
        or user.role == "admin"
        or (project.group_id and permissions.has_group_perm(db, user, project.group_id, "group.manage_members"))
    )


def _can_view_project(db: Session, user: models.User, project: models.Project) -> bool:
    open_only = permissions.open_programs_clause(db, user)
    if permissions.project_visible(db, user, project) and (
            open_only is None
            or db.query(models.Project.id).filter(models.Project.id == project.id, open_only).first() is not None):
        return True
    if "sheets.view" in permissions.project_extra_permissions(db, user, project.id):
        return True
    if _sheet_access(db, user, project.id):
        return True
    grant = _project_permission(db, user, project.id)
    return bool(grant and (grant.can_view or grant.can_view_registrations))


def _can_edit_project(db: Session, user: models.User, project: models.Project) -> bool:
    """Sheets are read-only for everyone (registrations are edited from
    Programs → Registrations instead). The old rules are kept below in
    _legacy_can_edit_project in case editing is ever switched back on."""
    return False


def _legacy_can_edit_project(db: Session, user: models.User, project: models.Project) -> bool:
    if user.is_super_admin:
        return True
    access = _sheet_access(db, user, project.id)
    if access and access.can_edit:
        return True
    grant = _project_permission(db, user, project.id)
    if grant and grant.can_edit_fields:
        return True
    return has_perm(db, user, "sheets.edit") and _can_view_project(db, user, project)


def _import_table(filename: str, data: bytes) -> dict[str, Any]:
    if social_ai_files.extension(filename) not in ("csv", "tsv", "xlsx"):
        raise ValueError("CSV, TSV বা XLSX ফাইল দিন")
    if len(data) > social_ai_files.MAX_BYTES:
        raise ValueError("ফাইল ১৫ MB-এর বেশি বড়")
    try:
        table = knowledge_io._table(filename, data)
    except social_ai_files.FileReadError as exc:
        raise ValueError(str(exc)) from None
    if len(table) < 2:
        raise ValueError("প্রথম সারিতে কলামের নাম আর অন্তত একটি তথ্যের সারি দরকার")
    width = max((len(row) for row in table), default=0)
    if width > IMPORTED_MAX_COLUMNS:
        raise ValueError(f"সর্বোচ্চ {IMPORTED_MAX_COLUMNS}টি কলাম ইমপোর্ট করা যাবে")
    columns = [(str(table[0][i]).strip() if i < len(table[0]) else "") or f"কলাম {i + 1}" for i in range(width)]
    columns = [column[:80] for column in columns]
    rows = []
    for row in table[1:]:
        values = [(str(row[i]).strip() if i < len(row) else "") for i in range(width)]
        if not any(values):
            continue
        if any(len(value) > MAX_CELL for value in values):
            raise ValueError(f"একটি ঘরে সর্বোচ্চ {MAX_CELL} অক্ষর রাখা যাবে")
        rows.append(values)
        if len(rows) > IMPORTED_MAX_ROWS:
            raise ValueError(f"একবারে সর্বোচ্চ {IMPORTED_MAX_ROWS}টি সারি ইমপোর্ট করা যাবে")
    if not rows:
        raise ValueError("ইমপোর্ট করার মতো কোনো তথ্যের সারি নেই")
    return {"columns": columns, "rows": rows}


def _google_sheet_ref(raw_url: str) -> tuple[str, str, Optional[str]]:
    parsed = urlsplit((raw_url or "").strip())
    try:
        allowed_port = parsed.port in (None, 443)
    except ValueError:
        allowed_port = False
    if (
        parsed.scheme != "https"
        or (parsed.hostname or "").lower() != "docs.google.com"
        or parsed.username
        or parsed.password
        or not allowed_port
        or not re.fullmatch(r"/spreadsheets/d/[A-Za-z0-9_-]{20,}(?:/[^?#]*)?", parsed.path)
    ):
        raise ValueError("শুধু public Google Sheets-এর HTTPS লিংক দিন")
    try:
        sheet_id, gid = google_sheets.parse_url(raw_url)
    except google_sheets.SheetError as exc:
        raise ValueError(str(exc)) from None
    canonical = f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"
    if gid is not None:
        canonical += f"?gid={gid}"
    return canonical, sheet_id, gid


def _is_google_export_url(url: str) -> bool:
    parsed = urlsplit(url)
    try:
        allowed_port = parsed.port in (None, 443)
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return bool(
        parsed.scheme == "https"
        and not parsed.username
        and not parsed.password
        and allowed_port
        and (host == "docs.google.com" or host == "drive.google.com" or host.endswith(".googleusercontent.com"))
    )


async def _public_google_table(raw_url: str) -> tuple[str, dict[str, Any]]:
    canonical, sheet_id, gid = _google_sheet_ref(raw_url)
    export_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export"
    params = {"format": "csv", **({"gid": gid} if gid is not None else {})}
    try:
        async with httpx.AsyncClient(
            timeout=30,
            follow_redirects=False,
            headers={"User-Agent": "Quantum-Foundation-Sheet-Import"},
        ) as client:
            current_url = export_url
            for redirect_count in range(4):
                async with client.stream("GET", current_url, params=params if redirect_count == 0 else None) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get("location", "")
                        next_url = urljoin(current_url, location)
                        if not location or not _is_google_export_url(next_url):
                            raise ValueError("Google Sheet-এর redirect নিরাপদ নয়")
                        current_url = next_url
                        continue
                    if response.status_code != 200 or "text/html" in response.headers.get("content-type", "").lower():
                        raise ValueError("Sheet-টি public করুন: “Anyone with the link can view”")
                    length = response.headers.get("content-length")
                    if length and length.isdigit() and int(length) > social_ai_files.MAX_BYTES:
                        raise ValueError("Google Sheet ১৫ MB-এর বেশি বড়")
                    chunks = []
                    size = 0
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > social_ai_files.MAX_BYTES:
                            raise ValueError("Google Sheet ১৫ MB-এর বেশি বড়")
                        chunks.append(chunk)
                    content = b"".join(chunks)
                    if b"<html" in content[:512].lower():
                        raise ValueError("Sheet-টি public করুন: “Anyone with the link can view”")
                    return canonical, _import_table("sheet.csv", content)
    except httpx.HTTPError as exc:
        raise ValueError("Google Sheet থেকে ডেটা আনা যায়নি — সংযোগ বা লিংক পরীক্ষা করুন") from exc
    raise ValueError("Google Sheet থেকে ডেটা আনা যায়নি")


def _imported_sheet_out(
    sheet: models.ImportedProgramSheet,
    include_rows: bool = False,
    group_name: str = "",
    can_sync: bool = False,
    db: Optional[Session] = None,
    user: Optional[models.User] = None,
) -> dict[str, Any]:
    columns = sheet.columns or []
    rows = sheet.rows or []
    sent_rows = sheet.sent_rows or {}
    result = {
        "id": sheet.id,
        "name": sheet.name,
        "group_id": sheet.group_id,
        "group_name": group_name or ("সবার জন্য" if sheet.group_id is None else "গ্রুপ"),
        "columns": columns,
        "row_count": len(rows),
        "source_type": "google" if sheet.source_url else "file",
        "synced_at": sheet.synced_at.isoformat() if sheet.synced_at else None,
        "can_sync": can_sync,
        "sent_count": len(sent_rows),
    }
    if include_rows:
        result["rows"] = rows
        result["row_keys"] = _imported_row_keys(columns, rows)
        result["sent_row_keys"] = list(sent_rows)
    if db is not None and user is not None:
        result["can_delete"] = _may_import_to_group(db, user, sheet.group_id)
        result["can_edit"] = _may_edit_imported_sheet(db, user, sheet.group_id)
        result["send_groups"] = _lead_group_options(db, user, sheet.group_id)
        result["can_send"] = bool(result["send_groups"])
    return result


def _imported_row_keys(columns: list[Any], rows: list[Any]) -> list[str]:
    occurrences: dict[str, int] = {}
    keys = []
    for row in rows:
        payload = json.dumps([columns, row], ensure_ascii=False, separators=(",", ":"), default=str)
        fingerprint = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        occurrence = occurrences.get(fingerprint, 0)
        occurrences[fingerprint] = occurrence + 1
        keys.append(hashlib.sha256(f"{fingerprint}:{occurrence}".encode("ascii")).hexdigest())
    return keys


def _imported_column_keys(columns: list[Any], mapping: dict[str, Optional[int]]) -> dict[str, str]:
    """Map each source column index to the task field created from that column."""
    keys = {
        str(index): field
        for field, index in mapping.items()
        if index is not None
    }
    used = set(keys.values()) | {
        "full_name", "mobile", "email", "source", "manual_field_labels",
        "family_member_id", "family_relation", "family_reverse_relation",
        "lead_source", "source_platform",
    }
    for index, label in enumerate(columns):
        if str(index) in keys:
            continue
        key = re.sub(r"[^a-z0-9]+", "_", str(label).lower()).strip("_") or f"field_{index + 1}"
        while key in used or key == "manual_field_labels":
            key += "_extra"
        keys[str(index)] = key
        used.add(key)
    return keys


def _infer_imported_column_key(columns: list[Any], row: list[Any], index: int, data: dict[str, Any]) -> str:
    """Recover a legacy sent-row mapping when the original send predates stored mappings."""
    label = str(columns[index] if index < len(columns) else "")
    normalized = re.sub(r"[\s_.\-()/]+", "", label.lower())
    aliases = {
        "full_name": {"name", "fullname", "guestname", "clientname", "customername", "নাম", "অতিথিরনাম"},
        "mobile": {"mobile", "mobilenumber", "phone", "phonenumber", "contactnumber", "cellphone", "মোবাইল", "মোবাইলনম্বর", "ফোন", "ফোননম্বর", "হোয়াটসঅ্যাপ"},
        "email": {"email", "emailaddress", "ইমেইল", "ইমেইলঠিকানা"},
    }
    value = str(row[index] if index < len(row) and row[index] is not None else "").strip()
    for field, names in aliases.items():
        if normalized in names and value == str(data.get(field) or "").strip():
            return field

    labels = data.get("manual_field_labels") or {}
    matching = [key for key, field_label in labels.items() if str(field_label) == label]
    if len(matching) == 1:
        return matching[0]

    key = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
    if key and key in data and key != "manual_field_labels":
        return key
    if value:
        matching = [
            field for field, field_value in data.items()
            if field != "manual_field_labels" and str(field_value or "").strip() == value
        ]
        if len(matching) == 1:
            return matching[0]
    return ""


def _sent_entry_task_id(entry: Any) -> Optional[int]:
    value = entry.get("task_id") if isinstance(entry, dict) else entry
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _sent_entry_aliases(entry: Any) -> set[str]:
    if not isinstance(entry, dict):
        return set()
    return {str(key) for key in entry.get("row_key_aliases", []) if key}


def _remap_sent_rows(row_keys: list[str], sent_rows: dict[str, Any]) -> dict[str, Any]:
    """Keep sent markers attached when a Google sync restores a previously edited row."""
    remaining = dict(sent_rows)
    remapped: dict[str, Any] = {}
    used_task_ids: set[int] = set()

    for row_key in row_keys:
        if row_key not in remaining:
            continue
        entry = remaining.pop(row_key)
        remapped[row_key] = entry
        task_id = _sent_entry_task_id(entry)
        if task_id is not None:
            used_task_ids.add(task_id)

    for row_key in row_keys:
        if row_key in remapped:
            continue
        candidates = [
            (old_key, entry)
            for old_key, entry in remaining.items()
            if row_key in _sent_entry_aliases(entry)
            and (_sent_entry_task_id(entry) is None or _sent_entry_task_id(entry) not in used_task_ids)
        ]
        if len(candidates) != 1:
            continue
        old_key, entry = candidates[0]
        remaining.pop(old_key)
        remapped[row_key] = entry
        task_id = _sent_entry_task_id(entry)
        if task_id is not None:
            used_task_ids.add(task_id)

    for old_key, entry in remaining.items():
        task_id = _sent_entry_task_id(entry)
        if task_id is not None and task_id in used_task_ids:
            continue
        remapped[old_key] = entry
        if task_id is not None:
            used_task_ids.add(task_id)
    return remapped


def _may_import_to_group(db: Session, user: models.User, group_id: Optional[str]) -> bool:
    if group_id is None:
        return bool(user.is_super_admin)
    group = db.query(models.Group).filter(models.Group.id == group_id, models.Group.is_active.is_(True)).first()
    if group is None:
        return False
    visible = permissions.visible_group_ids(db, user)
    return bool(
        (visible is None or group_id in visible)
        and (
            user.is_super_admin
            or (
                permissions.has_group_perm(db, user, group_id, "sheets.view")
                and permissions.has_group_perm(db, user, group_id, "sheets.edit")
            )
        )
    )


def _may_edit_imported_sheet(db: Session, user: models.User, group_id: Optional[str]) -> bool:
    if not permissions.is_legacy_admin(user):
        return False
    if group_id is None:
        return True
    group = db.query(models.Group).filter(
        models.Group.id == group_id,
        models.Group.is_active.is_(True),
    ).first()
    if group is None:
        return False
    visible = permissions.visible_group_ids(db, user)
    return visible is None or group_id in visible


def _lead_group_options(db: Session, user: models.User, sheet_group_id: Optional[str]) -> list[dict[str, str]]:
    if not has_perm(db, user, "sheets.edit") or not has_perm(db, user, "tasks.manual_entry"):
        return []
    if sheet_group_id:
        groups = db.query(models.Group).filter(
            models.Group.id == sheet_group_id,
            models.Group.is_active.is_(True),
        ).all()
    else:
        query = db.query(models.Group).filter(models.Group.is_active.is_(True)).order_by(models.Group.name)
        visible = permissions.visible_group_ids(db, user)
        if visible is not None:
            query = query.filter(models.Group.id.in_(visible)) if visible else query.filter(False)
        groups = query.all()
    return [
        {"id": group.id, "name": group.name}
        for group in groups
        if _may_import_to_group(db, user, group.id)
        and (
            user.is_super_admin
            or permissions.has_group_perm(db, user, group.id, "tasks.manual_entry")
        )
    ]


def _can_view_imported_sheet(db: Session, user: models.User, sheet: models.ImportedProgramSheet) -> bool:
    if not permissions.sees_imported_sheets(db, user):
        return False
    if sheet.group_id is None:
        return True
    visible = permissions.visible_group_ids(db, user)
    return visible is None or sheet.group_id in visible


def _import_group_options(db: Session, user: models.User) -> list[dict[str, Optional[str]]]:
    if not has_perm(db, user, "sheets.edit"):
        return []
    options: list[dict[str, Optional[str]]] = []
    if user.is_super_admin:
        options.append({"id": None, "name": "সবার জন্য"})
    visible = permissions.visible_group_ids(db, user)
    query = db.query(models.Group).filter(models.Group.is_active.is_(True)).order_by(models.Group.name)
    if visible is not None:
        query = query.filter(models.Group.id.in_(visible)) if visible else query.filter(False)
    for group in query.all():
        if _may_import_to_group(db, user, group.id):
            options.append({"id": group.id, "name": group.name})
    return options


def _row(
    reg: models.Registration,
    payments: dict[int, str],
    device_colors: dict[str, str],
    device_serials: dict[str, list[str]],
) -> dict[str, Any]:
    return {
        "id": reg.id,
        "reg_id": reg.reg_id,
        "data": reg.data or {},
        "created_at": reg.created_at,
        "email_status": reg.email_status or "",
        "payment_status": payments.get(reg.id, ""),
        "complete": reg.complete is not False,  # False: unpaid — highlighted, no lead yet
        "device_review_pending": bool(reg.device_review_pending),
        "device_group_color": device_colors.get(reg.device_id),
        "device_group_serials": device_serials.get(reg.device_id, []) if reg.device_review_pending else [],
    }


@router.get("")
def list_sheets(db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    counts = counters.totals(db)
    project_query = db.query(models.Project)
    if not has_perm(db, me, "sheets.view"):
        # no "শিট" in the role: only programs given to this person one by one
        only = _granted_sheet_projects(db, me)
        if not only:
            raise HTTPException(status_code=403, detail="এই কাজের অনুমতি আপনার নেই")
        project_query = project_query.filter(models.Project.id.in_(only))
    elif not me.is_super_admin:
        visible = permissions.event_group_ids(db, me)
        explicit_ids = {
            row[0]
            for row in db.query(models.SheetAccess.project_id)
            .filter(models.SheetAccess.user_id == me.id)
            .all()
        }
        explicit_ids |= _granted_sheet_projects(db, me)
        explicit_ids |= {
            row[0]
            for row in db.query(models.ProjectPermission.project_id)
            .filter(
                models.ProjectPermission.user_id == me.id,
                or_(models.ProjectPermission.can_view.is_(True), models.ProjectPermission.can_view_registrations.is_(True)),
            )
            .all()
        }
        # the same programs as the person's program list + the ones given one by one
        open_only = permissions.open_programs_clause(db, me)
        limits = [] if open_only is None else [open_only]
        if visible is not None:
            limits.append(or_(models.Project.group_id.is_(None), models.Project.group_id.in_(visible)))
        if limits:
            project_query = project_query.filter(or_(and_(*limits), models.Project.id.in_(explicit_ids)))
    projects = project_query.order_by(models.Project.created_at.desc()).all()
    project_ids = [project.id for project in projects]
    last_modified = {
        project_id: changed_at
        for project_id, changed_at in (
            db.query(
                models.Registration.project_id,
                func.max(func.coalesce(models.Registration.updated_at, models.Registration.created_at)),
            )
            .filter(models.Registration.project_id.in_(project_ids))
            .group_by(models.Registration.project_id)
            .all()
            if project_ids else []
        )
    }
    group_ids = {project.group_id for project in projects if project.group_id}
    group_names = dict(
        db.query(models.Group.id, models.Group.name).filter(models.Group.id.in_(group_ids)).all()
    ) if group_ids else {}
    pending_reviews = dict(
        db.query(models.Registration.project_id, func.count(models.Registration.id))
        .filter(
            models.Registration.project_id.in_(project_ids),
            models.Registration.device_review_pending.is_(True),
        )
        .group_by(models.Registration.project_id)
        .all()
    ) if project_ids else {}
    return [
        {
            "id": p.id,
            "name": p.name,
            "slug": p.slug,
            "published": bool(p.published),
            "registrations_count": counts.get(p.id, 0),
            "device_review_pending_count": int(pending_reviews.get(p.id, 0)),
            "group_id": p.group_id,
            "group_name": group_names.get(p.group_id, ""),
            "last_modified_at": last_modified.get(p.id) or p.updated_at,
            "can_manage_access": _can_manage_access(db, me, p),
        }
        for p in projects
    ]


@router.get("/imported")
def list_imported_sheets(db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    can_view = permissions.sees_imported_sheets(db, me)
    query = db.query(models.ImportedProgramSheet)
    visible = permissions.visible_group_ids(db, me)
    if visible is not None:
        scopes = [models.ImportedProgramSheet.group_id.is_(None)]
        if visible:
            scopes.append(models.ImportedProgramSheet.group_id.in_(visible))
        query = query.filter(or_(*scopes))
    items = query.order_by(models.ImportedProgramSheet.synced_at.desc()).all() if can_view else []
    group_ids = {item.group_id for item in items if item.group_id}
    group_names = dict(
        db.query(models.Group.id, models.Group.name).filter(models.Group.id.in_(group_ids)).all()
    ) if group_ids else {}
    group_options = _import_group_options(db, me)
    return {
        "items": [
            _imported_sheet_out(
                sheet,
                group_name=group_names.get(sheet.group_id, ""),
                can_sync=_may_import_to_group(db, me, sheet.group_id),
                db=db,
                user=me,
            )
            for sheet in items
        ],
        "can_import": bool(group_options),
        "import_groups": group_options,
    }


@router.post("/imported/preview")
async def preview_imported_sheet(
    name: str = Form(..., min_length=2, max_length=160),
    source_url: str = Form("", max_length=2048),
    group_id: str = Form(""),
    file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("sheets.edit")),
):
    source_url = source_url.strip()
    name = name.strip()
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="শিটের নাম অন্তত ২ অক্ষরের দিন")
    group_id = group_id.strip() or None
    if not _may_import_to_group(db, me, group_id):
        raise HTTPException(status_code=403, detail="এই গ্রুপে শিট ইমপোর্ট করার অনুমতি আপনার নেই")
    if bool(file) == bool(source_url):
        raise HTTPException(status_code=400, detail="একটি ফাইল বাছুন অথবা Google Sheets লিংক দিন")
    filename = ""
    canonical_url = None
    try:
        if file is not None:
            filename = file.filename or "import.csv"
            table = _import_table(filename, await file.read(social_ai_files.MAX_BYTES + 1))
        else:
            canonical_url, table = await _public_google_table(source_url)
            filename = "Google Sheets"
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    job = models.KnowledgeImport(
        user_id=me.id,
        filename=filename[:255],
        target="prog_sheet",
        rows=table["rows"],
        report={
            "name": name,
            "group_id": group_id,
            "columns": table["columns"],
            "source_url": canonical_url,
            "row_count": len(table["rows"]),
        },
        status="preview",
        created_at=models.bd_now(),
    )
    db.add(job)
    db.commit()
    return {
        "id": job.id,
        "filename": job.filename,
        "columns": table["columns"],
        "rows": table["rows"][:10],
        "row_count": len(table["rows"]),
        "source_type": "google" if canonical_url else "file",
    }


@router.post("/imported/commit/{job_id}")
def commit_imported_sheet(
    job_id: int,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("sheets.edit")),
):
    job = db.get(models.KnowledgeImport, job_id)
    if job is None or job.user_id != me.id or job.target != "prog_sheet":
        raise HTTPException(status_code=404, detail="ইমপোর্ট পাওয়া যায়নি")
    if job.status != "preview":
        raise HTTPException(status_code=409, detail="এই ইমপোর্ট আগেই শেষ হয়েছে")
    report = job.report or {}
    group_id = report.get("group_id")
    if not _may_import_to_group(db, me, group_id):
        raise HTTPException(status_code=403, detail="এই গ্রুপে শিট ইমপোর্ট করার অনুমতি আপনার নেই")
    sheet = models.ImportedProgramSheet(
        name=report["name"],
        group_id=group_id,
        columns=report["columns"],
        rows=job.rows or [],
        source_url=report.get("source_url"),
        imported_by=me.id,
        created_at=models.bd_now(),
        synced_at=models.bd_now(),
    )
    db.add(sheet)
    job.status = "committed"
    db.commit()
    db.refresh(sheet)
    group = db.get(models.Group, sheet.group_id) if sheet.group_id else None
    return _imported_sheet_out(
        sheet,
        group_name=group.name if group else "",
        can_sync=_may_import_to_group(db, me, sheet.group_id),
        db=db,
        user=me,
    )


@router.get("/imported/{sheet_id}")
def get_imported_sheet(
    sheet_id: int,
    db: Session = Depends(get_db),
    me: models.User = Depends(get_current_user),
):
    sheet = db.get(models.ImportedProgramSheet, sheet_id)
    if sheet is None or not _can_view_imported_sheet(db, me, sheet):
        raise HTTPException(status_code=404, detail="ইমপোর্ট করা শিট পাওয়া যায়নি")
    group = db.get(models.Group, sheet.group_id) if sheet.group_id else None
    return _imported_sheet_out(
        sheet,
        include_rows=True,
        group_name=group.name if group else "",
        can_sync=_may_import_to_group(db, me, sheet.group_id),
        db=db,
        user=me,
    )


@router.post("/imported/{sheet_id}/sync")
async def sync_imported_sheet(
    sheet_id: int,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("sheets.edit")),
):
    sheet = db.get(models.ImportedProgramSheet, sheet_id)
    if sheet is None:
        raise HTTPException(status_code=404, detail="ইমপোর্ট করা শিট পাওয়া যায়নি")
    if not _may_import_to_group(db, me, sheet.group_id):
        raise HTTPException(status_code=403, detail="এই গ্রুপের শিট সিঙ্ক করার অনুমতি আপনার নেই")
    if not sheet.source_url:
        raise HTTPException(status_code=400, detail="ফাইল থেকে ইমপোর্ট করা শিটে source link নেই")
    try:
        canonical_url, table = await _public_google_table(sheet.source_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    sheet.columns = table["columns"]
    sheet.rows = table["rows"]
    sheet.sent_rows = _remap_sent_rows(
        _imported_row_keys(table["columns"], table["rows"]),
        dict(sheet.sent_rows or {}),
    )
    sheet.source_url = canonical_url
    sheet.synced_at = models.bd_now()
    db.commit()
    db.refresh(sheet)
    group = db.get(models.Group, sheet.group_id) if sheet.group_id else None
    return _imported_sheet_out(
        sheet,
        include_rows=True,
        group_name=group.name if group else "",
        can_sync=_may_import_to_group(db, me, sheet.group_id),
        db=db,
        user=me,
    )


@router.delete("/imported/{sheet_id}")
def delete_imported_sheet(
    sheet_id: int,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("sheets.edit")),
):
    sheet = db.get(models.ImportedProgramSheet, sheet_id)
    if sheet is None:
        raise HTTPException(status_code=404, detail="ইমপোর্ট করা শিট পাওয়া যায়নি")
    if not _may_import_to_group(db, me, sheet.group_id):
        raise HTTPException(status_code=403, detail="এই শিট মুছতে আপনার অনুমতি নেই")
    db.delete(sheet)
    db.commit()
    return {"deleted": True}


@router.patch("/imported/{sheet_id}/name")
def rename_imported_sheet(
    sheet_id: int,
    payload: ImportedSheetRename,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("sheets.edit")),
):
    sheet = db.get(models.ImportedProgramSheet, sheet_id)
    if sheet is None:
        raise HTTPException(status_code=404, detail="ইমপোর্ট করা শিট পাওয়া যায়নি")
    if not _may_edit_imported_sheet(db, me, sheet.group_id):
        raise HTTPException(status_code=403, detail="এই শিট সম্পাদনার অনুমতি আপনার নেই")
    name = payload.name.strip()
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="শিটের নাম অন্তত ২ অক্ষরের দিন")
    sheet.name = name
    sheet.synced_at = models.bd_now()
    for sent_entry in (sheet.sent_rows or {}).values():
        task_id = sent_entry.get("task_id") if isinstance(sent_entry, dict) else sent_entry
        try:
            task_id = int(task_id)
        except (TypeError, ValueError):
            continue
        sent_task = db.get(models.Task, task_id)
        if sent_task is None or not sent_task.manual_lead_data:
            continue
        sent_task.manual_lead_data = {
            **dict(sent_task.manual_lead_data),
            "imported_sheet_name": name,
        }
    db.commit()
    db.refresh(sheet)
    group = db.get(models.Group, sheet.group_id) if sheet.group_id else None
    return _imported_sheet_out(
        sheet,
        include_rows=True,
        group_name=group.name if group else "",
        can_sync=bool(sheet.source_url and _may_import_to_group(db, me, sheet.group_id)),
        db=db,
        user=me,
    )


@router.patch("/imported/{sheet_id}/column")
def rename_imported_sheet_column(
    sheet_id: int,
    payload: ImportedColumnRename,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("sheets.edit")),
):
    """Rename one column of an imported sheet (who may edit the sheet). The rows already sent to tasks stay marked
    as sent (their keys include the column names: the old keys are kept as aliases, so a Google sync that brings
    the source's name back still matches), and those leads show the new name for that field."""
    sheet = db.get(models.ImportedProgramSheet, sheet_id)
    if sheet is None:
        raise HTTPException(status_code=404, detail="ইমপোর্ট করা শিট পাওয়া যায়নি")
    if not _may_edit_imported_sheet(db, me, sheet.group_id):
        raise HTTPException(status_code=403, detail="এই শিট সম্পাদনার অনুমতি আপনার নেই")
    columns = list(sheet.columns or [])
    if payload.column_index >= len(columns):
        raise HTTPException(status_code=400, detail="কলামটি এই শিটে নেই")
    name = " ".join(payload.name.split())
    if not name:
        raise HTTPException(status_code=400, detail="কলামের নাম দিন")
    if any(str(c).strip().lower() == name.lower() for i, c in enumerate(columns) if i != payload.column_index):
        raise HTTPException(status_code=400, detail="এই নামে আরেকটি কলাম আছে — আলাদা নাম দিন")
    if str(columns[payload.column_index]) != name:
        rows = sheet.rows or []
        old_keys = _imported_row_keys(columns, rows)
        new_columns = list(columns)
        new_columns[payload.column_index] = name
        new_keys = _imported_row_keys(new_columns, rows)
        sent_rows = dict(sheet.sent_rows or {})
        old_key_set = set(old_keys)
        remapped = {key: value for key, value in sent_rows.items() if key not in old_key_set}
        for index, old_key in enumerate(old_keys):
            if old_key not in sent_rows:
                continue
            entry = sent_rows[old_key]
            if isinstance(entry, dict):
                entry = {**entry, "row_key_aliases": sorted(_sent_entry_aliases(entry) | {old_key, new_keys[index]})}
                field_key = (entry.get("column_keys") or {}).get(str(payload.column_index))
                task_id = _sent_entry_task_id(entry)
                task = db.get(models.Task, task_id) if task_id is not None else None
                # the lead shows the new name for that field (its own fields — name, phone … — have fixed labels)
                if task is not None and task.manual_lead_data and field_key and field_key in task.manual_lead_data:
                    data = dict(task.manual_lead_data)
                    labels = dict(data.get("manual_field_labels") or {})
                    if field_key in labels:
                        labels[field_key] = name
                        data["manual_field_labels"] = labels
                        task.manual_lead_data = data
            remapped[new_keys[index]] = entry
        sheet.columns = new_columns
        sheet.sent_rows = remapped
        sheet.synced_at = models.bd_now()
        db.commit()
        db.refresh(sheet)
    group = db.get(models.Group, sheet.group_id) if sheet.group_id else None
    return _imported_sheet_out(
        sheet,
        include_rows=True,
        group_name=group.name if group else "",
        can_sync=bool(sheet.source_url and _may_import_to_group(db, me, sheet.group_id)),
        db=db,
        user=me,
    )


@router.patch("/imported/{sheet_id}/cell")
def update_imported_sheet_cell(
    sheet_id: int,
    payload: ImportedSheetCellPatch,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("sheets.edit")),
):
    sheet = db.get(models.ImportedProgramSheet, sheet_id)
    if sheet is None:
        raise HTTPException(status_code=404, detail="ইমপোর্ট করা শিট পাওয়া যায়নি")
    if not _may_edit_imported_sheet(db, me, sheet.group_id):
        raise HTTPException(status_code=403, detail="এই শিট সম্পাদনার অনুমতি আপনার নেই")

    columns = list(sheet.columns or [])
    original_rows = sheet.rows or []
    if payload.column_index >= len(columns):
        raise HTTPException(status_code=400, detail="কলামটি এই শিটে নেই")
    if payload.row_index >= len(original_rows):
        raise HTTPException(status_code=400, detail="সারিটি এই শিটে নেই")

    rows = [list(row) if isinstance(row, list) else [] for row in original_rows]
    row = rows[payload.row_index]
    while len(row) < len(columns):
        row.append("")
    old_value = str(row[payload.column_index] if row[payload.column_index] is not None else "")
    if old_value == payload.value:
        group = db.get(models.Group, sheet.group_id) if sheet.group_id else None
        return _imported_sheet_out(
            sheet,
            include_rows=True,
            group_name=group.name if group else "",
            can_sync=bool(sheet.source_url and _may_import_to_group(db, me, sheet.group_id)),
            db=db,
            user=me,
        )

    old_keys = _imported_row_keys(columns, original_rows)
    old_key = old_keys[payload.row_index]
    sent_rows = dict(sheet.sent_rows or {})
    sent_entry = sent_rows.get(old_key)
    updated_sent_entry = None

    if sent_entry is not None:
        if isinstance(sent_entry, dict):
            task_id = sent_entry.get("task_id")
            column_keys = dict(sent_entry.get("column_keys") or {})
        else:
            task_id = sent_entry
            column_keys = {}
        try:
            task_id = int(task_id)
        except (TypeError, ValueError):
            raise HTTPException(status_code=409, detail="এই সারির সংযুক্ত task খুঁজে পাওয়া যায়নি") from None

        from . import tasks as task_router

        task = task_router._get_visible_task(db, me, task_id)
        task_data = dict(task.manual_lead_data or {})
        field_key = column_keys.get(str(payload.column_index))
        if not field_key:
            field_key = _infer_imported_column_key(columns, row, payload.column_index, task_data)
        if not field_key:
            raise HTTPException(
                status_code=409,
                detail="এই পাঠানো সারির কলাম-ম্যাপিং পাওয়া যায়নি; task-এর তথ্য নিরাপদে হালনাগাদ করা যাচ্ছে না",
            )
        if field_key.startswith("_") or field_key in {
            "family_member_id", "family_relation", "family_reverse_relation",
            "lead_source", "source_platform", "source",
        }:
            raise HTTPException(status_code=409, detail="এই task field সম্পাদনা করা যাবে না")
        updated_data = dict(task_data)
        updated_data[field_key] = payload.value
        if field_key not in {"full_name", "mobile", "email", "location", "profession", "remarks", "age", "source"}:
            labels = dict(updated_data.get("manual_field_labels") or {})
            labels.setdefault(field_key, str(columns[payload.column_index]))
            updated_data["manual_field_labels"] = labels
        task = task_router._update_manual_lead_record(
            db,
            task,
            updated_data,
            me,
            require_mobile=False,
        )
        column_keys[str(payload.column_index)] = field_key
        old_aliases = _sent_entry_aliases(sent_entry)
        updated_sent_entry = {
            "task_id": task.id,
            "column_keys": column_keys,
            "row_key_aliases": sorted(old_aliases | {old_key}),
        }

    row[payload.column_index] = payload.value
    new_keys = _imported_row_keys(columns, rows)
    if updated_sent_entry is not None:
        updated_sent_entry["row_key_aliases"] = sorted(
            _sent_entry_aliases(updated_sent_entry) | {old_key, new_keys[payload.row_index]}
        )
    old_key_set = set(old_keys)
    updated_sent_rows = {key: value for key, value in sent_rows.items() if key not in old_key_set}
    for index, key in enumerate(old_keys):
        if key in sent_rows:
            value = updated_sent_entry if index == payload.row_index and updated_sent_entry is not None else sent_rows[key]
            updated_sent_rows[new_keys[index]] = value

    sheet.rows = rows
    sheet.sent_rows = updated_sent_rows
    sheet.synced_at = models.bd_now()
    db.commit()
    db.refresh(sheet)
    group = db.get(models.Group, sheet.group_id) if sheet.group_id else None
    return _imported_sheet_out(
        sheet,
        include_rows=True,
        group_name=group.name if group else "",
        can_sync=bool(sheet.source_url and _may_import_to_group(db, me, sheet.group_id)),
        db=db,
        user=me,
    )


@router.post("/imported/{sheet_id}/send-leads")
def send_imported_sheet_leads(
    sheet_id: int,
    payload: ImportedLeadSend,
    db: Session = Depends(get_db),
    me: models.User = Depends(require_perm("sheets.edit")),
):
    sheet = db.get(models.ImportedProgramSheet, sheet_id)
    if sheet is None or not _can_view_imported_sheet(db, me, sheet):
        raise HTTPException(status_code=404, detail="ইমপোর্ট করা শিট পাওয়া যায়নি")
    if not has_perm(db, me, "tasks.manual_entry"):
        raise HTTPException(status_code=403, detail="লিড task-এ পাঠানোর অনুমতি নেই")

    group_id = sheet.group_id or payload.group_id
    if sheet.group_id and payload.group_id and payload.group_id != sheet.group_id:
        raise HTTPException(status_code=400, detail="এই শিটের নির্ধারিত গ্রুপ বদলানো যাবে না")
    if not group_id:
        raise HTTPException(status_code=400, detail="লিড পাঠানোর জন্য একটি গ্রুপ বাছুন")
    group_options = _lead_group_options(db, me, sheet.group_id)
    if group_id not in {group["id"] for group in group_options}:
        raise HTTPException(status_code=403, detail="এই গ্রুপে লিড পাঠানোর অনুমতি নেই")

    columns = sheet.columns or []
    rows = sheet.rows or []
    mapping = payload.mapping.model_dump()
    mapped_indexes = [index for index in mapping.values() if index is not None]
    if any(index < 0 or index >= len(columns) for index in mapped_indexes):
        raise HTTPException(status_code=400, detail="কলাম ম্যাপিং ঠিক নয়")
    if len(set(mapped_indexes)) != len(mapped_indexes):
        raise HTTPException(status_code=400, detail="নাম, মোবাইল, ইমেইল ও মন্তব্যের জন্য আলাদা কলাম বাছুন")
    if mapping["mobile"] is None:  # user's rule 2026-12-03: name AND mobile are required (e-mail optional)
        raise HTTPException(status_code=400, detail="মোবাইল নম্বরের কলাম বাছুন")
    if len(set(payload.row_indexes)) != len(payload.row_indexes):
        raise HTTPException(status_code=400, detail="একটি সারি একবারই বাছুন")
    if any(index < 0 or index >= len(rows) for index in payload.row_indexes):
        raise HTTPException(status_code=400, detail="বাছা সারিটি আর এই শিটে নেই; শিটটি আবার লোড করুন")

    from .. import contact_keys
    from .tasks import _create_manual_lead_record
    from .notifications import notify, task_url

    row_keys = _imported_row_keys(columns, rows)
    column_keys = _imported_column_keys(columns, mapping)
    sent_rows = dict(sheet.sent_rows or {})
    selected_indexes = sorted(payload.row_indexes)
    result = {
        "created_count": 0,
        "assigned_count": 0,
        "new_leads_count": 0,
        "skipped": [],
    }
    seen_phones: set[str] = set()
    seen_emails: set[str] = set()

    for row_index in selected_indexes:
        row_key = row_keys[row_index]
        row = rows[row_index] if isinstance(rows[row_index], list) else []

        def cell(index: Optional[int]) -> str:
            if index is None or index >= len(row) or row[index] is None:
                return ""
            return str(row[index]).strip()

        full_name = cell(mapping["full_name"])
        mobile = cell(mapping["mobile"])
        email = cell(mapping["email"]).lower()
        if not full_name:
            result["skipped"].append({"row_index": row_index, "reason": "নামের তথ্য নেই"})
            continue
        if not mobile:
            result["skipped"].append({"row_index": row_index, "reason": "মোবাইল নম্বর নেই"})
            continue
        if mobile and not contact_keys.valid_phone(mobile):
            result["skipped"].append({"row_index": row_index, "reason": "মোবাইল নম্বরটি সঠিক নয়"})
            continue
        if email and not contact_keys.valid_email(email):
            result["skipped"].append({"row_index": row_index, "reason": "ইমেইল ঠিকানাটি সঠিক নয়"})
            continue

        phone_key = contact_keys.phone_key(mobile) if mobile else ""
        email_key = contact_keys.email_key(email) if email else ""
        if (phone_key and phone_key in seen_phones) or (email_key and email_key in seen_emails):
            result["skipped"].append({"row_index": row_index, "reason": "এই শিটে একই মোবাইল বা ইমেইল আগেই বাছা হয়েছে"})
            continue
        if row_key in sent_rows:
            if phone_key:
                seen_phones.add(phone_key)
            if email_key:
                seen_emails.add(email_key)
            result["skipped"].append({"row_index": row_index, "reason": "এই সারি আগেই task-এ পাঠানো হয়েছে"})
            continue

        data: dict[str, Any] = {
            "full_name": full_name,
            "mobile": mobile,
            "email": email,
            "source": "Imported sheet",
            "imported_sheet_name": sheet.name,
        }
        if mapping.get("remarks") is not None:  # the chosen column becomes the lead's মন্তব্য
            data["remarks"] = cell(mapping["remarks"])
        labels: dict[str, str] = {}
        excluded_indexes = set(mapped_indexes)
        for column_index, label in enumerate(columns):
            value = cell(column_index)
            if column_index in excluded_indexes or not value:
                continue
            key = column_keys[str(column_index)]
            data[key] = value
            labels[key] = str(label)
        if labels:
            data["manual_field_labels"] = labels

        try:
            with db.begin_nested():
                task, assigned_to, auto_assignee = _create_manual_lead_record(
                    db,
                    me,
                    schemas.ManualLeadCreate(
                        data=data,
                        group_id=group_id,
                        allow_duplicate=True,
                    ),
                    require_mobile=True,
                )
                updated_sent_rows = dict(sent_rows)
                updated_sent_rows[row_key] = {
                    "task_id": task.id,
                    "column_keys": column_keys,
                    "row_key_aliases": [row_key],
                }
                sheet.sent_rows = updated_sent_rows
                db.flush()
                if assigned_to:
                    notify(db, assigned_to, f'নতুন করণীয় এসাইন হয়েছে: "{task.title}"', "task_assigned", task_url(task))
                elif auto_assignee is not None:
                    notify(db, auto_assignee.id, f'নতুন করণীয় স্বয়ংক্রিয়ভাবে এসাইন হয়েছে: "{task.title}"', "task_assigned", task_url(task))
        except HTTPException as exc:
            sheet.sent_rows = dict(sent_rows)
            result["skipped"].append({"row_index": row_index, "reason": str(exc.detail)})
            continue

        sent_rows[row_key] = {
            "task_id": task.id,
            "column_keys": column_keys,
            "row_key_aliases": [row_key],
        }
        if phone_key:
            seen_phones.add(phone_key)
        if email_key:
            seen_emails.add(email_key)
        result["created_count"] += 1
        if task.assigned_to:
            result["assigned_count"] += 1
        else:
            result["new_leads_count"] += 1

    if result["created_count"]:
        db.commit()
    result["sent_row_keys"] = list(sent_rows)
    return result


@router.get("/{project_id}/access")
def list_sheet_access(
    project_id: str,
    db: Session = Depends(get_db),
    me: models.User = Depends(get_current_user),
):
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if project is None:
        raise HTTPException(status_code=404, detail="শিট পাওয়া যায়নি")
    if not _can_manage_access(db, me, project):
        raise HTTPException(status_code=403, detail="শিটের অ্যাকসেস পরিচালনার অনুমতি আপনার নেই")
    grants = {
        row.user_id: row
        for row in db.query(models.SheetAccess).filter(models.SheetAccess.project_id == project_id).all()
    }
    users = db.query(models.User).filter(
        models.User.is_active.is_(True),
        models.User.is_super_admin.isnot(True),
    ).order_by(models.User.name).all()
    return [{
        "user_id": user.id,
        "name": user.name,
        "designation": user.designation or "",
        "can_view": user.id in grants,
        "can_edit": bool(grants.get(user.id) and grants[user.id].can_edit),
    } for user in users]


@router.put("/{project_id}/access/{user_id}")
def set_sheet_access(
    project_id: str,
    user_id: str,
    payload: SheetAccessPatch,
    db: Session = Depends(get_db),
    me: models.User = Depends(get_current_user),
):
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if project is None:
        raise HTTPException(status_code=404, detail="শিট পাওয়া যায়নি")
    if not _can_manage_access(db, me, project):
        raise HTTPException(status_code=403, detail="শিটের অ্যাকসেস পরিচালনার অনুমতি আপনার নেই")
    user = db.query(models.User).filter(models.User.id == user_id, models.User.is_active.is_(True)).first()
    if user is None:
        raise HTTPException(status_code=404, detail="ইউজার পাওয়া যায়নি")
    grant = db.query(models.SheetAccess).filter(
        models.SheetAccess.project_id == project_id,
        models.SheetAccess.user_id == user_id,
    ).first()
    if not payload.can_view:
        if grant:
            db.delete(grant)
    elif grant:
        grant.can_edit = bool(payload.can_edit)
        grant.granted_by = me.id
    else:
        db.add(models.SheetAccess(
            project_id=project_id,
            user_id=user_id,
            can_edit=bool(payload.can_edit),
            granted_by=me.id,
        ))
    db.commit()
    return {"ok": True}


@router.get("/{project_id}")
def get_sheet(
    project_id: str,
    q: str = "",
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: int = Query(30, ge=1, le=1000),
    cursor: Optional[str] = None,
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    me: models.User = Depends(get_current_user),
):
    """A 30-row page of the sheet + the filtered total."""
    _require_sheet_perm(db, me, project_id, "sheets.view")
    project = _project(db, project_id, me)
    query = db.query(models.Registration).filter(models.Registration.project_id == project_id)
    if q.strip():
        query = query.filter(registration_search(models.Registration, q))
    if date_from:
        query = query.filter(models.Registration.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        query = query.filter(models.Registration.created_at < datetime.combine(date_to, datetime.min.time()) + timedelta(days=1))
    headers = Response()
    total = set_total(headers, query, capped=True)
    regs = keyset_page(query, headers, (models.Registration.created_at, models.Registration.id), desc=True, limit=limit, cursor=cursor, offset=offset)
    payments: dict[int, str] = {}
    if project.enable_payment and regs:
        for pay in (
            db.query(models.Payment)
            .filter(models.Payment.registration_id.in_([r.id for r in regs]))
            .order_by(models.Payment.id)
            .all()
        ):
            payments[pay.registration_id] = pay.status  # newest attempt wins
    fields = [{"key": f.key, "label": f.label, "type": f.type} for f in sorted(project.form_fields, key=lambda f: f.position or 0)]
    review_regs = (
        db.query(models.Registration)
        .filter(
            models.Registration.project_id == project_id,
            models.Registration.device_review_pending.is_(True),
        )
        .order_by(models.Registration.created_at.desc(), models.Registration.id.desc())
        .limit(100)
        .all()
    )
    device_colors, device_serials = registration_device_review.device_group_context(db, project_id)
    return {
        "project": {"id": project.id, "name": project.name, "enable_payment": bool(project.enable_payment)},
        "fields": fields,
        "rows": [_row(r, payments, device_colors, device_serials) for r in regs],
        "device_reviews": [_row(r, {}, device_colors, device_serials) for r in review_regs],
        "device_review_pending_count": int(
            db.query(func.count(models.Registration.id))
            .filter(
                models.Registration.project_id == project_id,
                models.Registration.device_review_pending.is_(True),
            )
            .scalar()
            or 0
        ),
        "total": total,
        "total_capped": headers.headers.get("X-Total-Capped") == "1",
        "next_cursor": headers.headers.get("X-Next-Cursor"),
        "limit": limit,
        "can_edit": _can_edit_project(db, me, project),
        "can_export": permissions.has_project_perm(db, me, project, "sheets.export"),
        "can_confirm_device_reviews": permissions.can_edit_registrations(db, me, project),
    }


@router.patch("/{project_id}/rows/{registration_id}")
def update_row(
    project_id: str,
    registration_id: int,
    payload: CellPatch,
    db: Session = Depends(get_db),
    me: models.User = Depends(get_current_user),
):
    project = _project(db, project_id, me)
    if not _can_edit_project(db, me, project):
        raise HTTPException(status_code=403, detail="এই শিট সম্পাদনার অনুমতি আপনার নেই")
    reg = (
        db.query(models.Registration)
        .filter(models.Registration.project_id == project_id, models.Registration.id == registration_id)
        .first()
    )
    if reg is None:
        raise HTTPException(status_code=404, detail="সারি পাওয়া যায়নি")
    if not payload.data:
        raise HTTPException(status_code=400, detail="কোনো পরিবর্তন নেই")
    data = dict(reg.data or {})
    for key, value in payload.data.items():
        key = str(key).strip()
        if not key or len(key) > 80:
            raise HTTPException(status_code=400, detail="কলামের নাম ঠিক নয়")
        if isinstance(value, (dict, list)):
            raise HTTPException(status_code=400, detail="শুধু লেখা বা সংখ্যা রাখা যাবে")
        text = "" if value is None else str(value)
        if len(text) > MAX_CELL:
            raise HTTPException(status_code=400, detail=f"একটি ঘরে সর্বোচ্চ {MAX_CELL} অক্ষর")
        data[key] = text
    reg.data = data  # reassign so SQLAlchemy notices the JSON change

    # keep the linked guest profile in step for the core contact fields
    if reg.customer_id:
        customer = db.query(models.Customer).filter(models.Customer.id == reg.customer_id).first()
        if customer is not None:
            for key, attr in (("full_name", "full_name"), ("email", "email"), ("location", "location"), ("profession", "profession")):
                if key in payload.data and str(payload.data[key]).strip():
                    setattr(customer, attr, str(payload.data[key]).strip())
    db.commit()
    db.refresh(reg)
    return _row(reg, {})


@router.get("/{project_id}/export.csv")
def export_sheet_csv(
    project_id: str,
    q: str = "",
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    db: Session = Depends(get_db),
    me: models.User = Depends(get_current_user),
):
    """Streams the whole (filtered) sheet as CSV — works for 100k+ rows
    without loading them all into memory or the browser."""
    import csv
    import io

    from fastapi.responses import StreamingResponse

    _require_sheet_perm(db, me, project_id, "sheets.export")
    project = _project(db, project_id, me)
    fields = sorted(project.form_fields, key=lambda f: f.position or 0)
    keys = [f.key for f in fields]
    query = db.query(models.Registration).filter(models.Registration.project_id == project_id)
    if q.strip():
        query = query.filter(registration_search(models.Registration, q))
    if date_from:
        query = query.filter(models.Registration.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        query = query.filter(models.Registration.created_at < datetime.combine(date_to, datetime.min.time()) + timedelta(days=1))
    query = query.order_by(models.Registration.id.desc())

    def rows():
        buf = io.StringIO()
        writer = csv.writer(buf)
        buf.write("﻿")
        writer.writerow([_cell(x) for x in ["Registration ID", *[f.label for f in fields], "Submitted At"]])
        yield buf.getvalue()
        last_id = None
        while True:
            page_q = query if last_id is None else query.filter(models.Registration.id < last_id)
            page = page_q.limit(2000).all()
            if not page:
                break
            buf = io.StringIO()
            writer = csv.writer(buf)
            for r in page:
                data = r.data or {}
                writer.writerow([_cell(x) for x in [r.reg_id, *[data.get(k, "") for k in keys], r.created_at.isoformat() if r.created_at else ""]])
            last_id = page[-1].id
            yield buf.getvalue()

    filename = f"{project.slug or project.id}-sheet.csv"
    return StreamingResponse(rows(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{filename}"'})
