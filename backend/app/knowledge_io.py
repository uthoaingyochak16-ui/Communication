"""Import / export of the AI's knowledge (CSV, XLSX, JSON, TXT) with a preview + validation report first.

Import: read rows → validate each (nothing is saved) → the person sees which rows are new / update / unchanged /
invalid (with the reason) → only on confirm are they saved, each with an audit entry (source "import").
Invalid rows are always reported, never silently dropped.
"""
from __future__ import annotations

import csv
import io
import json
import zipfile
from typing import Any
from xml.sax.saxutils import escape

from sqlalchemy.orm import Session

from . import knowledge, models, social_ai_files, social_ai_knowledge

MAX_ROWS = 5000
QA_ALIASES = {
    "question": ("question", "q", "প্রশ্ন"), "answer": ("answer", "a", "উত্তর", "জবাব"),
    "category": ("category", "বিভাগ", "ক্যাটাগরি"), "keywords": ("keywords", "keyword", "কিওয়ার্ড"),
    "data_class": ("data_class", "class", "ধরন", "type"), "valid_from": ("valid_from", "শুরু"),
    "valid_to": ("valid_to", "শেষ"), "review_due": ("review_due", "যাচাই"), "tags": ("tags", "ট্যাগ"),
    "enabled": ("enabled", "চালু"), "id": ("id",),
}
VAR_ALIASES = {
    "key": ("key", "কী"), "label": ("label", "নাম"), "value": ("value", "মান"), "value_type": ("value_type", "type", "ধরন"),
    "unit": ("unit", "একক"), "fresh_hours": ("fresh_hours", "ঘণ্টা"), "description": ("description", "বিবরণ"),
}


def _table(filename: str, data: bytes) -> list[list[str]]:
    ext = social_ai_files.extension(filename)
    if ext == "xlsx":
        return social_ai_files._xlsx_rows(data)
    raw = social_ai_files._decode(data)
    head = raw.split("\n", 1)[0]
    dialect = "excel-tab" if ext == "tsv" or ("\t" in head and "," not in head) else "excel"
    return [r for r in csv.reader(io.StringIO(raw), dialect=dialect) if any(c.strip() for c in r)]


def _map(header: list[str], aliases: dict[str, tuple[str, ...]]) -> dict[str, int]:
    head = [h.strip().lower().lstrip("﻿") for h in header]
    return {field: next(i for i, h in enumerate(head) if h in names) for field, names in aliases.items()
            if any(h in names for h in head)}


def read_rows(filename: str, data: bytes, target: str) -> list[dict[str, Any]]:
    """Raw rows as dicts (ValueError with a message when the file cannot be read at all)."""
    ext = social_ai_files.extension(filename)
    if len(data) > social_ai_files.MAX_BYTES:
        raise ValueError("ফাইল ১৫ MB-এর বেশি বড়")
    if ext == "json":
        try:
            parsed = json.loads(social_ai_files._decode(data))
        except ValueError as exc:
            raise ValueError("JSON ঠিক নেই") from exc
        items = parsed.get("items") or parsed.get("qa") or parsed.get("variables") if isinstance(parsed, dict) else parsed
        if not isinstance(items, list):
            raise ValueError("JSON-এ একটি তালিকা (list) দরকার")
        return [i if isinstance(i, dict) else {"__invalid__": str(i)[:80]} for i in items][:MAX_ROWS + 1]
    if ext in ("txt", "md") and target == "qa":
        pairs = social_ai_knowledge.parse_qa_text(social_ai_files._decode(data))
        if not pairs:
            raise ValueError('লেখায় কোনো "প্রশ্ন:" / "উত্তর:" জোড়া পাওয়া যায়নি')
        return pairs[:MAX_ROWS + 1]
    if ext not in ("csv", "tsv", "xlsx"):
        raise ValueError("CSV, XLSX, JSON বা TXT ফাইল দিন")
    rows = _table(filename, data)
    if len(rows) < 2:
        raise ValueError("ফাইলে শিরোনামের সারি আর অন্তত একটি তথ্যের সারি দরকার")
    cols = _map(rows[0], QA_ALIASES if target == "qa" else VAR_ALIASES)
    need = ("question", "answer") if target == "qa" else ("key", "value")
    missing = [n for n in need if n not in cols]
    if missing:
        raise ValueError(f"এই কলাম পাওয়া যায়নি: {', '.join(missing)} (প্রথম সারিতে কলামের নাম দিন)")
    out = []
    for r in rows[1:MAX_ROWS + 2]:
        out.append({f: (r[i].strip() if i < len(r) else "") for f, i in cols.items()})
    return out


