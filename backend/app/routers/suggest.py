"""Type-ahead suggestions for any input box (frontend GlobalAutosuggest).

GET /api/suggest?kind=location&q=dha → ["Dhaka", "Dhanmondi", …]

`kind` is guessed by the browser from the input's name / label / placeholder.
Every source stays inside what the user may already see: guest values only
from guests in the user's scope, program names only from visible programs.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models, permissions
from ..auth import get_current_user
from ..database import get_db
from ..search_text import BN_DIGITS, like_pattern

router = APIRouter(prefix="/api/suggest", tags=["suggest"])

KINDS = ("name", "mobile", "email", "location", "profession", "program", "designation", "center", "user", "stage", "text")


def _distinct(db: Session, column, q: str, limit: int, scope=None, base=None) -> list[str]:
    query = (base if base is not None else db.query(column)).filter(column.is_not(None), column != "")
    if scope is not None:
        query = query.filter(scope)
    out: list[str] = []
    contains = like_pattern(q)          # "%text%" with wildcards escaped by "!"
    starts = contains[1:]               # "text%"
    # starts-with first, then contains
    for pattern in (starts, contains):
        if len(out) >= limit:
            break
        rows = (
            query.filter(column.ilike(pattern, escape="!"))
            .with_entities(column)
            .group_by(column)
            .order_by(func.count().desc())
            .limit(limit * 2)
            .all()
        )
        for (value,) in rows:
            value = str(value).strip()
            if value and value not in out:
                out.append(value)
            if len(out) >= limit:
                break
    return out[:limit]


@router.get("")
def suggest(
    kind: str = "text",
    q: str = Query("", max_length=80),
    limit: int = Query(8, ge=1, le=20),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    term = q.strip()
    if not term:
        return {"kind": kind, "items": []}
    kind = kind if kind in KINDS else "text"
    perms = permissions.get_effective_permissions(db, current_user)
    sees_guests = current_user.is_super_admin or permissions.is_legacy_admin(current_user) or "guests.view" in perms
    guest_scope = permissions.customer_scope_clause(db, current_user) if sees_guests else None

    def guests(column, text=None):
        if not sees_guests:
            return []
        return _distinct(db, column, text or term, limit, guest_scope, db.query(column).select_from(models.Customer))

    def programs():
        query = permissions.scope_projects(db.query(models.Project.name), db, current_user)
        return _distinct(db, models.Project.name, term, limit, base=query)

    def users(column):
        return _distinct(db, column, term, limit, base=db.query(column).filter(models.User.is_active.is_(True)))

    if kind == "name":
        items = guests(models.Customer.full_name)
    elif kind == "mobile":
        items = guests(models.Customer.mobile, term.translate(BN_DIGITS))
    elif kind == "email":
        items = guests(models.Customer.email)
    elif kind == "location":
        items = guests(models.Customer.location)
        if len(items) < limit:
            items += [v for v in users(models.User.center) if v not in items]
    elif kind == "profession":
        items = guests(models.Customer.profession)
    elif kind == "program":
        items = programs()
    elif kind == "designation":
        items = users(models.User.designation)
    elif kind == "center":
        items = users(models.User.center)
        if len(items) < limit:
            items += [v for v in guests(models.Customer.location) if v not in items]
    elif kind == "user":
        items = users(models.User.name)
    elif kind == "stage":
        from .. import stages

        items = [s for s in stages.get_stages(db) if term.lower() in s.lower()]
    else:
        items = programs()
        for extra in (guests(models.Customer.location), guests(models.Customer.full_name)):
            items += [v for v in extra if v not in items]
    return {"kind": kind, "items": items[:limit]}
