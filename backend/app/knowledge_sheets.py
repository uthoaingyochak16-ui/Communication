"""Knowledge sheets — structured knowledge as tables (branches, fee list, schedules, contacts …).

A sheet has typed columns and rows of values. It is edited like a spreadsheet; every row change and every column
change is versioned in knowledge_changes (entity "row" / "sheet") with before/after, so history, diff, restore and
rollback work the same way as for Q&A. Rows are never hard-deleted.

The AI reads a sheet through `query` (by column value or text, Bangla / Banglish / English), so a value comes from
a row a person wrote — never from the model's memory.
"""
from __future__ import annotations

import re
from datetime import timedelta
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from . import knowledge, models
from .models import bd_now

TYPES = ("text", "number", "money", "date", "phone", "url", "bool", "choice")
TYPE_LABEL = {"text": "লেখা", "number": "সংখ্যা", "money": "টাকা", "date": "তারিখ", "phone": "ফোন", "url": "লিংক",
              "bool": "হ্যাঁ / না", "choice": "তালিকা থেকে"}
MAX_COLUMNS = 40
MAX_ROWS = 5000
SLUG_RE = re.compile(r"^[a-z][a-z0-9_]{1,59}$")
_BN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def slugify(text: str, fallback: str = "col") -> str:
    out = re.sub(r"[^a-z0-9]+", "_", (text or "").lower().translate(_BN)).strip("_")[:50]
    return out if out and out[0].isalpha() else f"{fallback}_{out}".strip("_")[:50] or fallback


# ── columns ──────────────────────────────────────────────────────────────


def clean_columns(raw: Any) -> list[dict[str, Any]]:
    """Validated column list (ValueError with a message for the person)."""
    if not isinstance(raw, list) or not raw:
        raise ValueError("অন্তত একটি কলাম দরকার")
    if len(raw) > MAX_COLUMNS:
        raise ValueError(f"সর্বোচ্চ {MAX_COLUMNS}টি কলাম")
    out, keys = [], set()
    for i, col in enumerate(raw, 1):
        if not isinstance(col, dict):
            raise ValueError(f"কলাম {i} ঠিক নেই")
        label = str(col.get("label") or "").strip()[:80]
        if not label:
            raise ValueError(f"কলাম {i}-এর নাম দিন")
        key = str(col.get("key") or "").strip().lower() or slugify(label, f"col{i}")
        if not SLUG_RE.match(key):
            key = slugify(key, f"col{i}")
        base, n = key, 2
        while key in keys:
            key, n = f"{base}_{n}", n + 1
        keys.add(key)
        ctype = str(col.get("type") or "text")
        if ctype not in TYPES:
            raise ValueError(f"'{label}' কলামের ধরন ঠিক নয়")
        options = [str(o).strip()[:60] for o in (col.get("options") or []) if str(o).strip()][:50] if ctype == "choice" else []
        if ctype == "choice" and not options:
            raise ValueError(f"'{label}' তালিকা কলামে অন্তত একটি বিকল্প দিন")
        out.append({"key": key, "label": label, "type": ctype, "required": bool(col.get("required")), "options": options})
    return out


def check_cell(col: dict[str, Any], value: Any) -> str:
    """The cell in canonical text form, or ValueError naming the column."""
    text = "" if value is None else str(value).strip()
    if text == "":
        if col.get("required"):
            raise ValueError(f"'{col['label']}' খালি রাখা যাবে না")
        return ""
    ctype = col.get("type", "text")
    try:
        if ctype in ("number", "money", "date", "bool"):
            return knowledge.check_value(ctype, text)
    except ValueError as exc:
        raise ValueError(f"'{col['label']}': {exc}") from None
    if ctype == "phone":
        digits = re.sub(r"[\s\-()]", "", text.translate(_BN))
        if not re.fullmatch(r"\+?\d{6,15}", digits):
            raise ValueError(f"'{col['label']}': ফোন নম্বর ঠিক নয়")
        return digits
    if ctype == "url":
        if not re.match(r"^https?://\S+\.\S+", text):
            raise ValueError(f"'{col['label']}': লিংক http:// বা https:// দিয়ে শুরু হতে হবে")
        return text[:500]
    if ctype == "choice":
        if text not in col.get("options", []):
            raise ValueError(f"'{col['label']}': '{text}' তালিকায় নেই ({', '.join(col['options'][:8])})")
        return text
    return text[:4000]


