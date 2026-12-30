"""Knowledge sheets API (AI এজেন্ট → নলেজ বেস → শিট). Same permissions as the rest of the knowledge pages:
knowledge.view reads, knowledge.edit changes (audited, restorable), knowledge.approve rolls back."""
from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import knowledge, knowledge_io, knowledge_sheets as ks, models, social_ai_files
from ..database import get_db
from ..models import bd_now
from ..permissions import has_perm, require_perm
from .knowledge import _change_out, _names

router = APIRouter(prefix="/api/knowledge/sheets", tags=["knowledge-sheets"])


def _can(db: Session, me: models.User, perm: str) -> bool:
    return bool(me.is_super_admin or has_perm(db, me, perm) or has_perm(db, me, "knowledge.admin"))


def _sheet(db: Session, sheet_id: int) -> models.KnowledgeSheet:
    s = db.get(models.KnowledgeSheet, sheet_id)
    if s is None:
        raise HTTPException(status_code=404, detail="শিট পাওয়া যায়নি")
    return s


def _row(db: Session, row_id: int) -> models.KnowledgeSheetRow:
    r = db.get(models.KnowledgeSheetRow, row_id)
    if r is None:
        raise HTTPException(status_code=404, detail="সারি পাওয়া যায়নি")
    return r


def _sheet_out(s: models.KnowledgeSheet, rows: Optional[int] = None, names: Optional[dict] = None) -> dict[str, Any]:
    from .. import builtin_data

    return {"id": s.id, **ks.snap_sheet(s), "flags": ks.sheet_flags(s), "rows": rows,
            "permanent": builtin_data.is_permanent(s),  # built-in: always there, never deleted / switched off
            "owner_id": s.owner_id, "owner_name": (names or {}).get(s.owner_id or "", ""),
            "updated_by_name": (names or {}).get(s.updated_by or "", ""),
            "reviewed_at": knowledge._iso(s.reviewed_at), "updated_at": knowledge._iso(s.updated_at),
            "deleted_at": knowledge._iso(s.deleted_at)}


def _row_out(r: models.KnowledgeSheetRow) -> dict[str, Any]:
    return {"id": r.id, "data": r.data or {}, "version": int(r.version or 1), "position": r.position,
            "updated_at": knowledge._iso(r.updated_at), "deleted_at": knowledge._iso(r.deleted_at)}


def _bad(exc: ValueError):
    raise HTTPException(status_code=400, detail=str(exc)) from None


# ── sheets ───────────────────────────────────────────────────────────────


