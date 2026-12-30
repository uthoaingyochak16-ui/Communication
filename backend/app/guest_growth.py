"""অতিথির ধাপ ও স্কোর — বিশ্লেষণ → অগ্রগতি (user, 14 Dec 2026). (Not guest_progress.py: that one is
বিশ্লেষণ → অগ্রগতি, the পরামর্শ → joined → attended → paid report; this module adds steps / score.)

The group (বিশ্লেষণ → অগ্রগতি page, `group_report`): the guests the person may see — how many on each step,
step-ups in the period (per communicator), and the cooling guests (score fell / no contact for long).
(The user had a per-guest card on the profile's Program tab removed, 14 Dec 2026: the report only.)
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any, Optional

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from . import models, report_autofill

SETTING_KEY = "guest_growth"
LEVELS = ("brandnew", "associate", "graduate", "promaster")  # low → high
LEVEL_LABELS = {k: report_autofill.GUEST_TYPE_LABELS[k] for k in LEVELS}
PART_LABELS = {
    "recency": "শেষ যোগাযোগ",
    "attendance": "প্রোগ্রামে উপস্থিতি",
    "response": "কল রিসিভ",
    "level": "ধাপ",
}
DEFAULTS: dict[str, Any] = {
    "weights": {"recency": 35, "attendance": 25, "response": 20, "level": 20},
    "cold_days": 30,      # no contact for this long → cooling + a next step
    "drop_points": 15,    # the score fell by this much in 30 days → cooling
}


# ── settings ─────────────────────────────────────────────────────────────


def settings(db: Session) -> dict[str, Any]:
    raw = db.query(models.AppSetting.value).filter(models.AppSetting.key == SETTING_KEY).scalar()
    try:
        stored = json.loads(raw) if raw else {}
    except ValueError:
        stored = {}
    return _clean(stored if isinstance(stored, dict) else {})


def _clean(data: dict[str, Any]) -> dict[str, Any]:
    weights_in = data.get("weights") if isinstance(data.get("weights"), dict) else {}
    weights = {}
    for key, default in DEFAULTS["weights"].items():
        try:
            weights[key] = max(0, min(100, int(weights_in.get(key, default))))
        except (TypeError, ValueError):
            weights[key] = default
    if not any(weights.values()):
        weights = dict(DEFAULTS["weights"])
    out = {"weights": weights}
    for key, low, high in (("cold_days", 3, 365), ("drop_points", 1, 100)):
        try:
            out[key] = max(low, min(high, int(data.get(key, DEFAULTS[key]))))
        except (TypeError, ValueError):
            out[key] = DEFAULTS[key]
    return out


def save_settings(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    clean = _clean(data)
    payload = json.dumps(clean, ensure_ascii=False)
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    if row is None:
        db.add(models.AppSetting(key=SETTING_KEY, label="Guest steps / score", category="guests",
                                 is_secret=False, value=payload))
    else:
        row.value = payload
    db.commit()
    return clean


# ── the score (one function for a guest and for the group list) ───────────


def _naive(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    return value


def level_of(stage: Optional[str], mapping: dict[str, str]) -> str:
    return report_autofill._type_of(stage, mapping) if stage else "brandnew"


def score(inputs: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    """inputs: last_contact_days (None = never), attended_year (int), answered (list of bool, newest first),
    level (key). Returns {score, parts: [{key, label, value 0-1 | None, weight, points}]}."""
    days = inputs.get("last_contact_days")
    recency = None if days is None else (1.0 if days <= 7 else 0.0 if days >= 90 else (90 - days) / 83)
    attended = int(inputs.get("attended_year") or 0)
    attendance = min(1.0, attended / 3)
    answered = [bool(a) for a in (inputs.get("answered") or [])][:5]
    response = (sum(answered) / len(answered)) if answered else None
    level = LEVELS.index(inputs.get("level") if inputs.get("level") in LEVELS else "brandnew") / (len(LEVELS) - 1)
    values = {"recency": recency, "attendance": attendance, "response": response, "level": level}
    weights = cfg["weights"]
    used = sum(weights[k] for k, v in values.items() if v is not None) or 1
    parts, total = [], 0.0
    for key in ("recency", "attendance", "response", "level"):
        value = values[key]
        points = 0.0 if value is None else 100 * weights[key] * value / used
        total += points
        parts.append({"key": key, "label": PART_LABELS[key], "value": None if value is None else round(value, 2),
                      "weight": weights[key], "points": round(points)})
    return {"score": max(0, min(100, round(total))), "parts": parts}


# ── the group report ─────────────────────────────────────────────────────


def group_report(db: Session, user: models.User, start: Optional[datetime] = None, end: Optional[datetime] = None,
                 now: Optional[datetime] = None, limit: int = 50) -> dict[str, Any]:
    """The guests this person may see: count per step, step-ups between `start` and `end` (per communicator; default
    the last 30 days), and the cooling guests (as of now). Guests = permissions.customer_scope_clause."""
    from . import permissions

    now = _naive(now) or datetime.now()
    end = _naive(end) or now
    start = _naive(start) or (end - timedelta(days=30))
    days = max(1, (end - start).days)
    cfg = settings(db)
    mapping = report_autofill.guest_type_map(db)
    C, T = models.Customer, models.Task
    scope = permissions.customer_scope_clause(db, user, C.id)
    cq = db.query(C.id, C.full_name, C.mobile, C.stage, C.followup_active, C.next_following_date)
    if scope is not None:
        cq = cq.filter(scope)
    customers = {row.id: row for row in cq.all()}
    if not customers:
        return {"days": days, "levels": [{"key": k, "label": LEVEL_LABELS[k], "count": 0} for k in LEVELS],
                "ups": 0, "downs": 0, "moves": [], "by_person": [], "cooling": [], "total": 0, "settings": cfg}
    ids = list(customers)

    # completed contacts of these guests, oldest first, + whether the call was received
    contacts: dict[str, list[tuple]] = {}
    for chunk in _chunks(ids):
        rows = (db.query(T.id, T.customer_id, T.stage, T.completed_at, T.assigned_to)
                .filter(T.customer_id.in_(chunk), T.status == "completed", T.completed_at.isnot(None)).all())
        received: dict[int, bool] = {}
        task_ids = [r.id for r in rows]
        for sub in _chunks(task_ids):
            for task_id, answered in (db.query(models.CallLog.task_id,
                                               func.max(case((models.CallLog.received.is_(True), 1), else_=0)))
                                      .filter(models.CallLog.task_id.in_(sub)).group_by(models.CallLog.task_id).all()):
                received[task_id] = bool(answered)
        for r in rows:
            contacts.setdefault(r.customer_id, []).append((_naive(r.completed_at), (r.stage or "").strip(),
                                                           r.assigned_to, received.get(r.id)))
    for rows in contacts.values():
        rows.sort(key=lambda x: x[0])

    attended: dict[str, list[datetime]] = {}
    for chunk in _chunks(ids):
        for cid, when in (db.query(models.GuestProgramEntry.customer_id,
                                   func.coalesce(models.GuestProgramEntry.program_date, models.GuestProgramEntry.created_at))
                          .filter(models.GuestProgramEntry.customer_id.in_(chunk),
                                  models.GuestProgramEntry.attended.is_(True)).all()):
            attended.setdefault(cid, []).append(_naive(when))
        for cid, when in (db.query(models.Registration.customer_id, models.Registration.created_at)
                          .filter(models.Registration.customer_id.in_(chunk), models.Registration.attended.is_(True)).all()):
            attended.setdefault(cid, []).append(_naive(when))

    counts = {k: 0 for k in LEVELS}
    moves: dict[tuple[str, str], int] = {}
    by_person: dict[str, dict[str, int]] = {}
    ups = downs = 0
    cooling = []
    for cid, row in customers.items():
        rows = contacts.get(cid, [])
        stage = (row.stage or "").strip() or next((s for _, s, _, _ in reversed(rows) if s), "")
        level = level_of(stage, mapping)
        counts[level] += 1
        # step changes inside the period
        prev_level = None
        for when, st, who, _ in rows:
            if not st:
                continue
            lv = level_of(st, mapping)
            if prev_level is not None and lv != prev_level and start <= when <= end:
                moves[(prev_level, lv)] = moves.get((prev_level, lv), 0) + 1
                if LEVELS.index(lv) > LEVELS.index(prev_level):
                    ups += 1
                    if who:
                        by_person.setdefault(who, {"ups": 0, "downs": 0})["ups"] += 1
                else:
                    downs += 1
                    if who:
                        by_person.setdefault(who, {"ups": 0, "downs": 0})["downs"] += 1
            prev_level = lv
        if row.followup_active is False:
            continue
        inputs_now = _bulk_inputs(rows, attended.get(cid, []), level, now)
        if inputs_now["last_contact_days"] is None:
            continue  # never contacted: not "cooling", it is a new guest
        sc_now = score(inputs_now, cfg)["score"]
        month_ago = now - timedelta(days=30)
        past_rows = [r for r in rows if r[0] <= month_ago]
        sc_then = None
        if past_rows:
            past_level = next((level_of(s, mapping) for _, s, _, _ in reversed(past_rows) if s), level)
            sc_then = score(_bulk_inputs(past_rows, attended.get(cid, []), past_level, month_ago), cfg)["score"]
        change = None if sc_then is None else sc_now - sc_then
        cold = inputs_now["last_contact_days"] >= cfg["cold_days"]
        falling = change is not None and change <= -cfg["drop_points"]
        if cold or falling:
            cooling.append({"id": cid, "name": row.full_name or row.mobile or "—", "level": level,
                            "level_label": LEVEL_LABELS[level], "stage": stage, "score": sc_now, "change_30d": change,
                            "last_contact_days": inputs_now["last_contact_days"],
                            "next_followup_date": row.next_following_date,
                            "reason": "স্কোর কমেছে" if falling and not cold else
                                      f"{inputs_now['last_contact_days']} দিন যোগাযোগ নেই"})
    cooling.sort(key=lambda r: (r["change_30d"] if r["change_30d"] is not None else 0, -r["last_contact_days"]))
    names = {}
    if by_person:
        names = dict(db.query(models.User.id, models.User.name).filter(models.User.id.in_(list(by_person))).all())
    people = sorted(({"user_id": uid, "name": names.get(uid, "—"), **v} for uid, v in by_person.items()),
                    key=lambda r: (-r["ups"], r["downs"], r["name"]))
    move_rows = sorted(({"from": a, "to": b, "from_label": LEVEL_LABELS[a], "to_label": LEVEL_LABELS[b],
                         "up": LEVELS.index(b) > LEVELS.index(a), "count": n} for (a, b), n in moves.items()),
                       key=lambda r: (-r["count"], r["from"]))
    return {"days": days, "total": len(customers),
            "levels": [{"key": k, "label": LEVEL_LABELS[k], "count": counts[k]} for k in LEVELS],
            "ups": ups, "downs": downs, "moves": move_rows, "by_person": people[:30],
            "cooling": cooling[:limit], "cooling_total": len(cooling), "settings": cfg}


def _bulk_inputs(rows: list[tuple], attended_dates: list[datetime], level: str, at: datetime) -> dict[str, Any]:
    before = [r for r in rows if r[0] <= at]
    last = before[-1][0] if before else None
    seen = [d for d in attended_dates if d and d <= at]
    if seen and (last is None or max(seen) > last):
        last = max(seen)
    year_ago = at - timedelta(days=365)
    return {"last_contact_days": None if last is None else max(0, (at - last).days),
            "attended_year": sum(1 for d in seen if d >= year_ago),
            "answered": [r[3] for r in reversed(before) if r[3] is not None], "level": level}


def _chunks(items: list, size: int = 500):
    for i in range(0, len(items), size):
        yield items[i:i + size]
