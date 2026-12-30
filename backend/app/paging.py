"""Paging for tables that can hold billions of rows.

Three rules, used by every big list endpoint (guests, tasks, registrations,
sheets, follow-ups, call logs):

1. **Keyset (cursor) pages, never OFFSET scans.** A page is "the next N rows
   after this (sort value, id)". The database jumps straight there through
   the index, so page 1 and page 40 000 cost the same. The cursor goes back
   to the browser in ``X-Next-Cursor``. Small offsets (≤ ``MAX_OFFSET``) are
   still accepted for old clients.
2. **Never count a whole big table.** Filtered totals are counted only up to
   ``COUNT_CAP`` (shown as "10,000+"); an unfiltered total on PostgreSQL is
   the planner estimate (``pg_class.reltuples``), exact enough for a header.
3. **One page = one bounded query** (limit + 1 row to know if more exist).
"""
from __future__ import annotations

import base64
import json
from datetime import date, datetime
from typing import Any, Sequence

from fastapi import HTTPException, Response
from sqlalchemy import and_, false, or_, text

COUNT_CAP = 10_000
MAX_OFFSET = 5_000
SEARCH_COUNT_CAP = COUNT_CAP  # backward name


def _enc(values: Sequence[Any]) -> str:
    def conv(v):
        if isinstance(v, (datetime, date)):
            return {"t": v.isoformat()}
        return v
    raw = json.dumps([conv(v) for v in values], separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _dec(cursor: str) -> list[Any]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        vals = json.loads(raw)
        return [datetime.fromisoformat(v["t"]) if isinstance(v, dict) and "t" in v else v for v in vals]
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="পেজের cursor সঠিক নয়") from exc


def _attr(column) -> str:
    """Attribute name behind an order column (``name COLLATE x`` → ``name``)."""
    key = getattr(column, "key", None)
    if key:
        return key
    inner = getattr(column, "left", None)  # (never `or`: a SQL clause has no truth value)
    if inner is None:
        inner = getattr(column, "element", None)
    if inner is None:
        raise ValueError(f"cannot page on {column!r}")
    return _attr(inner)


def _after(columns, values, desc: bool):
    """(c1, c2, …) < / > (v1, v2, …) written portably (works on SQLite too)."""
    clauses = []
    for i, col in enumerate(columns):
        eqs = [columns[j] == values[j] for j in range(i)]
        # SQL booleans do not support < / > on every dialect.  Treat their
        # two-value ordering explicitly so priority-first task cursors work.
        if isinstance(values[i], bool):
            has_later_boolean = values[i] if desc else not values[i]
            cmp = (col == (not values[i])) if has_later_boolean else false()
        else:
            cmp = col < values[i] if desc else col > values[i]
        clauses.append(and_(*eqs, cmp))
    return or_(*clauses)


def keyset_page(
    query,
    response: Response,
    columns: Sequence,
    *,
    desc: bool = True,
    limit: int = 50,
    cursor: str | None = None,
    offset: int = 0,
    row_key=None,
):
    """Return one page ordered by ``columns`` (last one must be unique, e.g. id)
    and set ``X-Next-Cursor`` when another page exists."""
    ordered = query.order_by(*[(c.desc() if desc else c.asc()) for c in columns])
    if cursor:
        vals = _dec(cursor)
        if len(vals) != len(columns):
            raise HTTPException(status_code=400, detail="পেজের cursor সঠিক নয়")
        ordered = ordered.filter(_after(columns, vals, desc))
    elif offset:
        if offset > MAX_OFFSET:
            raise HTTPException(status_code=400, detail="অনেক পরের পেজের জন্য offset নয়, cursor (X-Next-Cursor) ব্যবহার করুন")
        ordered = ordered.offset(offset)
    rows = ordered.limit(limit + 1).all()
    more = len(rows) > limit
    rows = rows[:limit]
    if more and rows:
        last = rows[-1]
        key = row_key(last) if row_key else [getattr(last, _attr(c)) for c in columns]
        response.headers["X-Next-Cursor"] = _enc(key)
    return rows


def estimated_rows(session, table: str) -> int | None:
    """Planner estimate of a table's row count (PostgreSQL), O(1)."""
    bind = session.get_bind()
    if bind.dialect.name != "postgresql":
        return None
    n = session.execute(text("SELECT reltuples::bigint FROM pg_class WHERE relname = :t"), {"t": table}).scalar()
    return int(n) if n and n > 0 else None


def set_total(response: Response, query, capped: bool = True, estimate_table: str | None = None) -> int:
    """X-Total-Count for the list header, without ever scanning a huge table.

    ``estimate_table`` = the query is unfiltered → use the planner estimate
    on PostgreSQL (X-Total-Estimated: 1). Otherwise count at most
    ``COUNT_CAP`` + 1 rows (X-Total-Capped: 1 when there are more)."""
    if estimate_table:
        est = estimated_rows(query.session, estimate_table)
        if est is not None and est > COUNT_CAP:
            response.headers["X-Total-Count"] = str(est)
            response.headers["X-Total-Estimated"] = "1"
            return est
    if capped:
        sub = query.order_by(None).limit(COUNT_CAP + 1).subquery()
        n = query.session.query(sub).count()
        if n > COUNT_CAP:
            response.headers["X-Total-Count"] = str(COUNT_CAP)
            response.headers["X-Total-Capped"] = "1"
            return COUNT_CAP
    else:
        n = query.order_by(None).count()
    response.headers["X-Total-Count"] = str(n)
    return n


def capped_count(query) -> tuple[int, bool]:
    sub = query.order_by(None).limit(COUNT_CAP + 1).subquery()
    n = query.session.query(sub).count()
    return (COUNT_CAP, True) if n > COUNT_CAP else (n, False)
