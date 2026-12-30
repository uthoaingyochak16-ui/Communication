"""Social Inbox → পেজ ইনসাইট: Page-level numbers of every connected Facebook Page and Instagram account — followers,
reach, views, engagement, new follows / unfollows per day, and (Instagram) the followers' age / gender / city.

Read from Meta (best effort: Meta renames and retires metrics often, so each number tries a list of names and the
first that answers is remembered; a number Meta does not give stays empty, never guessed). Stored one row per account
per day (social_page_stats), so the trend keeps growing here even after Meta's own window (≈ 90 days) has passed.
Followers are a snapshot per day: their trend starts on the day this feature first ran.

Refreshed by the job `social_page_insights` (every 6 hours) and by "এখনই আপডেট". Facebook demographics are not given
by Meta any more (retired 2024), so only Instagram has them.

Token permissions: Facebook read_insights + pages_read_engagement; Instagram instagram_manage_insights.
Permission here: social.view.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any, Optional

from sqlalchemy import distinct, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from . import job_lock, meta_quota, models, social_bot, social_comments, social_config
from .models import bd_now

logger = logging.getLogger(__name__)

PLATFORM = {"messenger": "facebook", "instagram": "instagram"}
# our name -> Meta metric names to try in order (daily values)
FB_METRICS = {
    "views": ("page_media_view", "page_impressions"),
    "reach": ("page_total_media_view_unique", "page_impressions_unique"),
    "engagement": ("page_post_engagements",),
    "new_follows": ("page_daily_follows_unique", "page_fan_adds_unique"),
    "unfollows": ("page_daily_unfollows_unique", "page_fan_removes_unique"),
}
IG_SERIES = {"reach": ("reach",), "new_follows": ("follower_count",)}  # period=day time series
IG_TOTALS = {"views": ("views", "impressions"), "engagement": ("accounts_engaged", "total_interactions")}  # one total per day
_works: dict[tuple[str, str], str] = {}  # (channel id, our name) -> the Meta metric name that answered


def accounts(db: Session, channel_id: Optional[str] = None) -> list[dict]:
    return [c for c in social_config.list_channels(db, active_only=True)
            if c["channel"] in PLATFORM and c["id"] and c["external_id"] and c["access_token"]
            and not (c["display_name"] or "").startswith("[ডেমো]") and (channel_id is None or c["id"] == channel_id)]


def _end_day(raw: Any) -> Optional[date]:
    """Meta's daily value carries the END of its day (next midnight, Page time): the day it counts is the one before."""
    try:
        return (datetime.fromisoformat(str(raw).replace("+0000", "+00:00")) - timedelta(hours=12)).date()
    except (TypeError, ValueError):
        return None


def _num(value: Any) -> Optional[int]:
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, dict):  # e.g. {"like": 3, "love": 1}
        nums = [v for v in value.values() if isinstance(v, (int, float))]
        return int(sum(nums)) if nums else None
    return None


async def _series(channel: dict, names: tuple[str, ...], ours: str, since: date, until: date, **extra) -> dict[date, int]:
    """Daily values of the first metric name Meta accepts ({} = none answered)."""
    tried = ([_works[(channel["id"], ours)]] if (channel["id"], ours) in _works else []) + [n for n in names]
    for name in dict.fromkeys(tried):
        try:
            body = await social_comments._call(channel, "GET", f"{channel['external_id']}/insights", params={
                "metric": name, "period": "day", "since": since.isoformat(), "until": (until + timedelta(days=1)).isoformat(), **extra})
        except social_bot.SocialSendError:
            continue
        out: dict[date, int] = {}
        for metric in body.get("data") or []:
            for point in metric.get("values") or []:
                day, value = _end_day(point.get("end_time")), _num(point.get("value"))
                if day and value is not None:
                    out[day] = value
        if out or body.get("data"):
            _works[(channel["id"], ours)] = name
            return out
    return {}