def clean_row(columns: list[dict[str, Any]], data: dict[str, Any], partial: bool = False) -> dict[str, str]:
    if not isinstance(data, dict):
        raise ValueError("সারির তথ্য ঠিক নেই")
    out = {}
    for col in columns:
        if partial and col["key"] not in data:
            continue
        out[col["key"]] = check_cell(col, data.get(col["key"]))
    if not partial and not any(out.values()):
        raise ValueError("সারিটি পুরো খালি")
    return out


# ── snapshots ────────────────────────────────────────────────────────────


def snap_sheet(s: models.KnowledgeSheet) -> dict[str, Any]:
    return {"slug": s.slug, "name": s.name, "description": s.description or "", "category": s.category or "",
            "columns": s.columns or [], "enabled": bool(s.enabled), "review_days": int(s.review_days or 30),
            "version": int(s.version or 1), "deleted": bool(s.deleted_at)}


def snap_row(r: models.KnowledgeSheetRow) -> dict[str, Any]:
    return {**{k: v for k, v in (r.data or {}).items()}, "_sheet_id": r.sheet_id, "_version": int(r.version or 1),
            "_deleted": bool(r.deleted_at)}


def sheet_flags(s: models.KnowledgeSheet) -> list[str]:
    flags = []
    if s.deleted_at:
        flags.append("deleted")
    if not s.reviewed_at:
        flags.append("never_reviewed")
    elif bd_now() - s.reviewed_at > timedelta(days=int(s.review_days or 30)):
        flags.append("review_overdue")
    return flags


# ── sheet life cycle ─────────────────────────────────────────────────────


def create_sheet(db: Session, data: dict[str, Any], user: Optional[models.User], reason: str = "", source: str = "ui") -> models.KnowledgeSheet:
    name = str(data.get("name") or "").strip()[:160]
    if len(name) < 2:
        raise ValueError("শিটের নাম দিন")
    slug = str(data.get("slug") or "").strip().lower() or slugify(name, "sheet")
    if not SLUG_RE.match(slug):
        slug = slugify(slug, "sheet")
    base, n = slug, 2
    while db.query(models.KnowledgeSheet.id).filter(models.KnowledgeSheet.slug == slug).first():
        slug, n = f"{base}_{n}", n + 1
    sheet = models.KnowledgeSheet(
        slug=slug, name=name, description=str(data.get("description") or "").strip()[:2000],
        category=str(data.get("category") or "").strip()[:60], columns=clean_columns(data.get("columns")),
        enabled=bool(data.get("enabled", True)), review_days=int(data.get("review_days") or 30), version=1,
        owner_id=data.get("owner_id") or None, updated_by=user.id if user else None, created_at=bd_now(), reviewed_at=bd_now(),
    )
    db.add(sheet)
    db.flush()
    knowledge.record(db, "sheet", sheet.id, 1, "create", None, snap_sheet(sheet), user, reason, source)
    return sheet


