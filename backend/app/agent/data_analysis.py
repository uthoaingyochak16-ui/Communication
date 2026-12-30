"""General data analysis for the AI chat — ONE engine for any question over any table (user, 20 Dec 2026: "protita
analysis er jonno amake alada alada vabe bole add kora lagche keno? sob possible analysis method add koro").
Widget tool `data_analyze`. A table / column / topic added later works with no code change: tables are read from the
database models, topics come as word lists the AI writes.

A request (all parts optional except `table`):
  filters   — any number, all must hold (AND); {"any_of": [...]} = one of them (OR). A filter = {"column", "op", "value"}:
              eq ne in not_in gt gte lt lte between contains contains_any not_contains starts is_empty not_empty.
              Column forms everywhere: "age" (plain), "profile.age" (inside JSON), "customer_id->age" (a column of the
              LINKED table, follows the foreign key), "customer_id->extra_data.gender".
  where / date_column + from / to — short forms of eq filters and a date range.
  group_by  — up to 3: a column, a number in bands, a date by day / week / month / year / weekday / hour, a topic.
  topics    — {"topic": ["word", ...]}: a row counts for every topic its text matches.
  measures  — up to 8: count, count_distinct, sum, avg, min, max, median, rate (% of the rows that match the measure's
              own `where` filters); every measure can have `where` (e.g. count of attended) and a name `as`.
  match     — how `filters` combine: "all" (default, AND), "any" (OR) or "both" (two results side by side). The date
              range and `where` always hold. A filter with "or_missing": true also lets rows WITHOUT that value pass
              (e.g. guests whose age is not written).
  having    — after grouping: keep only groups whose measure / key matches (e.g. guests with more than 2 registrations).
  then      — a SECOND step over those groups: {"group_by": [...], "measures": [...]} (e.g. how many guests registered
              1, 2, 3+ times; average registrations per guest).
  sort / order / limit.
Filters on a plain or linked column run in SQL; JSON / text-number / topic work is done here on at most MAX_ROWS rows
(the answer says when it was cut).

Who: a Super Admin — every table. Others need `insights.view` and only get SCOPED tables (their own visible guests, inbox,
tasks, registrations, leads — the rule of their pages); phone / e-mail / NID columns are never used for them.
Passwords / tokens / keys are never read for anybody. Read only.
"""
from __future__ import annotations

import json
import re
import statistics
from collections import defaultdict
from datetime import date, datetime
from typing import Any, Callable, Optional

from sqlalchemy.orm import Session

from .. import insights, models

MAX_ROWS = 150_000  # live 23 Dec 2026: 51,895 inbox messages, the old 50,000 silently left out the newest
TOP = 30
MAX_LIMIT = 200
_PRIVATE_COL = re.compile(r"(mobile|phone|email|e_mail|nid|passport|address_line)", re.I)
_DATE_TEXT = re.compile(r"^\d{4}-\d{2}(-\d{2})?([ T]\d{2}(:\d{2}){0,2})?$")
_NUM_TEXT = re.compile(r"\s*-?[\d০-৯]+(\.\d+)?\s*")
UNKNOWN = "জানা নেই"
OPS = ("eq", "ne", "in", "not_in", "gt", "gte", "lt", "lte", "between", "contains", "contains_any", "not_contains",
       "starts", "is_empty", "not_empty")
_NEGATIVE = {"ne": "eq", "not_in": "in", "not_contains": "contains_any", "is_empty": "not_empty"}
MEASURES = ("count", "count_distinct", "sum", "avg", "min", "max", "median", "rate")
PERIODS = ("day", "week", "month", "year", "weekday", "hour")
_WEEKDAYS = ["সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার", "শুক্রবার", "শনিবার", "রবিবার"]


# names people (and models) use for the main tables (real-model run 20 Dec 2026: "guests" was tried first every time)
ALIASES = {"guests": "customers", "guest": "customers", "customer": "customers", "crm_guests": "customers",
           "contacts": "social_contacts", "inbox_guests": "social_contacts", "social_guests": "social_contacts",
           "messages": "social_messages", "inbox_messages": "social_messages", "programs": "projects",
           "program": "projects", "events": "projects", "event": "projects", "registration": "registrations",
           "leads": "social_leads", "task": "tasks"}


class AnalysisError(ValueError):
    """Something the person asked that cannot be counted (unknown table / column, no permission, bad filter)."""


class _NotSql(Exception):
    """This condition is checked here, not in SQL."""


def _scoped(db: Session, me: models.User) -> dict[str, Callable[[], Any]]:
    """Table → the query of the rows this person may see (their pages' own rule)."""
    def messages():
        visible = insights.contacts_q(db, me).with_entities(models.SocialContact.id)
        return db.query(models.SocialMessage).filter(models.SocialMessage.contact_id.in_(visible.scalar_subquery()))

    return {
        "customers": lambda: insights.customers_q(db, me),
        "social_contacts": lambda: insights.contacts_q(db, me),
        "social_messages": messages,
        "tasks": lambda: insights.tasks_q(db, me),
        "registrations": lambda: insights.registrations_q(db, me),
        "social_leads": lambda: insights.social_leads_q(db, me),
    }


def scoped_tables(db: Session, me: models.User) -> list[str]:
    return sorted(_scoped(db, me))


