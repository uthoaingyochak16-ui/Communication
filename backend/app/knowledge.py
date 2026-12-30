"""AI knowledge management: every change to what the Social AI knows is versioned, audited and reversible.

Data classes (how often it changes) and where each lives:
  * STATIC  — company info, fixed policies, fixed Q&A, brand rules.      social_qa (data_class="static")
              Versioned; an edit by someone without knowledge.approve waits for approval (pending_change).
  * SLOW    — prices, programs, schedules, contact details.               social_qa (data_class="slow")
              Versioned, valid_from / valid_to window, review_due date; outside the window the AI does not use it.
  * VOLATILE— seats, offers, today's notice, status values.               knowledge_variables
              key → value with fresh_hours; read by KEY (never by similarity). Q&A answers use it as {{key}}.
              A missing / stale / invalid value is never stated: the AI says the team will confirm.

Audit + versions: knowledge_changes keeps the full record before and after every create / update / delete /
restore / import / rollback / approve, so history, diff and one-click rollback all come from it.
Nothing is hard-deleted: deleted_at marks it, restore clears it.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import models
from .models import bd_now

CLASSES = ("static", "slow")
STATUSES = ("draft", "pending", "active", "archived")
VALUE_TYPES = ("text", "number", "money", "date", "bool")
REVIEW_DAYS = {"static": 365, "slow": 30}  # default review cycle per class
QA_FIELDS = ("question", "answer", "keywords", "category", "enabled", "data_class", "status", "valid_from", "valid_to",
             "review_due", "owner_id", "tags")
VAR_FIELDS = ("key", "label", "value", "value_type", "unit", "description", "fresh_hours", "fresh_minutes", "owner_id",
              "source", "source_ref")
# how long a value stays right: the form gives a number + unit (user, 14 Dec 2026: "time kisar — second, minute, month,
# day?"); a month counts as 30 days. Kept as minutes (fresh_minutes) and as whole hours (fresh_hours, old readers).
FRESH_UNITS = {"minute": 1, "hour": 60, "day": 1440, "month": 43200}
FRESH_UNIT_BN = {"minute": "মিনিট", "hour": "ঘণ্টা", "day": "দিন", "month": "মাস"}
FRESH_MAX_MINUTES = 12 * 43200  # 12 months


def fresh_minutes_of(row: models.KnowledgeVariable) -> int:
    return int(row.fresh_minutes or 0) or int(row.fresh_hours or 24) * 60


def fresh_parts(minutes: int) -> tuple[int, str]:
    """(number, unit) for showing: the biggest unit that divides the minutes evenly."""
    for unit in ("month", "day", "hour"):
        if minutes % FRESH_UNITS[unit] == 0:
            return minutes // FRESH_UNITS[unit], unit
    return minutes, "minute"


def fresh_text(minutes: int) -> str:
    number, unit = fresh_parts(minutes)
    return f"{number} {FRESH_UNIT_BN[unit]}"
VAR_RE = re.compile(r"\{\{\s*([a-z0-9_]{1,60})\s*\}\}")
KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,59}$")


# ── snapshots and the audit / version log ────────────────────────────────


def _iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, (datetime, date)) else value


def snap_qa(row: models.SocialQA) -> dict[str, Any]:
    return {
        "question": row.question, "answer": row.answer, "keywords": row.keywords or "", "category": row.category or "",
        "enabled": bool(row.enabled), "data_class": row.data_class or "static", "status": row.status or "active",
        "valid_from": _iso(row.valid_from), "valid_to": _iso(row.valid_to), "review_due": _iso(row.review_due),
        "owner_id": row.owner_id, "tags": list(row.tags or []), "version": int(row.version or 1),
        "deleted": bool(row.deleted_at), "file_id": row.file_id,
    }


def snap_var(row: models.KnowledgeVariable) -> dict[str, Any]:
    return {
        "key": row.key, "label": row.label or "", "value": row.value or "", "value_type": row.value_type or "text",
        "unit": row.unit or "", "description": row.description or "", "fresh_hours": int(row.fresh_hours or 24),
        "fresh_minutes": fresh_minutes_of(row), "fresh_value": fresh_parts(fresh_minutes_of(row))[0],
        "fresh_unit": fresh_parts(fresh_minutes_of(row))[1], "fresh_text": fresh_text(fresh_minutes_of(row)),
        "owner_id": row.owner_id, "source": row.source or "manual", "source_ref": row.source_ref or "",
        "version": int(row.version or 1), "value_updated_at": _iso(row.value_updated_at), "deleted": bool(row.deleted_at),
        "valid_from": _iso(row.valid_from), "valid_to": _iso(row.valid_to), "next_value": row.next_value or "",
        "next_value_from": _iso(row.next_value_from),
    }


def record(db: Session, entity: str, entity_id: int, version: int, action: str, before: Optional[dict], after: Optional[dict],
           user: Optional[models.User], reason: str = "", source: str = "ui") -> models.KnowledgeChange:
    change = models.KnowledgeChange(
        entity=entity, entity_id=entity_id, version=version, action=action, before=before, after=after,
        reason=(reason or "").strip()[:1000], source=source[:20], user_id=user.id if user else None, created_at=bd_now(),
    )
    db.add(change)
    return change


# ── parsing / validation (shared by forms and imports) ───────────────────


def parse_dt(value: Any, field: str) -> Optional[datetime]:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    raise ValueError(f"{field}: তারিখ বোঝা যায়নি ({text[:30]}) — YYYY-MM-DD লিখুন")


def parse_date(value: Any, field: str) -> Optional[date]:
    dt = parse_dt(value, field)
    return dt.date() if dt else None


def clean_qa(data: dict[str, Any], partial: bool = False) -> dict[str, Any]:
    """Validated QA fields (ValueError with a message for the person)."""
    out: dict[str, Any] = {}
    if "question" in data or not partial:
        q = str(data.get("question") or "").strip()
        if len(q) < 2:
            raise ValueError("প্রশ্ন লিখুন (কমপক্ষে ২ অক্ষর)")
        out["question"] = q[:1000]
    if "answer" in data or not partial:
        a = str(data.get("answer") or "").strip()
        if not a:
            raise ValueError("উত্তর লিখুন")
        out["answer"] = a[:20000]
    for key, limit in (("keywords", 500), ("category", 60)):
        if key in data:
            out[key] = str(data.get(key) or "").strip()[:limit]
    if "enabled" in data:
        out["enabled"] = bool(data["enabled"])
    if "data_class" in data or not partial:
        cls = str(data.get("data_class") or "static").strip().lower()
        if cls not in CLASSES:
            raise ValueError("ধরন static বা slow হতে হবে (ঘন ঘন বদলায় এমন তথ্য ভেরিয়েবলে রাখুন)")
        out["data_class"] = cls
    if "status" in data and data["status"] not in (None, ""):
        if data["status"] not in STATUSES:
            raise ValueError("অবস্থা ঠিক নয়")
        out["status"] = data["status"]
    for key in ("valid_from", "valid_to"):
        if key in data:
            out[key] = parse_dt(data[key], key)
    if "review_due" in data:
        out["review_due"] = parse_date(data["review_due"], "review_due")
    if out.get("valid_from") and out.get("valid_to") and out["valid_to"] <= out["valid_from"]:
        raise ValueError("শেষের তারিখ শুরুর তারিখের পরে হতে হবে")
    if "owner_id" in data:
        out["owner_id"] = data["owner_id"] or None
    if "tags" in data:
        raw = data["tags"]
        items = raw if isinstance(raw, list) else re.split(r"[,;|]", str(raw or ""))
        out["tags"] = sorted({str(t).strip()[:30] for t in items if str(t).strip()})[:20]
    # placeholders must name a variable key
    for name in VAR_RE.findall(out.get("answer", "")):
        if not KEY_RE.match(name):
            raise ValueError(f"{{{{{name}}}}} ভেরিয়েবলের নাম ঠিক নয়")
    return out


def check_value(value_type: str, value: str) -> str:
    """The value in its canonical text form, or ValueError."""
    value = (value or "").strip()
    if value == "":
        return ""
    if value_type in ("number", "money"):
        num = value.replace(",", "").translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
        try:
            float(num)
        except ValueError:
            raise ValueError("মান একটি সংখ্যা হতে হবে") from None
        return num
    if value_type == "date":
        return parse_dt(value, "value").strftime("%Y-%m-%d")
    if value_type == "bool":
        low = value.lower()
        if low in ("true", "yes", "1", "হ্যাঁ", "হা", "চালু", "on"):
            return "হ্যাঁ"
        if low in ("false", "no", "0", "না", "বন্ধ", "off"):
            return "না"
        raise ValueError("মান হ্যাঁ / না হতে হবে")
    return value[:2000]


def clean_var(data: dict[str, Any], partial: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "key" in data or not partial:
        key = str(data.get("key") or "").strip().lower()
        if not KEY_RE.match(key):
            raise ValueError("কী ছোট হাতের ইংরেজি অক্ষর, সংখ্যা ও _ দিয়ে লিখুন (যেমন seats_left)")
        out["key"] = key
    if "label" in data or not partial:
        out["label"] = str(data.get("label") or "").strip()[:160] or out.get("key", "")
    if "value_type" in data or not partial:
        vt = str(data.get("value_type") or "text").strip()
        if vt not in VALUE_TYPES:
            raise ValueError("মানের ধরন ঠিক নয়")
        out["value_type"] = vt
    for key, limit in (("unit", 30), ("description", 1000), ("source_ref", 120)):
        if key in data:
            out[key] = str(data.get(key) or "").strip()[:limit]
    from . import validity

    # Step 5 / 5b: when the value is in force ("" = always) and a next value that takes over by itself on its date
    for key in ("valid_from", "valid_to", "next_value_from"):
        if key in data:
            out[key] = validity.parse(data[key], end_of_day=key == "valid_to") if data[key] else None
    if "next_value" in data:
        out["next_value"] = (str(data.get("next_value") or "").strip()[:2000]) or None
    validity.check_window(out.get("valid_from"), out.get("valid_to"))
    if any(k in data for k in ("fresh_value", "fresh_unit", "fresh_minutes")):
        # number + unit (minute / hour / day / month), or minutes as they are
        try:
            if "fresh_minutes" in data and "fresh_value" not in data:
                minutes = int(data.get("fresh_minutes") or 0)
            else:
                unit = str(data.get("fresh_unit") or "hour")
                if unit not in FRESH_UNITS:
                    raise ValueError("সময়ের একক: মিনিট / ঘণ্টা / দিন / মাস")
                minutes = int(data.get("fresh_value") or 0) * FRESH_UNITS[unit]
        except (TypeError, ValueError) as exc:
            raise ValueError(str(exc) if "একক" in str(exc) else "কত সময় সঠিক থাকে — সংখ্যা লিখুন") from None
        if not 1 <= minutes <= FRESH_MAX_MINUTES:
            raise ValueError("সঠিক থাকার সময় ১ মিনিট থেকে ১২ মাসের মধ্যে")
        out["fresh_minutes"] = minutes
        out["fresh_hours"] = max(1, -(-minutes // 60))
    elif "fresh_hours" in data or not partial:
        try:
            hours = int(data.get("fresh_hours") or 24)
        except (TypeError, ValueError):
            raise ValueError("কত ঘণ্টা সঠিক থাকে — সংখ্যা লিখুন") from None
        if not 1 <= hours <= FRESH_MAX_MINUTES // 60:
            raise ValueError("সঠিক থাকার সময় ১ ঘণ্টা থেকে ১২ মাসের মধ্যে")
        out["fresh_hours"] = hours
        out["fresh_minutes"] = hours * 60
    if "owner_id" in data:
        out["owner_id"] = data["owner_id"] or None
    if "value" in data:
        out["value"] = str(data.get("value") if data.get("value") is not None else "")
    return out


# ── freshness ────────────────────────────────────────────────────────────


def qa_flags(row: models.SocialQA, now: Optional[datetime] = None) -> list[str]:
    """What needs a person's attention: expired, not_yet, review_overdue, never_reviewed, pending, deleted."""
    now = now or bd_now()
    flags = []
    if row.deleted_at:
        flags.append("deleted")
    if row.status == "pending" or row.pending_change:
        flags.append("pending")
    if row.valid_to and row.valid_to < now:
        flags.append("expired")
    if row.valid_from and row.valid_from > now:
        flags.append("not_yet")
    if row.review_due and row.review_due < now.date():
        flags.append("review_overdue")
    if row.data_class == "slow" and not row.review_due:
        flags.append("no_review_date")
    if not row.reviewed_at:
        flags.append("never_reviewed")
    if row.index_status == "failed":
        flags.append("index_failed")
    return flags