def update_sheet(db: Session, sheet: models.KnowledgeSheet, data: dict[str, Any], user: models.User, reason: str = "") -> models.KnowledgeSheet:
    if sheet.deleted_at:
        raise HTTPException(status_code=400, detail="মুছে ফেলা শিট — আগে ফিরিয়ে আনুন")
    before = snap_sheet(sheet)
    if "name" in data and data["name"] is not None:
        name = str(data["name"]).strip()[:160]
        if len(name) < 2:
            raise ValueError("শিটের নাম দিন")
        sheet.name = name
    for key, limit in (("description", 2000), ("category", 60)):
        if key in data and data[key] is not None:
            setattr(sheet, key, str(data[key]).strip()[:limit])
    if data.get("enabled") is not None:
        sheet.enabled = bool(data["enabled"])
    if data.get("review_days"):
        sheet.review_days = max(1, min(int(data["review_days"]), 3650))
    if data.get("columns") is not None:
        old = {c["key"]: c for c in sheet.columns or []}
        cols = clean_columns(data["columns"])
        # a column's key is kept when only its label / type changes (rows keep their data); a removed column only
        # disappears from view — the values stay in the rows and come back if the column is added again
        sheet.columns = cols
        changed_type = [c for c in cols if c["key"] in old and old[c["key"]]["type"] != c["type"]]
        if changed_type:
            bad = []
            for row in db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id,
                                                                 models.KnowledgeSheetRow.deleted_at.is_(None)).all():
                for c in changed_type:
                    try:
                        check_cell({**c, "required": False}, (row.data or {}).get(c["key"]))
                    except ValueError:
                        bad.append(row.id)
            if bad:
                raise ValueError(f"ধরন বদলানো যাবে না: {len(set(bad))}টি সারির মান নতুন ধরনে মেলে না (যেমন সারি #{bad[0]})")
    after = snap_sheet(sheet)
    if after == before:
        return sheet
    sheet.version = int(sheet.version or 1) + 1
    sheet.updated_by = user.id
    sheet.updated_at = bd_now()
    knowledge.record(db, "sheet", sheet.id, sheet.version, "update", before, snap_sheet(sheet), user, reason)
    return sheet


def set_sheet_deleted(db: Session, sheet: models.KnowledgeSheet, user: models.User, deleted: bool, reason: str = "") -> None:
    if bool(sheet.deleted_at) == deleted:
        return
    before = snap_sheet(sheet)
    sheet.deleted_at = bd_now() if deleted else None
    sheet.version = int(sheet.version or 1) + 1
    knowledge.record(db, "sheet", sheet.id, sheet.version, "delete" if deleted else "restore", before, snap_sheet(sheet), user, reason)


def review_sheet(db: Session, sheet: models.KnowledgeSheet, user: models.User) -> None:
    before = snap_sheet(sheet)
    sheet.reviewed_at = bd_now()
    knowledge.record(db, "sheet", sheet.id, sheet.version, "review", before, snap_sheet(sheet), user, "যাচাই করা হলো")


# ── rows ─────────────────────────────────────────────────────────────────


def _row_count(db: Session, sheet_id: int) -> int:
    return db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet_id,
                                                     models.KnowledgeSheetRow.deleted_at.is_(None)).count()


def add_row(db: Session, sheet: models.KnowledgeSheet, data: dict[str, Any], user: Optional[models.User], reason: str = "",
            source: str = "ui") -> models.KnowledgeSheetRow:
    if _row_count(db, sheet.id) >= MAX_ROWS:
        raise ValueError(f"একটি শিটে সর্বোচ্চ {MAX_ROWS}টি সারি")
    clean = clean_row(sheet.columns or [], data)
    last = db.query(models.KnowledgeSheetRow.position).filter(models.KnowledgeSheetRow.sheet_id == sheet.id) \
        .order_by(models.KnowledgeSheetRow.position.desc()).first()
    row = models.KnowledgeSheetRow(sheet_id=sheet.id, data=clean, position=(last[0] + 1) if last else 1, version=1,
                                   created_by=user.id if user else None, updated_by=user.id if user else None, created_at=bd_now())
    db.add(row)
    db.flush()
    knowledge.record(db, "row", row.id, 1, "create", None, snap_row(row), user, reason, source)
    sheet.updated_at = bd_now()
    return row