async def _total(channel: dict, names: tuple[str, ...], ours: str, day: date) -> Optional[int]:
    """One day's total of an Instagram metric that only answers with metric_type=total_value."""
    for name in names:
        try:
            body = await social_comments._call(channel, "GET", f"{channel['external_id']}/insights", params={
                "metric": name, "period": "day", "metric_type": "total_value",
                "since": day.isoformat(), "until": (day + timedelta(days=1)).isoformat()})
        except social_bot.SocialSendError:
            continue
        for metric in body.get("data") or []:
            value = _num((metric.get("total_value") or {}).get("value"))
            if value is not None:
                _works[(channel["id"], ours)] = name
                return value
    return None


async def _demographics(channel: dict) -> dict[str, list[dict[str, Any]]]:
    """Instagram followers by age / gender / city (top 10 each); {} when Meta does not give them."""
    out: dict[str, list[dict[str, Any]]] = {}
    for breakdown in ("age", "gender", "city"):
        for extra in ({"timeframe": "this_month"}, {}):
            try:
                body = await social_comments._call(channel, "GET", f"{channel['external_id']}/insights", params={
                    "metric": "follower_demographics", "period": "lifetime", "metric_type": "total_value",
                    "breakdown": breakdown, **extra})
            except social_bot.SocialSendError:
                continue
            rows = []
            for metric in body.get("data") or []:
                for b in (metric.get("total_value") or {}).get("breakdowns") or []:
                    for r in b.get("results") or []:
                        key = ", ".join(str(x) for x in r.get("dimension_values") or [])
                        if key and isinstance(r.get("value"), (int, float)):
                            rows.append({"key": key, "value": int(r["value"])})
            if rows:
                out[breakdown] = sorted(rows, key=lambda r: -r["value"])[:10]
                break
    return out


def _upsert(db: Session, channel: dict, day: date, values: dict[str, Any]) -> None:
    def find():
        return db.query(models.SocialPageStat).filter(models.SocialPageStat.channel_id == channel["id"],
                                                      models.SocialPageStat.day == day).first()

    row = find()
    if row is None:
        # another worker / the refresh button may store the same day at the same moment: then update its row
        try:
            with db.begin_nested():
                row = models.SocialPageStat(channel_id=channel["id"], platform=PLATFORM[channel["channel"]], day=day)
                db.add(row)
                db.flush()
        except IntegrityError:
            row = find()
            if row is None:
                return
    for key, value in values.items():
        if value is not None:
            setattr(row, key, value)
    row.fetched_at = bd_now()


MAX_SPAN = 366       # days one report / one refresh may cover
OLDEST = 730         # Meta keeps Page / Instagram insights about two years
CHUNK = 90           # Meta answers at most ~93 days per insights call


def period(days: int = 28, start: Optional[date] = None, end: Optional[date] = None) -> tuple[date, date]:
    """The report's dates: the calendar's start / end when given (end not after today, at most MAX_SPAN days, not older
    than OLDEST days), else the last `days` days up to today."""
    today = bd_now().date()
    end = min(end or today, today)
    if start is None:
        start = end - timedelta(days=max(1, days) - 1)
    start = max(min(start, end), today - timedelta(days=OLDEST))
    if (end - start).days + 1 > MAX_SPAN:
        start = end - timedelta(days=MAX_SPAN - 1)
    return start, end


