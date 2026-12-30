"""AI knowledge management API (AI এজেন্ট → নলেজ বেস).

Permissions (checked here, not only in the UI):
  knowledge.view    read everything, audit log, run the AI test
  knowledge.edit    create / edit / delete (soft) / import; static edits wait for approval
  knowledge.approve approve / reject, rollback
  knowledge.admin   restore deleted, change a variable's key
"""
from __future__ import annotations

import time
import uuid
from datetime import date, timedelta
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import knowledge, knowledge_io, models, social_ai
from ..database import get_db
from ..models import bd_now
from ..permissions import has_perm, require_perm

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


def _can(db: Session, me: models.User, perm: str) -> bool:
    return bool(me.is_super_admin or has_perm(db, me, perm) or has_perm(db, me, "knowledge.admin"))


def _need(db: Session, me: models.User, perm: str, message: str) -> None:
    if not _can(db, me, perm):
        raise HTTPException(status_code=403, detail=message)


def _bad(exc: ValueError):
    raise HTTPException(status_code=400, detail=str(exc)) from None


def _names(db: Session, ids: set) -> dict[str, str]:
    ids = {i for i in ids if i}
    return {u.id: u.name for u in db.query(models.User).filter(models.User.id.in_(ids)).all()} if ids else {}


# ── Q&A / facts (static + slow-changing) ─────────────────────────────────


def _qa_out(row: models.SocialQA, names: dict[str, str]) -> dict[str, Any]:
    return {
        "id": row.id, **knowledge.snap_qa(row), "hit_count": int(row.hit_count or 0),
        "flags": knowledge.qa_flags(row), "used_by_ai": knowledge.usable(row), "pending_change": row.pending_change,
        "index_status": row.index_status or "indexed", "index_error": row.index_error or "",
        "owner_name": names.get(row.owner_id or "", ""), "updated_by_name": names.get(row.updated_by or "", ""),
        "reviewed_at": knowledge._iso(row.reviewed_at), "updated_at": knowledge._iso(row.updated_at),
        "created_at": knowledge._iso(row.created_at), "deleted_at": knowledge._iso(row.deleted_at),
    }


def _qa(db: Session, qa_id: int) -> models.SocialQA:
    row = db.get(models.SocialQA, qa_id)
    if row is None:
        raise HTTPException(status_code=404, detail="তথ্য পাওয়া যায়নি")
    return row


SORTS = {"updated": models.SocialQA.updated_at.desc(), "created": models.SocialQA.created_at.desc(),
         "question": models.SocialQA.question.asc(), "review": models.SocialQA.review_due.asc(),
         "used": models.SocialQA.hit_count.desc()}


@router.get("/items")
def list_items(
    q: str = "", data_class: str = "", category: str = "", status: str = "", owner: str = "", tag: str = "",
    flag: str = "", deleted: bool = False, sort: str = "updated", updated_days: int = Query(0, ge=0, le=3650),
    limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
    db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.view")),
):
    m = models.SocialQA
    query = db.query(m).filter(m.deleted_at.isnot(None) if deleted else m.deleted_at.is_(None))
    term = q.strip()
    if term:
        like = f"%{term}%"
        query = query.filter(or_(m.question.ilike(like), m.answer.ilike(like), m.keywords.ilike(like), m.category.ilike(like)))
    if data_class in knowledge.CLASSES:
        query = query.filter(m.data_class == data_class)
    if category:
        query = query.filter(m.category == category)
    if status in knowledge.STATUSES:
        query = query.filter(m.status == status)
    if owner:
        query = query.filter(m.owner_id == (me.id if owner == "me" else owner))
    if updated_days:
        query = query.filter(m.updated_at >= bd_now() - timedelta(days=updated_days))
    now = bd_now()
    flag_filters = {
        "expired": (m.valid_to.isnot(None)) & (m.valid_to < now),
        "not_yet": (m.valid_from.isnot(None)) & (m.valid_from > now),
        "review_overdue": (m.review_due.isnot(None)) & (m.review_due < now.date()),
        "never_reviewed": m.reviewed_at.is_(None),
        "pending": (m.status == "pending") | (m.pending_change.isnot(None)),
        "index_failed": m.index_status == "failed",
        "disabled": m.enabled.is_(False),
    }
    if flag in flag_filters:
        query = query.filter(flag_filters[flag])
    if flag in ("duplicates", "conflicts"):
        ids = [i for g in knowledge.duplicate_groups(db, 500) if g["conflict"] == (flag == "conflicts") for i in g["ids"]]
        query = query.filter(m.id.in_(ids or [-1]))
    rows = query.order_by(SORTS.get(sort, SORTS["updated"]), m.id.desc()).all() if tag else None
    if tag:  # tags live in JSON: filtered here (portable across SQLite / PostgreSQL)
        rows = [r for r in rows if tag in (r.tags or [])]
        total, page = len(rows), rows[offset:offset + limit]
    else:
        total = query.with_entities(func.count(m.id)).scalar() or 0
        page = query.order_by(SORTS.get(sort, SORTS["updated"]), m.id.desc()).offset(offset).limit(limit).all()
    names = _names(db, {r.owner_id for r in page} | {r.updated_by for r in page})
    return {"total": total, "items": [_qa_out(r, names) for r in page]}