# ── values ────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _num(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    m = re.match(r"-?\d+(?:\.\d+)?", text)
    return float(m.group(0)) if m else None


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "y", "হ্যাঁ", "ha", "haa", "on")


def _iso(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return str(value if value is not None else "").strip()


def _as_dt(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    text = str(value or "").strip()[:19].replace("T", " ")
    for fmt, size in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10), ("%Y-%m", 7)):
        try:
            return datetime.strptime(text[:size], fmt)
        except ValueError:
            continue
    return None


def _band_labels(edges: list[float]) -> list[str]:
    def span(lo, hi):
        return f"{lo:g}–{hi - 1:g}" if float(lo).is_integer() and float(hi).is_integer() else f"{lo:g}–{hi:g}"

    return [f"{edges[0]:g}-এর কম", *[span(lo, hi) for lo, hi in zip(edges, edges[1:])], f"{edges[-1]:g}+", UNKNOWN]


def _band_label(value: Any, edges: list[float]) -> str:
    n = _num(value)
    labels = _band_labels(edges)
    if n is None:
        return UNKNOWN
    if n < edges[0]:
        return labels[0]
    for i, (lo, hi) in enumerate(zip(edges, edges[1:])):
        if lo <= n < hi:
            return labels[i + 1]
    return labels[-2]


def _period(value: Any, period: str) -> str:
    if value is None or value == "":
        return UNKNOWN
    if period in ("day", "month", "year"):
        return _iso(value)[:{"day": 10, "month": 7, "year": 4}[period]] or UNKNOWN
    dt = _as_dt(value)
    if dt is None:
        return UNKNOWN
    if period == "week":
        y, w, _ = dt.isocalendar()
        return f"{y}-W{w:02d}"
    if period == "weekday":
        return _WEEKDAYS[dt.weekday()]
    return f"{dt.hour:02d}:00"


def _period_order(period: str, keys: list[str]) -> list[str]:
    if period == "weekday":
        return [d for d in _WEEKDAYS if d in keys] + [k for k in keys if k not in _WEEKDAYS]
    return sorted(keys, key=lambda k: (k == UNKNOWN, k))


def _plain(value: Any) -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        return UNKNOWN
    if isinstance(value, bool):
        return "হ্যাঁ" if value else "না"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (datetime, date)):
        return _iso(value)
    return str(value).strip()[:80]


def _json_get(value: Any, path: list[str]) -> Any:
    for key in path:
        if isinstance(value, str) and value.strip().startswith("{"):
            try:
                value = json.loads(value)
            except ValueError:
                return None
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip()) or value == [] or value == {}


def _same(value: Any, wanted: Any) -> bool:
    if isinstance(value, list):
        return any(_same(v, wanted) for v in value)
    if isinstance(value, bool) or isinstance(wanted, bool):
        return not _empty(value) and _truthy(value) == _truthy(wanted)
    if _NUM_TEXT.fullmatch(str(wanted)) and _NUM_TEXT.fullmatch(_iso(value) or "x"):
        return _num(value) == _num(wanted)
    return _iso(value).lower() == str(wanted).strip().lower()


def _compare(value: Any, op: str, wanted: Any) -> bool:
    if _empty(value):
        return False
    w = str(wanted).strip()
    if _DATE_TEXT.match(w):
        v = _iso(value)[:len(w)]
        if not _DATE_TEXT.match(v or "x"):
            return False
    else:
        v, w = _num(value), _num(wanted)
        if v is None or w is None:
            return False
    return {"gt": v > w, "gte": v >= w, "lt": v < w, "lte": v <= w}[op]


def _py_match(value: Any, op: str, wanted: Any) -> bool:
    if op in ("is_empty", "not_empty"):
        return _empty(value) == (op == "is_empty")
    many = wanted if isinstance(wanted, list) else [wanted]
    if op in ("eq", "in"):
        return any(_same(value, w) for w in many)
    if op in ("ne", "not_in"):
        return not any(_same(value, w) for w in many)
    if op == "between":
        return _compare(value, "gte", many[0]) and _compare(value, "lte", many[1])
    if op in ("gt", "gte", "lt", "lte"):
        return _compare(value, op, wanted)
    text = json.dumps(value, ensure_ascii=False).lower() if isinstance(value, (dict, list)) else _iso(value).lower()
    words = [str(w).strip().lower() for w in many if str(w).strip()]
    if op in ("contains", "contains_any"):
        return any(w in text for w in words)
    if op == "not_contains":
        return not any(w in text for w in words)
    return any(text.startswith(w) for w in words)  # starts


# ── the table and its column references ───────────────────────────────────────────────────────────────────────────────

