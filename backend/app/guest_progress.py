"""বিশ্লেষণ → অগ্রগতি (Guest progress report): what became of the communicators' পরামর্শ (Suggestion).

A communicator fills a follow-up form and picks a পরামর্শ (Suggestion: Quantum Method Course, Yoga, Counselling …,
the list in app/followup_options.py, kept on the task in `followup_extra_data["Suggestion"]`). This report follows
each suggested guest afterwards:

  suggested   a follow-up completed in the period with a Suggestion (one per communicator + guest + suggestion,
              the first one in the period counts as the date)
  interested  that follow-up's stage is not Dropped
  joined      on or after the suggestion day the guest has a program of the SAME type: a guest-profile program
              (guest_program_entries.program_type) or a registration of an app program saved under that type
              (the same type mapping as the program-type sheets, routers/program_sheets._project_types)
  attended    one of those programs is ticked উপস্থিত
  paid        a profile program with a fee (> 0 ৳) or a paid registration (payment success / paid program)
  sessions    how many of those programs (or the highest session no.) — e.g. counselling S1, S2, S3+

Plus: per communicator numbers and a short Bangla note (plain rules, no AI model), Problem → joined program
matrix, and the guests still waiting (suggested ≥ WAIT_DAYS ago, not joined, not dropped).

Read-only. Scope = the asking person's own (app/insights.py): Super Admin all, group admin own group + global,
communicator only their own follow-ups / guests. Hand-added programs follow guests.scope_program_entries.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from . import followup_options, insights, job_lock, models, permissions
from .models import bd_now

SUGGESTION_KEY = followup_options.KINDS["suggestion"]  # "Suggestion"
PROBLEM_KEY = followup_options.KINDS["problem"]  # "Problem"
WAIT_DAYS = 7
MAX_WAITING = 200
MAX_PROBLEMS = 15


def _naive(d: Optional[datetime]) -> Optional[datetime]:
    return d.replace(tzinfo=None) if d is not None and d.tzinfo is not None else d


def _day(d: Optional[datetime]) -> Optional[datetime]:
    d = _naive(d)
    return datetime.combine(d.date(), datetime.min.time()) if d else None


def _value(extra: Any, key: str) -> str:
    if not isinstance(extra, dict):
        return ""
    return " ".join(str(extra.get(key) or "").split())[:followup_options.MAX_LEN]


def _suggestions(db: Session, me: models.User, start: datetime, end: datetime, assigned_to: Optional[str]) -> list[dict]:
    """The first suggestion per (communicator, guest, suggestion) among the follow-ups completed in the period."""
    rows = (insights.tasks_q(db, me)
            .filter(models.Task.status == "completed", models.Task.completed_at >= start, models.Task.completed_at < end,
                    models.Task.customer_id.is_not(None))
            .with_entities(models.Task.id, models.Task.customer_id, models.Task.assigned_to, models.Task.completed_by,
                           models.Task.completed_at, models.Task.stage, models.Task.followup_extra_data)
            .limit(200_000).all())
    allowed = insights.team_ids(db, me)
    drop = insights._drop_stage()
    first: dict[tuple, dict] = {}
    for r in rows:
        suggestion = _value(r.followup_extra_data, SUGGESTION_KEY)
        if not suggestion:
            continue
        who = r.completed_by or r.assigned_to or ""
        if allowed is not None and who not in allowed:
            continue
        if assigned_to and who != assigned_to:
            continue
        key = (who, r.customer_id, suggestion.casefold())
        at = _naive(r.completed_at)
        item = first.get(key)
        if item is None or at < item["at"]:
            first[key] = {"task_id": r.id, "who": who, "customer_id": r.customer_id, "suggestion": suggestion,
                          "type": suggestion.casefold(), "at": at, "dropped": (r.stage or "") == drop,
                          "problem": _value(r.followup_extra_data, PROBLEM_KEY)}
        elif (r.stage or "") == drop:
            item["dropped"] = True  # a later follow-up on the same suggestion dropped the guest
    return list(first.values())


def project_type_map(db: Session, me: Optional[models.User] = None) -> dict[str, str]:
    """App program id → the program type it was last saved under in a guest profile (program-type sheets' rule).
    With `me` the person's own scope (routers/program_sheets._project_types); without, every profile entry."""
    if me is not None:
        from .routers.program_sheets import _project_types

        return _project_types(db, me)
    gpe = models.GuestProgramEntry
    out: dict[str, tuple] = {}
    for project_id, program_type, when, entry_id in (
            db.query(gpe.project_id, gpe.program_type, gpe.program_date, gpe.id)
            .filter(gpe.project_id.is_not(None), gpe.program_type != "").all()):
        key = (_naive(when) or datetime.min, entry_id)
        if project_id not in out or key > out[project_id][1]:
            out[project_id] = (program_type, key)
    return {pid: t for pid, (t, _) in out.items()}


def _programs_of(db: Session, me: Optional[models.User], customer_ids: list[str]) -> dict[str, list[dict]]:
    """customer_id → programs with a type: [{type, at, attended, fee, paid, session_no, name, kind}] (profile +
    registrations). `me` None = no scope filter (a job / the lead score, which already scoped the guests)."""
    from .routers.guests import scope_program_entries

    out: dict[str, list[dict]] = defaultdict(list)
    if not customer_ids:
        return out
    gpe = models.GuestProgramEntry
    for part in insights._chunks(sorted(set(customer_ids))):
        q = db.query(gpe).filter(gpe.customer_id.in_(part), gpe.program_type != "")
        if me is not None:
            q = scope_program_entries(db, me, q)
        for e in q.with_entities(gpe.customer_id, gpe.program_type, gpe.program_date, gpe.created_at, gpe.attended,
                                 gpe.fee, gpe.session_no, gpe.program_name).all():
            when = max(d for d in (_naive(e.program_date), _naive(e.created_at), datetime.min) if d is not None)
            fee = int(e.fee or 0)
            out[e.customer_id].append({"type": e.program_type.casefold(), "label": e.program_type, "at": when,
                                       "attended": bool(e.attended), "fee": max(fee, 0), "paid": fee > 0,
                                       "session_no": int(e.session_no or 0), "name": e.program_name or e.program_type,
                                       "kind": "profile"})
    types = project_type_map(db, me)
    if not types:
        return out
    reg = models.Registration
    projects = {p.id: p for p in db.query(models.Project).filter(models.Project.id.in_(list(types)))}
    hidden = permissions.hidden_project_ids_subquery(db, me) if me is not None else None
    for part in insights._chunks(sorted(set(customer_ids))):
        q = db.query(reg.id, reg.customer_id, reg.project_id, reg.created_at, reg.attended, reg.complete).filter(
            reg.customer_id.in_(part), reg.project_id.in_(list(types)),
            or_(reg.status.is_(None), reg.status != "cancelled"))
        if hidden is not None:
            q = q.filter(reg.project_id.not_in(hidden))
        regs = q.all()
        paid_amount: dict[int, int] = {}
        for rid, amount in (db.query(models.Payment.registration_id, models.Payment.amount)
                            .filter(models.Payment.registration_id.in_([r.id for r in regs] or [-1]),
                                    models.Payment.status == "success").all()):
            paid_amount[rid] = paid_amount.get(rid, 0) + int(amount or 0)
        for r in regs:
            project = projects.get(r.project_id)
            paid_program = bool(project and project.enable_payment and project.payment_amount and r.complete is not False)
            paid = r.id in paid_amount or paid_program
            fee = paid_amount.get(r.id) or (int(project.payment_amount) if paid_program else 0)
            out[r.customer_id].append({"type": types[r.project_id].casefold(), "label": types[r.project_id],
                                       "at": _naive(r.created_at) or datetime.min, "attended": bool(r.attended),
                                       "fee": fee, "paid": paid, "session_no": 0,
                                       "name": project.name if project else "", "kind": "registration"})
    return out


def _outcome(item: dict, programs: list[dict]) -> dict:
    since = _day(item["at"])
    hits = [p for p in programs if p["type"] == item["type"] and p["at"] >= since]
    sessions = max([len(hits)] + [p["session_no"] for p in hits]) if hits else 0
    return {"joined": bool(hits), "attended": any(p["attended"] for p in hits), "paid": any(p["paid"] for p in hits),
            "fee": sum(p["fee"] for p in hits if p["paid"]), "sessions": sessions}


def _bucket(n: int) -> str:
    return "3+" if n >= 3 else str(n)


def _row(label: str, c: Counter) -> dict:
    return {"suggestion": label, "suggested": c["suggested"], "interested": c["interested"], "joined": c["joined"],
            "attended": c["attended"], "paid": c["paid"], "fee_total": c["fee"], "waiting": c["waiting"],
            "dropped": c["dropped"], "conversion": insights._pct(c["joined"], c["suggested"]),
            "paid_rate": insights._pct(c["paid"], c["suggested"]),
            "sessions": {"1": c["s1"], "2": c["s2"], "3+": c["s3+"]}}


def _count(c: Counter, item: dict, o: dict, waiting: bool) -> None:
    c["suggested"] += 1
    c["interested"] += int(not item["dropped"])
    c["dropped"] += int(item["dropped"])
    c["joined"] += int(o["joined"])
    c["attended"] += int(o["attended"])
    c["paid"] += int(o["paid"])
    c["fee"] += o["fee"]
    c["waiting"] += int(waiting)
    if o["sessions"]:
        c["s" + _bucket(o["sessions"])] += 1


def _taka(n: int) -> str:
    return f"৳{n:,}"


def note_for(name: str, total: dict, by_suggestion: list[dict], wait_days: int = WAIT_DAYS) -> str:
    """A short Bangla note — plain rules, the same numbers as the table."""
    if not total["suggested"]:
        return f"{name}: এই সময়ে কোনো ফলোআপে পরামর্শ (Suggestion) দেওয়া হয়নি।"
    parts = [f"{name}: {total['suggested']} জন অতিথিকে প্রোগ্রামের পরামর্শ দিয়েছেন — "
             f"{total['joined']} জন সেই প্রোগ্রামে যোগ দিয়েছেন ({total['conversion'] or 0}%)"]
    if total["attended"]:
        parts.append(f", {total['attended']} জন উপস্থিত ছিলেন")
    if total["paid"]:
        parts.append(f", {total['paid']} জন ফি দিয়েছেন (মোট {_taka(total['fee_total'])})")
    text = "".join(parts) + "।"
    best = [r for r in by_suggestion if r["suggested"] >= 2 and r["joined"]]
    if best:
        b = max(best, key=lambda r: (r["conversion"] or 0, r["joined"]))
        text += f" সবচেয়ে ভালো ফল: {b['suggestion']} ({b['joined']}/{b['suggested']}, {b['conversion']}%)।"
    paid_sessions = [r for r in by_suggestion if r["sessions"]["2"] + r["sessions"]["3+"]]
    for r in paid_sessions[:1]:
        text += f" {r['suggestion']}-এ {r['sessions']['2'] + r['sessions']['3+']} জন একাধিক সেশন নিয়েছেন।"
    if total["waiting"]:
        text += f" {total['waiting']} জন {wait_days} দিনের বেশি হলো এখনো যোগ দেননি — আবার ফলোআপ দরকার।"
    if total["dropped"]:
        text += f" ড্রপ {total['dropped']} জন।"
    return text


def progress(db: Session, me: models.User, start: datetime, end: datetime, assigned_to: Optional[str] = None) -> dict:
    items = _suggestions(db, me, start, end, assigned_to)
    programs = _programs_of(db, me, [i["customer_id"] for i in items])
    now = _naive(bd_now())
    wait_days = get_settings(db)["wait_days"]
    wait_before = now - timedelta(days=wait_days)
    total, by_type, per_person = Counter(), defaultdict(Counter), defaultdict(lambda: defaultdict(Counter))
    labels: dict[str, str] = {}
    problems: dict[str, Counter] = defaultdict(Counter)
    problem_totals: Counter = Counter()
    waiting: list[dict] = []
    for item in items:
        o = _outcome(item, programs.get(item["customer_id"], []))
        is_waiting = not o["joined"] and not item["dropped"] and item["at"] < wait_before
        labels.setdefault(item["type"], item["suggestion"])
        _count(total, item, o, is_waiting)
        _count(by_type[item["type"]], item, o, is_waiting)
        _count(per_person[item["who"]]["__all__"], item, o, is_waiting)
        _count(per_person[item["who"]][item["type"]], item, o, is_waiting)
        if item["problem"]:
            problem_totals[item["problem"]] += 1
            if o["joined"]:
                problems[item["problem"]][item["type"]] += 1
        if is_waiting:
            waiting.append({"customer_id": item["customer_id"], "who": item["who"], "suggestion": item["suggestion"],
                            "suggested_on": item["at"].date().isoformat(), "days": (now - item["at"]).days})
    # labels follow the পরামর্শ list's spelling when the value is still in it
    for value in followup_options.get(db)["suggestion"]:
        if value.casefold() in labels:
            labels[value.casefold()] = value
    by_suggestion = sorted((_row(labels[t], c) for t, c in by_type.items()),
                           key=lambda r: (-r["suggested"], r["suggestion"]))
    names = insights._names(db, list(per_person) + [w["who"] for w in waiting])
    people = []
    for uid, counters in per_person.items():
        name = names.get(uid, "এসাইন হয়নি")
        rows = sorted((_row(labels[t], c) for t, c in counters.items() if t != "__all__"),
                      key=lambda r: (-r["suggested"], r["suggestion"]))
        all_row = _row("", counters["__all__"])
        people.append({"user_id": uid or None, "name": name, **{k: v for k, v in all_row.items() if k != "suggestion"},
                       "by_suggestion": rows, "note": note_for(name, all_row, rows, wait_days)})
    people.sort(key=lambda p: (-p["joined"], -p["suggested"], p["name"]))
    waiting.sort(key=lambda w: -w["days"])
    waiting = waiting[:MAX_WAITING]
    guests = {c.id: c for c in db.query(models.Customer).filter(
        models.Customer.id.in_([w["customer_id"] for w in waiting] or ["-"]))}
    for w in waiting:
        c = guests.get(w["customer_id"])
        w["name"] = (c.full_name if c else "") or "নামহীন অতিথি"
        w["assignee"] = names.get(w["who"], "—")
    open_tasks = _open_task_guests(db, [w["customer_id"] for w in waiting])
    for w in waiting:
        w["has_open_followup"] = w["customer_id"] in open_tasks
    top_problems = [p for p, _ in problem_totals.most_common(MAX_PROBLEMS)]
    all_row = _row("", total)
    scope = insights.scope_kind(db, me)
    return {
        "scope": scope,
        "total": {k: v for k, v in all_row.items() if k != "suggestion"},
        "note": note_for("সবাই মিলে" if scope != "own" else "আপনি", all_row, by_suggestion, wait_days),
        "by_suggestion": by_suggestion,
        "people": people,
        "problems": {
            "columns": [r["suggestion"] for r in by_suggestion],
            "rows": [{"problem": p, "suggested": problem_totals[p], "joined": sum(problems[p].values()),
                      "by": {labels[t]: n for t, n in problems[p].items()}} for p in top_problems],
        },
        "waiting": waiting,
        "wait_days": wait_days,
        "untyped": _untyped_count(db, me, items),
    }


# ── settings (Super Admin) ─────────────────────────────────────────────────────────────────────────────────────
SETTINGS_KEY = "guest_progress_settings"
TARGETS_KEY = "guest_progress_targets"
REMIND_MARK_KEY = "guest_progress_reminded_day"
NPS_MARK_KEY = "guest_progress_nps_reminded"
DEFAULTS: dict[str, Any] = {
    "wait_days": WAIT_DAYS,             # suggested this many days ago and not joined → "waiting"
    "reminders": True,                  # daily bell to each communicator: waiting guests + next sessions due
    "remind_hour": 10,                  # BD time, once a day after this hour
    "session_types": ["Counselling"],   # program types that run in sessions (S1, S2 …)
    "session_gap_days": 7,              # the last session this long ago, no open follow-up → next session due
    "nps_reminder": True,               # a program with attended guests ended, no feedback links yet → admins
}
LIMITS = {"wait_days": (1, 90), "remind_hour": (0, 23), "session_gap_days": (1, 90)}


def get_settings(db: Session) -> dict[str, Any]:
    stored = insights._read_json(db, SETTINGS_KEY, {})
    stored = stored if isinstance(stored, dict) else {}
    out = dict(DEFAULTS)
    for key, default in DEFAULTS.items():
        value = stored.get(key, default)
        if isinstance(default, bool):
            out[key] = bool(value)
        elif isinstance(default, int):
            lo, hi = LIMITS[key]
            try:
                out[key] = max(lo, min(hi, int(value)))
            except (TypeError, ValueError):
                out[key] = default
        elif isinstance(default, list):
            out[key] = followup_options.clean(value) if isinstance(value, list) else list(default)
    return out


def save_settings(db: Session, changes: dict[str, Any]) -> dict[str, Any]:
    current = get_settings(db)
    for key, value in changes.items():
        if key not in DEFAULTS or value is None:
            continue
        if key in LIMITS:
            lo, hi = LIMITS[key]
            if not isinstance(value, int) or not lo <= value <= hi:
                raise ValueError(f"{key}: {lo}–{hi} এর মধ্যে দিন")
        current[key] = followup_options.clean(value) if key == "session_types" else value
    insights._write_json(db, SETTINGS_KEY, current)
    db.commit()
    return get_settings(db)


# ── monthly targets (performance.manage) ───────────────────────────────────────────────────────────────────────
def _clean_target(t: Any) -> dict[str, int]:
    t = t if isinstance(t, dict) else {}
    out = {}
    for key in ("joined", "paid"):
        try:
            out[key] = max(0, min(10_000, int(t.get(key) or 0)))
        except (TypeError, ValueError):
            out[key] = 0
    return out


def get_targets(db: Session) -> dict[str, Any]:
    stored = insights._read_json(db, TARGETS_KEY, {})
    stored = stored if isinstance(stored, dict) else {}
    people = stored.get("people") if isinstance(stored.get("people"), dict) else {}
    return {"default": _clean_target(stored.get("default")), "people": {k: _clean_target(v) for k, v in people.items()}}


def save_target(db: Session, me: models.User, user_id: Optional[str], joined: int, paid: int) -> dict[str, Any]:
    """user_id None = the default for everyone (Super Admin only); else one person of the asker's team."""
    targets = get_targets(db)
    value = _clean_target({"joined": joined, "paid": paid})
    if not user_id:
        if not me.is_super_admin:
            raise PermissionError("সবার জন্য লক্ষ্য শুধু সুপার এডমিন ঠিক করতে পারেন")
        targets["default"] = value
    else:
        allowed = insights.team_ids(db, me)
        if allowed is not None and user_id not in allowed:
            raise PermissionError("এই ব্যক্তির লক্ষ্য ঠিক করার অনুমতি আপনার নেই")
        if value["joined"] or value["paid"]:
            targets["people"][user_id] = value
        else:
            targets["people"].pop(user_id, None)  # 0 / 0 = back to the default
    insights._write_json(db, TARGETS_KEY, targets)
    db.commit()
    return targets


def _month_counts(db: Session, me: models.User) -> tuple[str, dict[str, Counter]]:
    """This calendar month (BD): per communicator joined / paid of the suggestions made this month."""
    now = _naive(bd_now())
    start = datetime(now.year, now.month, 1)
    end = datetime(now.year + (now.month == 12), now.month % 12 + 1, 1)
    items = _suggestions(db, me, start, end, None)
    programs = _programs_of(db, me, [i["customer_id"] for i in items])
    out: dict[str, Counter] = defaultdict(Counter)
    for item in items:
        o = _outcome(item, programs.get(item["customer_id"], []))
        out[item["who"]]["joined"] += int(o["joined"])
        out[item["who"]]["paid"] += int(o["paid"])
    return start.strftime("%Y-%m"), out


def attach_targets(db: Session, me: models.User, result: dict) -> dict:
    targets = get_targets(db)
    month, counts = _month_counts(db, me)
    result["targets_month"] = month
    for p in result["people"]:
        uid = p["user_id"] or ""
        t = targets["people"].get(uid) or targets["default"]
        p["target"] = t if (t["joined"] or t["paid"]) else None
        c = counts.get(uid, Counter())
        p["month"] = {"joined": c["joined"], "paid": c["paid"]}
    return result


# ── helpers for the waiting list ───────────────────────────────────────────────────────────────────────────────
def _open_task_guests(db: Session, customer_ids: list[str]) -> set[str]:
    out: set[str] = set()
    for part in insights._chunks(sorted(set(c for c in customer_ids if c))):
        out |= {cid for (cid,) in db.query(models.Task.customer_id).filter(
            models.Task.customer_id.in_(part), models.Task.status == "pending").distinct()}
    return out


def _untyped_count(db: Session, me: models.User, items: list[dict]) -> int:
    """Suggested guests with a profile program WITHOUT a type after the suggestion: they cannot be matched."""
    from .routers.guests import scope_program_entries

    if not items:
        return 0
    first: dict[str, datetime] = {}
    for i in items:
        d = _day(i["at"])
        first[i["customer_id"]] = min(first.get(i["customer_id"], d), d)
    gpe = models.GuestProgramEntry
    found: set[str] = set()
    for part in insights._chunks(sorted(first)):
        q = scope_program_entries(db, me, db.query(gpe).filter(gpe.customer_id.in_(part), gpe.program_type == ""))
        for cid, when, created in q.with_entities(gpe.customer_id, gpe.program_date, gpe.created_at).all():
            at = max(d for d in (_naive(when), _naive(created), datetime.min) if d is not None)
            if at >= first[cid]:
                found.add(cid)
    return len(found)


# ── one click: follow-ups for the waiting guests ───────────────────────────────────────────────────────────────
MAX_FOLLOWUPS = 200


def create_followups(db: Session, me: models.User, items: list[dict], when: datetime, note: str) -> dict:
    """One follow-up (+ its to-do) per guest, for the communicator who made the suggestion (or the asker).
    Only guests in the asker's scope; another person needs tasks.view_all; a guest who already has an open
    follow-up for that person is skipped. Nothing is sent to guests."""
    from .routers.guests import _validate_followup_assignee
    from .routers.notifications import notify
    from .routers.tasks import _validate_assignment_capacity

    if not items:
        return {"created": 0, "skipped": 0}
    if len(items) > MAX_FOLLOWUPS:
        raise ValueError(f"একসাথে সর্বোচ্চ {MAX_FOLLOWUPS} জন")
    allowed = insights.team_ids(db, me)
    plan: dict[str, list[str]] = defaultdict(list)
    for it in items:
        cid = str(it.get("customer_id") or "")
        who = str(it.get("assigned_to") or "") or me.id
        if not cid:
            continue
        if who != me.id:
            if not permissions.sees_all_tasks(db, me) and not insights.scope_kind(db, me) == "all":
                raise PermissionError("অন্যকে ফলোআপ দিতে “সবার করণীয় দেখা” অনুমতি লাগে")
            if allowed is not None and who not in allowed:
                raise PermissionError("এই ব্যক্তিকে ফলোআপ দেওয়ার অনুমতি আপনার নেই")
        if cid not in plan[who]:
            plan[who].append(cid)
    visible = set()
    all_ids = sorted({c for ids in plan.values() for c in ids})
    for part in insights._chunks(all_ids):
        visible |= {c.id for c in insights.customers_q(db, me).filter(models.Customer.id.in_(part))}
    created = skipped = 0
    note = (note or "").strip()[:500] or "অগ্রগতি: পরামর্শের পর এখনো যোগ দেননি — আবার ফলোআপ"
    group_id = permissions.actor_group_id(db, me)
    for who, cids in plan.items():
        _validate_followup_assignee(db, who)
        busy = {cid for (cid,) in db.query(models.Task.customer_id).filter(
            models.Task.customer_id.in_(cids or ["-"]), models.Task.assigned_to == who, models.Task.status == "pending")}
        todo = [c for c in cids if c in visible and c not in busy]
        skipped += len(cids) - len(todo)
        if not todo:
            continue
        _validate_assignment_capacity(db, who, additional=len(todo))
        for c in db.query(models.Customer).filter(models.Customer.id.in_(todo)).all():
            item = models.CustomerFollowUp(customer_id=c.id, assigned_to=who, created_by=me.id, scheduled_at=when,
                                           note=note, result="", stage=c.stage or "")
            db.add(item)
            db.flush()
            task = models.Task(group_id=group_id, title=f"Follow-up — {c.full_name or 'Client'}", description=note,
                               assigned_to=who, assigned_at=bd_now(), created_by=me.id, customer_id=c.id,
                               followup_id=item.id, due_date=when, stage=c.stage or "", status="pending")
            db.add(task)
            db.flush()
            task.root_task_id = task.id
            c.followup_active = True
            c.next_following_date = when
            created += 1
        if who != me.id:
            notify(db, who, f"অগ্রগতি থেকে {len(todo)}টি ফলোআপ এসাইন হয়েছে (পরামর্শের পর যোগ দেননি)", "task_assigned",
                   "/admin/followups")
    db.commit()
    return {"created": created, "skipped": skipped}


# ── lead score / next step: an open suggestion ─────────────────────────────────────────────────────────────────
def open_suggestions(db: Session, customer_ids: list[str], days: int = 90) -> dict[str, list[dict]]:
    """customer_id → suggestions of the last `days` days not joined yet and not dropped (newest first).
    The callers already scoped the guests; this only reads their own follow-ups and programs."""
    ids = sorted(set(c for c in customer_ids if c))
    if not ids:
        return {}
    since = _naive(bd_now()) - timedelta(days=days)
    drop = insights._drop_stage()
    found: dict[tuple, dict] = {}
    for part in insights._chunks(ids):
        for cid, at, stage, extra in (db.query(models.Task.customer_id, models.Task.completed_at, models.Task.stage,
                                               models.Task.followup_extra_data)
                                      .filter(models.Task.customer_id.in_(part), models.Task.status == "completed",
                                              models.Task.completed_at >= since).all()):
            suggestion = _value(extra, SUGGESTION_KEY)
            if not suggestion:
                continue
            key = (cid, suggestion.casefold())
            at = _naive(at)
            item = found.setdefault(key, {"customer_id": cid, "suggestion": suggestion, "type": key[1], "at": at,
                                          "dropped": False})
            item["at"] = min(item["at"], at)
            item["dropped"] = item["dropped"] or (stage or "") == drop
    programs = _programs_of(db, None, ids)
    out: dict[str, list[dict]] = defaultdict(list)
    for item in found.values():
        if item["dropped"] or _outcome(item, programs.get(item["customer_id"], []))["joined"]:
            continue
        out[item["customer_id"]].append(item)
    for cid in out:
        out[cid].sort(key=lambda i: i["at"], reverse=True)
    return out


# ── the smart hint in the follow-up form ───────────────────────────────────────────────────────────────────────
HINT_DAYS = 365
HINT_MIN = 3


def hint(db: Session, me: models.User, problem: str) -> dict:
    """“Guests with this problem joined X most often (65%, 13/20)” — counted over the last year in the asker's
    group (a communicator sees their groups' numbers: counts only, no names)."""
    problem = " ".join(str(problem or "").split())[:followup_options.MAX_LEN]
    if not problem:
        return {"problem": "", "items": [], "text": ""}
    now = _naive(bd_now())
    base = db.query(models.Task)
    kind = insights.scope_kind(db, me)
    if kind != "all":
        groups = [g for (g,) in db.query(models.GroupMember.group_id).filter(models.GroupMember.user_id == me.id)]
        members = {u for (u,) in db.query(models.GroupMember.user_id).filter(models.GroupMember.group_id.in_(groups or ["-"]))}
        members.add(me.id)
        base = base.filter(or_(models.Task.completed_by.in_(sorted(members)), models.Task.assigned_to.in_(sorted(members))))
    rows = (base.filter(models.Task.status == "completed", models.Task.completed_at >= now - timedelta(days=HINT_DAYS),
                        models.Task.customer_id.is_not(None))
            .with_entities(models.Task.customer_id, models.Task.completed_at, models.Task.followup_extra_data)
            .limit(200_000).all())
    key = problem.casefold()
    first: dict[tuple, dict] = {}
    for cid, at, extra in rows:
        if _value(extra, PROBLEM_KEY).casefold() != key:
            continue
        suggestion = _value(extra, SUGGESTION_KEY)
        if not suggestion:
            continue
        k = (cid, suggestion.casefold())
        at = _naive(at)
        if k not in first or at < first[k]["at"]:
            first[k] = {"customer_id": cid, "suggestion": suggestion, "type": k[1], "at": at}
    programs = _programs_of(db, None, [i["customer_id"] for i in first.values()])
    stats: dict[str, Counter] = defaultdict(Counter)
    labels: dict[str, str] = {}
    for item in first.values():
        labels.setdefault(item["type"], item["suggestion"])
        stats[item["type"]]["suggested"] += 1
        stats[item["type"]]["joined"] += int(_outcome(item, programs.get(item["customer_id"], []))["joined"])
    for value in followup_options.get(db)["suggestion"]:
        if value.casefold() in labels:
            labels[value.casefold()] = value
    items = sorted(({"suggestion": labels[t], "suggested": c["suggested"], "joined": c["joined"],
                     "rate": insights._pct(c["joined"], c["suggested"])}
                    for t, c in stats.items() if c["suggested"] >= HINT_MIN and c["joined"]),
                   key=lambda r: (-(r["rate"] or 0), -r["joined"]))[:3]
    text = ""
    if items:
        text = "এই সমস্যার অতিথিরা বেশি যোগ দিয়েছেন: " + ", ".join(
            f"{r['suggestion']} ({r['rate']}%, {r['joined']}/{r['suggested']})" for r in items)
    return {"problem": problem, "items": items, "text": text}


# ── the guest's journey (guest profile) ────────────────────────────────────────────────────────────────────────
def journey(db: Session, me: models.User, customer_id: str) -> Optional[dict]:
    """সমস্যা → পরামর্শ → রেজিস্ট্রেশন / যোগ → উপস্থিত → ফি → পরের সেশন, in this person's scope."""
    from .routers.guests import scope_program_entries

    if not permissions.customer_visible(db, me, customer_id):
        return None
    names: dict[str, str] = {}
    events: list[dict] = []
    tasks = (insights.tasks_q(db, me).filter(models.Task.customer_id == customer_id, models.Task.status == "completed")
             .order_by(models.Task.completed_at.asc()).limit(300).all())
    names = insights._names(db, [t.completed_by or t.assigned_to for t in tasks])
    suggestions: dict[str, dict] = {}
    last_problem = ""
    for t in tasks:
        suggestion, problem = _value(t.followup_extra_data, SUGGESTION_KEY), _value(t.followup_extra_data, PROBLEM_KEY)
        if not (suggestion or problem):
            continue
        at = _naive(t.completed_at)
        last_problem = problem or last_problem
        events.append({"kind": "followup", "at": at.isoformat() if at else None, "problem": problem,
                       "suggestion": suggestion, "stage": t.stage or "",
                       "by": names.get(t.completed_by or t.assigned_to, "—")})
        if suggestion:
            k = suggestion.casefold()
            s = suggestions.setdefault(k, {"type": k, "suggestion": suggestion, "at": at, "dropped": False})
            s["at"] = min(s["at"], at) if s["at"] and at else (s["at"] or at)
            s["dropped"] = s["dropped"] or (t.stage or "") == insights._drop_stage()
    gpe = models.GuestProgramEntry
    for e in scope_program_entries(db, me, db.query(gpe).filter(gpe.customer_id == customer_id)).all():
        at = _naive(e.program_date or e.created_at)
        events.append({"kind": "program", "at": at.isoformat() if at else None, "name": e.program_name or e.program_type,
                       "type": e.program_type, "attended": bool(e.attended), "fee": e.fee, "paid": bool(e.fee and e.fee > 0),
                       "session_no": e.session_no})
    for r in insights.registrations_q(db, me).filter(models.Registration.customer_id == customer_id).all():
        if r.status == "cancelled":
            continue
        paid = db.query(models.Payment.id).filter(models.Payment.registration_id == r.id,
                                                  models.Payment.status == "success").first() is not None
        project = r.project
        paid = paid or bool(project and project.enable_payment and project.payment_amount and r.complete is not False)
        at = _naive(r.created_at)
        events.append({"kind": "registration", "at": at.isoformat() if at else None,
                       "name": project.name if project else "", "type": "", "attended": bool(r.attended),
                       "fee": int(project.payment_amount) if paid and project and project.payment_amount else None,
                       "paid": paid, "session_no": None})
    events.sort(key=lambda e: e["at"] or "")
    programs = _programs_of(db, me, [customer_id]).get(customer_id, [])
    settings = get_settings(db)
    session_types = {t.casefold() for t in settings["session_types"]}
    summary = []
    for s in sorted(suggestions.values(), key=lambda s: s["at"] or datetime.min, reverse=True):
        o = _outcome(s, programs)
        nxt = None
        if s["type"] in session_types and o["joined"] and not s["dropped"]:
            nxt = f"পরের সেশন: S{o['sessions'] + 1}"
        status = ("ড্রপ" if s["dropped"] else "ফি দিয়েছেন" if o["paid"] else "উপস্থিত" if o["attended"]
                  else "যোগ দিয়েছেন" if o["joined"] else "এখনো যোগ দেননি")
        summary.append({"suggestion": s["suggestion"], "suggested_on": s["at"].date().isoformat() if s["at"] else None,
                        "joined": o["joined"], "attended": o["attended"], "paid": o["paid"], "fee": o["fee"],
                        "sessions": o["sessions"], "dropped": s["dropped"], "status": status, "next": nxt})
    latest = summary[0] if summary else None
    steps = [
        {"key": "problem", "label": "সমস্যা", "done": bool(last_problem), "value": last_problem},
        {"key": "suggestion", "label": "পরামর্শ", "done": bool(latest), "value": latest["suggestion"] if latest else ""},
        {"key": "joined", "label": "যোগ / রেজিস্ট্রেশন", "done": bool(latest and latest["joined"]), "value": ""},
        {"key": "attended", "label": "উপস্থিত", "done": bool(latest and latest["attended"]), "value": ""},
        {"key": "paid", "label": "ফি", "done": bool(latest and latest["paid"]),
         "value": _taka(latest["fee"]) if latest and latest["fee"] else ""},
    ]
    if latest and latest["next"]:
        steps.append({"key": "next", "label": "পরের সেশন", "done": False, "value": f"S{latest['sessions'] + 1}"})
    return {"steps": steps, "suggestions": summary, "events": events[-60:]}


# ── daily reminders (job) ──────────────────────────────────────────────────────────────────────────────────────
def _due_lists(db: Session, settings: dict) -> dict[str, Counter]:
    """communicator → {"waiting": n, "sessions": m} (every group; the job tells each person about their own)."""
    now = _naive(bd_now())
    out: dict[str, Counter] = defaultdict(Counter)
    wait = settings["wait_days"]
    rows = (db.query(models.Task.customer_id, models.Task.assigned_to, models.Task.completed_by,
                     models.Task.completed_at, models.Task.stage, models.Task.followup_extra_data)
            .filter(models.Task.status == "completed", models.Task.customer_id.is_not(None),
                    models.Task.completed_at >= now - timedelta(days=60)).limit(200_000).all())
    drop = insights._drop_stage()
    first: dict[tuple, dict] = {}
    for cid, assignee, done_by, at, stage, extra in rows:
        suggestion = _value(extra, SUGGESTION_KEY)
        if not suggestion:
            continue
        who = done_by or assignee
        if not who:
            continue
        key = (who, cid, suggestion.casefold())
        at = _naive(at)
        item = first.setdefault(key, {"who": who, "customer_id": cid, "type": key[2], "at": at, "dropped": False})
        item["at"] = min(item["at"], at)
        item["dropped"] = item["dropped"] or (stage or "") == drop
    cids = sorted({i["customer_id"] for i in first.values()})
    programs = _programs_of(db, None, cids)
    busy = _open_task_guests(db, cids)
    for item in first.values():
        if item["dropped"] or item["customer_id"] in busy or item["at"] > now - timedelta(days=wait):
            continue
        if not _outcome(item, programs.get(item["customer_id"], []))["joined"]:
            out[item["who"]]["waiting"] += 1
    # next session due: the latest attended session of a session type is older than the gap, no open follow-up
    types = {t.casefold() for t in settings["session_types"]}
    if types:
        gpe = models.GuestProgramEntry
        latest: dict[tuple, tuple] = {}
        for cid, ptype, when, created, attended, by in (
                db.query(gpe.customer_id, gpe.program_type, gpe.program_date, gpe.created_at, gpe.attended, gpe.created_by)
                .filter(gpe.program_type != "", func.lower(gpe.program_type).in_(sorted(types))).all()):
            at = _naive(when or created)
            key = (cid, ptype.casefold())
            if key not in latest or (at or datetime.min) > (latest[key][0] or datetime.min):
                latest[key] = (at, bool(attended), by)
        due = [(cid, by) for (cid, _t), (at, attended, by) in latest.items()
               if attended and at and at <= now - timedelta(days=settings["session_gap_days"])
               and at >= now - timedelta(days=90)]
        busy = _open_task_guests(db, [cid for cid, _ in due])
        owners = {}
        for cid, assignee in (db.query(models.Task.customer_id, models.Task.assigned_to)
                              .filter(models.Task.customer_id.in_([c for c, _ in due] or ["-"]),
                                      models.Task.assigned_to.is_not(None))
                              .order_by(models.Task.created_at.asc()).all()):
            owners[cid] = assignee  # the newest assignee wins
        for cid, by in due:
            who = owners.get(cid) or by
            if who and cid not in busy:
                out[who]["sessions"] += 1
    return out


def _nps_due(db: Session, done: list[str]) -> list[models.Project]:
    now = bd_now()
    projects = (db.query(models.Project).filter(models.Project.event_date.is_not(None),
                                                models.Project.event_date <= now,
                                                models.Project.event_date >= now - timedelta(days=7)).all())
    out = []
    for p in projects:
        if p.id in done:
            continue
        attended = db.query(models.Registration.id).filter(models.Registration.project_id == p.id,
                                                           models.Registration.attended.is_(True)).first()
        links = db.query(models.ProgramFeedback.id).filter(models.ProgramFeedback.project_id == p.id).first()
        if attended and not links:
            out.append(p)
    return out


@job_lock.single(job_lock.GUEST_PROGRESS)
def run_reminder_job() -> None:
    """Every 30 min: once a day after the set hour — (1) each communicator: guests still not in the suggested
    program after N days + next sessions due (one bell, nothing to guests); (2) a program that ended in the last
    7 days with attended guests and no feedback links → Super Admins + that group's admins, once per program."""
    import logging

    from .activity_journal import admin_groups
    from .database import SessionLocal
    from .routers.notifications import notify

    log = logging.getLogger(__name__)
    db = SessionLocal()
    try:
        s = get_settings(db)
        now = bd_now()
        if not (s["reminders"] or s["nps_reminder"]) or now.hour < s["remind_hour"]:
            return
        day = now.date().isoformat()
        if insights._read_json(db, REMIND_MARK_KEY, "") == day:
            return
        insights._write_json(db, REMIND_MARK_KEY, day)
        db.commit()  # marked first: two workers never send it twice
        url = "/admin/settings?open=insights&tab=progress"
        if s["reminders"]:
            active = {u for (u,) in db.query(models.User.id).filter(models.User.is_active.is_(True))}
            for who, c in _due_lists(db, s).items():
                if who not in active:
                    continue
                parts = []
                if c["waiting"]:
                    parts.append(f"{c['waiting']} জন অতিথি পরামর্শের {s['wait_days']}+ দিন পরেও প্রোগ্রামে যোগ দেননি")
                if c["sessions"]:
                    parts.append(f"{c['sessions']} জনের পরের সেশন বাকি")
                if parts:
                    notify(db, who, "📌 অগ্রগতি: " + "; ".join(parts) + " — ফলোআপ দিন", "guest_progress", url)
        if s["nps_reminder"]:
            done = insights._read_json(db, NPS_MARK_KEY, [])
            done = done if isinstance(done, list) else []
            due = _nps_due(db, done)
            if due:
                people = db.query(models.User).filter(models.User.is_active.is_(True)).all()
                for p in due:
                    for u in people:
                        if u.is_super_admin or (p.group_id and p.group_id in admin_groups(db, u)):
                            notify(db, u.id, f"⭐ “{p.name}” শেষ হয়েছে — উপস্থিতদের মতামতের (NPS) লিংক তৈরি করে পাঠান",
                                   "guest_progress", "/admin/settings?open=insights&tab=feedback")
                    done.append(p.id)
                insights._write_json(db, NPS_MARK_KEY, done[-500:])
        db.commit()
    except Exception:  # pragma: no cover
        db.rollback()
        log.exception("guest progress reminder job failed")
    finally:
        db.close()