def usable(row: models.SocialQA, now: Optional[datetime] = None) -> bool:
    """May the AI use this entry right now?"""
    now = now or bd_now()
    return bool(row.enabled and not row.deleted_at and (row.status or "active") == "active"
                and (getattr(row, "visibility", None) or "public") != "internal"
                and not (row.valid_from and row.valid_from > now) and not (row.valid_to and row.valid_to < now))


def usable_filter(query, now: Optional[datetime] = None):
    """The same rule as `usable`, for a query on SocialQA."""
    from sqlalchemy import or_

    now = now or bd_now()
    m = models.SocialQA
    return (query.filter(m.enabled.is_(True), m.deleted_at.is_(None), or_(m.status.is_(None), m.status == "active"))
            .filter(or_(m.visibility.is_(None), m.visibility != "internal"))  # internal records never reach the AI
            .filter(or_(m.valid_from.is_(None), m.valid_from <= now))
            .filter(or_(m.valid_to.is_(None), m.valid_to >= now)))


def _taken_over(row: models.KnowledgeVariable, now: Optional[datetime] = None) -> bool:
    return bool((row.next_value or "").strip() and row.next_value_from and row.next_value_from <= (now or bd_now()))


def effective(row: models.KnowledgeVariable, now: Optional[datetime] = None) -> tuple[str, Optional[datetime]]:
    """(value, since when) in force now: the next value takes over by itself on its date (Step 5b, 21 Dec 2026) —
    nothing to press; the row keeps both until the next save (settle_var)."""
    if _taken_over(row, now):
        return str(row.next_value), row.next_value_from
    return row.value or "", row.value_updated_at