class _Table:
    def __init__(self, db: Session, me: models.User, name: str):
        from .widget_agent import _HIDDEN_COL, _tables

        self.db, self.me, self.name = db, me, name
        self.super = bool(me.is_super_admin)
        tables = _tables()
        self.asked = name
        if name not in tables:
            name = ALIASES.get(name.lower().strip(), name)
        if name not in tables:
            words = [w for w in re.split(r"[\s_\-]+", self.asked.lower()) if len(w) > 2]
            near = [n for n in sorted(tables) if any(w.rstrip("s") in n for w in words)][:12]
            raise AnalysisError(f"'{self.asked}' নামে টেবিল নেই। কাছাকাছি: {', '.join(near) or '—'}। প্রধান টেবিল: "
                                "customers (CRM অতিথি: age, profession, location, customer_problem), social_contacts "
                                "(ইনবক্স অতিথি: profile JSON), social_messages, registrations, projects (প্রোগ্রাম), tasks, "
                                "social_leads — বাকিগুলো database_map-এ")
        self.name = name
        if not self.super and name not in _scoped(db, me):
            raise AnalysisError("আপনি এই বিশ্লেষণ করতে পারেন শুধু এই টেবিলগুলোতে (আপনার দেখার সীমার ডেটা): "
                                + ", ".join(scoped_tables(db, me)))
        self.table = tables[name]
        self.hidden = _HIDDEN_COL
        self.cols = {c.name: c for c in self.table.columns if not _HIDDEN_COL.search(c.name)}
        self.needed: set[str] = set()
        self.links: dict[tuple, dict] = {}

    def column(self, key: str, what: str):
        if key not in self.cols:
            raise AnalysisError(f"{what}: '{self.name}' টেবিলে '{key}' কলাম নেই / দেখা যায় না। কলাম: "
                                + ", ".join(list(self.cols)[:40]))
        if not self.super and _PRIVATE_COL.search(key):
            raise AnalysisError(f"'{key}' (ফোন / ইমেইল ধরনের তথ্য) দিয়ে বিশ্লেষণ করা যায় না")
        return self.cols[key]

    def ref(self, raw: Any, what: str) -> dict:
        raw = str(raw or "").strip()
        if not raw:
            raise AnalysisError(f"{what}: column দিন")
        if "->" in raw:
            fk_name, rest = [p.strip() for p in raw.split("->", 1)]
            path = rest.split(".")
            fk = self.column(fk_name, what)
            targets = list(fk.foreign_keys)
            if not targets:
                raise AnalysisError(f"'{fk_name}' কোনো টেবিলের সঙ্গে যুক্ত নয় (foreign key নেই)")
            target_table = targets[0].column.table
            if path[0] not in target_table.columns or self.hidden.search(path[0]):
                visible = [c.name for c in target_table.columns if not self.hidden.search(c.name)]
                raise AnalysisError(f"'{target_table.name}' টেবিলে '{path[0]}' কলাম নেই / দেখা যায় না। কলাম: "
                                    + ", ".join(visible[:40]))
            if not self.super and _PRIVATE_COL.search(path[0]):
                raise AnalysisError(f"'{path[0]}' (ফোন / ইমেইল ধরনের তথ্য) দিয়ে বিশ্লেষণ করা যায় না")
            self.needed.add(fk_name)
            link = self.links.setdefault((fk_name, path[0]), {
                "fk": fk_name, "fk_col": fk, "table": target_table, "key": targets[0].column.name, "col": path[0],
                "map": {}, "load": False})
            return {"source": "link", "link": link, "path": path[1:], "label": raw,
                    "sql_col": None if path[1:] else target_table.c[path[0]]}
        path = raw.split(".")
        col = self.column(path[0], what)
        self.needed.add(path[0])
        return {"source": "row", "column": path[0], "path": path[1:], "label": raw,
                "sql_col": None if path[1:] else col}

    @staticmethod
    def use(ref: dict) -> dict:
        """The value of this reference is read here (not only in SQL)."""
        if ref["source"] == "link":
            ref["link"]["load"] = True
        return ref

    @staticmethod
    def value(ref: dict, row: dict) -> Any:
        if ref["source"] == "link":
            value = ref["link"]["map"].get(row.get(ref["link"]["fk"]))
        else:
            value = row.get(ref["column"])
        return _json_get(value, ref["path"]) if ref["path"] else value

    def base_query(self):
        if self.super:
            return self.db.query(self.table)
        return _scoped(self.db, self.me)[self.name]()


# ── filters ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def _filter(t: _Table, spec: Any) -> dict:
    if not isinstance(spec, dict):
        raise AnalysisError("filter = {\"column\", \"op\", \"value\"}")
    if "any_of" in spec:
        group = spec.get("any_of") if isinstance(spec.get("any_of"), list) else []
        if not group:
            raise AnalysisError("any_of-এ অন্তত একটি filter দিন")
        return {"any": [_filter(t, s) for s in group[:12]]}
    spec = _short_form(spec)
    op = str(spec.get("op") or "eq").lower()
    if op not in OPS:
        raise AnalysisError("op = " + " | ".join(OPS))
    value = spec.get("value")
    if op == "between" and not (isinstance(value, list) and len(value) == 2):
        raise AnalysisError("between-এর value = [থেকে, পর্যন্ত]")
    if op in ("in", "not_in", "contains_any", "not_contains") and not isinstance(value, list):
        value = [value]
    if isinstance(value, list):
        value = value[:60]
    if op not in ("is_empty", "not_empty") and (value is None or value == []):
        raise AnalysisError(f"'{op}'-এর value দিন")
    return {"ref": t.ref(spec.get("column"), "filter"), "op": op, "value": value,
            "or_missing": _truthy(spec.get("or_missing") or spec.get("keep_missing") or False)}