async def refresh(db: Session, channel_id: Optional[str] = None, days: int = 28,
                  start: Optional[date] = None, end: Optional[date] = None) -> dict[str, Any]:
    """Read Meta's numbers of every account (or one) for the last `days` days (or the calendar's start..end) and
    store them."""
    today = bd_now().date()
    if start is None and end is None:
        since, until = today - timedelta(days=days), today
    else:
        since, until = period(days, start, end)
    done, errors = 0, []
    for channel in accounts(db, channel_id):
        name = channel["display_name"] or channel["external_id"]
        platform = PLATFORM[channel["channel"]]
        try:
            fields = "followers_count,fan_count" if platform == "facebook" else "followers_count,media_count"
            info = await social_comments._call(channel, "GET", channel["external_id"], params={"fields": fields})
        except social_bot.SocialSendError as exc:
            errors.append(f"{name}: {exc}")
            continue
        per_day: dict[date, dict[str, Any]] = {}
        series = FB_METRICS if platform == "facebook" else IG_SERIES
        for ours, names in series.items():
            chunk_start = since
            while chunk_start <= until:  # Meta answers ~90 days per call
                chunk_end = min(chunk_start + timedelta(days=CHUNK - 1), until)
                for day, value in (await _series(channel, names, ours, chunk_start, chunk_end)).items():
                    per_day.setdefault(day, {})[ours] = value
                chunk_start = chunk_end + timedelta(days=1)
        if platform == "instagram" and until >= today - timedelta(days=1):
            for ours, names in IG_TOTALS.items():
                for day in (today - timedelta(days=1), today):
                    value = await _total(channel, names, ours, day)
                    if value is not None:
                        per_day.setdefault(day, {})[ours] = value
        followers = _num(info.get("followers_count")) if info.get("followers_count") is not None else _num(info.get("fan_count"))
        today_vals = per_day.setdefault(today, {})
        today_vals["followers"] = followers
        if platform == "instagram":
            demo = await _demographics(channel)
            if demo:
                today_vals["extra"] = {"demographics": demo}
        if len(per_day) <= 1 and not any(v for k, v in today_vals.items() if k != "followers"):
            errors.append(f"{name}: Meta দিনের হিসাব দেয়নি — টোকেনে "
                          + ("read_insights" if platform == "facebook" else "instagram_manage_insights") + " অনুমতি আছে কি না দেখুন")
        for day, values in per_day.items():
            if since <= day <= today:
                _upsert(db, channel, day, values)
        db.commit()
        done += 1
    return {"accounts": done, "errors": errors, "at": bd_now().isoformat()}


def _covered(prev: list, cur: list, key: str) -> bool:
    n_prev = sum(1 for r in prev if getattr(r, key) is not None)
    n_cur = sum(1 for r in cur if getattr(r, key) is not None)
    return n_cur > 0 and n_prev >= 0.8 * n_cur


def inbox_numbers(db: Session, first_day: date, last_day: date) -> dict[str, Any]:
    """The chosen Dhaka days, from our own inbox, per connected account: how many people wrote, how many of them for
    the first time ever, and on how many posts people commented (the Page's own comments, demo and test chats left out)."""
    start = datetime.combine(first_day, datetime.min.time())
    end = datetime.combine(last_day + timedelta(days=1), datetime.min.time())
    M, C, P, Old = models.SocialMessage, models.SocialContact, models.SocialPostComment, aliased(models.SocialMessage)
    wrote = (db.query(C.channel_id, C.channel, func.count(distinct(C.id)), func.count(M.id)).join(M, M.contact_id == C.id)
             .filter(M.direction == "in", M.created_at >= start, M.created_at < end,
                     ~C.external_id.like("aitest%"), ~C.external_id.like("demo-%"))
             .group_by(C.channel_id, C.channel))
    # an older imported message counts too: that person is not new
    first = wrote.filter(~db.query(Old.id).filter(Old.contact_id == C.id, Old.direction == "in", Old.created_at < start).exists())
    comments = (db.query(P.channel_id, P.platform, func.count(distinct(P.post_id)), func.count(P.id))
                .filter(P.received_at >= start, P.received_at < end, P.source != "demo", func.coalesce(P.from_id, "") != P.page_id)
                .group_by(P.channel_id, P.platform))
    names = {c["id"]: c["display_name"] or c["external_id"] for c in social_config.list_channels(db) if c["id"]}
    keys = ("people", "new_people", "messages", "posts", "comments")
    rows: dict[tuple, dict] = {}

    def add(channel_id, channel, **values):
        row = rows.setdefault((channel_id, channel), {"channel": channel, "name": names.get(channel_id, ""), **dict.fromkeys(keys, 0)})
        row.update(values)

    for channel_id, channel, people, messages in wrote:
        add(channel_id, channel, people=people, messages=messages)
    for channel_id, channel, people, _messages in first:
        add(channel_id, channel, new_people=people)
    for channel_id, platform, posts, count in comments:
        add(channel_id, "messenger" if platform == "facebook" else platform, posts=posts, comments=count)
    by_account = sorted(rows.values(), key=lambda r: (-r["people"], -r["comments"], r["name"]))
    return {"start": first_day.isoformat(), "end": last_day.isoformat(),
            "totals": {k: sum(r[k] for r in by_account) for k in keys}, "accounts": by_account}