def settle_var(db: Session, row: models.KnowledgeVariable) -> None:
    """Before any save: a next value already in force becomes THE value, else it would keep hiding what is saved now.
    Its own history row carries the date it took over ("age koto chilo")."""
    if not _taken_over(row):
        return
    before, since = snap_var(row), row.next_value_from
    row.value, row.value_updated_at = str(row.next_value), since
    row.next_value = row.next_value_from = None
    row.version = int(row.version or 1) + 1
    record(db, "variable", row.id, row.version, "update", before, snap_var(row), None,
           "পরের মান তার তারিখে চালু হয়েছে", "auto").created_at = since


def var_state(row: models.KnowledgeVariable, now: Optional[datetime] = None) -> str:
    """fresh | stale | missing | expired | not_yet | deleted — only "fresh" is ever stated to a guest."""
    from . import validity

    now = now or bd_now()
    if row.deleted_at:
        return "deleted"
    window = validity.state(row, now)
    if window == "expired":
        return "expired"
    if window == "future":
        return "not_yet"
    value, since = effective(row, now)
    if not value.strip():
        return "missing"
    if not since or now - since > timedelta(minutes=fresh_minutes_of(row)):
        return "stale"
    return "fresh"


def var_value_text(row: models.KnowledgeVariable, now: Optional[datetime] = None) -> str:
    value, _since = effective(row, now)
    return f"{value}{(' ' + row.unit) if row.unit else ''}"