def _short_form(spec: dict) -> dict:
    """{"customer_id->age": "between", "value": [12, 30]} / {"age": 20} → the full form (real-model run 20 Dec 2026)."""
    if spec.get("column"):
        return spec
    extra = [k for k in spec if k not in ("op", "value", "or_missing", "keep_missing")]
    if len(extra) != 1:
        raise AnalysisError("filter = {\"column\", \"op\", \"value\"}")
    key, given = extra[0], spec[extra[0]]
    if "value" in spec and isinstance(given, str) and given.lower() in OPS:
        return {**spec, "column": key, "op": given.lower()}
    if "value" not in spec and "op" not in spec:
        return {**spec, "column": key, "op": "in" if isinstance(given, list) else "eq", "value": given}
    raise AnalysisError("filter = {\"column\", \"op\", \"value\"}")


def _sql_one(col, op: str, value: Any):
    """A SQL condition on a plain column, or None when it must be checked here (JSON, text holding numbers …)."""
    from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, Numeric, String, and_, cast, func, not_, or_

    typ = col.type
    if isinstance(typ, JSON):
        return None
    is_bool = isinstance(typ, Boolean)
    is_num = isinstance(typ, (Integer, Numeric, Float)) and not is_bool
    is_date = isinstance(typ, (DateTime, Date))
    text = cast(col, String)
    many = value if isinstance(value, list) else [value]

    def compare(op: str, v: Any):
        if is_num:
            n = _num(v)
            if n is None:
                raise AnalysisError(f"'{col.name}' সংখ্যার কলাম — {op}-এর value সংখ্যা দিন")
            left, target = col, n
        elif is_date:
            target = str(v).strip()
            if not _DATE_TEXT.match(target):
                raise AnalysisError("তারিখ YYYY-MM-DD দিন")
            if op in ("lte", "gt") and len(target) == 10:
                target += " 23:59:59"
            elif op in ("lte", "gt") and len(target) == 7:
                target += "-31 23:59:59"
            left = text
        else:
            raise _NotSql()
        return {"gt": left > target, "gte": left >= target, "lt": left < target, "lte": left <= target}[op]

    def positive(op: str):
        if op in ("eq", "in"):
            if is_bool:
                return col.in_([_truthy(v) for v in many])
            if is_num:
                nums = [_num(v) for v in many]
                if any(n is None for n in nums):
                    raise AnalysisError(f"'{col.name}' সংখ্যার কলাম — value সংখ্যা দিন")
                return col.in_(nums)
            if is_date:
                return or_(*[text.like(f"{str(v).strip()[:19]}%") for v in many])
            return func.lower(text).in_([str(v).strip().lower() for v in many])
        if op in ("contains", "contains_any"):
            return or_(*[text.ilike(f"%{str(v).strip()}%") for v in many if str(v).strip()])
        if op == "starts":
            return or_(*[text.ilike(f"{str(v).strip()}%") for v in many if str(v).strip()])
        if op == "not_empty":
            return and_(col.is_not(None), text != "")
        if op == "between":
            return and_(compare("gte", many[0]), compare("lte", many[1]))
        return compare(op, value)

    try:
        if op in _NEGATIVE:
            return or_(col.is_(None), not_(positive(_NEGATIVE[op])))
        return positive(op)
    except _NotSql:
        return None


def _sql(t: _Table, f: dict):
    from sqlalchemy import not_, or_, select

    if "any" in f:
        parts = [_sql(t, g) for g in f["any"]]
        return None if any(p is None for p in parts) else or_(*parts)
    ref = f["ref"]
    if ref["sql_col"] is None or f.get("or_missing"):
        return None
    if ref["source"] == "row":
        return _sql_one(ref["sql_col"], f["op"], f["value"])
    link = ref["link"]
    cond = _sql_one(ref["sql_col"], _NEGATIVE.get(f["op"], f["op"]), f["value"])
    if cond is None:
        return None
    inner = select(link["table"].c[link["key"]]).where(cond)
    if f["op"] in _NEGATIVE:
        return or_(link["fk_col"].is_(None), not_(link["fk_col"].in_(inner)))
    return link["fk_col"].in_(inner)


def _use_filter(t: _Table, f: dict) -> None:
    for g in f.get("any", []):
        _use_filter(t, g)
    if "ref" in f:
        t.use(f["ref"])


def _py(t: _Table, f: dict, row: dict) -> bool:
    if "any" in f:
        return any(_py(t, g, row) for g in f["any"])
    value = t.value(f["ref"], row)
    if f.get("or_missing") and _empty(value):
        return True
    return _py_match(value, f["op"], f["value"])


def _describe(f: dict) -> str:
    if "any" in f:
        return "(" + " অথবা ".join(_describe(g) for g in f["any"]) + ")"
    value = "" if f["value"] is None else json.dumps(f["value"], ensure_ascii=False, default=str)
    text = f"{f['ref']['label']} {f['op']} {value}".strip()
    return text + (" (না থাকলেও ধরা হয়েছে)" if f.get("or_missing") else "")


# ── group-by dimensions ───────────────────────────────────────────────────────────────────────────────────────────────

