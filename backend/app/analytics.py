"""Exact, database-backed analytics for the AI chat.

Every number the AI chat shows (tables, charts) comes from these functions —
never from the LLM. The LLM only receives the result (`facts`) and writes the
narration around it.

Each function returns:
    {
        "title":  str,
        "facts":  dict,          # raw, exact data handed to the LLM for narration
        "blocks": list[dict],    # {"type": "table" | "chart", ...} for the UI
    }

`group_ids` is the group scope of the asking user: None = every group
(Super Admin / main-database grant), a set = only those groups.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models
from .models import bd_now

GroupScope = Optional[set[str]]

BN_MONTHS = [
    "জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন",
    "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর",
]

SYSTEM_ROLE_ORDER = ["new_user", "users", "communicator", "admin", "super_admin"]


# ── helpers ───────────────────────────────────────────────────────────────


def _now() -> datetime:
    return bd_now()


def _fmt(value: Optional[datetime]) -> str:
    return value.strftime("%Y-%m-%d %H:%M") if value else "—"


def _table(title: str, columns: list[str], rows: list[list[Any]]) -> dict:
    return {"type": "table", "title": title, "columns": columns, "rows": rows}


def _chart(title: str, chart_type: str, labels: list[str], series: list[dict]) -> dict:
    return {
        "type": "chart",
        "title": title,
        "chart_type": chart_type,
        "labels": labels,
        "series": series,  # [{"name": str, "data": [number | None, ...]}]
    }


def _users_query(db: Session, group_ids: GroupScope):
    query = db.query(models.User).filter(models.User.deleted_at.is_(None))  # not deleted (archived) accounts
    if group_ids is None:
        return query
    if not group_ids:
        return query.filter(False)
    member_ids = select(models.GroupMember.user_id).where(models.GroupMember.group_id.in_(group_ids))
    return query.filter(models.User.id.in_(member_ids))


def _month_start(reference: datetime, months_back: int) -> datetime:
    year, month = reference.year, reference.month - months_back
    while month <= 0:
        month += 12
        year -= 1
    return datetime(year, month, 1)


def _month_label(year: int, month: int) -> str:
    return f"{BN_MONTHS[month - 1]} {year}"


def _linear_fit(values: list[float]) -> tuple[float, float]:
    """Ordinary least squares over x = 0..n-1. Returns (slope, intercept)."""
    n = len(values)
    if n == 0:
        return 0.0, 0.0
    mean_x = (n - 1) / 2
    mean_y = sum(values) / n
    denom = sum((x - mean_x) ** 2 for x in range(n))
    if denom == 0:
        return 0.0, mean_y
    slope = sum((x - mean_x) * (y - mean_y) for x, y in enumerate(values)) / denom
    return slope, mean_y - slope * mean_x


# ── 1. user growth ────────────────────────────────────────────────────────


def user_growth_last_n_months(db: Session, months: int = 3, group_ids: GroupScope = None) -> dict:
    months = max(1, min(int(months), 24))
    now = _now()
    start = _month_start(now, months - 1)

    users = (
        _users_query(db, group_ids)
        .filter(models.User.created_at >= start)
        .order_by(models.User.created_at.desc())
        .all()
    )

    keys: list[tuple[int, int]] = []
    for back in range(months - 1, -1, -1):
        d = _month_start(now, back)
        keys.append((d.year, d.month))
    counts: dict[tuple[int, int], int] = defaultdict(int)
    for user in users:
        if user.created_at:
            counts[(user.created_at.year, user.created_at.month)] += 1

    labels = [_month_label(y, m) for y, m in keys]
    data = [counts[k] for k in keys]

    listed = users[:50]
    facts = {
        "months": [{"month": lbl, "new_users": n} for lbl, n in zip(labels, data)],
        "total_new_users": len(users),
        "users_listed_in_table": len(listed),
    }
    blocks = [
        _chart("মাসভিত্তিক নতুন ইউজার", "bar", labels, [{"name": "নতুন ইউজার", "data": data}]),
        _table("মাসভিত্তিক সংখ্যা", ["মাস", "নতুন ইউজার"], [[lbl, n] for lbl, n in zip(labels, data)]),
        _table(
            "নতুন ইউজারদের তালিকা" + (" (সর্বশেষ ৫০ জন)" if len(users) > 50 else ""),
            ["নাম", "ইমেইল", "যোগদান"],
            [[u.name, u.email, _fmt(u.created_at)] for u in listed],
        ),
    ]
    return {"title": f"গত {months} মাসের ইউজার বৃদ্ধি", "facts": facts, "blocks": blocks}


# ── 2. group membership ───────────────────────────────────────────────────


def group_membership_breakdown(db: Session, group_ids: GroupScope = None) -> dict:
    group_query = db.query(models.Group)
    if group_ids is not None:
        group_query = group_query.filter(models.Group.id.in_(group_ids)) if group_ids else group_query.filter(False)
    groups = group_query.order_by(models.Group.name).all()

    rows = (
        db.query(models.GroupMember.group_id, models.Role.key, func.count(models.GroupMember.id))
        .join(models.Role, models.Role.id == models.GroupMember.role_id)
        .group_by(models.GroupMember.group_id, models.Role.key)
        .all()
    )
    total: dict[str, int] = defaultdict(int)
    admins: dict[str, int] = defaultdict(int)
    for group_id, role_key, n in rows:
        total[group_id] += n
        if role_key == "admin":
            admins[group_id] += n

    names = [g.name for g in groups]
    admin_counts = [admins[g.id] for g in groups]
    member_counts = [total[g.id] - admins[g.id] for g in groups]

    facts = {
        "groups": [
            {"group": g.name, "total": total[g.id], "admins": admins[g.id], "members": total[g.id] - admins[g.id]}
            for g in groups
        ],
        "group_count": len(groups),
    }
    blocks = [
        _chart(
            "গ্রুপ অনুযায়ী সদস্য ও এডমিন", "bar", names,
            [{"name": "সদস্য", "data": member_counts}, {"name": "এডমিন", "data": admin_counts}],
        ),
        _table(
            "গ্রুপ মেম্বারশিপ", ["গ্রুপ", "মোট", "সদস্য", "এডমিন"],
            [[g.name, total[g.id], total[g.id] - admins[g.id], admins[g.id]] for g in groups],
        ),
    ]
    return {"title": "গ্রুপ মেম্বারশিপ", "facts": facts, "blocks": blocks}


# ── 3. role distribution ──────────────────────────────────────────────────


def role_distribution(db: Session, group_ids: GroupScope = None) -> dict:
    roles = db.query(models.Role).all()
    roles.sort(
        key=lambda r: (SYSTEM_ROLE_ORDER.index(r.key) if r.key in SYSTEM_ROLE_ORDER else len(SYSTEM_ROLE_ORDER), r.name)
    )

    member_query = (
        db.query(models.Role.key, func.count(func.distinct(models.GroupMember.user_id)))
        .join(models.GroupMember, models.GroupMember.role_id == models.Role.id)
    )
    if group_ids is not None:
        member_query = (
            member_query.filter(models.GroupMember.group_id.in_(group_ids)) if group_ids else member_query.filter(False)
        )
    counts: dict[str, int] = defaultdict(int, {key: n for key, n in member_query.group_by(models.Role.key).all()})

    if group_ids is None:
        counts["super_admin"] = (
            db.query(func.count(models.User.id)).filter(models.User.is_super_admin.is_(True)).scalar() or 0
        )
        # Accounts that are in no group yet are still "New User".
        in_any_group = select(models.GroupMember.user_id)
        counts["new_user"] += (
            db.query(func.count(models.User.id))
            .filter(models.User.is_super_admin.isnot(True), ~models.User.id.in_(in_any_group))
            .scalar()
            or 0
        )

    labels = [r.name for r in roles]
    data = [counts[r.key] for r in roles]
    grand_total = sum(data)
    facts = {
        "roles": [
            {"role": r.name, "users": counts[r.key], "percent": round(counts[r.key] * 100 / grand_total, 1) if grand_total else 0}
            for r in roles
        ],
        "total": grand_total,
        "note": "একজন ইউজার একাধিক গ্রুপে ভিন্ন রোলে থাকতে পারেন, তাই একই ইউজার একাধিক রোলে গণনা হতে পারে।",
    }
    blocks = [
        _chart("রোল অনুযায়ী ইউজার", "donut", labels, [{"name": "ইউজার", "data": data}]),
        _table(
            "রোল ডিস্ট্রিবিউশন", ["রোল", "ইউজার সংখ্যা", "শতাংশ"],
            [[r.name, counts[r.key], f"{counts[r.key] * 100 / grand_total:.1f}%" if grand_total else "0%"] for r in roles],
        ),
    ]
    return {"title": "রোল অনুযায়ী ইউজার অনুপাত", "facts": facts, "blocks": blocks}


# ── 4. temporary access audit ─────────────────────────────────────────────


def access_grant_audit(db: Session, days: int = 30) -> dict:
    days = max(1, min(int(days), 365))
    now = _now()
    grants = (
        db.query(models.DataAccessGrant)
        .filter(models.DataAccessGrant.created_at >= now - timedelta(days=days))
        .order_by(models.DataAccessGrant.created_at.desc())
        .all()
    )
    granter_ids = {g.granted_by for g in grants if g.granted_by}
    granters = (
        {u.id: u.name for u in db.query(models.User).filter(models.User.id.in_(granter_ids)).all()}
        if granter_ids
        else {}
    )

    def status(grant: models.DataAccessGrant) -> str:
        if grant.revoked_at:
            return "বাতিল"
        if grant.expires_at <= now:
            return "মেয়াদোত্তীর্ণ"
        if grant.starts_at and grant.starts_at > now:
            return "আসন্ন"
        return "সক্রিয়"

    rows = [
        [
            g.grantee.name if g.grantee else "—",
            g.group.name if g.group else "মূল ডেটাবেস (সব গ্রুপ)",
            _fmt(g.created_at),
            _fmt(g.expires_at),
            granters.get(g.granted_by, "—"),
            status(g),
            g.note or "",
        ]
        for g in grants
    ]

    per_grantee: dict[str, int] = defaultdict(int)
    for g in grants:
        per_grantee[g.grantee.name if g.grantee else "—"] += 1
    top = sorted(per_grantee.items(), key=lambda kv: kv[1], reverse=True)[:10]

    facts = {
        "days": days,
        "total_grants": len(grants),
        "grants": [
            {
                "grantee": r[0], "scope": r[1], "granted_at_utc": r[2], "expires_at_utc": r[3],
                "granted_by": r[4], "status": r[5], "note": r[6],
            }
            for r in rows[:50]
        ],
    }
    blocks = [
        _table(
            f"গত {days} দিনের সাময়িক অ্যাকসেস",
            ["কে পেয়েছেন", "পরিসর", "দেওয়া হয়েছে (UTC)", "মেয়াদ শেষ (UTC)", "কে দিয়েছেন", "অবস্থা", "নোট"],
            rows,
        ),
    ]
    if top:
        blocks.insert(
            0,
            _chart("ইউজার অনুযায়ী অ্যাকসেস সংখ্যা", "bar", [t[0] for t in top], [{"name": "অ্যাকসেস", "data": [t[1] for t in top]}]),
        )
    return {"title": f"গত {days} দিনের সাময়িক অ্যাকসেস অডিট", "facts": facts, "blocks": blocks}


# ── 5. inactive users ─────────────────────────────────────────────────────


def inactive_users(db: Session, days: int = 30, group_ids: GroupScope = None) -> dict:
    days = max(1, min(int(days), 365))
    cutoff = _now() - timedelta(days=days)

    recent_chat = select(models.ChatMessage.sender_id).where(models.ChatMessage.created_at >= cutoff)
    recent_join = select(models.JoinRequest.user_id).where(models.JoinRequest.created_at >= cutoff)

    base = _users_query(db, group_ids).filter(models.User.is_active.is_(True))
    active_total = base.count()
    inactive = (
        base.filter(~models.User.id.in_(recent_chat), ~models.User.id.in_(recent_join))
        .order_by(models.User.name)
        .all()
    )

    last_chat = dict(
        db.query(models.ChatMessage.sender_id, func.max(models.ChatMessage.created_at))
        .group_by(models.ChatMessage.sender_id)
        .all()
    )
    last_join = dict(
        db.query(models.JoinRequest.user_id, func.max(models.JoinRequest.created_at))
        .group_by(models.JoinRequest.user_id)
        .all()
    )

    def last_activity(user_id: str) -> Optional[datetime]:
        candidates = [d for d in (last_chat.get(user_id), last_join.get(user_id)) if d]
        return max(candidates) if candidates else None

    listed = inactive[:100]
    facts = {
        "days": days,
        "inactive_count": len(inactive),
        "active_users_in_scope": active_total,
        "engaged_count": active_total - len(inactive),
        "users_listed_in_table": len(listed),
    }
    blocks = [
        _chart(
            f"গত {days} দিনে কার্যকলাপ", "donut", ["কার্যকলাপ ছিল", "কোনো কার্যকলাপ নেই"],
            [{"name": "ইউজার", "data": [active_total - len(inactive), len(inactive)]}],
        ),
        _table(
            f"নিষ্ক্রিয় ইউজার (গত {days} দিনে চ্যাট বা যোগদানের অনুরোধ নেই)",
            ["নাম", "ইমেইল", "সর্বশেষ কার্যকলাপ (UTC)"],
            [[u.name, u.email, _fmt(last_activity(u.id))] for u in listed],
        ),
    ]
    return {"title": f"গত {days} দিনে নিষ্ক্রিয় ইউজার", "facts": facts, "blocks": blocks}


# ── 6. engagement trend (simple linear projection, NOT machine learning) ──


def engagement_trend_forecast(
    db: Session, weeks: int = 6, horizon: int = 2, group_ids: GroupScope = None
) -> dict:
    weeks = max(3, min(int(weeks), 26))
    horizon = max(1, min(int(horizon), 8))
    now = _now()
    start = now - timedelta(days=7 * weeks)

    join_query = db.query(models.JoinRequest.created_at).filter(models.JoinRequest.created_at >= start)
    chat_query = db.query(models.ChatMessage.created_at).filter(models.ChatMessage.created_at >= start)
    if group_ids is not None:
        join_query = join_query.filter(models.JoinRequest.group_id.in_(group_ids)) if group_ids else join_query.filter(False)
        scoped_ids = select(models.GroupMember.user_id).where(models.GroupMember.group_id.in_(group_ids or set()))
        chat_query = chat_query.filter(models.ChatMessage.sender_id.in_(scoped_ids))

    def weekly(rows) -> list[int]:
        buckets = [0] * weeks
        for (created_at,) in rows:
            if created_at is None:
                continue
            index = (created_at - start).days // 7
            if 0 <= index < weeks:
                buckets[index] += 1
        return buckets

    join_actual = weekly(join_query.all())
    chat_actual = weekly(chat_query.all())

    def project(values: list[int]) -> tuple[list[int], float]:
        slope, intercept = _linear_fit([float(v) for v in values])
        future = [max(0, round(intercept + slope * (len(values) + i))) for i in range(horizon)]
        return future, round(slope, 2)

    join_future, join_slope = project(join_actual)
    chat_future, chat_slope = project(chat_actual)

    actual_labels = [(start + timedelta(days=7 * i)).strftime("%m-%d") for i in range(weeks)]
    future_labels = [(start + timedelta(days=7 * (weeks + i))).strftime("%m-%d") + " (অনুমান)" for i in range(horizon)]
    labels = actual_labels + future_labels
    gap = [None] * (weeks - 1)

    series = [
        {"name": "যোগদানের অনুরোধ (প্রকৃত)", "data": join_actual + [None] * horizon},
        {"name": "যোগদানের অনুরোধ (অনুমান)", "data": gap + [join_actual[-1]] + join_future},
        {"name": "চ্যাট মেসেজ (প্রকৃত)", "data": chat_actual + [None] * horizon},
        {"name": "চ্যাট মেসেজ (অনুমান)", "data": gap + [chat_actual[-1]] + chat_future},
    ]
    rows = [[lbl, "প্রকৃত", j, c] for lbl, j, c in zip(actual_labels, join_actual, chat_actual)]
    rows += [[lbl, "অনুমান", j, c] for lbl, j, c in zip(future_labels, join_future, chat_future)]

    facts = {
        "method": "সাধারণ রৈখিক ট্রেন্ড বর্ধিতকরণ (least squares)। এটি মেশিন লার্নিং নয়, তাই ফলাফল শুধু আনুমানিক।",
        "weeks_analysed": weeks,
        "week_starting_dates": actual_labels,
        "join_requests_weekly_actual": join_actual,
        "chat_messages_weekly_actual": chat_actual,
        "join_requests_projection": join_future,
        "chat_messages_projection": chat_future,
        "join_requests_weekly_change": join_slope,
        "chat_messages_weekly_change": chat_slope,
        "projection_weeks": horizon,
    }
    blocks = [
        _chart("সাপ্তাহিক সক্রিয়তা ও অনুমান", "line", labels, series),
        _table("সাপ্তাহিক সংখ্যা", ["সপ্তাহ (শুরু)", "ধরন", "যোগদানের অনুরোধ", "চ্যাট মেসেজ"], rows),
    ]
    return {"title": "সক্রিয়তার ট্রেন্ড ও সাধারণ পূর্বাভাস", "facts": facts, "blocks": blocks}


# ── registrations over time (guests, not staff) ──────────────────────────


def registration_trend(db: Session, days: int = 30, project_ids: Optional[list[str]] = None,
                       event_name: str = "") -> dict:
    """Registrations per day for the last `days` days (optionally one event),
    plus successful payments per day. Grouped in the database (any table size)."""
    days = max(7, min(int(days), 180))
    bd_now = datetime.now(models.BD_TZ).replace(tzinfo=None)
    start = (bd_now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    day = func.date(models.Registration.created_at)
    q = db.query(day, func.count()).filter(models.Registration.created_at >= start)
    if project_ids is not None:
        q = q.filter(models.Registration.project_id.in_(project_ids or ["-"]))
    reg_by_day = {str(d): int(n) for d, n in q.group_by(day).all()}
    pday = func.date(models.Payment.updated_at)
    pq = db.query(pday, func.count()).filter(models.Payment.status == "success", models.Payment.updated_at >= start)
    if project_ids is not None:
        pq = pq.filter(models.Payment.project_id.in_(project_ids or ["-"]))
    paid_by_day = {str(d): int(n) for d, n in pq.group_by(pday).all()}
    keys = [(start + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days)]
    labels = [k[5:] for k in keys]
    regs = [reg_by_day.get(k, 0) for k in keys]
    paid = [paid_by_day.get(k, 0) for k in keys]
    total = sum(regs)
    best = max(range(days), key=lambda i: regs[i]) if total else None
    half = days // 2
    first, second = sum(regs[:half]), sum(regs[half:])
    change = None if first == 0 else round((second - first) * 100 / first)
    facts = {
        "event": event_name or "সব প্রোগ্রাম",
        "days": days, "from": keys[0], "to": keys[-1],
        "total_registrations": total, "total_paid": sum(paid),
        "busiest_day": keys[best] if best is not None else None,
        "busiest_day_count": regs[best] if best is not None else 0,
        "first_half_total": first, "second_half_total": second,
        "change_percent_second_half_vs_first": change,
        "per_day": [{"date": k, "registrations": r, "paid": p} for k, r, p in zip(keys, regs, paid)],
    }
    title = f"গত {days} দিনের রেজিস্ট্রেশন" + (f" — {event_name}" if event_name else "")
    blocks = [
        _chart(title, "line", labels, [{"name": "রেজিস্ট্রেশন", "data": regs}, {"name": "পেমেন্ট সফল", "data": paid}]),
        _table("দিনভিত্তিক সংখ্যা", ["তারিখ", "রেজিস্ট্রেশন", "পেমেন্ট সফল"],
               [[k, r, p] for k, r, p in zip(keys, regs, paid) if r or p] or [["—", 0, 0]]),
    ]
    return {"title": title, "facts": facts, "blocks": blocks}