def var_line(row: models.KnowledgeVariable, now: Optional[datetime] = None) -> str:
    """One variable for the guest model: the value when fresh, else NOT CONFIRMED with why (and its window)."""
    from . import validity

    state = var_state(row, now)
    window = validity.window_en(row)
    head = f"- {row.label or row.key} [{row.key}]"
    if state == "fresh":
        return f"{head}: {var_value_text(row, now)}" + (f" ({window})" if window else "")
    return f"{head}: NOT CONFIRMED ({state}) - do not state a value, say the team will confirm"


_var_cache: dict[str, Any] = {"key": None, "rows": []}


def var_search(db: Session, text: str, top: int = 5) -> list[models.KnowledgeVariable]:
    """The variables that fit `text` (never internal ones): label, key, unit, description and the questions of the Q&A
    that use {{key}} — words + Banglish map + sound key (social_ai._features), best first. Every variable is searched
    (no cut list)."""
    from sqlalchemy import func

    from . import ai_learning, social_ai

    q = social_ai._features(text)
    if not q:
        return []
    live = db.query(models.KnowledgeVariable).filter(models.KnowledgeVariable.deleted_at.is_(None),
                                                     models.KnowledgeVariable.visibility != "internal")
    key = tuple(str(x) for x in live.with_entities(func.count(models.KnowledgeVariable.id),
                                                   func.max(models.KnowledgeVariable.updated_at)).one()) \
        + tuple(str(x) for x in db.query(func.count(models.SocialQA.id), func.max(models.SocialQA.updated_at)).one())
    if _var_cache["key"] != key:
        users: dict[str, list[str]] = {}
        for question, answer in (db.query(models.SocialQA.question, models.SocialQA.answer)
                                 .filter(models.SocialQA.deleted_at.is_(None), models.SocialQA.answer.like("%{{%")).limit(5000)):
            for k in set(VAR_RE.findall(answer or "")):
                users.setdefault(k, []).append(question)
        rows = []
        for v in live.limit(5000).all():
            text_of = " ".join([v.label or "", v.key.replace("_", " "), v.unit or "", v.description or "",
                                *users.get(v.key, [])[:5]])
            feats = social_ai._features(text_of)
            if feats:
                rows.append((v.id, feats))
        _var_cache.update(key=key, rows=rows)
    scored = sorted(((ai_learning._cos(q, f), vid) for vid, f in _var_cache["rows"]), reverse=True)
    ids = [vid for score, vid in scored[:top] if score >= 0.2]
    if not ids:
        return []
    by_id = {v.id: v for v in live.filter(models.KnowledgeVariable.id.in_(ids)).all()}
    return [by_id[i] for i in ids if i in by_id]


