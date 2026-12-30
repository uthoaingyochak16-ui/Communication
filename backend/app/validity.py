"""Validity windows (Step 5, user 21 Dec 2026: "ekta data er sathe date thakbe. se date porjonto valid, er pore wrong
data — AI agent use korbe na ... user jodi specific vabe jante chay age etar price koto chilo, tahole show korbe").

One rule for every kind of data the guest AI answers from — Q&A (social_qa: knowledge.usable), sheet rows / topic
documents (knowledge_sheet_rows), rules / workflows / lessons (ai_lessons), variables (knowledge_variables):
  current  = (valid_from empty or <= now) and (valid_to empty or >= now)   — the only facts the guest AI states
  expired  = valid_to < now   — kept (never deleted); shown only when someone asks about the past, always with dates
  future   = valid_from > now — entered in advance; takes over by itself on its date (nothing to press)
A NEW value is a NEW row (a new version): the old row gets valid_to, the new one valid_from. A window can be added,
changed or cleared later on the same row (`set_window`, history in knowledge_changes, action "window").
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Any, Optional

from sqlalchemy import or_

from .models import bd_now

MONTHS_BN = ("জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর",
             "নভেম্বর", "ডিসেম্বর")
_BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
_EN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def now() -> datetime:
    return bd_now().replace(tzinfo=None)


def _naive(value: Optional[datetime]) -> Optional[datetime]:
    return value.replace(tzinfo=None) if isinstance(value, datetime) and value.tzinfo else value


def state(obj: Any, at: Optional[datetime] = None) -> str:
    """always | current | expired | future"""
    at = _naive(at) or now()
    start, end = _naive(getattr(obj, "valid_from", None)), _naive(getattr(obj, "valid_to", None))
    if end is not None and end < at:
        return "expired"
    if start is not None and start > at:
        return "future"
    return "current" if (start or end) else "always"


def is_current(obj: Any, at: Optional[datetime] = None) -> bool:
    return state(obj, at) in ("always", "current")


def apart(a: Any, b: Any) -> bool:
    """Two windows that never overlap: an old and a new version of one thing, not a duplicate."""
    return any(x.valid_to and y.valid_from and _naive(x.valid_to) < _naive(y.valid_from) for x, y in ((a, b), (b, a)))


def clause(model: Any, at: Optional[datetime] = None):
    """SQL filter: only rows in force at `at` (empty window = always)."""
    at = _naive(at) or now()
    return (or_(model.valid_from.is_(None), model.valid_from <= at)) & (or_(model.valid_to.is_(None), model.valid_to >= at))


def hour_key(at: Optional[datetime] = None) -> str:
    """Part of an in-memory index's cache key: a window that passes is picked up / dropped within the hour (minute
    precision would rebuild too often; the post-filter `keep_current` makes the hour exact anyway)."""
    return (_naive(at) or now()).strftime("%Y%m%d%H")


def day_bn(value: Optional[datetime]) -> str:
    if not value:
        return ""
    return f"{str(value.day).translate(_BN)} {MONTHS_BN[value.month - 1]} {str(value.year).translate(_BN)}"


def window_bn(obj: Any) -> str:
    """"কার্যকর: ১ জানুয়ারি ২০২৭ থেকে ৩১ জানুয়ারি ২০২৭ পর্যন্ত" ("" = always)."""
    start, end = getattr(obj, "valid_from", None), getattr(obj, "valid_to", None)
    if not (start or end):
        return ""
    parts = ([f"{day_bn(start)} থেকে"] if start else []) + ([f"{day_bn(end)} পর্যন্ত"] if end else [])
    return "কার্যকর: " + " ".join(parts)


def window_en(obj: Any) -> str:
    """For the model: "valid from 2027-01-01 until 2027-01-30"."""
    start, end = getattr(obj, "valid_from", None), getattr(obj, "valid_to", None)
    return " ".join(x for x in (f"valid from {start:%Y-%m-%d}" if start else "", f"valid until {end:%Y-%m-%d}" if end else "") if x)


def parse(value: Any, end_of_day: bool = False) -> Optional[datetime]:
    """"2027-01-31" / "2027-01-31T10:00" / "৩১-০১-২০২৭" / "31/01/2027" → datetime ("" / None → None). A date alone =
    the start of that day, or its last second for an end date (valid_to = "until that day, inclusive")."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return _naive(value)
    if isinstance(value, date):
        return datetime.combine(value, time.max.replace(microsecond=0) if end_of_day else time.min)
    text = str(value).strip().translate(_EN)
    try:
        if "T" in text or re.search(r"\d:\d", text):
            return _naive(datetime.fromisoformat(text.replace("Z", "+00:00").replace(" ", "T")))
        m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text) or None
        if m:
            d = date(int(m[1]), int(m[2]), int(m[3]))
        else:
            m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", text)
            if not m:
                raise ValueError
            d = date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError as exc:
        raise ValueError(f"তারিখ বোঝা যায়নি: {value} (যেমন 2027-01-31)") from exc
    return datetime.combine(d, time(23, 59, 59) if end_of_day else time.min)


def check_window(start: Optional[datetime], end: Optional[datetime]) -> None:
    if start and end and end <= start:
        raise ValueError("শেষ তারিখ শুরুর তারিখের পরে হতে হবে")


def keep_current(db, model: Any, ids: list[int], at: Optional[datetime] = None) -> set[int]:
    """Of these ids, the ones in force now (an exact post-filter for cached indexes)."""
    if not ids:
        return set()
    return {i for (i,) in db.query(model.id).filter(model.id.in_(list(ids)), clause(model, at)).all()}


def previous_day_end(start: datetime) -> datetime:
    """The old version ends the second before the new one starts."""
    return start - timedelta(seconds=1)