def _dimension(t: _Table, spec: Any) -> dict:
    if isinstance(spec, str):
        spec = {"column": spec}
    if not isinstance(spec, dict):
        raise AnalysisError("group_by: {\"column\": …} দিন")
    if spec.get("topic") or spec.get("column") == "topic":
        return {"kind": "topic", "label": "বিষয়"}
    edges = None
    if spec.get("bands") is not None:
        try:
            edges = sorted({float(b) for b in spec.get("bands")})
        except (TypeError, ValueError):
            raise AnalysisError("bands = সংখ্যার তালিকা, যেমন [18, 25, 35, 45, 55]") from None
        if not 1 <= len(edges) <= 20:
            raise AnalysisError("bands-এ ১ থেকে ২০টি সংখ্যা দিন")
    period = str(spec.get("period") or "")
    if period and period not in PERIODS:
        raise AnalysisError("period = " + " | ".join(PERIODS))
    ref = t.use(t.ref(spec.get("column"), "group_by"))
    return {"kind": "value", "label": ref["label"], "ref": ref, "edges": edges, "period": period}


def _dim_values(t: _Table, dim: dict, row: dict, topics: dict, text_cols: list[str]) -> list[str]:
    if dim["kind"] == "topic":
        text = " \n ".join(str(row.get(c) or "") for c in text_cols).lower()
        return [name for name, words in topics.items() if text.strip() and insights._has(text, words)]
    value = t.value(dim["ref"], row)
    if dim["edges"]:
        return [_band_label(value, dim["edges"])]
    if dim["period"]:
        return [_period(value, dim["period"])]
    return [_plain(value)]


# ── measures ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def _measures(t: _Table, a: dict) -> list[dict]:
    raw = a.get("measures")
    if not isinstance(raw, list) or not raw:
        raw = [a["measure"]] if isinstance(a.get("measure"), dict) else [{"op": "count"}]
    out: list[dict] = []
    names: set[str] = set()
    for spec in raw[:8]:
        if isinstance(spec, str):
            spec = {"op": spec}
        if not isinstance(spec, dict):
            raise AnalysisError("measure = {\"op\", \"column\"?, \"where\"?, \"as\"?}")
        op = str(spec.get("op") or "count").lower()
        if op not in MEASURES:
            raise AnalysisError("measure op = " + " | ".join(MEASURES))
        ref = None
        if spec.get("column"):
            ref = t.use(t.ref(spec.get("column"), "measure"))
        elif op not in ("count", "rate"):
            raise AnalysisError(f"{op}-এর column দিন")
        where = spec.get("where") or spec.get("filters") or []
        where = where if isinstance(where, list) else [where]
        conds = [_filter(t, w) for w in where[:10]]
        for c in conds:
            _use_filter(t, c)
        if op == "rate" and not conds:
            raise AnalysisError("rate-এর where দিন (কোন সারিগুলোর শতাংশ)")
        name = str(spec.get("as") or "").strip()[:40] or op
        if name in names and ref is not None:
            name = f"{op}_{ref['label']}"
        while name in names:
            name += "_2"
        names.add(name)
        out.append({"name": name, "op": op, "ref": ref, "where": conds})
    return out


def _measure(t: _Table, m: dict, rows: list[dict]) -> Any:
    if m["op"] == "rate":
        if not rows:
            return None
        hit = sum(1 for r in rows if all(_py(t, c, r) for c in m["where"]))
        return round(100 * hit / len(rows), 1)
    if m["where"]:
        rows = [r for r in rows if all(_py(t, c, r) for c in m["where"])]
    if m["op"] == "count":
        if m["ref"] is None:
            return len(rows)
        return sum(1 for r in rows if not _empty(t.value(m["ref"], r)))
    values = [t.value(m["ref"], r) for r in rows]
    if m["op"] == "count_distinct":
        return len({_iso(v) for v in values if not _empty(v)})
    present = [v for v in values if not _empty(v)]
    nums = [float(v) if isinstance(v, bool) else n for v, n in ((v, _num(v)) for v in present)]  # yes / no → 1 / 0
    nums = [n for n in nums if n is not None]
    if m["op"] in ("min", "max"):
        if nums and len(nums) == len(present):
            return round(min(nums) if m["op"] == "min" else max(nums), 2)
        texts = [_iso(v) for v in present]
        return (min(texts) if m["op"] == "min" else max(texts)) if texts else None
    if not nums:
        return None
    value = {"sum": sum(nums), "avg": sum(nums) / len(nums), "median": statistics.median(nums)}[m["op"]]
    return round(value, 2)


# ── second step: over the groups of the first ──────────────────────────────────────────────────────────────────────────

def _pseudo(fields: set[str], name: Any, what: str) -> dict:
    name = str(name or "").strip()
    if name not in fields:
        raise AnalysisError(f"{what}: '{name}' নেই — প্রথম ধাপের এগুলোর একটি দিন: " + ", ".join(sorted(fields)))
    return {"source": "row", "column": name, "path": [], "label": name, "sql_col": None}


def _pseudo_filter(fields: set[str], spec: Any, what: str) -> dict:
    if not isinstance(spec, dict):
        raise AnalysisError(f"{what} = {{\"column\", \"op\", \"value\"}}")
    op = str(spec.get("op") or "eq").lower()
    if op not in OPS:
        raise AnalysisError("op = " + " | ".join(OPS))
    value = spec.get("value")
    if op == "between" and not (isinstance(value, list) and len(value) == 2):
        raise AnalysisError("between-এর value = [থেকে, পর্যন্ত]")
    return {"ref": _pseudo(fields, spec.get("column"), what), "op": op, "value": value}