@router.get("")
def list_sheets(deleted: bool = False, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    from .. import program_sheet

    program_sheet.ensure_sheet(db)  # the permanent program list is always there
    m = models.KnowledgeSheet
    sheets = db.query(m).filter(m.deleted_at.isnot(None) if deleted else m.deleted_at.is_(None)).order_by(m.name).all()
    counts = dict(db.query(models.KnowledgeSheetRow.sheet_id, func.count(models.KnowledgeSheetRow.id))
                  .filter(models.KnowledgeSheetRow.deleted_at.is_(None)).group_by(models.KnowledgeSheetRow.sheet_id).all())
    names = _names(db, {s.owner_id for s in sheets} | {s.updated_by for s in sheets})
    return {"items": [_sheet_out(s, counts.get(s.id, 0), names) for s in sheets],
            "types": [{"value": k, "label": v} for k, v in ks.TYPE_LABEL.items()]}


@router.get("/find")
def find_in_sheets(q: str = Query("", max_length=200), db: Session = Depends(get_db),
                   _me: models.User = Depends(require_perm("knowledge.view"))):
    """The search box above the sheet list (user, 14 Dec 2026): which sheets hold `q` and in how many rows — every
    word must be in the row, Banglish / Bangla equivalents count (the same rule as a sheet's own search, ks.query)."""
    groups = ks.word_groups(q.strip())
    if not groups:
        return {"q": q.strip(), "items": [], "rows": 0}
    m = models.KnowledgeSheet
    sheets = {s.id: s for s in db.query(m).filter(m.deleted_at.is_(None)).all()}
    counts: dict[int, int] = {}
    for sheet_id, blobs in ks.row_blobs(db, sheets).items():
        n = sum(1 for blob in blobs if all(any(alt in blob for alt in g) for g in groups))
        if n:
            counts[sheet_id] = n
    items = sorted(({"id": i, "name": sheets[i].name, "rows": n} for i, n in counts.items()), key=lambda x: (-x["rows"], x["name"]))
    return {"q": q.strip(), "items": items, "rows": sum(counts.values())}


@router.get("/export-all")
def export_all_sheets(format: Literal["xlsx", "csv"] = "xlsx", db: Session = Depends(get_db),
                      _me: models.User = Depends(require_perm("knowledge.view"))):
    """Every sheet in the database in one .zip (user, 14 Dec 2026: "sob sheet database thake download korar option"):
    one file per sheet named after the sheet (the same file the sheet's own download gives — it imports back), and
    00_সূচিপত্র = the list (name, slug, rows, columns, AI on / off, what it holds). Deleted sheets / rows are left out."""
    import io
    import re
    import zipfile

    m = models.KnowledgeSheet
    sheets = db.query(m).filter(m.deleted_at.is_(None)).order_by(m.name).all()
    counts = dict(db.query(models.KnowledgeSheetRow.sheet_id, func.count(models.KnowledgeSheetRow.id))
                  .filter(models.KnowledgeSheetRow.deleted_at.is_(None)).group_by(models.KnowledgeSheetRow.sheet_id).all())
    buf = io.BytesIO()
    used: set[str] = set()
    index = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for s in sheets:
            base = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", s.name or s.slug or str(s.id)).strip()[:80] or str(s.id)
            fname = f"{base}.{format}"
            if fname.lower() in used:
                fname = f"{base} ({s.slug or s.id}).{format}"
            used.add(fname.lower())
            body, _mime = _export_body(db, s, format)
            z.writestr(fname, body)
            index.append({"শিট": s.name, "ফাইল": fname, "স্লাগ": s.slug or "", "সারি": str(counts.get(s.id, 0)),
                          "কলাম": ", ".join(c.get("label", "") for c in s.columns or [] if isinstance(c, dict)),
                          "AI ব্যবহার করে": "হ্যাঁ" if s.enabled else "না", "কী আছে": (s.description or "")[:500]})
        labels = ("শিট", "ফাইল", "স্লাগ", "সারি", "কলাম", "AI ব্যবহার করে", "কী আছে")
        z.writestr(f"00_সূচিপত্র.{format}", knowledge_io.to_xlsx(labels, index) if format == "xlsx" else knowledge_io.to_csv(labels, index))
    name = f"knowledge-sheets-{bd_now().strftime('%Y%m%d-%H%M')}.zip"
    return Response(content=buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


class ColumnIn(BaseModel):
    key: str = Field(default="", max_length=60)
    label: str = Field(min_length=1, max_length=80)
    type: Literal["text", "number", "money", "date", "phone", "url", "bool", "choice"] = "text"
    required: bool = False
    options: list[str] = Field(default_factory=list, max_length=50)


class SheetIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    slug: str = Field(default="", max_length=60)
    description: str = Field(default="", max_length=2000)
    category: str = Field(default="", max_length=60)
    columns: list[ColumnIn] = Field(min_length=1, max_length=ks.MAX_COLUMNS)
    enabled: bool = True
    review_days: int = Field(default=30, ge=1, le=3650)
    reason: str = Field(default="", max_length=1000)


class SheetPatch(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    description: Optional[str] = Field(default=None, max_length=2000)
    category: Optional[str] = Field(default=None, max_length=60)
    columns: Optional[list[ColumnIn]] = Field(default=None, min_length=1, max_length=ks.MAX_COLUMNS)
    enabled: Optional[bool] = None
    review_days: Optional[int] = Field(default=None, ge=1, le=3650)
    reason: str = Field(default="", max_length=1000)


@router.post("")
def create_sheet(payload: SheetIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    try:
        s = ks.create_sheet(db, payload.model_dump(exclude={"reason"}), me, payload.reason)
    except ValueError as exc:
        _bad(exc)
    db.commit()
    return _sheet_out(s, 0)


BIG_SHEET = 2000  # more rows than this (the website library: 25,000): pages of rows + search on the server
BIG_SHEET_PAGE = 300  # one page; the page asks for the next ones (?offset=) while scrolling — every row can be seen


@router.get("/{sheet_id}")
def get_sheet(sheet_id: int, deleted_rows: bool = False, db: Session = Depends(get_db),
              _me: models.User = Depends(require_perm("knowledge.view")), q: str = "",
              offset: int = Query(0, ge=0, le=10_000_000)):
    s = _sheet(db, sheet_id)
    query = db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == s.id)
    query = query.filter(models.KnowledgeSheetRow.deleted_at.isnot(None) if deleted_rows
                         else models.KnowledgeSheetRow.deleted_at.is_(None))
    total = query.count()
    big = total > BIG_SHEET and not deleted_rows
    if big and (q or "").strip():
        rows = ks.query(db, s, q.strip()[:300], limit=offset + BIG_SHEET_PAGE)[offset:]
    elif big:
        rows = (query.order_by(models.KnowledgeSheetRow.position.desc(), models.KnowledgeSheetRow.id.desc())
                .offset(offset).limit(BIG_SHEET_PAGE).all())
    else:
        rows = query.order_by(models.KnowledgeSheetRow.position, models.KnowledgeSheetRow.id).all()
    out = _sheet_out(s, total if not deleted_rows else None, _names(db, {s.owner_id, s.updated_by}))
    out["row_items"] = [_row_out(r) for r in rows]
    if big:  # the page shows these rows; the search box asks the server (?q=)
        more = len(rows) == BIG_SHEET_PAGE and (bool((q or "").strip()) or offset + len(rows) < total)
        out.update(rows_limited=True, rows_total=total, rows_shown=len(rows), rows_offset=offset, rows_has_more=more,
                   q=(q or "").strip()[:300])
    return out


@router.patch("/{sheet_id}")
def update_sheet(sheet_id: int, payload: SheetPatch, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    from .. import builtin_data, program_sheet

    data = payload.model_dump(exclude_unset=True, exclude={"reason"})
    sheet = _sheet(db, sheet_id)
    if builtin_data.is_permanent(sheet):
        if data.get("enabled") is False:
            raise HTTPException(status_code=409, detail="এটি স্থায়ী শিট — AI সবসময় এটি ব্যবহার করবে, বন্ধ করা যায় না")
        if "columns" in data:
            old_columns = sheet.columns or []
            new_columns = data["columns"]
            if [c["key"] for c in new_columns] != [c.get("key") for c in old_columns]:
                raise HTTPException(status_code=409, detail="এটি স্থায়ী শিট — কলাম যোগ, সরানো বা অবস্থান বদলানো যায় না")
            if program_sheet.is_locked(sheet):
                for old, new in zip(old_columns, new_columns):
                    if (old.get("key") != new.get("key")
                            or old.get("type") != new.get("type")
                            or bool(old.get("required")) != bool(new.get("required"))
                            or (old.get("options") or []) != (new.get("options") or [])):
                        raise HTTPException(status_code=409, detail="প্রোগ্রাম শিটের কলামের শুধু নাম বদলানো যায়")
                data["columns"] = [{**old, "label": str(new.get("label") or "").strip()[:80]}
                                   for old, new in zip(old_columns, new_columns)]
            else:
                raise HTTPException(status_code=409, detail="এটি স্থায়ী শিট — কলামের ধরন বা নাম বদলানো যায় না")
        data["enabled"] = True
    try:
        ks.update_sheet(db, sheet, data, me, payload.reason)
    except ValueError as exc:
        _bad(exc)
    db.commit()
    return get_sheet(sheet_id, False, db, me)


@router.delete("/{sheet_id}")
def delete_sheet(sheet_id: int, reason: str = Query("", max_length=1000), db: Session = Depends(get_db),
                 me: models.User = Depends(require_perm("knowledge.edit"))):
    from .. import program_sheet

    sheet = _sheet(db, sheet_id)
    from .. import builtin_data

    if program_sheet.is_locked(sheet) or builtin_data.is_permanent(sheet):
        raise HTTPException(status_code=409, detail="এটি স্থায়ী শিট — পুরো শিট মোছা যায় না (সারি সম্পাদনা / মোছা যায়; তথ্য নিজে থেকে আপডেট হয়)")
    ks.set_sheet_deleted(db, sheet, me, True, reason)
    db.commit()
    return {"ok": True}


@router.post("/{sheet_id}/restore")
def restore_sheet(sheet_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    ks.set_sheet_deleted(db, _sheet(db, sheet_id), me, False)
    db.commit()
    return get_sheet(sheet_id, False, db, me)


@router.post("/{sheet_id}/review")
def review_sheet(sheet_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    ks.review_sheet(db, _sheet(db, sheet_id), me)
    db.commit()
    return get_sheet(sheet_id, False, db, me)


@router.get("/{sheet_id}/history")
def sheet_history(sheet_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    """The sheet's own changes (name, columns …) and every row change of it, newest first."""
    row_ids = [r for (r,) in db.query(models.KnowledgeSheetRow.id).filter(models.KnowledgeSheetRow.sheet_id == sheet_id).all()]
    c = models.KnowledgeChange
    rows = (db.query(c).filter(((c.entity == "sheet") & (c.entity_id == sheet_id)) | ((c.entity == "row") & c.entity_id.in_(row_ids or [-1])))
            .order_by(c.id.desc()).limit(300).all())
    names = _names(db, {r.user_id for r in rows})
    return [_change_out(r, names) for r in rows]


# ── rows: one save for every change made in the grid ────────────────────


class RowCreate(BaseModel):
    key: str = Field(default="", max_length=40)  # the grid's temporary id, echoed back with any error
    data: dict[str, Any]


class RowUpdate(BaseModel):
    id: int
    data: dict[str, Any]


class SaveIn(BaseModel):
    create: list[RowCreate] = Field(default_factory=list, max_length=2000)
    update: list[RowUpdate] = Field(default_factory=list, max_length=2000)
    delete: list[int] = Field(default_factory=list, max_length=2000)
    reason: str = Field(default="", max_length=1000)


@router.post("/{sheet_id}/rows/save")
def save_rows(sheet_id: int, payload: SaveIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    """All grid changes at once. Nothing is saved if any row is invalid: the errors name each row and column."""
    s = _sheet(db, sheet_id)
    if s.deleted_at:
        raise HTTPException(status_code=400, detail="মুছে ফেলা শিট — আগে ফিরিয়ে আনুন")
    errors: list[dict[str, Any]] = []
    created = updated = deleted = 0
    for item in payload.create:
        try:
            ks.add_row(db, s, item.data, me, payload.reason)
            created += 1
        except ValueError as exc:
            errors.append({"key": item.key, "error": str(exc)})
    for item in payload.update:
        row = db.get(models.KnowledgeSheetRow, item.id)
        if row is None or row.sheet_id != s.id:
            errors.append({"id": item.id, "error": "সারি পাওয়া যায়নি"})
            continue
        try:
            updated += int(ks.update_row(db, s, row, item.data, me, payload.reason))
        except ValueError as exc:
            errors.append({"id": item.id, "error": str(exc)})
    for rid in dict.fromkeys(payload.delete):
        row = db.get(models.KnowledgeSheetRow, rid)
        if row is None or row.sheet_id != s.id:
            errors.append({"id": rid, "error": "সারি পাওয়া যায়নি"})
            continue
        ks.set_row_deleted(db, row, me, True, payload.reason)
        deleted += 1
    if errors:
        db.rollback()
        raise HTTPException(status_code=422, detail={"message": f"{len(errors)}টি সারিতে ভুল — কিছুই সংরক্ষণ হয়নি", "errors": errors})
    db.commit()
    from .. import program_sheet

    if program_sheet.is_locked(s):  # the program list: status / source at once, a program already over goes away
        program_sheet.tidy(db)
    return {"created": created, "updated": updated, "deleted": deleted, "sheet": get_sheet(sheet_id, False, db, me)}


@router.post("/rows/{row_id}/restore")
def restore_row(row_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    row = _row(db, row_id)
    ks.set_row_deleted(db, row, me, False)
    db.commit()
    return _row_out(row)


@router.get("/rows/{row_id}/history")
def row_history(row_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    from .knowledge import _history

    return _history(db, "row", row_id)


class RollbackIn(BaseModel):
    version: int = Field(ge=1)
    reason: str = Field(default="", max_length=1000)


@router.post("/rows/{row_id}/rollback")
def rollback_row(row_id: int, payload: RollbackIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.view"))):
    if not _can(db, me, "knowledge.approve"):
        raise HTTPException(status_code=403, detail="আগের ভার্সনে ফেরানোর অনুমতি নেই")
    row = _row(db, row_id)
    ks.rollback_row(db, row, payload.version, me, payload.reason)
    db.commit()
    return _row_out(row)


# ── query (what the AI will see) ─────────────────────────────────────────


@router.get("/{sheet_id}/query")
def query_sheet(sheet_id: int, q: str = Query("", max_length=300), column: str = Query("", max_length=60),
                value: str = Query("", max_length=300), db: Session = Depends(get_db),
                _me: models.User = Depends(require_perm("knowledge.view"))):
    s = _sheet(db, sheet_id)
    rows = ks.query(db, s, q, {column: value} if column else None)
    return {"rows": [_row_out(r) for r in rows], "count": len(rows)}


# ── import / export ──────────────────────────────────────────────────────


def _table(file_name: str, data: bytes) -> list[list[str]]:
    ext = social_ai_files.extension(file_name)
    if ext not in ("csv", "tsv", "xlsx"):
        raise ValueError("CSV বা XLSX ফাইল দিন")
    if len(data) > social_ai_files.MAX_BYTES:
        raise ValueError("ফাইল ১৫ MB-এর বেশি বড়")
    try:
        table = knowledge_io._table(file_name, data)
    except social_ai_files.FileReadError as exc:
        raise ValueError(str(exc)) from None
    if len(table) < 2:
        raise ValueError("প্রথম সারিতে কলামের নাম আর অন্তত একটি তথ্যের সারি দরকার")
    return table


def _job(db: Session, me: models.User, sheet: models.KnowledgeSheet, filename: str, table: list[list[str]]) -> dict[str, Any]:
    report = ks.preview_rows(sheet, table)
    job = models.KnowledgeImport(user_id=me.id, filename=filename[:255], target="sheet", rows=[i["data"] for i in report["items"]],
                                 report={**report, "sheet_id": sheet.id}, status="preview", created_at=bd_now())
    db.add(job)
    db.commit()
    return {"id": job.id, "filename": job.filename, **report}


@router.post("/{sheet_id}/import/preview")
async def import_preview(sheet_id: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                         me: models.User = Depends(require_perm("knowledge.edit"))):
    s = _sheet(db, sheet_id)
    try:
        table = _table(file.filename or "", await file.read(social_ai_files.MAX_BYTES + 1))
    except ValueError as exc:
        _bad(exc)
    if not ks.map_header(s, table[0]):
        raise HTTPException(status_code=400, detail="ফাইলের কোনো কলামের নাম এই শিটের কলামের সাথে মেলেনি — প্রথম সারিতে কলামের নাম দিন")
    return _job(db, me, s, file.filename or "", table)


@router.post("/from-file")
async def sheet_from_file(file: UploadFile = File(...), name: str = Form(..., min_length=2, max_length=160),
                          description: str = Form("", max_length=2000), db: Session = Depends(get_db),
                          me: models.User = Depends(require_perm("knowledge.edit"))):
    """A new sheet whose columns are the file's first row; its rows come as an import preview to confirm."""
    try:
        table = _table(file.filename or "", await file.read(social_ai_files.MAX_BYTES + 1))
        s = ks.create_sheet(db, {"name": name, "description": description, "columns": ks.columns_from_header(table[0])}, me,
                            f"ফাইল থেকে: {file.filename}", source="import")
    except ValueError as exc:
        _bad(exc)
    db.flush()
    preview = _job(db, me, s, file.filename or "", table)
    return {"sheet": _sheet_out(s, 0), "preview": preview}


@router.post("/import/{job_id}/commit")
def import_commit(job_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    job = db.get(models.KnowledgeImport, job_id)
    if job is None or job.user_id != me.id or job.target != "sheet":
        raise HTTPException(status_code=404, detail="ইমপোর্ট পাওয়া যায়নি")
    if job.status != "preview":
        raise HTTPException(status_code=409, detail="এই ইমপোর্ট আগেই শেষ হয়েছে")
    s = _sheet(db, int(job.report.get("sheet_id")))
    created, failed = 0, []
    for item in job.report.get("items", []):
        if item.get("verdict") != "new":
            continue
        try:
            ks.add_row(db, s, item["data"], me, f"ইমপোর্ট: {job.filename}", source="import")
            created += 1
        except ValueError as exc:  # checked again: the sheet may have changed since the preview
            failed.append({"row": item["row"], "reason": str(exc)})
    job.status = "committed"
    db.commit()
    invalid = [{"row": i["row"], "reason": i.get("error")} for i in job.report.get("items", []) if i.get("verdict") == "invalid"]
    return {"created": created, "invalid": invalid, "failed": failed}


def _export_body(db: Session, s: models.KnowledgeSheet, format: str) -> tuple[bytes, str]:
    """One sheet as a file: the first row = the column names (as on the screen), then every live row."""
    cols = s.columns or []
    rows = (db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == s.id, models.KnowledgeSheetRow.deleted_at.is_(None))
            .order_by(models.KnowledgeSheetRow.position, models.KnowledgeSheetRow.id).all())
    labels = tuple(c["label"] for c in cols)
    records = [{c["label"]: (r.data or {}).get(c["key"], "") for c in cols} for r in rows]
    if format == "json":
        import json

        body, mime = json.dumps({"sheet": s.name, "columns": cols, "rows": [r.data for r in rows]}, ensure_ascii=False, indent=2).encode(), "application/json"
    elif format == "xlsx":
        body, mime = knowledge_io.to_xlsx(labels, records), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        body, mime = knowledge_io.to_csv(labels, records), "text/csv; charset=utf-8"
    return body, mime


@router.get("/{sheet_id}/export")
def export_sheet(sheet_id: int, format: Literal["csv", "xlsx", "json"] = "csv", db: Session = Depends(get_db),
                 _me: models.User = Depends(require_perm("knowledge.view"))):
    s = _sheet(db, sheet_id)
    body, mime = _export_body(db, s, format)
    name = f"{s.slug}-{bd_now().strftime('%Y%m%d-%H%M')}.{format}"
    return Response(content=body, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'})
