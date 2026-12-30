"""কল ম্যানেজমেন্ট — the SIP trunk's calls: who may see which call, call rates / cost, monthly limits.

* Scope (the user's group rule): Super Admin sees every call; a person with ``calls.recordings`` sees the calls of
  the members of the groups where they hold that key (never another group's); everyone else with ``calls.make``
  sees only their own calls. Everyone's calls = Super Admin only (user's rule, 22 Dec 2026: an old admin account
  that is in no group sees only its own calls too).
* Rates live in one app_settings row (``call_rates``): a default per-minute rate, a billing pulse, prefix rules
  (longest prefix wins), VAT, a fixed monthly fee and a monthly budget. A call's price is fixed when it ends.
* Per-person monthly minute limits (``call_limits``): over the limit → a new call is refused.
"""
from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, timedelta
from typing import Any, Optional

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, joinedload

from . import call_providers, contact_keys, guest_contacts, models, permissions

RATES_KEY = "call_rates"
LIMITS_KEY = "call_limits"
STALE_AFTER = timedelta(hours=3)  # a "calling" row older than this lost its browser: shown as failed

DISPOSITIONS = ("interested", "not_interested", "call_back", "wants_to_join", "wrong_number", "busy",
                "no_answer", "switched_off", "other")

DEFAULT_RATES: dict[str, Any] = {
    "currency": "৳",
    "default_rate": 0.0,        # per minute
    "pulse_seconds": 60,        # 60 = per minute, 1 = per second
    "min_seconds": 0,           # minimum billed time of an answered call
    "vat_percent": 0.0,
    "monthly_fixed": 0.0,       # trunk / line rent per month
    "monthly_budget": 0.0,      # 0 = no budget
    "rules": [],                # [{name, prefixes: "017,013", rate, pulse_seconds}]
}


# ── settings rows ────────────────────────────────────────────────────────

def _read_json(db: Session, key: str, default: Any) -> Any:
    raw = db.query(models.AppSetting.value).filter(models.AppSetting.key == key).scalar()
    if not raw:
        return default
    try:
        return json.loads(raw)
    except ValueError:
        return default


def _write_json(db: Session, key: str, value: Any, label: str) -> None:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    text = json.dumps(value, ensure_ascii=False)
    if row is None:
        db.add(models.AppSetting(key=key, value=text, label=label, category="calls", is_secret=False))
    else:
        row.value = text