def var_history(db: Session, row: models.KnowledgeVariable) -> list[dict[str, Any]]:
    """Earlier values of a variable with the time each was in force (from knowledge_changes) — for "age koto chilo"."""
    changes = (db.query(models.KnowledgeChange).filter(models.KnowledgeChange.entity == "variable",
                                                       models.KnowledgeChange.entity_id == row.id)
               .order_by(models.KnowledgeChange.id).all())
    out, start = [], None
    for ch in changes:
        before, after = ch.before or {}, ch.after or {}
        if ch.action == "create":
            start = ch.created_at
            continue
        if before.get("value") not in (None, "") and before.get("value") != after.get("value"):
            out.append({"value": before.get("value"), "from": start, "until": ch.created_at})
            start = ch.created_at
    return out


def resolve(db: Session, text: str, now: Optional[datetime] = None) -> tuple[str, list[dict[str, Any]], list[str]]:
    """Fill {{key}} from the latest variable values. Returns (text, used, problems). A missing / stale / unknown
    variable is NOT filled with a guess: it stays marked and is listed in `problems` so the caller holds back."""
    keys = set(VAR_RE.findall(text or ""))
    if not keys:
        return text, [], []
    now = now or bd_now()
    rows = {v.key: v for v in db.query(models.KnowledgeVariable).filter(
        models.KnowledgeVariable.key.in_(keys), models.KnowledgeVariable.visibility != "internal").all()}
    used, problems = [], []

    def fill(match: re.Match) -> str:
        key = match.group(1)
        row = rows.get(key)
        state = var_state(row, now) if row else "unknown"
        used.append({"type": "variable", "key": key, "id": row.id if row else None, "version": row.version if row else None,
                     "value": effective(row, now)[0] if row else None, "state": state,
                     "updated_at": _iso(row.value_updated_at) if row else None})
        if state != "fresh":
            problems.append(f"{key}:{state}")
            return "[নিশ্চিত তথ্য নেই]"
        return var_value_text(row, now)

    return VAR_RE.sub(fill, text), used, problems


# ── Q&A life cycle ───────────────────────────────────────────────────────


def _apply(row: models.SocialQA, data: dict[str, Any]) -> None:
    for key, value in data.items():
        if key in QA_FIELDS:
            setattr(row, key, value)


def create_qa(db: Session, data: dict[str, Any], user: Optional[models.User], *, can_approve: bool, reason: str = "",
              source: str = "ui", file_id: Optional[int] = None) -> models.SocialQA:
    clean = clean_qa(data)
    row = models.SocialQA(created_by=user.id if user else None, updated_by=user.id if user else None, version=1,
                          file_id=file_id, index_status="indexed", enabled=clean.pop("enabled", True))
    _apply(row, clean)
    if not row.review_due:
        row.review_due = (bd_now() + timedelta(days=REVIEW_DAYS[row.data_class])).date()
    # static knowledge from someone who may not approve waits for an approver before the AI uses it
    row.status = clean.get("status") or ("pending" if row.data_class == "static" and not can_approve else "active")
    db.add(row)
    db.flush()
    record(db, "qa", row.id, 1, "create", None, snap_qa(row), user, reason, source)
    return row


def update_qa(db: Session, row: models.SocialQA, data: dict[str, Any], user: Optional[models.User], *, can_approve: bool,
              reason: str = "", source: str = "ui") -> tuple[models.SocialQA, str]:
    """Apply (or, for static data without approval rights, propose) a change. Returns (row, "applied"|"proposed")."""
    if row.deleted_at:
        raise HTTPException(status_code=400, detail="মুছে ফেলা তথ্য — আগে ফিরিয়ে আনুন")
    clean = clean_qa(data, partial=True)
    before = snap_qa(row)
    changed = {k: v for k, v in clean.items() if _iso(v) != before.get(k)}
    if not changed:
        return row, "unchanged"
    if row.data_class == "static" and row.status == "active" and not can_approve and set(changed) - {"enabled"}:
        if not (reason or "").strip():
            raise HTTPException(status_code=400, detail="স্থির তথ্য বদলাতে কারণ লিখুন")
        row.pending_change = {"data": {k: _iso(v) for k, v in changed.items()}, "reason": reason.strip()[:1000],
                              "by": user.id if user else None, "at": bd_now().isoformat(timespec="seconds")}
        record(db, "qa", row.id, row.version, "propose", before, {**before, **{k: _iso(v) for k, v in changed.items()}},
               user, reason, source)
        return row, "proposed"
    if row.data_class == "static" and not (reason or "").strip() and set(changed) - {"enabled", "tags", "category"}:
        raise HTTPException(status_code=400, detail="স্থির তথ্য বদলাতে কারণ লিখুন")
    _apply(row, changed)
    row.version = int(row.version or 1) + 1
    row.updated_by = user.id if user else None
    row.updated_at = bd_now()
    row.index_status = "indexed"
    row.index_error = ""
    record(db, "qa", row.id, row.version, "update", before, snap_qa(row), user, reason, source)
    return row, "applied"