def _second_step(t: _Table, a: dict, dims: list[dict], measures: list[dict], cells: dict, out: dict, limit: int,
                 descending: bool) -> dict:
    """Group rows of step one (one per key: its keys + its measures) → `having` keeps some → `then` groups / measures
    them again. E.g. registrations by customer_id, count → having count > 2 → then count = guests with 3+."""
    labels = [d["label"] for d in dims]
    rows = []
    for key, part in cells.items():
        row = dict(zip(labels, key))
        row.update({m["name"]: _measure(t, m, part) for m in measures})
        rows.append(row)
    fields = set(labels) | {m["name"] for m in measures}
    having = a.get("having")
    having = having if isinstance(having, list) else ([having] if isinstance(having, dict) else [])
    conds = [_pseudo_filter(fields, h, "having") for h in having[:10]]
    kept = [r for r in rows if all(_py(t, c, r) for c in conds)]
    out["step1"] = {"grouped_by": labels, "measures": [m["name"] for m in measures], "groups": len(rows),
                    "groups_kept": len(kept), "having": [_describe(c) for c in conds]}
    first = measures[0]["name"]

    def by(rows_: list[dict], name: str) -> None:
        rows_.sort(key=lambda r: (r.get(name) is None, -(r.get(name) or 0) if descending else (r.get(name) or 0)))

    then = a.get("then") if isinstance(a.get("then"), dict) else None
    if not then:
        by(kept, first)
        out["groups"] = kept[:limit]
        if len(kept) > limit:
            out["groups_more"] = len(kept) - limit
        return out

    tdims = []
    group = then.get("group_by")
    for spec in (group if isinstance(group, list) else [group] if group else [])[:2]:
        spec = {"column": spec} if isinstance(spec, str) else spec
        if not isinstance(spec, dict):
            raise AnalysisError("then.group_by: {\"column\": …} দিন")
        edges = None
        if spec.get("bands") is not None:
            try:
                edges = sorted({float(b) for b in spec.get("bands")})
            except (TypeError, ValueError):
                raise AnalysisError("bands = সংখ্যার তালিকা") from None
        tdims.append({"kind": "value", "label": str(spec.get("column")), "ref": _pseudo(fields, spec.get("column"), "then.group_by"),
                      "edges": edges, "period": ""})
    tmeasures, names = [], set()
    raw = then.get("measures")
    for spec in (raw if isinstance(raw, list) and raw else [{"op": "count"}])[:8]:
        spec = {"op": spec} if isinstance(spec, str) else spec
        if not isinstance(spec, dict):
            raise AnalysisError("then.measures = [{\"op\", \"column\"?}]")
        op = str(spec.get("op") or "count").lower()
        if op not in MEASURES:
            raise AnalysisError("measure op = " + " | ".join(MEASURES))
        ref = _pseudo(fields, spec.get("column"), "then.measures") if spec.get("column") else None
        if ref is None and op not in ("count", "rate"):
            raise AnalysisError(f"{op}-এর column দিন")
        where = spec.get("where") or []
        where = [_pseudo_filter(fields, w, "then.measures.where") for w in (where if isinstance(where, list) else [where])[:10]]
        if op == "rate" and not where:
            raise AnalysisError("rate-এর where দিন")
        name = str(spec.get("as") or "").strip()[:40] or (op if ref is None else f"{op}_{ref['label']}")
        while name in names:
            name += "_2"
        names.add(name)
        tmeasures.append({"name": name, "op": op, "ref": ref, "where": where})
    out["then_measures"] = [m["name"] for m in tmeasures]
    overall = {m["name"]: _measure(t, m, kept) for m in tmeasures}
    if not tdims:
        out["values"] = overall
        if len(tmeasures) == 1:
            out["value"] = overall[tmeasures[0]["name"]]
        return out
    out["then_overall"] = overall
    cells2: dict[tuple, list] = defaultdict(list)
    for r in kept:
        keys: list[tuple] = [()]
        for d in tdims:
            keys = [k + (v,) for k in keys for v in _dim_values(t, d, r, {}, [])]
        for k in keys:
            cells2[k].append(r)
    groups = [{"keys": list(k), **{m["name"]: _measure(t, m, part) for m in tmeasures}} for k, part in cells2.items()]
    if len(tdims) == 1 and tdims[0]["edges"]:
        order = _band_labels(tdims[0]["edges"])
        groups.sort(key=lambda g: order.index(g["keys"][0]) if g["keys"][0] in order else 99)
    elif len(tdims) == 1 and all(_num(g["keys"][0]) is not None for g in groups):
        groups.sort(key=lambda g: _num(g["keys"][0]))
    else:
        by(groups, tmeasures[0]["name"])
    if len(tdims) == 1:
        groups = [{"value": g.pop("keys")[0], **g} for g in groups]
    out["then_by"] = [d["label"] for d in tdims]
    out["groups"] = groups[:limit]
    if len(groups) > limit:
        out["groups_more"] = len(groups) - limit
    return out


