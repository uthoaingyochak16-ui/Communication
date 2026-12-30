"""The AI agent's tools on the foundation database: what it may READ and WRITE for a guest, and how.

The model never touches the database. It returns an `action` ({"tool", "fields"}) in its JSON; this module
  1. checks the tool and every field against an allow-list (anything else is refused and logged "denied"),
  2. fills what the guest's own profile already holds, normalizes (phone, name, date, district, e-mail),
  3. asks for whatever is still missing or invalid — never guesses,
  4. checks for duplicates,
  5. shows the guest a summary and waits for "হ্যাঁ / yes" (ai_pending_actions),
  6. saves exactly once (idempotency key: a repeated "yes", a retry or a double click returns the same record),
  7. writes an ai_write_audit row for every attempt (ok | duplicate | rejected | denied | needs_input).

Identity: a guest only ever reaches records made in THIS conversation. Records from the same person's other chats
(another platform) are reachable only with their reference number (registration id / ticket no.), because a
phone number typed in chat proves nothing.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import secrets
from datetime import date, datetime, timedelta
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import contact_keys, models
from .models import bd_now

PENDING_MINUTES = 30

# tool -> the table it writes and the ONLY fields the model may send
TOOLS: dict[str, dict[str, Any]] = {
    "register": {"table": "registrations", "fields": {"project_id", "name", "phone", "email", "district", "age"}},
    "cancel_registration": {"table": "registrations", "fields": {"reg_id", "reason"}},
    "update_my_details": {"table": "social_guests", "fields": {"name", "phone", "email", "district"}},
    "create_request": {"table": "guest_requests", "fields": {
        "kind", "category", "subject", "details", "branch", "preferred_date", "preferred_time", "amount_bdt",
        "purpose", "rating", "project_id", "name", "phone"}},
}
KINDS = ("appointment", "service", "complaint", "donation_inquiry", "feedback", "callback")
REQUIRED_BY_KIND = {
    "appointment": ["branch", "preferred_date", "subject", "name", "phone"],
    "service": ["subject", "details", "name", "phone"],
    "complaint": ["details", "name", "phone"],
    "donation_inquiry": ["purpose", "name", "phone"],
    "feedback": ["details"],
    "callback": ["name", "phone"],
}
COMPLAINT_CATEGORIES = ("fee", "staff", "schedule", "service", "venue", "website", "other")
REF_PREFIX = {"appointment": "APT", "service": "SRV", "complaint": "CMP", "donation_inquiry": "DON",
              "feedback": "FDB", "callback": "CLB"}
# card / bank / mobile-wallet numbers are never stored, whatever the guest types
_PAYMENT_LIKE = re.compile(r"\b(?:\d[ -]?){12,19}\b|\b(?:bkash|bikash|nagad|rocket|বিকাশ|নগদ|রকেট)\b.{0,20}\b01\d{9}\b", re.I)

FIELD_BN = {"project_id": "কোন প্রোগ্রাম", "name": "পূর্ণ নাম", "phone": "মোবাইল নম্বর (01XXXXXXXXX)",
            "email": "ই-মেইল", "district": "জেলা", "age": "বয়স", "reg_id": "রেজিস্ট্রেশন আইডি (QF-…)",
            "branch": "কোন শাখা", "preferred_date": "কোন তারিখে", "preferred_time": "কোন সময়ে",
            "subject": "বিষয়", "details": "বিস্তারিত", "purpose": "কোন খাতে / উদ্দেশ্য", "amount_bdt": "পরিমাণ (টাকা)",
            "rating": "রেটিং (১-৫)", "kind": "কী ধরনের অনুরোধ", "category": "অভিযোগের ধরন"}

# ── normalizers ──────────────────────────────────────────────────────────

_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def norm_phone(raw: Any) -> Optional[str]:
    """Any BD mobile form (+880 17…, 88017…, ০১৭…, 017-…) -> 01XXXXXXXXX; None if it is not a BD mobile number."""
    key = contact_keys.phone_key(raw)
    if re.fullmatch(r"1[3-9]\d{8}", key or ""):
        return "0" + key
    return None


def norm_name(raw: Any) -> Optional[str]:
    name = re.sub(r"\s+", " ", str(raw or "")).strip(" .,-")
    name = re.sub(r"^(?:আমি|আমার নাম|my name is|i am|ami|amar nam)\s+", "", name, flags=re.I).strip()
    if len(name) < 2 or len(name) > 80 or re.search(r"\d", name.translate(_BN_DIGITS)):
        return None
    if re.fullmatch(r"[A-Za-z .'-]+", name):
        name = " ".join(w.capitalize() if w.islower() or w.isupper() else w for w in name.split())
    return name


def norm_email(raw: Any) -> Optional[str]:
    value = str(raw or "").strip().lower()
    return value if re.fullmatch(r"[^@\s]+@[^@\s.]+(\.[^@\s.]+)*\.[a-z]{2,}", value) else None


_MONTHS = {
    "jan": 1, "january": 1, "জানুয়ারি": 1, "জানুয়ারী": 1, "feb": 2, "february": 2, "ফেব্রুয়ারি": 2, "ফেব্রুয়ারী": 2,
    "mar": 3, "march": 3, "মার্চ": 3, "apr": 4, "april": 4, "এপ্রিল": 4, "may": 5, "মে": 5, "jun": 6, "june": 6,
    "জুন": 6, "jul": 7, "july": 7, "জুলাই": 7, "aug": 8, "august": 8, "আগস্ট": 8, "sep": 9, "sept": 9,
    "september": 9, "সেপ্টেম্বর": 9, "oct": 10, "october": 10, "অক্টোবর": 10, "nov": 11, "november": 11,
    "নভেম্বর": 11, "dec": 12, "december": 12, "ডিসেম্বর": 12,
}
_WEEKDAYS = {"শনিবার": 5, "রবিবার": 6, "সোমবার": 0, "মঙ্গলবার": 1, "বুধবার": 2, "বৃহস্পতিবার": 3, "শুক্রবার": 4,
             "saturday": 5, "sunday": 6, "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4}


def _nukta(text: str) -> str:
    return unicodedata.normalize("NFC", text)  # one spelling of these letters (typed two ways)


def norm_date(raw: Any, today: Optional[date] = None) -> Optional[str]:
    """ISO date from "2026-12-15", "15/12/2026", "১৫ ডিসেম্বর", "15 dec", "আগামীকাল", "শুক্রবার" … (future dates)."""
    today = today or bd_now().date()
    text = _nukta(str(raw or "").strip().lower().translate(_BN_DIGITS))
    if not text:
        return None
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", text)
        if m:
            d, mo, y = map(int, m.groups())
            y = y + 2000 if y < 100 else y
        else:
            # whole words only: "সকাল" (morning) ends in "কাল" (tomorrow), "আজকের" starts with "আজ"
            W, E = r"(?<![\wঀ-৿])", r"(?![ঀ-৿]|\w)"
            for word, wd in _WEEKDAYS.items():  # a named weekday wins over "tomorrow"
                if _nukta(word) in text:
                    ahead = (wd - today.weekday()) % 7 or 7
                    return (today + timedelta(days=ahead)).isoformat()
            if re.search(rf"{W}(?:পরশু|porshu){E}|day after tomorrow", text):
                return (today + timedelta(days=2)).isoformat()
            if re.search(rf"{W}(?:আগামীকাল|কাল|kal|agamikal){E}|tomorrow", text):
                return (today + timedelta(days=1)).isoformat()
            if re.search(rf"{W}(?:আজ|aj){E}|today", text):
                return today.isoformat()
            day = re.search(r"\b(\d{1,2})\b", text)
            month = next((n for word, n in _MONTHS.items() if re.search(rf"(?<!\w){re.escape(_nukta(word))}(?!\w)", text)), None)
            if not (day and month):
                return None
            d, mo = int(day.group(1)), month
            y = today.year if (mo, d) >= (today.month, today.day) else today.year + 1
            yr = re.search(r"\b(20\d{2})\b", text)
            if yr:
                y = int(yr.group(1))
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def norm_district(raw: Any) -> Optional[str]:
    from . import program_sheet

    return program_sheet.district_of(str(raw or "")) or None


def mask_phone(phone: str) -> str:
    return (phone[:3] + "X" * max(len(phone) - 6, 0) + phone[-3:]) if phone and len(phone) > 6 else phone


# ── audit ────────────────────────────────────────────────────────────────


def _masked(data: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not data:
        return data
    return {k: (mask_phone(str(v)) if k in ("phone", "mobile") and v else v) for k, v in data.items()}


def audit(db: Session, contact: Optional[models.SocialContact], tool: str, table: str, action: str, outcome: str,
          reason: str = "", target_id: Any = None, before: Optional[dict] = None, after: Optional[dict] = None,
          key: Optional[str] = None) -> None:
    db.add(models.AiWriteAudit(
        contact_id=contact.id if contact else None, guest_id=contact.guest_id if contact else None, tool=tool,
        target_table=table, target_id=str(target_id) if target_id is not None else None, action=action,
        outcome=outcome, reason=reason[:1000] or None, before=_masked(before), after=_masked(after),
        idempotency_key=key, created_at=bd_now()))


# ── reading: the guest's own records ─────────────────────────────────────


def _reg_out(r: models.Registration, project: Optional[models.Project]) -> dict[str, Any]:
    return {"type": "registration", "ref": r.reg_id, "program": project.name if project else r.project_id,
            "program_id": r.project_id, "status": r.status or "active",
            "date": project.event_date.date().isoformat() if project and project.event_date else None,
            "name": (r.data or {}).get("name"), "created": r.created_at.date().isoformat() if r.created_at else None}


def _req_out(q: models.GuestRequest) -> dict[str, Any]:
    out = {"type": q.kind, "ref": q.ref_no, "status": q.status, "subject": q.subject,
           "created": q.created_at.date().isoformat() if q.created_at else None}
    if q.kind == "complaint":
        out["priority"] = q.priority
    if (q.data or {}).get("preferred_date"):
        out["preferred_date"] = q.data["preferred_date"]
    return out


def my_records(db: Session, contact: models.SocialContact) -> dict[str, Any]:
    """Records made in THIS conversation (full), and how many the same person has from other chats (count only)."""
    regs = (db.query(models.Registration).filter(models.Registration.social_contact_id == contact.id)
            .order_by(models.Registration.id.desc()).limit(20).all())
    projects = {p.id: p for p in db.query(models.Project).filter(models.Project.id.in_([r.project_id for r in regs] or ["-"]))}
    reqs = (db.query(models.GuestRequest).filter(models.GuestRequest.contact_id == contact.id)
            .order_by(models.GuestRequest.id.desc()).limit(20).all())
    other = 0
    if contact.guest_id:
        other = (db.query(models.Registration).filter(models.Registration.guest_id == contact.guest_id,
                                                      models.Registration.social_contact_id != contact.id).count()
                 + db.query(models.GuestRequest).filter(models.GuestRequest.guest_id == contact.guest_id,
                                                        models.GuestRequest.contact_id != contact.id).count())
    return {"records": [_reg_out(r, projects.get(r.project_id)) for r in regs] + [_req_out(q) for q in reqs],
            "other_chats": other}


def lookup_ref(db: Session, contact: models.SocialContact, ref: str) -> Optional[dict[str, Any]]:
    """A record from the same person's other chat, by its reference number (registration id / ticket no.)."""
    ref = (ref or "").strip().upper()
    if not ref or not contact.guest_id:
        return None
    r = db.query(models.Registration).filter(models.Registration.reg_id == ref,
                                             models.Registration.guest_id == contact.guest_id).first()
    if r is not None:
        return _reg_out(r, db.get(models.Project, r.project_id))
    q = db.query(models.GuestRequest).filter(models.GuestRequest.ref_no == ref,
                                             models.GuestRequest.guest_id == contact.guest_id).first()
    return _req_out(q) if q is not None else None


