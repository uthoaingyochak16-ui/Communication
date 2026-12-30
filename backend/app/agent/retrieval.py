"""Grounded retrieval for the AI assistant (RAG).

The database — not the language model — produces every fact the user sees:

1. `plan()` reads the question: which data (events, guests, tasks, registrations,
   communicators, reports), which filters (status, stage, search words, phone
   numbers) and whether it is a "how many" question.
2. `retrieve()` runs permission-filtered queries and returns ready TABLE blocks
   plus an exact one-line answer (`summary`) built from the rows.
3. The LLM only gets these rows (as JSON) and must answer from them; its reply is
   then checked by `unsupported_numbers()` — if it mentions a number that is not
   in the data, the reply is replaced by the exact summary.

Everything the user may not see is simply never queried.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import models, permissions

MAX_ROWS = 50
BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

ENTITY_WORDS: dict[str, tuple[str, ...]] = {
    "events": ("event", "events", "ইভেন্ট", "প্রোগ্রাম", "program", "অনুষ্ঠান", "প্রজেক্ট", "project"),
    "guests": ("guest", "guests", "গেস্ট", "অতিথি", "customer", "lead", "leads", "লিড", "গ্রাহক"),
    "tasks": ("task", "tasks", "টাস্ক", "কাজ", "follow", "ফলোআপ", "ফলো-আপ", "followup"),
    "registrations": ("registration", "registrations", "রেজিস্ট্রেশন", "নিবন্ধন", "রেজিস্টার"),
    "communicators": ("communicator", "communicators", "কমিউনিকেটর", "staff", "স্টাফ", "executive", "কর্মী"),
    "reports": ("report", "reports", "রিপোর্ট", "প্রতিবেদন"),
}
ENTITY_WORDS["payments"] = ("payment", "payments", "paid", "pay", "পেমেন্ট", "পেইড", "টাকা", "taka", "fee", "ফি",
                            "sslcommerz", "bkash", "বিকাশ", "collection", "কালেকশন", "unpaid", "আনপেইড")
COUNT_WORDS = ("কতজন", "কত জন", "কয়জন", "কয়টি", "কয়টা", "কতটি", "কতগুলো", "কত", "how many", "count", "number of", "মোট", "total",
               "koto", "kotojon", "koto jon", "koyta", "koyjon", "kotogula", "koyti", "moto", "mot")
PENDING_WORDS = ("pending", "পেন্ডিং", "বাকি", "অসম্পূর্ণ", "open", "baki", "baaki")
COMPLETED_WORDS = ("completed", "complete", "done", "সম্পন্ন", "শেষ", "কমপ্লিট", "sesh", "shesh")
TODAY_WORDS = ("আজ", "আজকে", "আজকের", "today", "aj", "ajke", "aajke", "ajker", "aaj")
EVENT_DETAIL_WORDS = ("কবে", "তারিখ", "date", "kobe", "কোথায়", "কোথায়", "kothay", "place", "venue", "স্থান", "ঠিকানা", "জায়গা",
                      "time", "সময়", "সময়", "somoy", "fee", "ফি", "link", "লিংক", "লিঙ্ক", "seat", "সিট", "limit", "কত টাকা", "koto taka")
MINE_WORDS = ("আমার", "আমাকে", "amar", "amake", "my", "mine", "নিজের", "nijer")
DEICTIC_WORDS = ("এই", "ওই", "সেই", "ei", "oi", "sei", "this", "that", "same", "ওটা", "এটা", "eta", "ota")
GREETING_WORDS = ("hi", "hello", "hey", "hlw", "হাই", "হ্যালো", "হেলো", "salam", "assalamualaikum", "আসসালামু আলাইকুম",
                  "আসসালামুয়ালাইকুম", "কেমন আছ", "kemon acho", "kemon achen", "thanks", "thank you", "ধন্যবাদ", "dhonnobad",
                  "good morning", "শুভ সকাল", "ok", "okay", "ঠিক আছে", "accha", "আচ্ছা")
PUBLISHED_WORDS = ("published", "running", "active", "চালু", "পাবলিশ", "চলমান", "সক্রিয়")
UNPUBLISHED_WORDS = ("unpublished", "paused", "inactive", "বন্ধ", "আনপাবলিশ", "স্থগিত", "নিষ্ক্রিয়")
STAGES = ("Interested", "Dropped", "Counselling", "Associate", "Course Acc", "Potential Batch", "QG", "Quantier",
          "QPM", "Ardentiar", "Organier", "Foreigner")
STOP = set(
    """
    guest guests customer customers client lead leads communicator communicators executive executives user users staff
    event events project projects program programs task tasks todo report reports daily registration registrations reg
    all list show get find who what which how many total count active status published unpublished running paused pending
    completed complete done give tell please me my are is the a an in on at yes no not with from to for of and or by about
    এর এ কি কী কে কারা কোন কোনো কয়টি কয়টা কতজন কত মোট সব সকল দেখাও দেখান বলো বলুন জানাও তালিকা লিস্ট আছে নেই আমার আমাদের
    গেস্ট অতিথি ইভেন্ট প্রোগ্রাম টাস্ক কাজ রিপোর্ট রেজিস্ট্রেশন কমিউনিকেটর স্টাফ চালু বন্ধ পেন্ডিং বাকি সম্পন্ন শেষ হয়েছে
    করা করেছে করুন দিন দাও এবং বা ও থেকে জন্য সাথে নিয়ে নাম ফোন মোবাইল কতগুলো কয়জন কতটি
    নামের নামে নামটা নম্বরের নম্বর নাম্বার এর তে টি টা গুলো গুলি কেউ কাউকে কার কাদের named name number phone mobile there any
    er der e ke te re koto kotojon koyta koyjon jon ta ti gula guli kon ki kar kara ache achhe ase ase? hoyeche hoise koreche korse korche
    dao den dekhao dekhan bolo bolen list amar amader ei oi sei eta ota kobe kothay date time somoy niye jao kivabe kibhabe sob shob
    moddhe beshi kom sobcheye sobche please plz pls ekta ekhon akhon aj ajke ajker aaj today now baki sesh shesh
    payment payments paid pay taka fee sslcommerz bkash unpaid collection পেমেন্ট পেইড টাকা ফি বিকাশ কালেকশন আনপেইড
    কবে তারিখ কোথায় কোথায় সময় সময় স্থান ঠিকানা জায়গা লিংক লিঙ্ক সিট আজ আজকে আজকের এখন কতো সবচেয়ে বেশি কম মধ্যে
    হবে হচ্ছে হলো হয়েছে হয়েছে পেয়েছে করেছেন দিয়েছে পাঠাও চাই চাচ্ছি জানতে দরকার
    """.split()
)

_BN_SUFFIXES = ("গুলোর", "গুলো", "গুলি", "দের", "েরা", "য়ের", "য়ের", "এর", "ের", "কে", "তে", "টি", "টা", "রা", "র", "ে")


def _base(word: str) -> str:
    """event-এর → event, ইভেন্টের → ইভেন্ট, guest-der → guest (search words only)."""
    w = word.strip("-")
    if "-" in w:
        w = w.split("-")[0]
    if re.search(r"[\u0980-\u09FF]", w):
        for suf in _BN_SUFFIXES:
            if w.endswith(suf) and len(w) - len(suf) >= 2:
                return w[: -len(suf)]
    return w


@dataclass
class Plan:
    entities: list[str] = field(default_factory=list)
    terms: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)
    count: bool = False
    task_status: Optional[str] = None
    published: Optional[bool] = None
    stage: Optional[str] = None
    today: bool = False
    mine: bool = False
    greeting: bool = False
    event_detail: bool = False
    asks_detail: bool = False   # "কবে / কোথায় / fee" — about an event, even if its name was not found
    event: Any = None          # the event the question is about (models.Project)
    event_from_history: bool = False


def _has(text: str, words: tuple[str, ...]) -> bool:
    for w in words:
        if re.fullmatch(r"[a-z\- ]+", w):
            if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", text):
                return True
        elif w in text:
            return True
    return False


def _event_mentioned(text: str, projects) -> Any:
    found = []
    for p in projects:
        for name in (p.name, f"{p.title_part1 or ''} {p.title_part2 or ''}".strip()):
            n = (name or "").strip().lower()
            if n and re.search(rf"(?<![\w]){re.escape(n)}(?![\w])", text):
                found.append((len(n), p))
    found.sort(key=lambda x: -x[0])
    return found[0][1] if found else None


def is_greeting(message: str) -> bool:
    """Small talk only ("hi", "ধন্যবাদ") — nothing to look up."""
    text = re.sub(r"[?!,.:;।😊🙂👋]", " ", (message or "").lower()).strip()
    if not text or len(text) > 40:
        return False
    rest = text
    for w in sorted(GREETING_WORDS, key=len, reverse=True):
        rest = re.sub(rf"(?<![\w]){re.escape(w)}(?![\w])", " ", rest)
    rest = re.sub(r"\b(ji|jee|bhai|vai|apu|sir|madam|ai|claude|assistant)\b", " ", rest)
    return not rest.strip()


def plan(message: str, db: Session | None = None, user: models.User | None = None, history=None) -> Plan:
    text = (message or "").translate(BN_DIGITS).lower()
    p = Plan()
    p.greeting = is_greeting(message)
    # the event the question is about — by name, or "ei event" / follow-up from the conversation
    if db is not None and user is not None:
        projects = permissions.scope_projects(db.query(models.Project), db, user).order_by(models.Project.created_at.desc()).limit(500).all()
        p.event = _event_mentioned(text, projects)
        if p.event is None and history:
            deictic = _has(text, DEICTIC_WORDS) or _has(text, EVENT_DETAIL_WORDS)
            if deictic:
                for turn in reversed(list(history)[-8:]):
                    role = turn.role if hasattr(turn, "role") else turn.get("role")
                    said = (turn.text if hasattr(turn, "text") else turn.get("text", "")) or ""
                    if role in ("user", "assistant"):
                        ev = _event_mentioned(said.translate(BN_DIGITS).lower(), projects)
                        if ev is not None:
                            p.event, p.event_from_history = ev, True
                            break
        if p.event is not None:
            for name in (p.event.name, f"{p.event.title_part1 or ''} {p.event.title_part2 or ''}".strip()):
                if name:
                    text = re.sub(re.escape(name.lower()), " ", text)
    p.entities = [e for e, words in ENTITY_WORDS.items() if _has(text, words)]
    p.count = _has(text, COUNT_WORDS)
    p.today = _has(text, TODAY_WORDS)
    p.asks_detail = _has(text, EVENT_DETAIL_WORDS)
    p.event_detail = p.event is not None and p.asks_detail
    if p.event is not None and not p.entities and history and len(text.split()) <= 5:
        # "আর Paid Workshop?" — same question as before, about another event
        for turn in reversed(list(history)[-8:]):
            role = turn.role if hasattr(turn, "role") else turn.get("role")
            said = (turn.text if hasattr(turn, "text") else turn.get("text", "")) or ""
            if role == "user" and said.strip():
                prev = plan(said)
                p.entities = [e for e in prev.entities if e != "events"] or prev.entities
                p.count, p.task_status = prev.count, prev.task_status
                break
    if p.event is not None and not p.entities:
        p.entities = ["events"]
    if _has(text, COMPLETED_WORDS):
        p.task_status = "completed"
    elif _has(text, PENDING_WORDS):
        p.task_status = "pending"
    if _has(text, UNPUBLISHED_WORDS):
        p.published = False
    elif _has(text, PUBLISHED_WORDS):
        p.published = True
    for stage in STAGES:
        if re.search(rf"(?<![a-z]){re.escape(stage.lower())}(?![a-z])", text):
            p.stage = stage
            break
    p.phones = [m for m in re.findall(r"\+?\d[\d\- ]{6,}\d", text)]
    p.phones = [re.sub(r"[^\d]", "", ph)[-10:] for ph in p.phones]
    clean = re.sub(r"[?!,.:;()\[\]{}\"'`~।]", " ", text)
    stage_words = {s.lower() for s in STAGES} | {w for s in STAGES for w in s.lower().split()}
    vocab = ({w for ws in ENTITY_WORDS.values() for w in ws} | set(COUNT_WORDS) | set(PENDING_WORDS) | set(COMPLETED_WORDS)
             | set(PUBLISHED_WORDS) | set(UNPUBLISHED_WORDS) | set(TODAY_WORDS) | set(EVENT_DETAIL_WORDS)
             | set(DEICTIC_WORDS) | set(MINE_WORDS) | STOP | stage_words)
    terms = []
    for raw in clean.split():
        raw = raw.strip()
        base = _base(raw)
        if len(base) < 2 or raw in vocab or base in vocab or base.isdigit():
            continue
        terms.append(base)
    p.terms = terms[:8]
    p.mine = _has(text, MINE_WORDS)
    return p


def _like_any(columns, terms: list[str]):
    return or_(*[col.ilike(f"%{t}%") for t in terms for col in columns])


def _fmt_dt(value) -> str:
    if not value:
        return ""
    try:
        return value.strftime("%Y-%m-%d")
    except AttributeError:
        return str(value)


def _table(title: str, columns: list[str], rows: list[list[Any]], total: int) -> dict:
    shown = len(rows)
    suffix = f" — {shown} / {total}" if total > shown else f" — {total}"
    return {"type": "table", "title": f"{title}{suffix}", "columns": columns, "rows": rows, "total": total, "editable": True}


class _AtLeast(int):
    """A capped count: behaves as an int, prints as "10000+"."""

    def __format__(self, spec):
        return f"{int(self):{spec}}+"

    def __str__(self):
        return f"{int(self)}+"


def _n(query) -> int:
    """Row count that never scans more than 10 001 rows (billion-row tables)."""
    from ..paging import capped_count

    n, capped = capped_count(query)
    return _AtLeast(n) if capped else n


def _is_admin(user: models.User) -> bool:
    return bool(user.is_super_admin or user.role == "admin")


# ── per-entity retrieval ──────────────────────────────────────────────────


def _event_details(db: Session, user, p: Plan) -> dict:
    ev = p.event
    fee = f"{ev.payment_amount} BDT" if ev.enable_payment and (ev.payment_amount or 0) > 0 else "Free"
    seats = f"{int(ev.registration_total or 0)}/{ev.max_registrations}" if ev.max_registrations else str(int(ev.registration_total or 0))
    rows = [
        ["Event", ev.name],
        ["Title", f"{ev.title_part1 or ''} {ev.title_part2 or ''}".strip()],
        ["Status", "চালু (Published)" if ev.published else "বন্ধ (Unpublished)"],
        ["Date", ev.display_date or _fmt_dt(ev.event_date) or "—"],
        ["Time", ev.display_time or (ev.event_date.strftime("%I:%M %p") if ev.event_date else "—")],
        ["Place", ev.place or "—"],
        ["Fee", fee],
        ["Registrations", seats],
        ["Registration link", f"/?{ev.slug or ev.id}"],
    ]
    return _table(f"Event — {ev.name}", ["Field", "Value"], rows, 1)


def _events(db: Session, user, p: Plan) -> dict:
    if p.event is not None:
        return _event_details(db, user, p)
    q = permissions.scope_projects(db.query(models.Project), db, user)
    if p.published is not None:
        q = q.filter(models.Project.published.is_(p.published))
    if p.terms:
        filtered = q.filter(_like_any([models.Project.name, models.Project.title_part1, models.Project.title_part2, models.Project.place], p.terms))
        if _n(filtered):
            q = filtered
    total = _n(q)
    rows = []
    for ev in q.order_by(models.Project.created_at.desc()).limit(MAX_ROWS).all():
        regs = int(ev.registration_total or 0)  # O(1) counter
        rows.append([
            ev.name,
            "চালু (Published)" if ev.published else "বন্ধ (Unpublished)",
            ev.display_date or _fmt_dt(ev.event_date),
            ev.place or "",
            f"{regs}/{ev.max_registrations}" if ev.max_registrations else str(regs),
            f"{ev.payment_amount} BDT" if ev.enable_payment and (ev.payment_amount or 0) > 0 else "Free",
        ])
    return _table("Events", ["Event", "Status", "Date", "Place", "Registrations", "Payment"], rows, total)


def _guest_scope(db: Session, user):
    from .. import permissions as _perms
    q = db.query(models.Customer)
    scope = _perms.customer_scope_clause(db, user)
    if scope is not None:  # never other groups' guests
        q = q.filter(scope)
    if not _is_admin(user):
        q = q.filter(models.Customer.id.in_(
            db.query(models.Task.customer_id).filter(models.Task.assigned_to == user.id, models.Task.customer_id.isnot(None))
        ))
    return q


def _guests(db: Session, user, p: Plan) -> dict:
    q = _guest_scope(db, user)
    if p.stage:
        q = q.filter(models.Customer.stage == p.stage)
    # index-friendly look-ups only (phone prefix, e-mail prefix, reg-ID exact,
    # name trigram) — safe on a billion-row guests table
    from ..routers.guests import customer_search_filter

    capped = _is_admin(user)  # a communicator's guest set is already small
    if p.phones:
        q = q.filter(or_(*[customer_search_filter(db, "0" + ph if len(ph) == 10 else ph, capped) for ph in p.phones]))
    elif p.terms:
        # a named guest that does not exist must answer "0", not "all guests"
        q = q.filter(or_(*[customer_search_filter(db, t, capped) for t in p.terms[:3]]))
    if p.event is not None:
        q = q.filter(models.Customer.id.in_(
            db.query(models.Registration.customer_id).filter(models.Registration.project_id == p.event.id)))
    total = _n(q)
    guests = q.order_by(models.Customer.updated_at.desc()).limit(MAX_ROWS).all()
    last: dict = {}
    if guests:
        for cid, name in (db.query(models.Task.customer_id, models.User.name)
                          .join(models.User, models.User.id == models.Task.assigned_to)
                          .filter(models.Task.customer_id.in_([g.id for g in guests]))
                          .order_by(models.Task.customer_id, models.Task.created_at.desc()).all()):
            last.setdefault(cid, name)
    rows = [[g.full_name or "", g.mobile or "", g.email or "", g.stage or "", g.profession or "", g.location or "",
             last.get(g.id, "")] for g in guests]
    return _table("Guest Profile", ["Name", "Mobile", "Email", "Stage", "Profession", "Location", "Communicator"], rows, total)


def _tasks(db: Session, user, p: Plan) -> dict:
    q = db.query(models.Task)
    if not _is_admin(user):
        q = q.filter(or_(models.Task.assigned_to == user.id, models.Task.created_by == user.id))
    hidden = permissions.hidden_project_ids_subquery(db, user)
    if hidden is not None:
        q = q.filter(or_(models.Task.project_id.is_(None), models.Task.project_id.not_in(hidden)))
    if p.task_status:
        q = q.filter(models.Task.status == p.task_status)
    if p.stage:
        q = q.filter(models.Task.stage == p.stage)
    if p.mine:
        q = q.filter(models.Task.assigned_to == user.id)  # "আমার task" — even for an admin
    if p.event is not None:
        q = q.filter(models.Task.project_id == p.event.id)
    if p.today:
        from datetime import datetime, timedelta
        start = datetime.now(models.BD_TZ).replace(tzinfo=None, hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        q = q.filter(or_(models.Task.due_date.between(start, end), models.Task.created_at.between(start, end)))
    if p.terms:
        title_match = _like_any([models.Task.title], p.terms[:3])
        # matches collected first (inside the user's own scope), capped, then sorted
        filtered = q.filter(models.Task.id.in_(q.with_entities(models.Task.id).filter(title_match).limit(20_001).scalar_subquery()))
        if _n(filtered):
            q = filtered
    total = _n(q)
    rows = [
        [t.id, t.title, t.status, t.stage or "", t.assignee.name if t.assignee else "Unassigned",
         t.customer.full_name if t.customer else "", _fmt_dt(t.created_at)]
        for t in q.order_by(models.Task.created_at.desc()).limit(MAX_ROWS).all()
    ]
    return _table("Tasks", ["#", "Title", "Status", "Stage", "Communicator", "Guest", "Created"], rows, total)


def _registrations(db: Session, user, p: Plan) -> dict:
    q = permissions.scope_projects(db.query(models.Registration).join(models.Project), db, user)
    if not _is_admin(user):
        q = q.join(models.Task, models.Task.registration_id == models.Registration.id).filter(models.Task.assigned_to == user.id)
    if p.event is not None:
        q = q.filter(models.Registration.project_id == p.event.id)
    if p.today:
        from datetime import datetime, timedelta
        start = datetime.now(models.BD_TZ).replace(tzinfo=None, hour=0, minute=0, second=0, microsecond=0)
        q = q.filter(models.Registration.created_at >= start, models.Registration.created_at < start + timedelta(days=1))
    if p.terms and p.event is None:
        reg_ids = [t.upper() for t in p.terms if re.fullmatch(r"qf-?[0-9a-z]{6,}", t)]
        name_terms = [t for t in p.terms if t.upper() not in reg_ids]
        conds = [models.Registration.reg_id.in_(reg_ids)] if reg_ids else []
        if name_terms:
            conds.append(_like_any([models.Project.name], name_terms))  # few events → cheap
        filtered = q.filter(or_(*conds)) if conds else q
        if _n(filtered):
            q = filtered
    total = _n(q)
    rows = []
    for r in q.order_by(models.Registration.created_at.desc()).limit(MAX_ROWS).all():
        data = r.data or {}
        rows.append([r.reg_id, r.project.name if r.project else "", r.customer.full_name if r.customer else str(data.get("full_name", "")),
                     str(data.get("mobile", "")) or (r.customer.mobile if r.customer else ""), _fmt_dt(r.created_at)])
    return _table("Registrations", ["Reg ID", "Event", "Name", "Mobile", "Date"], rows, total)


def _communicators(db: Session, user, p: Plan) -> dict:
    q = db.query(models.User).filter(models.User.is_active.is_(True), models.User.role.in_(["executive", "admin"]))
    if p.terms:
        filtered = q.filter(_like_any([models.User.name, models.User.username, models.User.designation], p.terms))
        if _n(filtered):
            q = filtered
    total = _n(q)
    from sqlalchemy import func

    people = q.order_by(models.User.name).limit(MAX_ROWS).all()
    counts: dict = {}
    if people:
        for uid, st, n in (db.query(models.Task.assigned_to, models.Task.status, func.count())
                           .filter(models.Task.assigned_to.in_([u.id for u in people]),
                                   models.Task.status.in_(["pending", "completed"]))
                           .group_by(models.Task.assigned_to, models.Task.status).all()):
            counts[(uid, st)] = n
    rows = [[u.name, u.designation or "", u.phone or "", counts.get((u.id, "pending"), 0), counts.get((u.id, "completed"), 0)]
            for u in people]
    rows.sort(key=lambda r: -int(r[3]))  # busiest first
    return _table("Communicators", ["Name", "Designation", "Phone", "Pending tasks", "Completed tasks"], rows, total)


def _reports(db: Session, user, p: Plan) -> dict:
    q = db.query(models.DailyReport)
    if not _is_admin(user):
        q = q.filter(models.DailyReport.executive_id == user.id)
    total = _n(q)
    rows = []
    for rep in q.order_by(models.DailyReport.created_at.desc()).limit(20).all():
        who = db.query(models.User).filter(models.User.id == rep.executive_id).first()
        rows.append([str(rep.report_date or ""), who.name if who else "", rep.purpose or "", rep.positives or "", rep.challenges or ""])
    return _table("Daily reports", ["Date", "Communicator", "Purpose", "Positives", "Challenges"], rows, total)


def _payments(db: Session, user, p: Plan) -> dict:
    """Per event: how many paid, how much collected, how many still unpaid."""
    from sqlalchemy import func

    q = permissions.scope_projects(db.query(models.Project), db, user)
    if p.event is not None:
        q = q.filter(models.Project.id == p.event.id)
    else:
        q = q.filter(models.Project.enable_payment.is_(True))
    events = q.order_by(models.Project.created_at.desc()).limit(MAX_ROWS).all()
    ids = [e.id for e in events]
    paid, amount, failed = {}, {}, {}
    if ids:
        for pid, n_regs, total in (db.query(models.Payment.project_id, func.count(func.distinct(models.Payment.registration_id)),
                                            func.coalesce(func.sum(models.Payment.amount), 0))
                                   .filter(models.Payment.project_id.in_(ids), models.Payment.status == "success")
                                   .group_by(models.Payment.project_id).all()):
            paid[pid], amount[pid] = int(n_regs), int(total or 0)
        for pid, n in (db.query(models.Payment.project_id, func.count())
                       .filter(models.Payment.project_id.in_(ids), models.Payment.status.in_(["failed", "cancelled"]))
                       .group_by(models.Payment.project_id).all()):
            failed[pid] = int(n)
    rows = []
    for e in events:
        regs = int(e.registration_total or 0)
        fee = int(e.payment_amount or 0) if e.enable_payment else 0
        rows.append([e.name, f"{fee} BDT" if fee else "Free", regs, paid.get(e.id, 0),
                     max(0, regs - paid.get(e.id, 0)) if fee else 0, amount.get(e.id, 0), failed.get(e.id, 0)])
    block = _table("Payments", ["Event", "Fee", "Registrations", "Paid (সফল)", "Unpaid (বাকি)", "Collected (BDT)", "Failed/Cancelled"],
                   rows, len(rows))
    block["paid_total"] = sum(paid.values())
    block["amount_total"] = sum(amount.values())
    return block


FETCHERS = {
    "payments": ("registrations", _payments),
    "events": ("events", _events),
    "guests": ("guests", _guests),
    "tasks": ("tasks", _tasks),
    "registrations": ("registrations", _registrations),
    "communicators": ("communicators", _communicators),
    "reports": ("reports", _reports),
}
LABELS_BN = {"payments": "পেমেন্ট", "events": "ইভেন্ট", "guests": "গেস্ট", "tasks": "টাস্ক", "registrations": "রেজিস্ট্রেশন",
             "communicators": "কমিউনিকেটর", "reports": "রিপোর্ট"}


def retrieve(db: Session, user: models.User, access: dict[str, bool], message: str, history=None,
             p: Plan | None = None) -> dict:
    """Returns {"blocks": [...tables], "summary": str, "plan": Plan, "denied": [entities]}."""
    p = p or plan(message, db, user, history)
    entities = list(p.entities)
    if "payments" in entities and "registrations" in entities:
        entities.remove("registrations")  # "payment করেছে কতজন" — the payments table answers it
    if not entities:
        # no subject word: "X কোথায় / কবে হবে?" is about an event; a phone number / a name is a guest
        if p.asks_detail and not p.phones:
            entities = ["events"]
        else:
            entities = ["guests"] if (p.phones or p.terms) else []
    blocks, denied, parts = [], [], []
    for entity in entities:
        access_key, fn = FETCHERS[entity]
        allowed = access.get(access_key, False) or (entity == "guests" and access.get("customers", False))
        if not allowed:
            denied.append(entity)
            continue
        block = fn(db, user, p)
        if block["total"] == 0 and entity not in p.entities:
            continue  # implicit guess found nothing — don't show an empty table
        blocks.append(block)
        qualifier = []
        if entity == "tasks" and p.task_status:
            qualifier.append("Pending" if p.task_status == "pending" else "Completed")
        if entity == "events" and p.published is not None:
            qualifier.append("চালু" if p.published else "বন্ধ")
        if p.stage and entity in ("guests", "tasks"):
            qualifier.append(p.stage)
        if entity == "payments":
            parts.append(f"পেমেন্ট সম্পন্ন: {block['paid_total']} জন, মোট আদায় {block['amount_total']} টাকা")
            continue
        if entity == "events" and p.event is not None:
            parts.append(f"ইভেন্ট: {p.event.name}")
            continue
        if p.today and entity in ("tasks", "registrations"):
            qualifier.insert(0, "আজকের")
        parts.append(f"{' '.join(qualifier) + ' ' if qualifier else ''}{LABELS_BN[entity]}: {block['total']}টি")
    summary = ("মোট — " + ", ".join(parts)) if parts else ""
    if summary and p.event is not None and not any(pt.startswith("ইভেন্ট:") for pt in parts):
        summary = f"{p.event.name} — " + summary
    if denied and not blocks:
        summary = "এই তথ্য দেখার অনুমতি আপনার নেই: " + ", ".join(LABELS_BN[d] for d in denied)
    elif not parts and entities:
        summary = "ডেটাবেজে এমন কোনো তথ্য পাওয়া যায়নি।"
    return {"blocks": blocks, "summary": summary, "plan": p, "denied": denied}


def blocks_as_context(blocks: list[dict]) -> str:
    lines = []
    for b in blocks:
        lines.append(f"### {b['title']} (total={b['total']})")
        lines.append(" | ".join(map(str, b["columns"])))
        for row in b["rows"]:
            lines.append(" | ".join("" if v is None else str(v) for v in row))
    return "\n".join(lines)


def unsupported_numbers(answer: str, evidence: str) -> list[str]:
    """Numbers (2+ digits) in the answer that appear nowhere in the evidence."""
    ans = (answer or "").translate(BN_DIGITS)
    ev = (evidence or "").translate(BN_DIGITS)
    ev_numbers = set(re.findall(r"\d+", ev))
    bad = []
    for num in re.findall(r"\d{2,}", ans):
        if num not in ev_numbers and num.lstrip("0") not in ev_numbers:
            bad.append(num)
    return bad


def _numbers(text: str) -> list[str]:
    return re.findall(r"\d+", (text or "").translate(BN_DIGITS).replace(",", ""))


def guard_answer(answer: str, evidence: str, question: str = "", history=None, summary: str = "") -> tuple[str, bool]:
    """Keeps the model honest WITHOUT throwing its whole answer away.

    Numbers (2+ digits) are allowed when they come from the data, the question,
    the conversation, today's date, or a simple sum / difference / percentage of
    two data numbers. Only the sentences that carry an invented number are
    removed; if that guts the answer, the exact database summary is returned
    instead. (Before, ANY stray number — a year, "30 দিন" from the question —
    replaced the whole reply with a summary of something else.)"""
    from datetime import datetime

    ev = [int(n) for n in _numbers(evidence)[:400] if len(n) < 12]
    ok = {str(n) for n in ev}
    ok |= set(_numbers(question))
    for turn in list(history or [])[-8:]:
        said = (turn.text if hasattr(turn, "text") else turn.get("text", "")) or ""
        ok |= set(_numbers(said))
    now = models.bd_now()
    ok |= {str(now.year), str(now.year + 1), str(now.year - 1), f"{now.month:02d}", f"{now.day:02d}"}
    small = sorted({n for n in ev if 0 < n < 100000})[:60]
    for i, a in enumerate(small):
        for b in small[i:]:
            ok |= {str(a + b), str(abs(a - b))}
            if b:
                ok.add(str(round(a * 100 / b)))
            if a:
                ok.add(str(round(b * 100 / a)))

    def bad_in(part: str) -> bool:
        return any(len(n) >= 2 and n not in ok and n.lstrip("0") not in ok for n in _numbers(part))

    parts = re.split(r"(?<=[।.!?\n])", answer or "")
    kept = [pt for pt in parts if not bad_in(pt)]
    if len(kept) == len(parts):
        return answer, False
    removed = len(parts) - len(kept)
    rest = "".join(kept).strip()
    if not rest or removed * 2 > len([pt for pt in parts if pt.strip()]) or len(rest) < 6:
        return (summary or "ডেটাবেজ থেকে হিসাব করা তথ্য নিচের table-এ দেখানো হলো।"), True
    if summary and summary not in rest:
        rest += "\n\n" + summary
    return rest, True