# ── the analysis ──────────────────────────────────────────────────────────────────────────────────────────────────────

def analyze(db: Session, me: models.User, a: dict) -> dict:
    from .widget_agent import _s

    if not me.is_super_admin:
        from .. import permissions

        if not permissions.has_perm(db, me, "insights.view"):
            raise AnalysisError("এই বিশ্লেষণের অনুমতি (insights.view) আপনার নেই")
    match = str(a.get("match") or "all").lower()
    if match not in ("all", "any", "both"):
        raise AnalysisError("match = all (সব শর্ত) | any (যেকোনো একটি) | both (দুটোই আলাদা ফল)")
    if match == "both":
        return {"match": "both", "all": analyze(db, me, {**a, "match": "all"}), "any": analyze(db, me, {**a, "match": "any"}),
                "note": "all = filters-এর সব শর্ত মেলে এমন সারি; any = যেকোনো একটি শর্ত মেলে এমন সারি (সময় ও where সব সময় খাটে)"}
    t = _Table(db, me, _s(a.get("table"), 80))

    # filters: where (short form) + filters + a date range
    specs: list[Any] = []
    where = a.get("where") if isinstance(a.get("where"), dict) else {}
    for key, value in where.items():
        specs.append({"column": key, "op": "is_empty"} if value is None else
                     {"column": key, "op": "in" if isinstance(value, list) else "eq", "value": value})
    raw = a.get("filters")
    listed = (raw if isinstance(raw, list) else [raw] if isinstance(raw, dict) else [])[:20]
    specs += [{"any_of": listed}] if match == "any" and len(listed) > 1 else listed
    for bound, op in (("from", "gte"), ("to", "lte")):
        value = _s(a.get(bound), 30)
        if value:
            if not a.get("date_column"):
                raise AnalysisError("from / to-এর সঙ্গে date_column দিন")
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                raise AnalysisError("তারিখ YYYY-MM-DD দিন")
            specs.append({"column": a.get("date_column"), "op": op, "value": value})
    filters = [_filter(t, s) for s in specs]

    # topics
    topics: dict[str, list[str]] = {}
    raw_topics = a.get("topics") if isinstance(a.get("topics"), dict) else {}
    for name, words in list(raw_topics.items())[:25]:
        if isinstance(words, str):
            words = [words]
        clean = [str(w).strip().lower() for w in (words or []) if str(w).strip()][:40]
        if clean:
            topics[str(name)[:60]] = clean
    text_cols: list[str] = []
    if topics:
        from sqlalchemy import JSON, String, Text

        asked = a.get("text_columns") if isinstance(a.get("text_columns"), list) else []
        for key in asked or [c.name for c in t.cols.values() if isinstance(c.type, (String, Text, JSON))]:
            if key in t.cols and not _PRIVATE_COL.search(key):
                text_cols.append(key)
        if not text_cols:
            raise AnalysisError("এই টেবিলে লেখার কোনো কলাম নেই — topics খোঁজা যায় না")
        t.needed.update(text_cols)

    group = a.get("group_by")
    group = group if isinstance(group, list) else ([group] if group else [])
    dims = [_dimension(t, g) for g in group[:3]]
    if topics and not any(d["kind"] == "topic" for d in dims):
        dims = [{"kind": "topic", "label": "বিষয়"}, *dims][:3]
    if not topics and any(d["kind"] == "topic" for d in dims):
        raise AnalysisError("topic দিয়ে ভাগ করতে topics দিন: {\"বিষয়ের নাম\": [\"শব্দ\", …]}")
    measures = _measures(t, a)

    # SQL where it can, the rest here
    q = t.base_query()
    later: list[dict] = []
    for f in filters:
        cond = _sql(t, f)
        if cond is None:
            _use_filter(t, f)
            later.append(f)
        else:
            q = q.filter(cond)
    names = sorted(t.needed) or [next(iter(t.cols))]
    newest_by = next((t.cols[n] for n in (a.get("date_column"), "created_at") if n in t.cols), None)
    if newest_by is not None:
        q = q.order_by(newest_by.desc())  # over the cap the oldest rows are left out, never the newest
    try:
        fetched = q.with_entities(*[t.cols[n] for n in names]).limit(MAX_ROWS + 1).all()
    except Exception as exc:  # noqa: BLE001 - a value the column type refuses
        db.rollback()
        raise AnalysisError(f"পড়া গেল না: {type(exc).__name__}") from exc
    cut = len(fetched) > MAX_ROWS
    rows = [dict(zip(names, r)) for r in fetched[:MAX_ROWS]]
    for link in t.links.values():
        if not link["load"]:
            continue
        ids = list({r.get(link["fk"]) for r in rows if r.get(link["fk"]) is not None})
        key_col, val_col = link["table"].c[link["key"]], link["table"].c[link["col"]]
        for i in range(0, len(ids), 900):
            for k, v in db.query(key_col, val_col).filter(key_col.in_(ids[i:i + 900])).all():
                link["map"][k] = v
    rows_read = len(rows)
    if later:
        rows = [r for r in rows if all(_py(t, f, r) for f in later)]

    out: dict[str, Any] = {"table": t.name + (f" ('{t.asked}' বলে চাওয়া)" if t.asked != t.name else ""), "match": match, "rows_matched": len(rows), "cut_at": MAX_ROWS if cut else None,
                           "filters": [_describe(f) for f in filters], "measures": [m["name"] for m in measures],
                           "scope": "সব ডেটা" if t.super else "আপনার দেখার সীমার ডেটা"}
    if cut:
        out["warning"] = (f"ডেটা {MAX_ROWS:,} সারির বেশি — শুধু {'সবচেয়ে নতুন ' if newest_by is not None else ''}{MAX_ROWS:,}টি গোনা হয়েছে, তাই মোট "
                          "সংখ্যা অসম্পূর্ণ। উত্তরে এটা বলো; পুরোটার জন্য from / to দিয়ে সময় ছোট করো")
    if later:
        out["rows_read_before_last_filters"] = rows_read
    if topics:
        out["text_columns"] = text_cols
    overall = {m["name"]: _measure(t, m, rows) for m in measures}
    single = measures[0]["name"] if len(measures) == 1 else None
    if (a.get("having") or a.get("then")) and not dims:
        raise AnalysisError("having / then-এর আগে group_by দিন (যেমন customer_id = প্রতি অতিথি)")
    if not dims:
        out["values"] = overall
        if single:
            out["value"] = overall[single]
        return out
    out["overall"] = overall

    cells: dict[tuple, list] = defaultdict(list)
    firsts: dict[str, dict[int, dict]] = defaultdict(dict)
    topic_rows = 0
    for row in rows:
        options = [_dim_values(t, d, row, topics, text_cols) for d in dims]
        if topics:
            topic_rows += bool(next(o for d, o in zip(dims, options) if d["kind"] == "topic"))
        keys: list[tuple] = [()]
        for opts in options:
            keys = [k + (v,) for k in keys for v in opts]
        for key in keys:
            cells[key].append(row)
            firsts[key[0]][id(row)] = row
    if topics:
        out["rows_with_a_topic"] = topic_rows

    def natural(i: int, keys: list[str], size: dict) -> list[str]:
        d = dims[i]
        if d.get("edges"):
            return [k for k in _band_labels(d["edges"]) if k in keys]
        if d.get("period"):
            return _period_order(d["period"], keys)
        return sorted(keys, key=lambda k: (-(size.get(k) or 0), k))

    try:
        limit = max(1, min(MAX_LIMIT, int(a.get("limit") or TOP)))
    except (TypeError, ValueError):
        limit = TOP
    sort_by = str(a.get("sort") or "")
    descending = str(a.get("order") or "desc").lower() != "asc"
    if a.get("having") or a.get("then"):
        return _second_step(t, a, dims, measures, cells, out, limit, descending)

    # too many days / weeks / months: the newest stay (live 23 Dec 2026: "messages per day" gave the oldest 120 days)
    newest = dims[0].get("period") in ("day", "week", "month", "year")

    def shown(items: list) -> list:
        return items[-limit:] if newest else items[:limit]

    def by_measure(groups: list[dict], name: str) -> None:
        groups.sort(key=lambda g: (g[name] is None, -(g[name] or 0) if descending else (g[name] or 0)))

    if len(dims) == 1:
        plain_count = measures[0]["op"] == "count" and not measures[0]["where"] and measures[0]["ref"] is None
        groups = []
        for (k,), part in cells.items():
            g = {"value": k, **{m["name"]: _measure(t, m, part) for m in measures}}
            if plain_count:
                g["share"] = insights._pct(len(part), len(rows))
            groups.append(g)
        if sort_by in out["measures"]:
            by_measure(groups, sort_by)
            newest = False
        else:
            order = natural(0, [g["value"] for g in groups], {g["value"]: len(cells[(g["value"],)]) for g in groups})
            groups.sort(key=lambda g: order.index(g["value"]))
        out["by"] = dims[0]["label"]
        out["groups"] = shown(groups)
        if len(groups) > limit:
            out["groups_more"] = len(groups) - limit
        return out

    if len(dims) == 2 and single:
        m = measures[0]
        rsize = {r: len(v) for r, v in firsts.items()}
        csize: dict[str, int] = defaultdict(int)
        for (_, c), part in cells.items():
            csize[c] += len(part)
        rkeys = shown(natural(0, list(rsize), rsize))
        ckeys = natural(1, list(csize), csize)[:15]
        out["rows_by"], out["columns_by"], out["columns"] = dims[0]["label"], dims[1]["label"], ckeys
        out["table_rows"] = [{"value": r, "cells": [_measure(t, m, cells[(r, c)]) if (r, c) in cells else 0 for c in ckeys],
                              "row_total": _measure(t, m, list(firsts[r].values()))} for r in rkeys]
        if len(rsize) > len(rkeys) or len(csize) > len(ckeys):
            out["cut_groups"] = {"rows": len(rsize) - len(rkeys), "columns": len(csize) - len(ckeys)}
        return out

    groups = [{"keys": list(k), **{m["name"]: _measure(t, m, part) for m in measures}} for k, part in cells.items()]
    by_measure(groups, sort_by if sort_by in out["measures"] else out["measures"][0])
    out["by"] = [d["label"] for d in dims]
    out["groups"] = groups[:limit]
    if len(groups) > limit:
        out["groups_more"] = len(groups) - limit
    return out