def update_row(db: Session, sheet: models.KnowledgeSheet, row: models.KnowledgeSheetRow, data: dict[str, Any],
               user: Optional[models.User], reason: str = "", source: str = "ui") -> bool:
    if row.deleted_at:
        raise ValueError("মুছে ফেলা সারি — আগে ফিরিয়ে আনুন")
    clean = clean_row(sheet.columns or [], data, partial=True)
    merged = {**(row.data or {}), **clean}
    if not any(merged.get(c["key"]) for c in sheet.columns or []):
        raise ValueError("সারিটি পুরো খালি — মুছতে চাইলে মুছুন")
    if merged == (row.data or {}):
        return False
    before = snap_row(row)
    row.data = merged
    row.version = int(row.version or 1) + 1
    row.updated_by = user.id if user else None
    row.updated_at = bd_now()
    knowledge.record(db, "row", row.id, row.version, "update", before, snap_row(row), user, reason, source)
    sheet.updated_at = bd_now()
    return True


def set_row_deleted(db: Session, row: models.KnowledgeSheetRow, user: models.User, deleted: bool, reason: str = "") -> None:
    if bool(row.deleted_at) == deleted:
        return
    before = snap_row(row)
    row.deleted_at = bd_now() if deleted else None
    row.version = int(row.version or 1) + 1
    knowledge.record(db, "row", row.id, row.version, "delete" if deleted else "restore", before, snap_row(row), user, reason)


def rollback_row(db: Session, row: models.KnowledgeSheetRow, version: int, user: models.User, reason: str = "") -> None:
    change = (db.query(models.KnowledgeChange)
              .filter(models.KnowledgeChange.entity == "row", models.KnowledgeChange.entity_id == row.id,
                      models.KnowledgeChange.version == version, models.KnowledgeChange.after.isnot(None))
              .order_by(models.KnowledgeChange.id.desc()).first())
    if change is None:
        raise HTTPException(status_code=404, detail="এই ভার্সন পাওয়া যায়নি")
    before = snap_row(row)
    row.data = {k: v for k, v in change.after.items() if not k.startswith("_")}
    row.deleted_at = None
    row.version = int(row.version or 1) + 1
    row.updated_by = user.id
    row.updated_at = bd_now()
    knowledge.record(db, "row", row.id, row.version, "rollback", before, snap_row(row), user, reason or f"ভার্সন {version}-এ ফেরানো হলো")


# ── reading (the AI's tool and the search box) ──────────────────────────


def _norm(text: str) -> str:
    return knowledge.normalize(text or "")


def _matches(row_text: str, words: list[str]) -> bool:
    return all(w in row_text for w in words)


def word_groups(text: str) -> list[set[str]]:
    """Each word of `text` with its Banglish / Bangla equivalents (the inbox AI's word map): a row matches when every
    group has one of its words in the row."""
    from .social_ai import _same

    return [{w, *(_same(w))} for w in _norm(text).split() if len(w) >= 2]


def row_matches(sheet: models.KnowledgeSheet, data: dict[str, Any], groups: list[set[str]]) -> bool:
    keys = [c["key"] for c in sheet.columns or [] if isinstance(c, dict) and c.get("key")] or list(data or {})
    blob = _norm(" ".join(str((data or {}).get(k, "")) for k in keys))
    return bool(groups) and all(any(alt in blob for alt in g) for g in groups)


_BLOBS: dict[int, tuple[tuple, list[str]]] = {}  # sheet id -> (row count, last change, last id) and each row's text


def row_blobs(db: Session, sheets: dict[int, models.KnowledgeSheet]) -> dict[int, list[str]]:
    """Each live row's normalised text per sheet, kept until the sheet changes (the find box above the sheet list
    reads 26,000+ rows: 2 s each time without this, a few ms with it)."""
    from sqlalchemy import func

    r = models.KnowledgeSheetRow
    keys = {sid: (n, str(last), top) for sid, n, last, top in db.query(r.sheet_id, func.count(r.id), func.max(r.updated_at), func.max(r.id))
            .filter(r.deleted_at.is_(None), r.sheet_id.in_(list(sheets) or [0])).group_by(r.sheet_id).all()}
    out: dict[int, list[str]] = {}
    for sid, key in keys.items():
        cached = _BLOBS.get(sid)
        if cached and cached[0] == (key, str(sheets[sid].columns)):
            out[sid] = cached[1]
            continue
        cols = [c["key"] for c in sheets[sid].columns or [] if isinstance(c, dict) and c.get("key")]
        blobs = [_norm(" ".join(str((d or {}).get(k, "")) for k in (cols or list(d or {}))))
                 for (d,) in db.query(r.data).filter(r.sheet_id == sid, r.deleted_at.is_(None)).yield_per(2000)]
        _BLOBS[sid] = ((key, str(sheets[sid].columns)), blobs)
        out[sid] = blobs
    for gone in set(_BLOBS) - set(keys):
        _BLOBS.pop(gone, None)
    return out