@router.get("/facets")
def facets(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    """Categories, tags and owners for the filters."""
    m = models.SocialQA
    cats = (db.query(m.category, func.count(m.id)).filter(m.deleted_at.is_(None)).group_by(m.category)
            .order_by(func.count(m.id).desc()).all())
    tags: dict[str, int] = {}
    for (t,) in db.query(m.tags).filter(m.deleted_at.is_(None), m.tags.isnot(None)).all():
        for tag in t or []:
            tags[tag] = tags.get(tag, 0) + 1
    owners = _names(db, {o for (o,) in db.query(m.owner_id).distinct().all()})
    return {"categories": [{"name": c or "", "count": n} for c, n in cats],
            "tags": sorted(tags.items(), key=lambda kv: -kv[1])[:100],
            "owners": [{"id": k, "name": v} for k, v in owners.items()],
            "users": [{"id": u.id, "name": u.name} for u in db.query(models.User).filter(models.User.is_active.is_(True)).order_by(models.User.name).all()]}


class ItemIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    answer: str = Field(min_length=1, max_length=20000)
    keywords: str = Field(default="", max_length=500)
    category: str = Field(default="", max_length=60)
    data_class: Literal["static", "slow"] = "static"
    enabled: bool = True
    valid_from: Optional[str] = None
    valid_to: Optional[str] = None
    review_due: Optional[str] = None
    owner_id: Optional[str] = None
    tags: list[str] = Field(default_factory=list, max_length=20)
    reason: str = Field(default="", max_length=1000)


class ItemPatch(BaseModel):
    question: Optional[str] = Field(default=None, min_length=2, max_length=1000)
    answer: Optional[str] = Field(default=None, min_length=1, max_length=20000)
    keywords: Optional[str] = Field(default=None, max_length=500)
    category: Optional[str] = Field(default=None, max_length=60)
    data_class: Optional[Literal["static", "slow"]] = None
    enabled: Optional[bool] = None
    status: Optional[Literal["draft", "active", "archived"]] = None
    valid_from: Optional[str] = None
    valid_to: Optional[str] = None
    review_due: Optional[str] = None
    owner_id: Optional[str] = None
    tags: Optional[list[str]] = Field(default=None, max_length=20)
    reason: str = Field(default="", max_length=1000)


class ReasonIn(BaseModel):
    reason: str = Field(default="", max_length=1000)


@router.get("/items/{qa_id}")
def get_item(qa_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    row = _qa(db, qa_id)
    return _qa_out(row, _names(db, {row.owner_id, row.updated_by}))


@router.post("/items")
def create_item(payload: ItemIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    data = payload.model_dump(exclude={"reason"})
    try:
        row = knowledge.create_qa(db, data, me, can_approve=_can(db, me, "knowledge.approve"), reason=payload.reason)
    except ValueError as exc:
        _bad(exc)
    db.commit()
    return _qa_out(row, _names(db, {row.owner_id, row.updated_by}))


@router.patch("/items/{qa_id}")
def update_item(qa_id: int, payload: ItemPatch, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    row = _qa(db, qa_id)
    data = payload.model_dump(exclude_unset=True, exclude={"reason"})
    try:
        row, outcome = knowledge.update_qa(db, row, data, me, can_approve=_can(db, me, "knowledge.approve"), reason=payload.reason)
    except ValueError as exc:
        _bad(exc)
    db.commit()
    return {**_qa_out(row, _names(db, {row.owner_id, row.updated_by})), "outcome": outcome}


@router.delete("/items/{qa_id}")
def delete_item(qa_id: int, reason: str = Query("", max_length=1000), db: Session = Depends(get_db),
                me: models.User = Depends(require_perm("knowledge.edit"))):
    knowledge.delete_qa(db, _qa(db, qa_id), me, reason)
    db.commit()
    return {"ok": True}


@router.post("/items/{qa_id}/restore")
def restore_item(qa_id: int, payload: ReasonIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.view"))):
    _need(db, me, "knowledge.edit", "ফিরিয়ে আনার অনুমতি নেই")
    knowledge.restore_qa(db, _qa(db, qa_id), me, payload.reason)
    db.commit()
    return get_item(qa_id, db, me)


@router.post("/items/{qa_id}/approve")
def approve_item(qa_id: int, payload: ReasonIn, approve: bool = True, db: Session = Depends(get_db),
                 me: models.User = Depends(require_perm("knowledge.view"))):
    _need(db, me, "knowledge.approve", "অনুমোদনের অনুমতি নেই")
    knowledge.approve_qa(db, _qa(db, qa_id), me, approve, payload.reason)
    db.commit()
    return get_item(qa_id, db, me)


class RollbackIn(BaseModel):
    version: int = Field(ge=1)
    reason: str = Field(default="", max_length=1000)


@router.post("/items/{qa_id}/rollback")
def rollback_item(qa_id: int, payload: RollbackIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.view"))):
    _need(db, me, "knowledge.approve", "আগের ভার্সনে ফেরানোর অনুমতি নেই")
    try:
        knowledge.rollback_qa(db, _qa(db, qa_id), payload.version, me, payload.reason)
    except ValueError as exc:
        _bad(exc)
    db.commit()
    return get_item(qa_id, db, me)


@router.post("/items/{qa_id}/review")
def review_item(qa_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    knowledge.review_qa(db, _qa(db, qa_id), me)
    db.commit()
    return get_item(qa_id, db, me)


@router.post("/items/{qa_id}/reindex")
def reindex_item(qa_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    """Rebuild this entry's search features now (the shared index refreshes itself from the table)."""
    row = _qa(db, qa_id)
    try:
        features = social_ai._features(f"{row.question} {row.keywords or ''}")
        if not features:
            raise ValueError("প্রশ্নে খোঁজার মতো কোনো শব্দ নেই")
        row.index_status, row.index_error = "indexed", ""
    except Exception as exc:  # noqa: BLE001 - shown on the record, retry possible
        row.index_status, row.index_error = "failed", str(exc)[:300]
    row.updated_at = bd_now()  # the in-memory index sees the change and rebuilds
    db.commit()
    return get_item(qa_id, db, me)


@router.get("/items/{qa_id}/history")
def item_history(qa_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    return _history(db, "qa", qa_id)


class BulkIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=2000)
    action: Literal["enable", "disable", "archive", "activate", "delete", "review", "set_category", "set_class"]
    value: str = Field(default="", max_length=60)
    reason: str = Field(default="", max_length=1000)


@router.post("/items/bulk")
def bulk_items(payload: BulkIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    """One action on many entries; each change is audited on its own, failures are reported per entry."""
    can_approve = _can(db, me, "knowledge.approve")
    done, failed = 0, []
    for row in db.query(models.SocialQA).filter(models.SocialQA.id.in_(payload.ids)).all():
        try:
            if payload.action == "delete":
                knowledge.delete_qa(db, row, me, payload.reason)
            elif payload.action == "review":
                knowledge.review_qa(db, row, me)
            else:
                change = {"enable": {"enabled": True}, "disable": {"enabled": False}, "archive": {"status": "archived"},
                          "activate": {"status": "active"}, "set_category": {"category": payload.value},
                          "set_class": {"data_class": payload.value}}[payload.action]
                knowledge.update_qa(db, row, change, me, can_approve=can_approve, reason=payload.reason or "একসাথে বদল")
            done += 1
        except (HTTPException, ValueError) as exc:
            failed.append({"id": row.id, "reason": getattr(exc, "detail", None) or str(exc)})
    db.commit()
    return {"done": done, "failed": failed}


# ── variables (volatile) ─────────────────────────────────────────────────


def _var_out(row: models.KnowledgeVariable, names: dict[str, str]) -> dict[str, Any]:
    value, since = knowledge.effective(row)  # the value in force now, also when the next value has taken over
    return {"id": row.id, **knowledge.snap_var(row), "value": value, "value_updated_at": knowledge._iso(since),
            "state": knowledge.var_state(row),
            "owner_name": names.get(row.owner_id or "", ""), "updated_by_name": names.get(row.updated_by or "", ""),
            "used_in": 0, "updated_at": knowledge._iso(row.updated_at), "deleted_at": knowledge._iso(row.deleted_at)}


def _var(db: Session, var_id: int) -> models.KnowledgeVariable:
    row = db.get(models.KnowledgeVariable, var_id)
    if row is None:
        raise HTTPException(status_code=404, detail="ভেরিয়েবল পাওয়া যায়নি")
    return row


@router.get("/variables")
def list_variables(q: str = "", state: str = "", deleted: bool = False, db: Session = Depends(get_db),
                   _me: models.User = Depends(require_perm("knowledge.view"))):
    v = models.KnowledgeVariable
    query = db.query(v).filter(v.deleted_at.isnot(None) if deleted else v.deleted_at.is_(None))
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(or_(v.key.ilike(like), v.label.ilike(like), v.value.ilike(like)))
    rows = query.order_by(v.key).all()
    if state:
        rows = [r for r in rows if knowledge.var_state(r) == state]
    names = _names(db, {r.owner_id for r in rows} | {r.updated_by for r in rows})
    # where each variable is used ({{key}} in live answers)
    usage: dict[str, int] = {}
    for (answer,) in db.query(models.SocialQA.answer).filter(models.SocialQA.deleted_at.is_(None),
                                                             models.SocialQA.answer.like("%{{%")).all():
        for key in set(knowledge.VAR_RE.findall(answer or "")):
            usage[key] = usage.get(key, 0) + 1
    out = []
    for r in rows:
        item = _var_out(r, names)
        item["used_in"] = usage.get(r.key, 0)
        out.append(item)
    missing = sorted(k for k in usage if k not in {r.key for r in rows})  # answers use a key that does not exist
    return {"items": out, "missing_keys": missing}


class VarIn(BaseModel):
    key: str = Field(min_length=2, max_length=60)
    label: str = Field(default="", max_length=160)
    value: str = Field(default="", max_length=2000)
    value_type: Literal["text", "number", "money", "date", "bool"] = "text"
    unit: str = Field(default="", max_length=30)
    description: str = Field(default="", max_length=1000)
    fresh_hours: int = Field(default=24, ge=1, le=24 * 365)
    # how long the value stays right: number + unit (minute / hour / day / month); wins over fresh_hours
    fresh_value: Optional[int] = Field(default=None, ge=1, le=525600)
    fresh_unit: Optional[Literal["minute", "hour", "day", "month"]] = None
    owner_id: Optional[str] = None
    # Step 5 / 5b: when the value is in force ("YYYY-MM-DD" / ISO; "" = always), and a next value that takes over by
    # itself on its date (a planned price change)
    valid_from: Optional[str] = Field(default=None, max_length=40)
    valid_to: Optional[str] = Field(default=None, max_length=40)
    next_value: Optional[str] = Field(default=None, max_length=2000)
    next_value_from: Optional[str] = Field(default=None, max_length=40)
    reason: str = Field(default="", max_length=1000)


class VarPatch(BaseModel):
    key: Optional[str] = Field(default=None, min_length=2, max_length=60)
    label: Optional[str] = Field(default=None, max_length=160)
    value: Optional[str] = Field(default=None, max_length=2000)
    value_type: Optional[Literal["text", "number", "money", "date", "bool"]] = None
    unit: Optional[str] = Field(default=None, max_length=30)
    description: Optional[str] = Field(default=None, max_length=1000)
    fresh_hours: Optional[int] = Field(default=None, ge=1, le=24 * 365)
    fresh_value: Optional[int] = Field(default=None, ge=1, le=525600)
    fresh_unit: Optional[Literal["minute", "hour", "day", "month"]] = None
    owner_id: Optional[str] = None
    # Step 5 / 5b: when the value is in force ("YYYY-MM-DD" / ISO; "" = always), and a next value that takes over by
    # itself on its date (a planned price change)
    valid_from: Optional[str] = Field(default=None, max_length=40)
    valid_to: Optional[str] = Field(default=None, max_length=40)
    next_value: Optional[str] = Field(default=None, max_length=2000)
    next_value_from: Optional[str] = Field(default=None, max_length=40)
    reason: str = Field(default="", max_length=1000)


def _var_data(payload: BaseModel, unset: bool) -> dict[str, Any]:
    data = payload.model_dump(exclude_unset=unset, exclude={"reason"})
    if data.get("fresh_value") is None:
        data.pop("fresh_value", None)
        data.pop("fresh_unit", None)
    else:
        data.pop("fresh_hours", None)
        data["fresh_unit"] = data.get("fresh_unit") or "hour"
    return data


@router.post("/variables")
def create_variable(payload: VarIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    try:
        row = knowledge.save_var(db, None, _var_data(payload, False), me,
                                 can_admin=_can(db, me, "knowledge.admin"), reason=payload.reason)
    except ValueError as exc:
        _bad(exc)
    db.commit()
    return _var_out(row, {})


@router.patch("/variables/{var_id}")
def update_variable(var_id: int, payload: VarPatch, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    try:
        row = knowledge.save_var(db, _var(db, var_id), _var_data(payload, True), me,
                                 can_admin=_can(db, me, "knowledge.admin"), reason=payload.reason)
    except ValueError as exc:
        _bad(exc)
    db.commit()
    return _var_out(row, {})


@router.post("/variables/{var_id}/confirm")
def confirm_variable(var_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    row = _var(db, var_id)
    if row.deleted_at or not (row.value or "").strip():
        raise HTTPException(status_code=400, detail="মান নেই — আগে মান দিন")
    knowledge.confirm_var(db, row, me)
    db.commit()
    return _var_out(row, {})


@router.delete("/variables/{var_id}")
def delete_variable(var_id: int, reason: str = Query("", max_length=1000), db: Session = Depends(get_db),
                    me: models.User = Depends(require_perm("knowledge.edit"))):
    knowledge.delete_var(db, _var(db, var_id), me, reason)
    db.commit()
    return {"ok": True}


@router.post("/variables/{var_id}/restore")
def restore_variable(var_id: int, payload: ReasonIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.view"))):
    _need(db, me, "knowledge.edit", "ফিরিয়ে আনার অনুমতি নেই")
    knowledge.restore_var(db, _var(db, var_id), me, payload.reason)
    db.commit()
    return _var_out(_var(db, var_id), {})


@router.post("/variables/{var_id}/rollback")
def rollback_variable(var_id: int, payload: RollbackIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.view"))):
    _need(db, me, "knowledge.approve", "আগের ভার্সনে ফেরানোর অনুমতি নেই")
    knowledge.rollback_var(db, _var(db, var_id), payload.version, me, payload.reason)
    db.commit()
    return _var_out(_var(db, var_id), {})


@router.get("/variables/{var_id}/history")
def variable_history(var_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    return _history(db, "variable", var_id)


@router.post("/variables/sync-events")
def sync_events(db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    out = knowledge.sync_event_variables(db, me)
    db.commit()
    return out


# ── audit log, history, dashboard ────────────────────────────────────────


def _change_out(c: models.KnowledgeChange, names: dict[str, str]) -> dict[str, Any]:
    before, after = c.before or {}, c.after or {}
    fields = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k) and k not in ("version",))
    return {"id": c.id, "entity": c.entity, "entity_id": c.entity_id, "version": c.version, "action": c.action,
            "reason": c.reason or "", "source": c.source or "", "user_name": names.get(c.user_id or "", "সিস্টেম"),
            "at": knowledge._iso(c.created_at), "fields": fields, "before": before, "after": after,
            "title": (after or before).get("question") or (after or before).get("key") or ""}


def _history(db: Session, entity: str, entity_id: int) -> list[dict[str, Any]]:
    rows = (db.query(models.KnowledgeChange).filter(models.KnowledgeChange.entity == entity,
                                                    models.KnowledgeChange.entity_id == entity_id)
            .order_by(models.KnowledgeChange.id.desc()).limit(200).all())
    names = _names(db, {r.user_id for r in rows})
    return [_change_out(r, names) for r in rows]


@router.get("/changes")
def audit_log(entity: str = "", action: str = "", user_id: str = "", days: int = Query(0, ge=0, le=3650), q: str = "",
              limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
              db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    c = models.KnowledgeChange
    query = db.query(c)
    if entity:
        query = query.filter(c.entity == entity)
    if action:
        query = query.filter(c.action == action)
    if user_id:
        query = query.filter(c.user_id == user_id)
    if days:
        query = query.filter(c.created_at >= bd_now() - timedelta(days=days))
    if q.strip():
        query = query.filter(c.reason.ilike(f"%{q.strip()}%"))
    total = query.with_entities(func.count(c.id)).scalar() or 0
    rows = query.order_by(c.id.desc()).offset(offset).limit(limit).all()
    names = _names(db, {r.user_id for r in rows})
    return {"total": total, "items": [_change_out(r, names) for r in rows]}


@router.get("/dashboard")
def get_dashboard(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    out = knowledge.dashboard(db)
    out["duplicate_groups"] = knowledge.duplicate_groups(db, 20)
    return out


# ── import / export ──────────────────────────────────────────────────────


@router.post("/import/preview")
async def import_preview(file: UploadFile = File(...), target: Literal["qa", "variable"] = Form("qa"),
                         db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    data = await file.read(knowledge_io.social_ai_files.MAX_BYTES + 1)
    try:
        rows = knowledge_io.read_rows(file.filename or "file", data, target)
    except (ValueError, KeyError, IndexError) as exc:
        raise HTTPException(status_code=400, detail=str(exc) or "ফাইলটি পড়া যায়নি") from None
    report = knowledge_io.preview(db, rows, target)
    job = models.KnowledgeImport(user_id=me.id, filename=(file.filename or "")[:255], target=target, rows=rows[:knowledge_io.MAX_ROWS],
                                 report={"items": report, "summary": knowledge_io.summary(report)}, status="preview", created_at=bd_now())
    db.add(job)
    db.commit()
    return {"id": job.id, "filename": job.filename, "target": target, **job.report}


class CommitIn(BaseModel):
    update_existing: bool = True
    reason: str = Field(default="", max_length=1000)


@router.post("/import/{job_id}/commit")
def import_commit(job_id: int, payload: CommitIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    job = db.get(models.KnowledgeImport, job_id)
    if job is None or job.user_id != me.id:
        raise HTTPException(status_code=404, detail="ইমপোর্ট পাওয়া যায়নি")
    if job.status != "preview":
        raise HTTPException(status_code=409, detail="এই ইমপোর্ট আগেই শেষ হয়েছে")
    report = knowledge_io.preview(db, job.rows, job.target)  # checked again: the data may have changed meanwhile
    can_approve, can_admin = _can(db, me, "knowledge.approve"), _can(db, me, "knowledge.admin")
    reason = payload.reason or f"ইমপোর্ট: {job.filename}"
    created = updated = 0
    failed = []
    for item, raw in zip(report, job.rows):
        try:
            if item["verdict"] == "new":
                if job.target == "qa":
                    knowledge.create_qa(db, raw, me, can_approve=can_approve, reason=reason, source="import")
                else:
                    knowledge.save_var(db, None, {**raw, "label": raw.get("label") or raw.get("key")}, me,
                                       can_admin=can_admin, reason=reason, source="import")
                created += 1
            elif item["verdict"] == "update" and payload.update_existing:
                if job.target == "qa":
                    knowledge.update_qa(db, db.get(models.SocialQA, item["id"]), {k: raw[k] for k in item["changes"]}, me,
                                        can_approve=can_approve, reason=reason, source="import")
                else:
                    knowledge.save_var(db, db.get(models.KnowledgeVariable, item["id"]), {k: raw[k] for k in item["changes"]}, me,
                                       can_admin=can_admin, reason=reason, source="import")
                updated += 1
        except (HTTPException, ValueError) as exc:
            failed.append({"row": item["row"], "reason": getattr(exc, "detail", None) or str(exc)})
    job.status = "committed"
    db.commit()
    invalid = [{"row": i["row"], "reason": i.get("error")} for i in report if i["verdict"] == "invalid"]
    return {"created": created, "updated": updated, "unchanged": sum(1 for i in report if i["verdict"] == "unchanged"),
            "invalid": invalid, "failed": failed}


@router.get("/export")
def export(target: Literal["qa", "variable"] = "qa", format: Literal["csv", "xlsx", "json", "txt"] = "csv",
           db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    cols, rows = knowledge_io.export_rows(db, target)
    stamp = bd_now().strftime("%Y%m%d-%H%M")
    name = f"ai-knowledge-{'qa' if target == 'qa' else 'variables'}-{stamp}.{format}"
    if format == "json":
        body, mime = json_dumps({"items": rows}), "application/json"
    elif format == "xlsx":
        body, mime = knowledge_io.to_xlsx(cols, rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif format == "txt":
        body, mime = knowledge_io.to_txt(cols, rows, target), "text/plain; charset=utf-8"
    else:
        body, mime = knowledge_io.to_csv(cols, rows), "text/csv; charset=utf-8"
    return Response(content=body, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'})


def json_dumps(value: Any) -> bytes:
    import json

    return json.dumps(value, ensure_ascii=False, indent=2, default=str).encode("utf-8")


# ── saved views ──────────────────────────────────────────────────────────


class ViewIn(BaseModel):
    page: Literal["items", "variables", "changes"] = "items"
    name: str = Field(min_length=1, max_length=80)
    filters: dict[str, Any] = Field(default_factory=dict)


@router.get("/views")
def list_views(page: str = "items", db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.view"))):
    rows = (db.query(models.KnowledgeSavedView).filter(models.KnowledgeSavedView.user_id == me.id,
                                                       models.KnowledgeSavedView.page == page)
            .order_by(models.KnowledgeSavedView.name).all())
    return [{"id": r.id, "name": r.name, "filters": r.filters or {}} for r in rows]


@router.post("/views")
def save_view(payload: ViewIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.view"))):
    allowed = {"q", "data_class", "category", "status", "owner", "tag", "flag", "sort", "updated_days", "state", "entity", "action", "days"}
    row = models.KnowledgeSavedView(user_id=me.id, page=payload.page, name=payload.name.strip(),
                                    filters={k: v for k, v in payload.filters.items() if k in allowed and isinstance(v, (str, int, bool))},
                                    created_at=bd_now())
    db.add(row)
    db.commit()
    return {"id": row.id, "name": row.name, "filters": row.filters}


@router.delete("/views/{view_id}")
def delete_view(view_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.view"))):
    row = db.get(models.KnowledgeSavedView, view_id)
    if row is None or row.user_id != me.id:  # only one's own
        raise HTTPException(status_code=404, detail="পাওয়া যায়নি")
    db.delete(row)  # a saved filter is a personal shortcut, not knowledge
    db.commit()
    return {"ok": True}


# ── test the AI (nothing is sent anywhere) and "what did the AI use" ─────


class TestIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


@router.post("/test")
async def test_ai(payload: TestIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.view"))):
    """The guest-facing answer for this question, with every source and how fresh it is. A throwaway conversation is
    used and rolled back: no message is stored or sent, no lead is made."""
    cfg = social_ai.load_config(db)
    contact = models.SocialContact(channel="messenger", external_id=f"aitest-probe-{uuid.uuid4().hex[:10]}",
                                   profile_name="AI পরীক্ষা", bot_state={}, bot_paused=False)
    db.add(contact)
    db.flush()
    started = time.monotonic()
    try:
        outcome = await social_ai.respond(db, contact, payload.question.strip(), cfg)
        sources = social_ai.outcome_sources(db, outcome)
    finally:
        db.rollback()
    return {"reply": outcome.reply, "mode": outcome.mode, "handoff": bool(outcome.handoff), "model": outcome.model or "",
            "error": outcome.error or "", "ms": int((time.monotonic() - started) * 1000), "sources": sources,
            "ai_enabled": bool(cfg.get("enabled"))}


@router.get("/ai-log")
def ai_log(limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    """Recent AI replies with the records / variables (and their versions then) they were built from."""
    rows = db.query(models.SocialAiLog).order_by(models.SocialAiLog.id.desc()).limit(limit).all()
    return [{"id": r.id, "at": knowledge._iso(r.created_at), "mode": r.mode, "guest_text": r.guest_text or "",
             "reply": r.reply or "", "sources": r.sources or [{"type": "qa", "id": int(i)} for i in (r.qa_ids or [])],
             "handoff": bool(r.handoff), "model": r.model or ""} for r in rows]