_STATUS_Q = re.compile(
    r"(আমার|amar|my)\S*\s(?:\S+\s){0,4}?(রেজিস্ট্রেশন|নিবন্ধন|ভর্তি|টিকেট|অভিযোগ|অ্যাপয়েন্টমেন্ট|অনুরোধ|registration|booking|ticket|complaint|request)"
    r"\S*\s(?:\S+\s){0,5}?\S*(অবস্থা|আইডি|স্ট্যাটাস|কী হলো|কি হলো|খবর|status|\bid\b|নম্বর কত)", re.I)
_STATUS_REF = re.compile(r"\b(?:QF|APT|SRV|CMP|DON|FDB|CLB)-[A-Z0-9-]{4,20}\b", re.I)
_STATUS_BN = {"active": "সক্রিয়", "cancelled": "বাতিল", "open": "খোলা (কাজ শুরু হয়নি)", "in_progress": "কাজ চলছে",
              "resolved": "সমাধান হয়েছে"}
_KIND_BN = {"registration": "রেজিস্ট্রেশন", "appointment": "অ্যাপয়েন্টমেন্ট", "service": "সেবার অনুরোধ", "complaint": "অভিযোগ",
            "donation_inquiry": "অনুদান জিজ্ঞাসা", "feedback": "মতামত", "callback": "কল-ব্যাক অনুরোধ"}