def preview(db: Session, rows: list[dict[str, Any]], target: str) -> list[dict[str, Any]]:
    """Each row with a verdict: new | update | unchanged | invalid (+ errors). Nothing is saved."""
    report = []
    if target == "qa":
        existing = {}
        for row in db.query(models.SocialQA).filter(models.SocialQA.deleted_at.is_(None)).all():
            existing.setdefault(knowledge.normalize(row.question), row)
        seen: set[str] = set()
        for n, raw in enumerate(rows[:MAX_ROWS], start=2):
            item = {"row": n, "data": {k: v for k, v in raw.items() if not k.startswith("__")}}
            try:
                if raw.get("__invalid__"):
                    raise ValueError("সারিটি বস্তু (object) নয়")
                clean = knowledge.clean_qa(raw)
                key = knowledge.normalize(clean["question"])
                if key in seen:
                    raise ValueError("এই ফাইলে একই প্রশ্ন আগেও আছে")
                seen.add(key)
                match = existing.get(key)
                if match is None:
                    item["verdict"] = "new"
                else:
                    old = knowledge.snap_qa(match)
                    diff = [k for k, v in clean.items() if knowledge._iso(v) != old.get(k) and k in raw]
                    item["verdict"], item["id"], item["changes"] = ("update", match.id, diff) if diff else ("unchanged", match.id, [])
            except ValueError as exc:
                item["verdict"], item["error"] = "invalid", str(exc)
            report.append(item)
    else:
        existing = {v.key: v for v in db.query(models.KnowledgeVariable).filter(models.KnowledgeVariable.deleted_at.is_(None)).all()}
        seen = set()
        for n, raw in enumerate(rows[:MAX_ROWS], start=2):
            item = {"row": n, "data": {k: v for k, v in raw.items() if not k.startswith("__")}}
            try:
                clean = knowledge.clean_var({**raw, "label": raw.get("label") or raw.get("key")}, partial=False)
                clean["value"] = knowledge.check_value(clean["value_type"], raw.get("value") or "")
                if clean["key"] in seen:
                    raise ValueError("এই ফাইলে একই কী আগেও আছে")
                seen.add(clean["key"])
                match = existing.get(clean["key"])
                if match is None:
                    item["verdict"] = "new"
                else:
                    diff = [k for k in ("label", "value", "value_type", "unit", "fresh_hours", "description")
                            if k in raw and str(clean.get(k, "")) != str(getattr(match, k) or "")]
                    item["verdict"], item["id"], item["changes"] = ("update", match.id, diff) if diff else ("unchanged", match.id, [])
            except ValueError as exc:
                item["verdict"], item["error"] = "invalid", str(exc)
            report.append(item)
    if len(rows) > MAX_ROWS:
        report.append({"row": MAX_ROWS + 2, "verdict": "invalid", "error": f"একবারে সর্বোচ্চ {MAX_ROWS}টি সারি — বাকিগুলো আলাদা ফাইলে দিন", "data": {}})
    return report


def summary(report: list[dict[str, Any]]) -> dict[str, int]:
    out = {"new": 0, "update": 0, "unchanged": 0, "invalid": 0}
    for item in report:
        out[item["verdict"]] = out.get(item["verdict"], 0) + 1
    return out


# ── export ───────────────────────────────────────────────────────────────

QA_EXPORT = ("id", "question", "answer", "category", "keywords", "data_class", "status", "enabled", "valid_from",
             "valid_to", "review_due", "tags", "version", "updated_at")
VAR_EXPORT = ("key", "label", "value", "value_type", "unit", "fresh_hours", "state", "value_updated_at", "version", "description")


def export_rows(db: Session, target: str) -> tuple[tuple[str, ...], list[dict[str, Any]]]:
    if target == "variable":
        rows = (db.query(models.KnowledgeVariable).filter(models.KnowledgeVariable.deleted_at.is_(None))
                .order_by(models.KnowledgeVariable.key).all())
        return VAR_EXPORT, [{**knowledge.snap_var(r), "state": knowledge.var_state(r)} for r in rows]
    rows = (db.query(models.SocialQA).filter(models.SocialQA.deleted_at.is_(None))
            .order_by(models.SocialQA.category, models.SocialQA.id).all())
    return QA_EXPORT, [{**knowledge.snap_qa(r), "id": r.id, "updated_at": knowledge._iso(r.updated_at)} for r in rows]


def _cell(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    if value is None:
        return ""
    text = str(value)
    # a cell starting with = + - @ is run as a formula by Excel: keep it as text
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def to_csv(cols, rows) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    for r in rows:
        w.writerow([_cell(r.get(c)) for c in cols])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_xlsx(cols, rows) -> bytes:
    """A minimal valid .xlsx (inline strings), no extra library."""
    def ref(ci: int, ri: int) -> str:
        name = ""
        ci += 1
        while ci:
            ci, rem = divmod(ci - 1, 26)
            name = chr(65 + rem) + name
        return f"{name}{ri}"

    sheet_rows = []
    for ri, values in enumerate([list(cols)] + [[_cell(r.get(c)) for c in cols] for r in rows], start=1):
        cells = "".join(f'<c r="{ref(ci, ri)}" t="inlineStr"><is><t xml:space="preserve">{escape(str(v))}</t></is></c>'
                        for ci, v in enumerate(values))
        sheet_rows.append(f'<row r="{ri}">{cells}</row>')
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             f'<sheetData>{"".join(sheet_rows)}</sheetData></worksheet>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="knowledge" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


def to_txt(cols, rows, target: str) -> bytes:
    if target == "variable":
        lines = [f"{r['key']} = {r['value']} {r.get('unit') or ''} ({r['state']})".strip() for r in rows]
    else:
        lines = [f"প্রশ্ন: {r['question']}\nউত্তর: {r['answer']}\n" for r in rows]
    return "\n".join(lines).encode("utf-8")