def report(db: Session, channel_id: Optional[str] = None, days: int = 28,
           start: Optional[date] = None, end: Optional[date] = None) -> dict[str, Any]:
    """What the পেজ ইনসাইট tab shows: per account totals of the period (the last `days` days, or the calendar's
    start..end), the change against the period of the same length just before, followers at the end of the period and
    their change, the daily series and (Instagram) demographics."""
    start, end = period(days, start, end)
    days = (end - start).days + 1
    prev_start = start - timedelta(days=days)
    rows = (db.query(models.SocialPageStat).filter(models.SocialPageStat.day >= prev_start,
                                                   models.SocialPageStat.day <= end)
            .order_by(models.SocialPageStat.day).all())
    out = []
    for channel in [c for c in social_config.list_channels(db) if c["channel"] in PLATFORM and c["id"]
                    and (channel_id is None or c["id"] == channel_id)]:
        mine = [r for r in rows if r.channel_id == channel["id"]]
        if not mine and channel_id is None and not channel["active"]:
            continue
        cur = [r for r in mine if r.day >= start]
        prev = [r for r in mine if r.day < start]

        def total(items, key):
            vals = [getattr(r, key) for r in items if getattr(r, key) is not None]
            return sum(vals) if vals else None

        followers = [(r.day, r.followers) for r in mine if r.followers is not None]
        now = followers[-1][1] if followers else None
        first = next((f for d, f in followers if d >= start), None)
        latest_extra = next((r.extra for r in reversed(mine) if r.extra), None) or {}
        out.append({
            "channel_id": channel["id"], "platform": PLATFORM[channel["channel"]],
            "name": channel["display_name"] or channel["external_id"], "active": bool(channel["active"]),
            "followers": now, "followers_change": (now - first) if now is not None and first is not None else None,
            "totals": {k: total(cur, k) for k in ("reach", "views", "engagement", "new_follows", "unfollows")},
            # the period before is compared only when it was measured about as fully (else "+2,000%" from one stray day)
            "previous": {k: (total(prev, k) if _covered(prev, cur, k) else None)
                         for k in ("reach", "views", "engagement", "new_follows", "unfollows")},
            "series": [{"day": r.day.isoformat(), "followers": r.followers, "reach": r.reach, "views": r.views,
                        "engagement": r.engagement, "new_follows": r.new_follows, "unfollows": r.unfollows} for r in cur],
            "demographics": latest_extra.get("demographics") or {},
            "updated_at": max((r.fetched_at for r in mine), default=None),
        })
    now_day = bd_now().date()
    return {"days": days, "start": start.isoformat(), "end": end.isoformat(), "accounts": out,
            "today": inbox_numbers(db, now_day, now_day), "inbox": inbox_numbers(db, start, end)}


async def run_job() -> None:
    from .database import SessionLocal

    try:
        async with job_lock.only_one(job_lock.PAGE_INSIGHTS) as mine:
            if not mine:
                return  # another worker is already reading
            with SessionLocal() as db:
                if not meta_quota.paused() and accounts(db):
                    await refresh(db)
    except Exception:  # noqa: BLE001 - a scheduled job must never crash the scheduler
        logger.exception("page insights refresh failed")