def status_reply(db: Session, contact: models.SocialContact, text: str) -> Optional[str]:
    """"আমার রেজিস্ট্রেশনের অবস্থা কী?" answered straight from THIS guest's own records (no model, nothing else)."""
    t = _nukta(text or "")
    refs = [m.group(0).upper() for m in _STATUS_REF.finditer(t)]
    if not (_STATUS_Q.search(t) or (refs and re.search(r"অবস্থা|status|কী হলো|কি হলো|খবর", t, re.I))):
        return None
    mine = my_records(db, contact)
    records = list(mine["records"])
    for ref in refs:
        found = lookup_ref(db, contact, ref)
        if found and all(r["ref"] != found["ref"] for r in records):
            records.append(found)
    if refs and not any(r["ref"] in refs for r in records):
        return ("এই রেফারেন্স নম্বরটি আপনার নামে খুঁজে পাইনি। নম্বরটি আবার মিলিয়ে দেখুন, অথবা যে চ্যাট থেকে করেছিলেন "
                "সেখান থেকে জিজ্ঞেস করুন।")
    if not records:
        if mine["other_chats"]:
            return ("আপনার আরেকটি চ্যাট থেকে করা রেকর্ড আছে। নিরাপত্তার জন্য রেফারেন্স নম্বরটি (যেমন QF-… বা CMP-…) "
                    "লিখলে এখানে অবস্থা জানাতে পারব।")
        return "এই কথোপকথন থেকে করা কোনো রেজিস্ট্রেশন বা অনুরোধ খুঁজে পাইনি। কোন প্রোগ্রাম বা বিষয়ে জানতে চান বলুন।"
    lines = []
    for r in records[:6]:
        kind = _KIND_BN.get(r["type"], r["type"])
        what = r.get("program") or r.get("subject") or ""
        when = f", তারিখ {r['date']}" if r.get("date") else (f", পছন্দের তারিখ {r['preferred_date']}" if r.get("preferred_date") else "")
        lines.append(f"• {kind}: {what} — আইডি {r['ref']} — অবস্থা: {_STATUS_BN.get(r['status'], r['status'])}{when}")
    extra = f"\n(আরেকটি চ্যাট থেকে আরও {mine['other_chats']}টি রেকর্ড আছে — রেফারেন্স নম্বর দিলে দেখাতে পারব।)" if mine["other_chats"] else ""
    return "আপনার রেকর্ড:\n" + "\n".join(lines) + extra


def records_block(db: Session, contact: models.SocialContact, text: str = "") -> str:
    """MY_RECORDS for the prompt: only this guest's own records."""
    mine = my_records(db, contact)
    lines = [json.dumps(r, ensure_ascii=False) for r in mine["records"]]
    for ref in set(re.findall(r"\b(?:QF|APT|SRV|CMP|DON|FDB|CLB)-[A-Z0-9-]{4,20}\b", (text or "").upper())):
        found = lookup_ref(db, contact, ref)
        if found and json.dumps(found, ensure_ascii=False) not in lines:
            lines.append(json.dumps(found, ensure_ascii=False))
    out = "MY_RECORDS (this guest's own records, newest first; never mention any other person's records):\n"
    out += "\n".join(lines) if lines else "none in this conversation"
    if mine["other_chats"]:
        out += (f"\n(+{mine['other_chats']} record(s) from this guest's other chat(s): show one only when the guest "
                "gives its reference number, e.g. QF-XXXX or CMP-XXXX)")
    pending = pending_for(db, contact)
    if pending is not None:
        out += f"\nAWAITING CONFIRMATION: {pending.tool} {json.dumps(_masked(pending.payload), ensure_ascii=False)}"
    draft = (contact.bot_state or {}).get("draft_action")
    if draft:
        out += f"\nDRAFT (still missing {', '.join(draft.get('missing') or [])}): {json.dumps(draft, ensure_ascii=False)}"
    return out


# ── proposing a write ────────────────────────────────────────────────────