def approve_qa(db: Session, row: models.SocialQA, user: models.User, approve: bool, reason: str = "") -> models.SocialQA:
    before = snap_qa(row)
    if row.pending_change:
        if approve:
            data = clean_qa(row.pending_change.get("data") or {}, partial=True)
            _apply(row, data)
            row.version = int(row.version or 1) + 1
            row.updated_by = user.id
        row.pending_change = None
    elif row.status == "pending":
        row.status = "active" if approve else "draft"
        if approve:
            row.version = int(row.version or 1) + 1
    else:
        raise HTTPException(status_code=400, detail="অনুমোদনের জন্য কিছু অপেক্ষায় নেই")
    row.updated_at = bd_now()
    record(db, "qa", row.id, row.version, "approve" if approve else "reject", before, snap_qa(row), user, reason)
    return row


def delete_qa(db: Session, row: models.SocialQA, user: Optional[models.User], reason: str = "", source: str = "ui") -> None:
    if row.deleted_at:
        return
    before = snap_qa(row)
    row.deleted_at = bd_now()
    row.updated_by = user.id if user else None
    row.version = int(row.version or 1) + 1
    record(db, "qa", row.id, row.version, "delete", before, snap_qa(row), user, reason, source)


def restore_qa(db: Session, row: models.SocialQA, user: models.User, reason: str = "") -> None:
    if not row.deleted_at:
        return
    before = snap_qa(row)
    row.deleted_at = None
    row.version = int(row.version or 1) + 1
    row.updated_by = user.id
    record(db, "qa", row.id, row.version, "restore", before, snap_qa(row), user, reason)


def rollback_qa(db: Session, row: models.SocialQA, version: int, user: models.User, reason: str = "") -> models.SocialQA:
    """Make the content of an earlier version current again (as a NEW version — history is never rewritten)."""
    change = (db.query(models.KnowledgeChange)
              .filter(models.KnowledgeChange.entity == "qa", models.KnowledgeChange.entity_id == row.id,
                      models.KnowledgeChange.version == version, models.KnowledgeChange.after.isnot(None),
                      models.KnowledgeChange.action != "propose")
              .order_by(models.KnowledgeChange.id.desc()).first())
    if change is None:
        raise HTTPException(status_code=404, detail="এই ভার্সন পাওয়া যায়নি")
    target = change.after
    before = snap_qa(row)
    _apply(row, clean_qa({k: target.get(k) for k in QA_FIELDS if k in target}, partial=True))
    row.deleted_at = None
    row.pending_change = None
    row.version = int(row.version or 1) + 1
    row.updated_by = user.id
    row.updated_at = bd_now()
    record(db, "qa", row.id, row.version, "rollback", before, snap_qa(row), user,
           reason or f"ভার্সন {version}-এ ফেরানো হলো")
    return row


def review_qa(db: Session, row: models.SocialQA, user: models.User, next_due: Optional[date] = None) -> None:
    before = snap_qa(row)
    row.reviewed_at = bd_now()
    row.review_due = next_due or (bd_now() + timedelta(days=REVIEW_DAYS.get(row.data_class or "static", 365))).date()
    record(db, "qa", row.id, row.version, "review", before, snap_qa(row), user, "যাচাই করা হলো")


# ── variables ────────────────────────────────────────────────────────────