def query(db: Session, sheet: models.KnowledgeSheet, text: str = "", filters: Optional[dict[str, str]] = None,
          limit: int = 50) -> list[models.KnowledgeSheetRow]:
    """Rows matching every filter (column = value, normalised contains) and every word of `text` (in any column).
    Banglish / Bangla words are also matched through the same equivalences the inbox AI uses."""
    from .social_ai import _same

    rows = (db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id,
                                                      models.KnowledgeSheetRow.deleted_at.is_(None))
            .order_by(models.KnowledgeSheetRow.position, models.KnowledgeSheetRow.id).all())
    keys = {c["key"] for c in sheet.columns or []}
    filters = {k: _norm(str(v)) for k, v in (filters or {}).items() if k in keys and str(v).strip()}
    word_groups = []
    for w in _norm(text).split():
        if len(w) < 2:
            continue
        word_groups.append({w, *(_same(w))})
    out = []
    for r in rows:
        data = r.data or {}
        if any(f not in _norm(str(data.get(k, ""))) for k, f in filters.items()):
            continue
        blob = _norm(" ".join(str(data.get(k, "")) for k in keys))
        if word_groups and not all(any(alt in blob for alt in group) for group in word_groups):
            continue
        out.append(r)
        if len(out) >= limit:
            break
    return out


# ── import ───────────────────────────────────────────────────────────────


def map_header(sheet: models.KnowledgeSheet, header: list[str]) -> dict[int, str]:
    """File column index → sheet column key (by label or key, case / spacing ignored)."""
    names = {}
    for c in sheet.columns or []:
        names[_norm(c["label"])] = c["key"]
        names[c["key"]] = c["key"]
    out = {}
    for i, h in enumerate(header):
        key = names.get(_norm(h)) or names.get(str(h).strip().lower())
        if key and key not in out.values():
            out[i] = key
    return out


def columns_from_header(header: list[str]) -> list[dict[str, Any]]:
    return clean_columns([{"label": (h or f"কলাম {i + 1}").strip()[:80], "type": "text"} for i, h in enumerate(header)][:MAX_COLUMNS])


def preview_rows(sheet: models.KnowledgeSheet, table: list[list[str]]) -> dict[str, Any]:
    """Verdict per data row (new | invalid) and which file columns were not matched. Nothing is saved."""
    header, body = table[0], table[1:]
    mapping = map_header(sheet, header)
    unmatched = [h for i, h in enumerate(header) if i not in mapping and str(h).strip()]
    items = []
    for n, raw in enumerate(body[:MAX_ROWS], start=2):
        data = {key: (raw[i] if i < len(raw) else "") for i, key in mapping.items()}
        item = {"row": n, "data": data}
        try:
            item["data"] = clean_row(sheet.columns or [], data)
            item["verdict"] = "new"
        except ValueError as exc:
            item["verdict"], item["error"] = "invalid", str(exc)
        items.append(item)
    if len(body) > MAX_ROWS:
        items.append({"row": MAX_ROWS + 2, "verdict": "invalid", "error": f"একবারে সর্বোচ্চ {MAX_ROWS}টি সারি", "data": {}})
    return {"items": items, "unmatched": unmatched, "matched": [next(c["label"] for c in sheet.columns if c["key"] == k) for k in mapping.values()],
            "summary": {"new": sum(1 for i in items if i["verdict"] == "new"), "invalid": sum(1 for i in items if i["verdict"] == "invalid")}}