def _key(contact_id: int, tool: str, payload: dict[str, Any]) -> str:
    body = json.dumps({"c": contact_id, "t": tool, "p": payload}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest()[:40]


def pending_for(db: Session, contact: models.SocialContact) -> Optional[models.AiPendingAction]:
    row = (db.query(models.AiPendingAction)
           .filter(models.AiPendingAction.contact_id == contact.id, models.AiPendingAction.status == "awaiting")
           .order_by(models.AiPendingAction.id.desc()).first())
    if row is not None and row.expires_at and row.expires_at < bd_now():
        row.status, row.decided_at = "expired", bd_now()
        return None
    return row


def _guest(db: Session, contact: models.SocialContact) -> Optional[models.SocialGuest]:
    return db.get(models.SocialGuest, contact.guest_id) if contact.guest_id else None


def _open_project(db: Session, value: Any) -> Optional[models.Project]:
    pid = str(value or "").strip()
    if not pid:
        return None
    p = db.get(models.Project, pid)
    if p is None:  # the model may send the program's name, its short code or a loose version of the name
        p = (db.query(models.Project).filter(models.Project.name == pid).first()
             or db.query(models.Project).filter(models.Project.slug == pid.lower()).first()
             or db.get(models.Project, f"prg-{pid.lower()}")
             or find_project(db, pid))
    return p if p is not None and p.published else None


def _summary(tool: str, payload: dict[str, Any], db: Session) -> str:
    if tool == "register":
        p = db.get(models.Project, payload["project_id"])
        lines = [f"প্রোগ্রাম: {p.name if p else payload['project_id']}", f"নাম: {payload['name']}", f"মোবাইল: {payload['phone']}"]
        lines += [f"{FIELD_BN[k]}: {payload[k]}" for k in ("email", "district", "age") if payload.get(k)]
        head = "রেজিস্ট্রেশনের তথ্যগুলো মিলিয়ে নিন:"
    elif tool == "cancel_registration":
        head, lines = "এই রেজিস্ট্রেশনটি বাতিল করা হবে:", [f"রেজিস্ট্রেশন আইডি: {payload['reg_id']}"]
    elif tool == "update_my_details":
        head = "আপনার তথ্য এভাবে বদলানো হবে:"
        lines = [f"{FIELD_BN[k]}: {v}" for k, v in payload.items()]
    else:
        names = {"appointment": "অ্যাপয়েন্টমেন্ট", "service": "সেবার অনুরোধ", "complaint": "অভিযোগ",
                 "donation_inquiry": "অনুদান বিষয়ে জিজ্ঞাসা", "feedback": "মতামত", "callback": "কল-ব্যাক অনুরোধ"}
        head = f"{names.get(payload['kind'], 'অনুরোধ')} হিসেবে রাখা হবে:"
        lines = [f"{FIELD_BN.get(k, k)}: {v}" for k, v in payload.items() if k not in ("kind", "priority") and v not in (None, "")]
    return head + "\n" + "\n".join(f"• {line}" for line in lines) + "\n\nঠিক থাকলে \"হ্যাঁ\" লিখুন, বদলাতে চাইলে কোনটি বদলাবেন লিখুন।"


def _ask_missing(tool: str, missing: list[str], invalid: list[str]) -> str:
    parts = []
    if invalid:
        parts.append("এই তথ্যগুলো ঠিক মনে হচ্ছে না, আবার দিন: " + ", ".join(FIELD_BN.get(f, f) for f in invalid) + "।")
    if missing:
        parts.append("এগুলো জানালে কাজটি করে দিতে পারব: " + ", ".join(FIELD_BN.get(f, f) for f in missing) + "।")
    return " ".join(parts)


def _priority(text: str) -> str:
    t = (text or "").lower()
    if re.search(r"জরুরি|urgent|emergency|হুমকি|threat|প্রতারণা|fraud|scam|হয়রানি|harass|আত্মহত্যা|অসুস্থ হয়ে", t):
        return "urgent"
    if re.search(r"টাকা ফেরত|refund|ভুল টাকা|overcharg|দুর্ব্যবহার|rude|অপমান|খারাপ ব্যবহার|প্রতিশ্রুতি", t):
        return "high"
    return "normal"


def _category(text: str, given: Any) -> str:
    g = str(given or "").lower().strip()
    if g in COMPLAINT_CATEGORIES:
        return g
    t = (text or "").lower()
    for cat, pat in (("fee", r"ফি|টাকা|fee|refund|payment|পেমেন্ট"), ("staff", r"স্টাফ|কর্মী|staff|ব্যবহার|rude"),
                     ("schedule", r"সময়|তারিখ|schedule|late|দেরি|বাতিল"), ("venue", r"ভেন্যু|জায়গা|venue|হল|এসি|পানি"),
                     ("website", r"ওয়েবসাইট|লিংক|website|link|অ্যাপ|app")):
        if re.search(pat, t):
            return cat
    return "other"


def propose(db: Session, contact: models.SocialContact, action: dict[str, Any], guest_text: str = "") -> dict[str, Any]:
    """Validate + normalize a write the model asked for. Returns {status, reply} where status is
    denied | needs_input | duplicate | awaiting (a summary to confirm) | done (an identical earlier write)."""
    tool = str((action or {}).get("tool") or "").strip()
    fields = (action or {}).get("fields") or {}
    if not isinstance(fields, dict):
        fields = {}
    spec = TOOLS.get(tool)
    if spec is None:
        audit(db, contact, tool or "?", str((action or {}).get("table") or "?"), "propose", "denied",
              f"tool not allowed: {tool!r}", after=fields if isinstance(fields, dict) else None)
        return {"status": "denied", "reply": ""}
    from . import ai_access

    if not ai_access.allowed(db, ai_access.TOOL_SWITCH.get(tool, "requests")):
        audit(db, contact, tool, spec["table"], "propose", "denied", "switched off on the AI access board")
        return {"status": "denied", "reply": ""}
    extra = sorted(set(fields) - spec["fields"])
    if extra:  # e.g. status, guest_id, created_via, payment numbers: never accepted from the model
        audit(db, contact, tool, spec["table"], "propose", "denied", "fields not allowed: " + ", ".join(extra))
        fields = {k: v for k, v in fields.items() if k in spec["fields"]}
    # a name THIS turn's message did not contain is the model's guess ("আর" from "আমার নাম আর নম্বর"): dropped, so
    # the name collected earlier (draft) or saved in the profile is used
    if fields.get("name") and tool != "update_my_details" and guest_text and \
            _nukta(str(fields["name"])).lower() not in _nukta(guest_text).lower():
        fields = {k: v for k, v in fields.items() if k != "name"}
    # carry over what an earlier turn already collected for the same tool
    draft = (contact.bot_state or {}).get("draft_action") or {}
    if draft.get("tool") == tool:
        fields = {**{k: v for k, v in (draft.get("fields") or {}).items() if k in spec["fields"]},
                  **{k: v for k, v in fields.items() if v not in (None, "")}}
    guest = _guest(db, contact)
    payload: dict[str, Any] = {}
    invalid: list[str] = []
    missing: list[str] = []
    said = _nukta(guest_text or "")
    # the model never sees phone numbers / e-mails (privacy masking): take them from the guest's own words
    if "phone" in spec["fields"] and fields.get("phone") not in (None, "") and not re.search(r"\d", str(fields["phone"]).translate(_BN_DIGITS)):
        fields.pop("phone")
    if "email" in spec["fields"] and fields.get("email") not in (None, "") and "@" not in str(fields["email"]):
        fields.pop("email")
    typed = re.search(r"(?:\+|০০|00)?(?:88|৮৮)?\s*[0০]\s*[1১][0-9০-৯\s-]{8,16}[0-9০-৯]", said)
    if "phone" in spec["fields"] and fields.get("phone") and typed:
        # the guest's own number wins: the model may "fix" a wrong number by dropping a digit — a guess
        if norm_phone(typed.group(0)) != norm_phone(fields["phone"]):
            fields["phone"] = typed.group(0)
    if "phone" in spec["fields"] and not fields.get("phone") and typed:
        fields["phone"] = typed.group(0)
    if "email" in spec["fields"] and not fields.get("email") and _EMAIL_IN.search(said):
        fields["email"] = _EMAIL_IN.search(said).group(0)
    # a date / branch written in the guest's own words beats the model's arithmetic ("আগামী রবিবার")
    if tool == "create_request":
        own_date = norm_date(said) if re.search(r"আজ|কাল|পরশু|বার\b|বার |[০-৯0-9]{1,2}\s*\S*\s*(?:জানু|ফেব্রু|মার্চ|এপ্রিল|মে|জুন|জুলাই|আগস্ট|সেপ্টে|অক্টো|নভে|ডিসে)|\d{1,2}[/.-]\d{1,2}", said) else None
        if own_date:
            fields["preferred_date"] = own_date
        for name, word in _branch_words(db):
            if word in said:
                fields["branch"] = name
                break

    def take(name: str, normalizer, fallback: Any = None) -> None:
        raw = fields.get(name)
        if raw in (None, "") and fallback not in (None, ""):
            raw = fallback
        if raw in (None, ""):
            return
        value = normalizer(raw)
        if value is None:
            invalid.append(name)
        else:
            payload[name] = value

    if tool == "register":
        project = _open_project(db, fields.get("project_id"))
        if project is None:
            (invalid if fields.get("project_id") else missing).append("project_id")
        else:
            payload["project_id"] = project.id
        take("name", norm_name, contact.name or (guest.name if guest else ""))
        take("phone", norm_phone, contact.phone or (guest.phone if guest else ""))
        take("email", norm_email)
        take("district", norm_district, ((guest.profile or {}).get("district") if guest else None))
        take("age", lambda v: int(str(v).translate(_BN_DIGITS)) if re.fullmatch(r"\d{1,3}", str(v).translate(_BN_DIGITS)) and 5 <= int(str(v).translate(_BN_DIGITS)) <= 110 else None)
        invalid = [f for f in invalid if f not in ("email", "district", "age")]  # optional: a bad one is just left out
        missing += [f for f in ("name", "phone") if f not in payload and f not in invalid]
    elif tool == "cancel_registration":
        ref = str(fields.get("reg_id") or "").strip().upper()
        reg = None
        if ref:
            reg = (db.query(models.Registration).filter(models.Registration.reg_id == ref).first())
        elif contact.id:  # "cancel my registration" with exactly one active one in this chat
            mine = (db.query(models.Registration).filter(models.Registration.social_contact_id == contact.id,
                                                         models.Registration.status == "active").all())
            reg = mine[0] if len(mine) == 1 else None
        if reg is None:
            (invalid if ref else missing).append("reg_id")
        elif not (reg.social_contact_id == contact.id or (contact.guest_id and reg.guest_id == contact.guest_id and ref)):
            audit(db, contact, tool, "registrations", "propose", "denied", "registration of another guest", target_id=reg.reg_id)
            return {"status": "denied", "reply": "দুঃখিত, এই রেজিস্ট্রেশনটি আপনার এই কথোপকথনের সাথে যুক্ত নয়, তাই এখান থেকে বদলানো যাবে না।"}
        elif reg.status == "cancelled":
            audit(db, contact, tool, "registrations", "propose", "duplicate", "already cancelled", target_id=reg.reg_id)
            return {"status": "duplicate", "reply": f"রেজিস্ট্রেশন {reg.reg_id} আগেই বাতিল করা হয়েছে।"}
        else:
            payload["reg_id"] = reg.reg_id
            if fields.get("reason"):
                payload["reason"] = str(fields["reason"])[:300]
    elif tool == "update_my_details":
        take("name", norm_name)
        take("phone", norm_phone)
        take("email", norm_email)
        take("district", norm_district)
        if not payload and not invalid:
            missing.append("name")
    else:  # create_request
        kind = str(fields.get("kind") or "").strip()
        if kind not in KINDS:
            (invalid if kind else missing).append("kind")
        else:
            payload["kind"] = kind
            for k in ("subject", "details", "branch", "purpose", "preferred_time"):
                if fields.get(k) not in (None, ""):
                    payload[k] = str(fields[k]).strip()[:1000 if k == "details" else 200]
            take("preferred_date", norm_date)
            take("name", norm_name, contact.name or (guest.name if guest else ""))
            take("phone", norm_phone, contact.phone or (guest.phone if guest else ""))
            take("amount_bdt", lambda v: int(re.sub(r"[^\d]", "", str(v).translate(_BN_DIGITS)) or 0) or None)
            take("rating", lambda v: int(str(v).translate(_BN_DIGITS)) if str(v).translate(_BN_DIGITS) in "12345" and str(v).strip() else None)
            if fields.get("project_id"):
                p = _open_project(db, fields["project_id"])
                if p is not None:
                    payload["project_id"] = p.id
            if kind == "complaint":
                if "details" not in payload and len((guest_text or "").strip()) >= 25:
                    payload["details"] = guest_text.strip()[:1000]  # the guest just described it: never ask again
                text = f"{payload.get('details', '')} {guest_text}"
                payload["category"] = _category(text, fields.get("category"))
                payload["priority"] = _priority(text)
            if kind == "feedback" and "details" not in payload and "rating" in payload:
                payload["details"] = f"রেটিং {payload['rating']}"
            missing += [f for f in REQUIRED_BY_KIND[kind] if f not in payload and f not in invalid]
        for k in ("details", "subject", "purpose"):
            if payload.get(k) and _PAYMENT_LIKE.search(payload[k]):
                payload[k] = _PAYMENT_LIKE.sub("[সংখ্যা মুছে ফেলা হয়েছে]", payload[k])

    if invalid or missing:
        state = dict(contact.bot_state or {})
        state["draft_action"] = {"tool": tool, "fields": {**fields, **payload},
                                 "missing": sorted(set(missing + invalid))}
        contact.bot_state = state
        audit(db, contact, tool, spec["table"], "propose", "needs_input",
              f"missing={missing} invalid={invalid}", after=payload)
        return {"status": "needs_input", "reply": _ask_missing(tool, missing, invalid), "missing": missing, "invalid": invalid}

    # duplicates
    if tool == "register":
        regs = db.query(models.Registration).filter(models.Registration.project_id == payload["project_id"],
                                                    models.Registration.status == "active")
        same_guest = None
        if contact.guest_id:
            same_guest = regs.filter(models.Registration.guest_id == contact.guest_id).first()
        same_phone = [r for r in regs.filter(models.Registration.mobile_key == contact_keys.phone_key(payload["phone"])).all()]
        twin = same_guest or next((r for r in same_phone if norm_name((r.data or {}).get("name")) == payload["name"]), None)
        if twin is not None:
            _clear_draft(contact)
            audit(db, contact, tool, "registrations", "propose", "duplicate", "already registered for this program",
                  target_id=twin.reg_id, after=payload)
            mine = twin.social_contact_id == contact.id
            return {"status": "duplicate", "reply": (f"আপনি এই প্রোগ্রামে আগেই রেজিস্ট্রেশন করেছেন (আইডি: {twin.reg_id})।"
                                                     if mine else "এই নাম ও নম্বরে এই প্রোগ্রামে আগেই একটি রেজিস্ট্রেশন আছে। "
                                                     "রেজিস্ট্রেশন আইডিটি দিলে মিলিয়ে দেখতে পারি।")}
        if same_phone:  # one phone, another person (family member): allowed, but marked for staff
            payload["shared_phone"] = True

    key = _key(contact.id, tool, payload)
    row = db.query(models.AiPendingAction).filter(models.AiPendingAction.idempotency_key == key).first()
    if row is not None and row.status == "done":
        _clear_draft(contact)
        audit(db, contact, tool, spec["table"], "propose", "duplicate", "identical write already done", target_id=row.result_ref, key=key)
        return {"status": "done", "reply": f"এটি আগেই সম্পন্ন হয়েছে (রেফারেন্স: {row.result_ref})।"}
    # one open proposal per conversation: a new one replaces the old
    for old in db.query(models.AiPendingAction).filter(models.AiPendingAction.contact_id == contact.id,
                                                      models.AiPendingAction.status == "awaiting",
                                                      models.AiPendingAction.idempotency_key != key):
        old.status, old.decided_at = "cancelled", bd_now()
    if row is None:
        row = models.AiPendingAction(contact_id=contact.id, tool=tool, payload=payload, idempotency_key=key,
                                     status="awaiting", created_at=bd_now(),
                                     expires_at=bd_now() + timedelta(minutes=PENDING_MINUTES))
        db.add(row)
    else:
        row.status, row.expires_at = "awaiting", bd_now() + timedelta(minutes=PENDING_MINUTES)
    _clear_draft(contact)
    audit(db, contact, tool, spec["table"], "propose", "ok", "awaiting confirmation", after=payload, key=key)
    db.flush()
    return {"status": "awaiting", "reply": _summary(tool, payload, db)}


_PHONEISH = re.compile(r"(?:\+|০০|00)?[0-9০-৯][0-9০-৯\s-]{6,18}[0-9০-৯]")
_EMAIL_IN = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def fill_draft(db: Session, contact: models.SocialContact, text: str,
               extracted: Optional[dict[str, Any]] = None) -> Optional[dict[str, Any]]:
    """The guest answers what an open action still needs (name / phone / e-mail / district): fill it without the
    model and propose again. None = the message does not supply any missing field (the model handles it)."""
    draft = (contact.bot_state or {}).get("draft_action")
    if not draft or draft.get("tool") not in TOOLS:
        return None
    missing = set(draft.get("missing") or [])
    fill: dict[str, Any] = {}
    ext = extracted or {}
    if "name" in missing and ext.get("name"):
        fill["name"] = ext["name"]
    if "phone" in missing:
        if ext.get("phone"):
            fill["phone"] = ext["phone"]
        else:
            m = _PHONEISH.search(text or "")
            if m:
                fill["phone"] = m.group(0)  # possibly wrong: propose() says so and asks again
    if "email" in missing:
        m = _EMAIL_IN.search(text or "")
        if m:
            fill["email"] = m.group(0)
    if "district" in missing and norm_district(text):
        fill["district"] = norm_district(text)
    if ("details" in missing and len((text or "").strip()) >= 25 and not is_yes(text) and not is_no(text)
            and not _PHONEISH.search(text or "") and not (ext.get("name") and len(text) < 60)):
        fill["details"] = text.strip()[:1000]  # the guest's description of the problem / request
    if not fill:
        return None
    result = propose(db, contact, {"tool": draft["tool"], "fields": fill}, text)
    result["tool"] = draft["tool"]
    return result


# what the guest clearly asks the foundation to DO (a backstop for when the model only talks)
_WANT_REGISTER = re.compile(r"(রেজিস্ট্রেশন|রেজিষ্ট্রেশন|নিবন্ধন)\s*(করতে চাই|করব|করে দিন|করুন|করতে চাচ্ছি)|ভর্তি\s*(হতে চাই|হব|করুন|করে নিন)|"
                            r"\b(register|registration korte|vorti hote|vorti hobo|vorti korte)\b", re.I)
_WANT_COMPLAIN = re.compile(r"অভিযোগ\s*(করতে চাই|করব|জানাতে চাই|দিতে চাই|আছে)|নালিশ|\bcomplain|\bobhijog", re.I)
_WANT_CANCEL = re.compile(r"(রেজিস্ট্রেশন\S*|ভর্তি)\s*\S*\s*বাতিল\s*(করতে চাই|করুন|করে দিন)|বাতিল\s*(করতে চাই|করে দিন)|\bcancel (my|the) (registration|booking)", re.I)
_WANT_APPOINT = re.compile(r"অ্যাপয়েন্টমেন্ট|এপয়েন্টমেন্ট|appointment|সাক্ষাতের সময়", re.I)
_WANT_EMAIL = re.compile(r"(ই-?মেইল|email|mail)\S*\s.*(যোগ|বদল|দিন|update|add|change)|(যোগ|বদল|update|add|change)\S*.*(ই-?মেইল|email)", re.I)
_TIME = re.compile(r"(সকাল|দুপুর|বিকেল|সন্ধ্যা|রাত)?\s*[০-৯0-9]{1,2}(?::[০-৯0-9]{2})?\s*(টায়|টা|am|pm)", re.I)


def _strip(text: str) -> str:
    return re.sub(r"[()\[\],।:;!?'\"-]", " ", _nukta((text or "").lower()))


def find_project(db: Session, *texts: str) -> Optional[models.Project]:
    """The open program the conversation is about: the newest text that names one wins."""
    projects = (db.query(models.Project).filter(models.Project.published.is_(True), models.Project.event_date >= bd_now())
                .all())
    for t in texts:
        hay = _strip(t)
        best, score = None, 0.0
        for p in projects:
            words = [w for w in _strip(p.name).split() if len(w) > 1]
            if not words:
                continue
            hit = sum(1 for w in words if w in hay) / len(words)
            if hit > score:
                best, score = p, hit
        if best is not None and score >= 0.75:
            return best
    return None


def infer_action(db: Session, contact: models.SocialContact, text: str, context: list[str]) -> Optional[dict[str, Any]]:
    """An action the guest's own words clearly ask for, when the model sent none. Never a guess about WHAT to save:
    only fields read from the guest's words (or the program named in the conversation); the guest still confirms."""
    t = _nukta(text or "")
    if pending_for(db, contact) is not None:
        return None
    if _WANT_CANCEL.search(t):
        return {"tool": "cancel_registration", "fields": {"reason": text[:200]}}
    if _WANT_COMPLAIN.search(t):
        return {"tool": "create_request", "fields": {"kind": "complaint", "details": text[:1000]}}
    if _WANT_APPOINT.search(t):
        fields: dict[str, Any] = {"kind": "appointment", "subject": text[:200]}
        date_ = norm_date(t)
        if date_:
            fields["preferred_date"] = date_
        m = _TIME.search(t)
        if m:
            fields["preferred_time"] = m.group(0).strip()
        for code, label in _branch_words(db):
            if label in t:
                fields["branch"] = code
                break
        return {"tool": "create_request", "fields": fields}
    if _WANT_REGISTER.search(t):
        project = find_project(db, text, *context)
        fields = {"project_id": project.id} if project else {}
        m = _PHONEISH.search(text or "")
        if m:
            fields["phone"] = m.group(0)
        return {"tool": "register", "fields": fields}
    if _EMAIL_IN.search(t) and _WANT_EMAIL.search(t):
        return {"tool": "update_my_details", "fields": {"email": _EMAIL_IN.search(t).group(0)}}
    return None


def _branch_words(db: Session) -> list[tuple[str, str]]:
    """(branch name, a distinctive word of it) from the branch sheet, e.g. ("ঢাকা কাকরাইল (প্রধান কার্যালয়)", "কাকরাইল")."""
    sheet = db.query(models.KnowledgeSheet).filter(models.KnowledgeSheet.slug == "branches").first()
    out = []
    if sheet is not None:
        for row in db.query(models.KnowledgeSheetRow).filter(models.KnowledgeSheetRow.sheet_id == sheet.id,
                                                             models.KnowledgeSheetRow.deleted_at.is_(None)):
            name = str((row.data or {}).get("branch") or "")
            words = [w for w in re.split(r"[\s()]+", _nukta(name)) if len(w) > 3 and w not in ("ঢাকা", "শাখা", "প্রধান", "কার্যালয়")]
            if words:
                out.append((name, words[0]))
    return out


def _clear_draft(contact: models.SocialContact) -> None:
    state = dict(contact.bot_state or {})
    if state.pop("draft_action", None) is not None:
        contact.bot_state = state


# ── confirming and executing ─────────────────────────────────────────────

# the end of a word: `\b` does not work after Bangla vowel signs (ঁ া ি are not "word" characters to `re`)
_END = r"(?![\wঀ-৿])"
_YES = re.compile(r"^\s*(?:হ্যাঁ|হ্যা|হাঁ|হা|জ্বি|জি|জী|ঠিক আছে|ঠিক|yes|y|ok|okay|hya|ha|haa|hmm?|ji|confirm|কনফার্ম|সেভ করুন|করুন)"
                  + _END, re.I)
_NO = re.compile(r"^\s*(?:নাহ|না|no|n|cancel|বাতিল|থাক|na|nah)" + _END, re.I)


def is_yes(text: str) -> bool:
    return bool(_YES.match(_nukta(text or "").strip())) and not _NO.match(text or "")


def is_no(text: str) -> bool:
    return bool(_NO.match(text or ""))


def _ref(kind: str) -> str:
    return f"{REF_PREFIX[kind]}-{bd_now().strftime('%y%m')}-{secrets.token_hex(3).upper()}"


def execute(db: Session, contact: models.SocialContact, row: models.AiPendingAction) -> dict[str, Any]:
    """Run a confirmed write exactly once. A second call returns the first result."""
    from . import counters, social_guests

    if row.status == "done":
        return {"status": "done", "ref": row.result_ref, "reply": f"এটি আগেই সম্পন্ন হয়েছে (রেফারেন্স: {row.result_ref})।"}
    p = dict(row.payload or {})
    tool, key = row.tool, row.idempotency_key
    guest = social_guests.ensure_guest(db, contact)
    if not contact.name and p.get("name"):
        contact.name = p["name"]
    if not contact.phone and p.get("phone"):
        contact.phone = p["phone"]
    if not guest.name and p.get("name"):
        guest.name = p["name"]
    if not guest.phone and p.get("phone"):
        guest.phone = p["phone"]

    if tool == "register":
        existing = db.query(models.Registration).filter(models.Registration.idempotency_key == key).first()
        if existing is not None:
            ref = existing.reg_id
        else:
            if not counters.take_seat(db, p["project_id"]):
                row.status, row.decided_at = "failed", bd_now()
                audit(db, contact, tool, "registrations", "create", "rejected", "no seat left", after=p, key=key)
                return {"status": "full", "reply": "দুঃখিত, এই প্রোগ্রামের সব আসন এইমাত্র পূর্ণ হয়ে গেছে। পরের ব্যাচ এলে জানাতে পারি।"}
            data = {"name": p["name"], "mobile": p["phone"]}
            for k in ("email", "district", "age"):
                if p.get(k):
                    data[k] = p[k]
            if p.get("shared_phone"):
                data["shared_phone"] = True
            project = db.get(models.Project, p["project_id"])
            reg = models.Registration(project_id=p["project_id"], data=data, source="ai_chat", status="active",
                                      social_contact_id=contact.id, guest_id=guest.id, idempotency_key=key,
                                      program_date=project.event_date if project else None, created_at=bd_now())
            db.add(reg)
            db.flush()
            ref = reg.reg_id
            audit(db, contact, tool, "registrations", "create", "ok", "", target_id=ref, after=data, key=key)
        reply = f"রেজিস্ট্রেশন সম্পন্ন হয়েছে ✅ আপনার রেজিস্ট্রেশন আইডি: {ref} — এটি সংরক্ষণ করে রাখুন।"
    elif tool == "cancel_registration":
        reg = db.query(models.Registration).filter(models.Registration.reg_id == p["reg_id"]).first()
        if reg is None or not (reg.social_contact_id == contact.id or (contact.guest_id and reg.guest_id == contact.guest_id)):
            row.status, row.decided_at = "failed", bd_now()
            audit(db, contact, tool, "registrations", "cancel", "denied", "not this guest's registration", target_id=p["reg_id"], key=key)
            return {"status": "denied", "reply": "দুঃখিত, এই রেজিস্ট্রেশনটি এখান থেকে বাতিল করা যাবে না।"}
        before = {"status": reg.status}
        if reg.status != "cancelled":
            reg.status, reg.cancelled_at, reg.cancel_reason = "cancelled", bd_now(), p.get("reason") or "guest asked in chat"
            counters.release_seat(db, reg.project_id)
        ref = reg.reg_id
        audit(db, contact, tool, "registrations", "cancel", "ok", "", target_id=ref, before=before,
              after={"status": "cancelled"}, key=key)
        reply = f"রেজিস্ট্রেশন {ref} বাতিল করা হয়েছে।"
    elif tool == "update_my_details":
        before = {"name": guest.name, "phone": guest.phone, "email": guest.email,
                  "district": (guest.profile or {}).get("district")}
        note = ""
        if p.get("phone"):
            other = (db.query(models.SocialGuest).filter(models.SocialGuest.phone == p["phone"],
                                                         models.SocialGuest.id != guest.id).first())
            if other is not None:  # never merged on a typed number: staff decide
                note = " (এই নম্বরটি আরেকটি প্রোফাইলেও আছে — আমাদের টিম মিলিয়ে দেখবে।)"
                from . import handoff_text

                handoff_text.mark(contact, kind="check", text="অতিথি অন্য প্রোফাইলের নম্বর দিয়েছেন — একই মানুষ কিনা মিলিয়ে দেখুন",
                                  reason="guest gave a phone number that belongs to another profile",
                                  details={"নম্বর": p["phone"], "অন্য প্রোফাইল": f"#{other.id} {other.name or ''}".strip()})
            guest.phone = p["phone"]
            contact.phone = p["phone"]
        if p.get("name"):
            guest.name = p["name"]
            contact.name = p["name"]
        if p.get("email"):
            guest.email = p["email"]
        if p.get("district"):
            guest.profile = {**(guest.profile or {}), "district": p["district"]}
        ref = f"guest:{guest.id}"
        audit(db, contact, tool, "social_guests", "update", "ok", note.strip(), target_id=guest.id, before=before,
              after={k: v for k, v in p.items()}, key=key)
        reply = "আপনার তথ্য হালনাগাদ করা হয়েছে ✅" + note
    else:
        existing = db.query(models.GuestRequest).filter(models.GuestRequest.idempotency_key == key).first()
        if existing is not None:
            ref = existing.ref_no
        else:
            kind = p["kind"]
            data = {k: p[k] for k in ("preferred_date", "preferred_time", "amount_bdt", "purpose", "rating") if p.get(k) is not None}
            req = models.GuestRequest(
                ref_no=_ref(kind), kind=kind, guest_id=guest.id, contact_id=contact.id, project_id=p.get("project_id"),
                branch=p.get("branch"), category=p.get("category"), priority=p.get("priority") or "normal",
                status="open", subject=(p.get("subject") or p.get("purpose") or p.get("details") or kind)[:200],
                details=p.get("details") or "", data=data or None, name=p.get("name") or guest.name or "",
                phone=p.get("phone") or guest.phone or "", handed_over=kind == "complaint", created_via="ai",
                idempotency_key=key, created_at=bd_now())
            db.add(req)
            db.flush()
            ref = req.ref_no
            audit(db, contact, tool, "guest_requests", "create", "ok", "", target_id=ref,
                  after={**{k: v for k, v in p.items()}, "ref_no": ref}, key=key)
            # every request a person has to act on puts the guest on the "স্টাফ দরকার" list (until "কাজ শেষ")
            if kind in ("complaint", "callback", "appointment", "service", "donation_inquiry"):
                from . import handoff_text

                title = handoff_text.KINDS[kind][0]
                details = {"রেফারেন্স": ref, "বিষয়": req.subject, "বিস্তারিত": (req.details or "")[:300],
                           "নাম": req.name, "ফোন": req.phone, "পছন্দের তারিখ": p.get("preferred_date"),
                           "পছন্দের সময়": p.get("preferred_time"), "পরিমাণ (টাকা)": p.get("amount_bdt"),
                           "ধরন": req.category, "অগ্রাধিকার": req.priority if kind == "complaint" else None}
                handoff_text.mark(contact, kind=kind, text=f"{title} — রেফারেন্স {ref}", ref=ref, details=details,
                                  reason=f"{kind} {ref} ({req.category}, {req.priority})",
                                  priority=req.priority if kind == "complaint" else "")
                if kind == "complaint":
                    _tell_staff(db, contact, f"নতুন অভিযোগ {ref} — {req.category}, অগ্রাধিকার {req.priority}")
                else:
                    _tell_staff(db, contact, f"{title} {ref} — {req.name or ''} {req.phone or ''}".strip())
        names = {"appointment": "অ্যাপয়েন্টমেন্টের অনুরোধ", "service": "সেবার অনুরোধ", "complaint": "অভিযোগ",
                 "donation_inquiry": "অনুদান বিষয়ে জিজ্ঞাসা", "feedback": "মতামত", "callback": "কল-ব্যাক অনুরোধ"}
        reply = f"আপনার {names[p['kind']]} গ্রহণ করা হয়েছে ✅ রেফারেন্স নম্বর: {ref}।"
        if p["kind"] == "complaint":
            reply += " আমাদের একজন দায়িত্বপ্রাপ্ত সদস্য শীঘ্রই আপনার সাথে যোগাযোগ করবেন।"
    row.status, row.result_ref, row.decided_at = "done", ref, bd_now()
    return {"status": "done", "ref": ref, "reply": reply}


def _tell_staff(db: Session, contact: models.SocialContact, message: str) -> None:
    try:
        from . import social_access

        for uid in social_access._ids_with(db, "social.notify")[:50]:
            social_access._upsert(db, uid, "social_complaint", f"/admin/social?c={contact.id}", message[:300])
    except Exception:  # noqa: BLE001 - a missing notification must never lose the ticket
        pass


def handle_confirmation(db: Session, contact: models.SocialContact, text: str) -> Optional[dict[str, Any]]:
    """The guest's answer to an open proposal: yes -> execute, no -> drop. None = not an answer to it."""
    row = pending_for(db, contact)
    if row is None:
        return None
    if is_yes(text):
        return execute(db, contact, row)
    if is_no(text):
        row.status, row.decided_at = "cancelled", bd_now()
        audit(db, contact, row.tool, TOOLS[row.tool]["table"], "confirm", "rejected", "guest said no",
              key=row.idempotency_key)
        return {"status": "cancelled", "reply": "ঠিক আছে, কিছু সংরক্ষণ করা হয়নি। আর কিছু জানতে চাইলে বলুন।"}
    return None


def internal_leaks(db: Session, reply: str) -> list[str]:
    """Numbers / e-mails that exist ONLY in internal records and appear in a draft reply."""
    from sqlalchemy import or_

    texts_internal: list[str] = []
    texts_public: list[str] = []
    for q in db.query(models.SocialQA.answer, models.SocialQA.visibility).filter(models.SocialQA.deleted_at.is_(None)).limit(5000):
        (texts_internal if q.visibility == "internal" else texts_public).append(q.answer or "")
    for v in db.query(models.KnowledgeVariable.value, models.KnowledgeVariable.visibility).filter(
            models.KnowledgeVariable.deleted_at.is_(None)):
        (texts_internal if v.visibility == "internal" else texts_public).append(v.value or "")
    for r, vis in (db.query(models.KnowledgeSheetRow.data, models.KnowledgeSheet.visibility)
                   .join(models.KnowledgeSheet, models.KnowledgeSheet.id == models.KnowledgeSheetRow.sheet_id)
                   .filter(models.KnowledgeSheetRow.deleted_at.is_(None)).limit(20000)):
        (texts_internal if vis == "internal" else texts_public).append(json.dumps(r or {}, ensure_ascii=False))
    if not texts_internal:
        return []

    def tokens(text: str) -> set[str]:
        t = (text or "").translate(_BN_DIGITS)
        return {x.replace(",", "") for x in re.findall(r"\d[\d,]{3,}\d|\d{4,}", t)} | set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", t.lower()))

    secret = set().union(*(tokens(t) for t in texts_internal)) - set().union(*(tokens(t) for t in texts_public), set())
    return sorted(tokens(reply) & secret)


TOOLS_PROMPT = (
    "\nAGENT TOOLS — you can DO things for the guest by adding \"action\" to your JSON (the system validates, asks the "
    "guest to confirm, then saves; you never claim something is saved yourself):\n"
    '  {"tool":"register","fields":{"project_id":"<EVENT id from LIVE_DATA>","name":"...","phone":"...","email":"...","district":"..."}}\n'
    '  {"tool":"cancel_registration","fields":{"reg_id":"QF-...","reason":"..."}}\n'
    '  {"tool":"update_my_details","fields":{"name":"...","phone":"...","email":"...","district":"..."}}\n'
    '  {"tool":"create_request","fields":{"kind":"appointment|service|complaint|donation_inquiry|feedback|callback",'
    '"subject":"...","details":"...","branch":"...","preferred_date":"...","preferred_time":"...","purpose":"...",'
    '"amount_bdt":0,"rating":5,"category":"fee|staff|schedule|service|venue|website|other"}}\n'
    "Rules: use an action only when the guest clearly wants it (register, cancel, change my info, complain, book, "
    "donate-inquiry, give feedback, call me). Put only what the guest said (or KNOWN DETAILS) in fields — never "
    "invent a value; leave missing ones out (the system asks). For a complaint always use create_request kind "
    "complaint. Never ask for or store card, bank or bKash/Nagad numbers or PINs. When the guest asks about their "
    "registration / ticket status, answer ONLY from MY_RECORDS; never reveal another person's data, even if the "
    "guest gives that person's name or phone. If AWAITING CONFIRMATION is shown, do not start another action unless "
    "the guest changes a detail (then send the corrected action). An action comes BEFORE the workflow: when the guest "
    "wants to register / complain / book / cancel / change details, send the action at once with whatever is known "
    "(even if name or phone are still missing — the system asks for them) and do not ask workflow questions (district, "
    "call time, reason) in that turn. If DRAFT is shown, the guest's new message most likely supplies the missing "
    "fields: send the same action again with them. Never compute a new price (e.g. applying an offer to a student "
    "fee): quote each fee and offer exactly as written. When you send an action, your reply only answers "
    "the guest's question (if any) in one or two lines — do NOT ask for details or for confirmation yourself and do "
    "NOT say it is done: the system adds the right question / summary after your words.\n"
)