def _num(value: Any, default: float = 0.0, low: float = 0.0, high: float = 1_000_000.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(number) or math.isinf(number):
        return default
    return max(low, min(high, number))


def _pulse(value: Any) -> int:
    return int(_num(value, 60, 1, 3600)) or 60


def clean_rates(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate what a manager typed (never trust the browser)."""
    raw = raw or {}
    rules = []
    for item in (raw.get("rules") or [])[:50]:
        if not isinstance(item, dict):
            continue
        prefixes = [p for p in re.split(r"[\s,;]+", str(item.get("prefixes") or "")) if p]
        prefixes = [re.sub(r"[^\d+]", "", p) for p in prefixes][:30]
        prefixes = [p for p in prefixes if p]
        if not prefixes:
            continue
        rules.append({
            "name": str(item.get("name") or "").strip()[:60] or ", ".join(prefixes),
            "prefixes": ",".join(prefixes),
            "rate": round(_num(item.get("rate")), 4),
            "pulse_seconds": _pulse(item.get("pulse_seconds") or raw.get("pulse_seconds") or 60),
        })
    return {
        "currency": (str(raw.get("currency") or "৳").strip() or "৳")[:6],
        "default_rate": round(_num(raw.get("default_rate")), 4),
        "pulse_seconds": _pulse(raw.get("pulse_seconds")),
        "min_seconds": int(_num(raw.get("min_seconds"), 0, 0, 3600)),
        "vat_percent": round(_num(raw.get("vat_percent"), 0, 0, 100), 2),
        "monthly_fixed": round(_num(raw.get("monthly_fixed")), 2),
        "monthly_budget": round(_num(raw.get("monthly_budget")), 2),
        "rules": rules,
    }


def load_rates(db: Session) -> dict[str, Any]:
    return clean_rates({**DEFAULT_RATES, **(_read_json(db, RATES_KEY, {}) or {})})


def save_rates(db: Session, raw: dict[str, Any]) -> dict[str, Any]:
    rates = clean_rates(raw)
    _write_json(db, RATES_KEY, rates, "Call rates")
    db.commit()
    return rates


def load_limits(db: Session) -> dict[str, dict[str, Any]]:
    data = _read_json(db, LIMITS_KEY, {})
    return data if isinstance(data, dict) else {}


def set_limit(db: Session, user_id: str, monthly_minutes: int) -> None:
    limits = load_limits(db)
    if monthly_minutes > 0:
        limits[user_id] = {"monthly_minutes": int(monthly_minutes)}
    else:
        limits.pop(user_id, None)
    _write_json(db, LIMITS_KEY, limits, "Call limits")
    db.commit()


# ── pricing ──────────────────────────────────────────────────────────────

def _national(prefix: str) -> str:
    """A prefix without its country / trunk part: +88017 / 88017 / 017 → 17."""
    digits = "".join(ch for ch in prefix if ch.isdigit())
    if digits.startswith("880"):
        digits = digits[3:]
    elif digits.startswith("88"):
        digits = digits[2:]
    return digits[1:] if digits.startswith("0") else digits


def rule_for(rates: dict[str, Any], phone: str) -> tuple[str, float, int]:
    """(rule name, per-minute rate, pulse) for a number — the longest matching prefix wins."""
    formats = call_providers.phone_formats(phone or "")
    candidates = {phone or "", formats["local"], formats["intl"], formats["e164"]}
    best: Optional[tuple[int, dict[str, Any]]] = None
    for rule in rates.get("rules") or []:
        for prefix in str(rule.get("prefixes") or "").split(","):
            if prefix and any(c.startswith(prefix) for c in candidates if c):
                # "0171" is more specific than "88017" (= 017): compare in one format, not by raw length
                size = len(_national(prefix))
                if best is None or size > best[0]:
                    best = (size, rule)
    if best:
        return best[1]["name"], float(best[1]["rate"]), int(best[1]["pulse_seconds"])
    return "সাধারণ রেট", float(rates.get("default_rate") or 0), int(rates.get("pulse_seconds") or 60)


def price(rates: dict[str, Any], phone: str, seconds: int, answered: bool) -> dict[str, Any]:
    if call_providers.is_internal(phone):  # never leaves our PBX: no carrier, no cost
        return {"billable_seconds": 0, "rate_per_min": 0.0, "rate_name": "ভেতরের কল", "cost": 0.0}
    name, rate, pulse = rule_for(rates, phone)
    if not answered or seconds <= 0:
        return {"billable_seconds": 0, "rate_per_min": rate, "rate_name": name, "cost": 0.0}
    seconds = max(seconds, int(rates.get("min_seconds") or 0))
    billable = int(math.ceil(seconds / pulse) * pulse)
    return {"billable_seconds": billable, "rate_per_min": rate, "rate_name": name,
            "cost": round(billable / 60.0 * rate, 4)}


# a call made with the mobile SIM / another app whose recording a staff member uploaded (POST /api/calls/records/upload):
# not a SIP trunk call — no price, never counted in the monthly SIP minute limit
UPLOAD_PROVIDER = "মোবাইল / অন্য অ্যাপ (আপলোড)"
FORWARD_PROVIDER = "কল ফরওয়ার্ড"  # passed on by the PBX to the person's other number (pbx_manager._save_forwarded)
MESSAGE_PROVIDER = "অটো ভয়েস"  # taken by the PBX outside office hours (pbx_manager.save_message)


def apply_price(db: Session, row: models.CallRecord, rates: Optional[dict[str, Any]] = None) -> None:
    if (row.provider or "") == UPLOAD_PROVIDER:
        for key, value in {"billable_seconds": 0, "rate_per_min": 0.0, "rate_name": "মোবাইল / অন্য অ্যাপ (খরচ নেই)", "cost": 0.0}.items():
            setattr(row, key, value)
        return
    if (row.direction or "out") == "in":  # an incoming call costs the office nothing (the caller pays)
        for key, value in {"billable_seconds": 0, "rate_per_min": 0.0, "rate_name": "ইনকামিং (খরচ নেই)", "cost": 0.0}.items():
            setattr(row, key, value)
        return
    result = price(rates or load_rates(db), row.phone, row.duration_seconds or 0, row.status == "answered")
    for key, value in result.items():
        setattr(row, key, value)


# ── scope ────────────────────────────────────────────────────────────────

def team_user_ids(db: Session, user: models.User) -> Optional[set[str]]:
    """Whose calls this person may see. None = everyone's."""
    if user.is_super_admin:
        return None
    # only the groups where they are the ADMIN: an admin of A who is a communicator in B sees none of B's calls
    groups = permissions.managed_group_ids(db, user, "calls.recordings") & (
        permissions.managed_group_ids(db, user, "guests.view_all") | permissions.managed_group_ids(db, user, "tasks.assign"))
    ids = {user.id}
    if groups:
        ids |= {uid for (uid,) in db.query(models.GroupMember.user_id).filter(models.GroupMember.group_id.in_(groups)).all()}
    return ids


def sees_team(db: Session, user: models.User) -> bool:
    return user.is_super_admin or permissions.has_perm(db, user, "calls.recordings")


def may_hear(db: Session, user: models.User, row: models.CallRecord) -> bool:
    """Of a call they may see: a recorded talk needs calls.recordings; a message left for them is theirs to hear."""
    return sees_team(db, user) or row.provider == MESSAGE_PROVIDER


def scope_query(query, db: Session, user: models.User):
    """Calls this person may see: their team's (calls.recordings) or only their own."""
    if not sees_team(db, user):
        return query.filter(models.CallRecord.user_id == user.id)
    ids = team_user_ids(db, user)
    return query if ids is None else query.filter(models.CallRecord.user_id.in_(ids))


def guest_calls(db: Session, user: models.User, customer_id: str) -> list[models.CallRecord]:
    """The guest's calls this person may see, newest first: linked to the guest, or made to one of the guest's numbers
    before it was saved (never a call that belongs to another guest with the same number)."""
    C = models.CallRecord
    customer = db.get(models.Customer, customer_id)
    if customer is None:
        return []
    keys = {contact_keys.phone_key(p) for p in guest_contacts.all_values(db, customer)[0]}
    keys = {k for k in keys if len(k) >= 7}
    mine = or_(C.customer_id == customer_id, *[and_(C.customer_id.is_(None), C.phone.ilike(f"%{k[-10:]}%")) for k in keys])
    rows = (scope_query(db.query(C), db, user).filter(mine).options(joinedload(C.user))
            .order_by(C.started_at.desc(), C.id.desc()).all())
    return [r for r in rows if r.customer_id or contact_keys.phone_key(r.phone) in keys]


def may_see_user(db: Session, viewer: models.User, user_id: str) -> bool:
    if viewer.id == user_id:
        return True
    if not sees_team(db, viewer):
        return False
    ids = team_user_ids(db, viewer)
    return ids is None or user_id in ids


# ── time helpers ─────────────────────────────────────────────────────────

def parse_day(value: Optional[str], fallback: date) -> date:
    try:
        return datetime.strptime((value or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return fallback


def period(start: Optional[str], end: Optional[str], default_days: int = 30) -> tuple[datetime, datetime, date, date]:
    """[from, to) datetimes for two YYYY-MM-DD days (inclusive), at most 400 days."""
    today = models.bd_now().date()
    d_end = parse_day(end, today)
    d_start = parse_day(start, d_end - timedelta(days=default_days - 1))
    if d_start > d_end:
        d_start, d_end = d_end, d_start
    if (d_end - d_start).days > 400:
        d_start = d_end - timedelta(days=400)
    return datetime.combine(d_start, datetime.min.time()), datetime.combine(d_end + timedelta(days=1), datetime.min.time()), d_start, d_end


def month_range(month: Optional[str]) -> tuple[datetime, datetime, str]:
    today = models.bd_now().date()
    try:
        first = datetime.strptime((month or "")[:7] + "-01", "%Y-%m-%d").date()
    except ValueError:
        first = today.replace(day=1)
    nxt = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    return datetime.combine(first, datetime.min.time()), datetime.combine(nxt, datetime.min.time()), first.strftime("%Y-%m")


def status_of(row: models.CallRecord, now: Optional[datetime] = None) -> str:
    """calling / talking rows whose browser never reported the end are 'failed' after a while."""
    if row.status in ("calling", "talking") and row.ended_at is None:
        now = now or models.bd_now()
        if row.started_at and now - row.started_at > STALE_AFTER:
            return "failed"
    return row.status or "calling"


def minutes_used(db: Session, user_id: str) -> float:
    start, end, _ = month_range(None)
    total = 0
    for (seconds,) in db.query(models.CallRecord.duration_seconds).filter(
            models.CallRecord.user_id == user_id, models.CallRecord.started_at >= start,
            models.CallRecord.started_at < end, models.CallRecord.provider != UPLOAD_PROVIDER).all():
        total += seconds or 0
    return round(total / 60.0, 1)


def over_limit(db: Session, user_id: str) -> Optional[str]:
    limit = (load_limits(db).get(user_id) or {}).get("monthly_minutes") or 0
    if limit and minutes_used(db, user_id) >= limit:
        return f"এই মাসের কলের সীমা ({limit} মিনিট) শেষ — এডমিন / সুপার এডমিনকে বলুন"
    return None