def save_var(db: Session, row: Optional[models.KnowledgeVariable], data: dict[str, Any], user: Optional[models.User], *,
             can_admin: bool, reason: str = "", source: str = "ui") -> models.KnowledgeVariable:
    clean = clean_var(data, partial=row is not None)
    if row is None:
        if db.query(models.KnowledgeVariable.id).filter(models.KnowledgeVariable.key == clean["key"]).first():
            raise HTTPException(status_code=409, detail="এই কী আগে থেকেই আছে")
        row = models.KnowledgeVariable(created_at=bd_now(), version=1, source=data.get("source") or "manual",
                                       updated_by=user.id if user else None)
        vt = clean.get("value_type", "text")
        if "value" in clean:
            clean["value"] = _check(vt, clean["value"])
            row.value_updated_at = bd_now() if clean["value"] else None
        for k, v in clean.items():
            setattr(row, k, v)
        db.add(row)
        db.flush()
        record(db, "variable", row.id, 1, "create", None, snap_var(row), user, reason, source)
        return row
    if row.deleted_at:
        raise HTTPException(status_code=400, detail="মুছে ফেলা ভেরিয়েবল — আগে ফিরিয়ে আনুন")
    if "key" in clean and clean["key"] != row.key:
        if not can_admin:
            raise HTTPException(status_code=403, detail="কী বদলানো যায় শুধু নলেজ এডমিন — উত্তরে এই কী ব্যবহার হয়ে থাকতে পারে")
        if db.query(models.KnowledgeVariable.id).filter(models.KnowledgeVariable.key == clean["key"]).first():
            raise HTTPException(status_code=409, detail="এই কী আগে থেকেই আছে")
    vt = clean.get("value_type", row.value_type or "text")
    if "value" in clean:
        clean["value"] = _check(vt, clean["value"])
    settle_var(db, row)
    before = snap_var(row)
    changed = {k: v for k, v in clean.items() if v != before.get(k)}
    if not changed:
        return row
    for k, v in changed.items():
        setattr(row, k, v)
    if "value" in changed:
        row.value_updated_at = bd_now() if row.value else None
    row.version = int(row.version or 1) + 1
    row.updated_by = user.id if user else None
    row.updated_at = bd_now()
    record(db, "variable", row.id, row.version, "update", before, snap_var(row), user, reason, source)
    return row


def _check(value_type: str, value: str) -> str:
    try:
        return check_value(value_type, value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


def confirm_var(db: Session, row: models.KnowledgeVariable, user: Optional[models.User]) -> None:
    """The value is still right: refresh its time without changing it."""
    settle_var(db, row)
    before = snap_var(row)
    row.value_updated_at = bd_now()
    row.updated_by = user.id if user else None
    record(db, "variable", row.id, row.version, "review", before, snap_var(row), user, "মান এখনো ঠিক আছে")


def delete_var(db: Session, row: models.KnowledgeVariable, user: models.User, reason: str = "") -> None:
    if row.deleted_at:
        return
    before = snap_var(row)
    row.deleted_at = bd_now()
    row.version = int(row.version or 1) + 1
    record(db, "variable", row.id, row.version, "delete", before, snap_var(row), user, reason)


def restore_var(db: Session, row: models.KnowledgeVariable, user: models.User, reason: str = "") -> None:
    if not row.deleted_at:
        return
    before = snap_var(row)
    row.deleted_at = None
    row.version = int(row.version or 1) + 1
    record(db, "variable", row.id, row.version, "restore", before, snap_var(row), user, reason)


def rollback_var(db: Session, row: models.KnowledgeVariable, version: int, user: models.User, reason: str = "") -> None:
    change = (db.query(models.KnowledgeChange)
              .filter(models.KnowledgeChange.entity == "variable", models.KnowledgeChange.entity_id == row.id,
                      models.KnowledgeChange.version == version, models.KnowledgeChange.after.isnot(None))
              .order_by(models.KnowledgeChange.id.desc()).first())
    if change is None:
        raise HTTPException(status_code=404, detail="এই ভার্সন পাওয়া যায়নি")
    target = change.after
    settle_var(db, row)
    before = snap_var(row)
    for k in ("label", "value", "value_type", "unit", "description", "fresh_hours", "fresh_minutes"):
        if k in target:
            setattr(row, k, target[k])
    if "fresh_minutes" not in target and "fresh_hours" in target:
        row.fresh_minutes = int(target["fresh_hours"] or 24) * 60
    row.value_updated_at = bd_now() if row.value else None  # the restored value is (re)confirmed now
    row.deleted_at = None
    row.version = int(row.version or 1) + 1
    row.updated_by = user.id
    record(db, "variable", row.id, row.version, "rollback", before, snap_var(row), user, reason or f"ভার্সন {version}-এ ফেরানো হলো")


def sync_event_variables(db: Session, user: Optional[models.User]) -> dict[str, int]:
    """Seats left of every upcoming published program, kept as event_<id>_seats_left (read from the event)."""
    now = bd_now()
    created = updated = 0
    events = (db.query(models.Project).filter(models.Project.published.is_(True))
              .filter((models.Project.event_date.is_(None)) | (models.Project.event_date >= now)).all())
    for event in events:
        if not event.max_registrations:
            continue
        key = f"event_{re.sub(r'[^a-z0-9]', '', str(event.id).lower())[:30]}_seats_left"
        value = str(max(int(event.max_registrations) - int(event.registration_total or 0), 0))
        title = " ".join(p for p in (event.title_part1, event.title_part2) if p).strip() or event.name or ""
        row = db.query(models.KnowledgeVariable).filter(models.KnowledgeVariable.key == key).first()
        data = {"key": key, "label": f"{title} — খালি আসন"[:160], "value": value, "value_type": "number", "unit": "টি",
                "fresh_hours": 6, "source_ref": f"event:{event.id}"}
        if row is None:
            save_var(db, None, {**data, "source": "event"}, user, can_admin=True, reason="প্রোগ্রাম থেকে", source="system")
            created += 1
        elif not row.deleted_at:
            before_version = row.version
            save_var(db, row, data, user, can_admin=True, reason="প্রোগ্রাম থেকে", source="system")
            if row.version == before_version:  # same number as before: it is still current (read just now)
                confirm_var(db, row, user)
            updated += 1
    return {"created": created, "updated": updated}


# ── dashboard: what needs attention ──────────────────────────────────────


def normalize(text: str) -> str:
    from .social_ai import _words  # same normalisation as retrieval (digits, nukta, punctuation)

    return " ".join(_words(text))


def duplicate_groups(db: Session, limit: int = 50) -> list[dict[str, Any]]:
    """Live entries with the same question; `conflict` = the answers differ."""
    rows = (db.query(models.SocialQA.id, models.SocialQA.question, models.SocialQA.answer)
            .filter(models.SocialQA.deleted_at.is_(None), models.SocialQA.status != "archived").all())
    groups: dict[str, list] = {}
    for rid, q, a in rows:
        key = normalize(q)
        if key:
            groups.setdefault(key, []).append((rid, q, a))
    out = []
    for items in groups.values():
        if len(items) > 1:
            answers = {normalize(a) for _, _, a in items}
            out.append({"question": items[0][1], "ids": [i[0] for i in items], "conflict": len(answers) > 1})
    out.sort(key=lambda g: (not g["conflict"], -len(g["ids"])))
    return out[:limit]


def _sheet_stats(db: Session) -> dict[str, int]:
    from . import knowledge_sheets

    sheets = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.deleted_at.is_(None)).all()
    rows = (db.query(func.count(models.KnowledgeSheetRow.id))
            .filter(models.KnowledgeSheetRow.deleted_at.is_(None),
                    models.KnowledgeSheetRow.sheet_id.in_([s.id for s in sheets] or [-1])).scalar() or 0)
    return {"total": len(sheets), "rows": rows,
            "review_overdue": sum(1 for s in sheets if "review_overdue" in knowledge_sheets.sheet_flags(s))}


def dashboard(db: Session) -> dict[str, Any]:
    now = bd_now()
    m = models.SocialQA
    live = db.query(m).filter(m.deleted_at.is_(None))
    count = lambda q: q.with_entities(func.count(m.id)).scalar() or 0  # noqa: E731
    variables = db.query(models.KnowledgeVariable).filter(models.KnowledgeVariable.deleted_at.is_(None)).all()
    states: dict[str, int] = {}
    for v in variables:
        s = var_state(v, now)
        states[s] = states.get(s, 0) + 1
    dupes = duplicate_groups(db, 500)
    return {
        "qa": {
            "total": count(live),
            "static": count(live.filter(m.data_class == "static")),
            "slow": count(live.filter(m.data_class == "slow")),
            "used_by_ai": count(usable_filter(db.query(m), now)),
            "expired": count(live.filter(m.valid_to.isnot(None), m.valid_to < now)),
            "not_yet": count(live.filter(m.valid_from.isnot(None), m.valid_from > now)),
            "review_overdue": count(live.filter(m.review_due.isnot(None), m.review_due < now.date())),
            "never_reviewed": count(live.filter(m.reviewed_at.is_(None))),
            "pending": count(live.filter((m.status == "pending") | (m.pending_change.isnot(None)))),
            "index_failed": count(live.filter(m.index_status == "failed")),
            "disabled": count(live.filter(m.enabled.is_(False))),
            "deleted": count(db.query(m).filter(m.deleted_at.isnot(None))),
            "duplicates": sum(1 for g in dupes if not g["conflict"]),
            "conflicts": sum(1 for g in dupes if g["conflict"]),
        },
        "variables": {"total": len(variables), **{k: states.get(k, 0) for k in ("fresh", "stale", "missing")}},
        "sheets": _sheet_stats(db),
        "changes_7d": db.query(func.count(models.KnowledgeChange.id))
        .filter(models.KnowledgeChange.created_at >= now - timedelta(days=7)).scalar() or 0,
    }
