"""The nearest office for a guest (Social Inbox agent).

1. A guest asks for our contact / address and names a place where we have SEVERAL offices ("ঢাকায় অফিস কোথায়",
   "মিরপুরে আপনাদের নম্বর"): instead of a list, the agent asks where exactly they are ("ঢাকার কোন এলাকায়?").
2. Their answer ("শান্তিনগর", "মিরপুর ১০") is matched against those offices' names and addresses, and the closest
   one's number is given — with an invitation to visit it some time and see us in person.
3. Now and then (the guest's place is not known yet, a few replies after the last time, at most twice a month) the
   agent asks where they live, so it can suggest the nearest office to visit.

The directory has map coordinates for only a few offices, so "nearest" means: the office whose name / address
names the guest's place (its area, road, thana). When no office names it, the guest gets the few offices of the
area plus the full list — never an office passed off as theirs.

State (conversation's bot_state):
  office_ask   {"keys": [...candidate office keys], "label": "ঢাকা", "kind": "narrow" | "invite", "at": iso}
  office_seen  {"label": "...", "at": iso}   the guest's place is known: the periodic question stops
  office_invite {"count": n, "since": replies since the last ask, "at": iso}
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import builtin_data, models
from .models import bd_now

PENDING_FOR = timedelta(hours=6)  # an unanswered "which area?" is forgotten after this
INVITE_EVERY = 4  # replies between two "where do you live?" questions
INVITE_MAX = 2  # … and at most this many in INVITE_WINDOW
INVITE_WINDOW = timedelta(days=30)
SHOW_WHEN_UNSURE = 3

VISIT = "সময় করে একবার এই অফিসে ঘুরে আসতে পারেন — সরাসরি খোঁজখবর নিতে পারবেন, আমাদের খুব ভালো লাগবে। 🙂"
INVITE = ("আপনি কোন এলাকায় থাকেন জানাবেন? তাহলে আপনার সবচেয়ে কাছের অফিসের ঠিকানা ও নম্বর দিতে পারব — "
          "সময় করে একবার ঘুরে এসে খোঁজখবর নিতে পারবেন।")

# words that say nothing about WHERE inside an area (they are in almost every address)
_ADDRESS_NOISE = {
    "রোড", "রোড়", "সড়ক", "সড়ক", "লেন", "বাড়ি", "বাসা", "তলা", "ভবন", "মার্কেট", "নং", "নম্বর", "নিচতলা", "পাশে", "সামনে",
    "বিপরীতে", "কাছে", "মোড়", "মোড়", "উত্তর", "দক্ষিণ", "পূর্ব", "পশ্চিম", "থানা", "উপজেলা", "জেলা", "বিভাগ", "সদর", "শহর",
    "হোল্ডিং", "ফ্ল্যাট", "প্লট", "ব্লক", "সেক্টর", "সেকশন", "আবাসিক", "এলাকা", "আমি", "থাকি", "আমার", "বাসা", "এখানে",
    "road", "lane", "house", "floor", "block", "sector", "section", "thaki", "ami", "amar", "basa", "e", "te", "a",
}


_QUESTION_NOISE = {
    "অফিস", "অফিসের", "অফিসে", "আপনাদের", "আপনার", "তোমাদের", "আমাদের", "কোথায়", "কোথায়", "নম্বরটা", "নাম্বারটা", "ঠিকানাটা",
    "একটু", "প্লিজ", "please", "office", "apnader", "apnar", "number", "nambar", "thikana", "kothay", "plz", "din", "den",
}


def _sb():
    from . import social_builtin  # imported late: social_builtin imports social_ai

    return social_builtin


def _forms_of(text: str) -> set[str]:
    sb = _sb()
    forms: set[str] = set()
    for w in (sb._n(x) for x in sb._words(text)):
        forms |= sb._forms(w)
        if w in sb._LATIN:
            forms.add(sb._LATIN[w])
    forms |= {sb._ABROAD[w] for w in list(forms) if w in sb._ABROAD}
    return forms


def _place_of(row: dict[str, str]) -> str:
    near = [p.strip() for p in (row.get("area") or "").split(",") if p.strip() and "বিভাগ" not in p]
    return near[0] if near else ""


def _address_words(row: dict[str, str]) -> set[str]:
    sb = _sb()
    return {w for w in (sb._n(x) for x in sb._words(row.get("address", ""))) if len(w) >= 2 and not w.isdigit()
            and not re.fullmatch(r"[০-৯\d\-/]+", w) and w not in _ADDRESS_NOISE}


def _key(row: dict[str, str]) -> str:
    return str(row.get("_key") or row.get("name") or "")


def _rows(db: Session) -> list[dict[str, str]]:
    return [r for r in builtin_data.rows_of(db, "contacts") if r.get("type") != "বিশেষ সেবা"]


def _match(db: Session, text: str) -> dict[str, Any]:
    """Offices named by their own name, and offices in the named area (same rules as social_builtin.contacts_reply)."""
    sb = _sb()
    forms = _forms_of(text)
    by_name, by_area = [], []
    for row in _rows(db):
        name, area = sb._row_places(row)
        if forms & name:
            by_name.append(row)
        elif forms & area:
            by_area.append(row)
    kinds = {sb._KIND_WORDS[w] for w in forms if w in sb._KIND_WORDS}
    exact = [r for r in by_name if any(k in sb._n(r.get("name", "")) for k in kinds)]
    # "চট্টগ্রাম সেন্টার" names that one office; plain "চট্টগ্রাম" is a place — every office named after it or in it
    places = [] if exact else list({_key(r): r for r in by_name + by_area}.values())
    return {"forms": forms, "exact": exact, "places": places,
            "contact": bool(forms & sb._CONTACT_WORDS), "where": bool(forms & sb._WHERE_WORDS)}


def _settle(contact: models.SocialContact, rows: list[dict[str, str]], text: str) -> str:
    """One office → it; several → the one the text points at, else ask where exactly."""
    if len(rows) == 1:
        return _give(contact, rows[0], _label(rows, text))
    narrowed = _narrow(rows, text)
    if narrowed:
        return _give(contact, narrowed[0], _label(narrowed, text), narrowed[1:])
    return _ask(contact, rows, _label(rows, text))


def _narrow(rows: list[dict[str, str]], text: str) -> list[dict[str, str]]:
    """The candidates whose name / address names the guest's place, best first."""
    sb = _sb()
    # only the place words: "অফিসের নম্বর দিন" must not match "কাজী অফিসের পাশে" in some address
    forms = {w for w in _forms_of(text) if w not in sb._CONTACT_WORDS and w not in sb._WHERE_WORDS
             and w not in sb._ASK_WORDS and w not in sb._TYPE_WORDS and w not in _ADDRESS_NOISE and w not in _QUESTION_NOISE}
    # a word every second candidate has (the district itself, "ঢাকা") does not tell them apart
    common = Counter(w for r in rows for w in _address_words(r) | sb._row_places(r)[0])
    limit = max(2, len(rows) // 2)
    scored = []
    for row in rows:
        name_words = sb._row_places(row)[0]
        address = _address_words(row)
        score = 3 * len({w for w in forms & name_words if common[w] <= limit})
        score += len({w for w in forms & address if common[w] <= limit})
        if score:
            scored.append((score, row))
    scored.sort(key=lambda x: -x[0])
    return [r for _s, r in scored]


def _label(rows: list[dict[str, str]], text: str) -> str:
    places = Counter(_place_of(r) for r in rows if _place_of(r))
    if places:
        return places.most_common(1)[0][0]
    from . import social_ai

    return social_ai.find_district(text) or "ওই এলাকা"


def _examples(rows: list[dict[str, str]]) -> str:
    sb = _sb()
    names = []
    for r in rows:
        words = [w for w in sb._words(r.get("name", "")) if sb._n(w) not in sb._TYPE_WORDS]
        if words:
            names.append(" ".join(words))
    return ", ".join(list(dict.fromkeys(names))[:5])


def _now_iso() -> str:
    return bd_now().isoformat(timespec="seconds")


def _fresh(at: Optional[str], within: timedelta) -> bool:
    try:
        return bool(at) and bd_now().replace(tzinfo=None) - datetime.fromisoformat(at).replace(tzinfo=None) < within
    except (TypeError, ValueError):
        return False


def _set(contact: models.SocialContact, **changes: Any) -> None:
    state = dict(contact.bot_state or {})
    for key, value in changes.items():
        if value is None:
            state.pop(key, None)
        else:
            state[key] = value
    contact.bot_state = state


def _give(contact: models.SocialContact, row: dict[str, str], label: str, others: list[dict[str, str]] = (),
          head: str = "আপনার সবচেয়ে কাছের অফিস:") -> str:
    sb = _sb()
    _set(contact, office_ask=None, office_seen={"label": label, "office": row.get("name", ""), "at": _now_iso()})
    out = f"{head}\n{sb._fmt_contact(row, True)}"
    if others:
        out += "\n\nকাছাকাছি আরও:\n" + "\n".join(sb._fmt_contact(r, False) for r in others[:2])
    return out + "\n\n" + VISIT


_VOWEL_END = set("ািীুূৃেৈোৌঅআইঈউঊঋএঐওঔ")


def _of(place: str) -> str:
    """Bangla genitive: ঢাকা → ঢাকার, মিরপুর → মিরপুরের."""
    place = (place or "").strip()
    return place + ("র" if place and place[-1] in _VOWEL_END else "ের")


def _ask(contact: models.SocialContact, rows: list[dict[str, str]], label: str) -> str:
    _set(contact, office_ask={"keys": [_key(r) for r in rows], "label": label, "kind": "narrow", "at": _now_iso()})
    examples = ", ".join(x for x in _examples(rows).split(", ") if x and x != label)
    return (f"{label} এলাকায় আমাদের {_sb()._bn(len(rows))}টি অফিস আছে। আপনি {_of(label)} ঠিক কোন জায়গায় থাকেন "
            f"(এলাকা / রোড / থানা) জানাবেন? তাহলে সবচেয়ে কাছের অফিসের নম্বর দিতে পারব।"
            + (f"\nযেমন: {examples} …" if examples else ""))


def _unsure(contact: models.SocialContact, rows: list[dict[str, str]], label: str) -> str:
    sb = _sb()
    _set(contact, office_ask=None, office_seen={"label": label, "at": _now_iso()})
    shown = rows[:SHOW_WHEN_UNSURE]
    return (f"আপনার জায়গাটা দিয়ে নির্দিষ্ট অফিস মেলাতে পারিনি। {label} এলাকার কয়েকটি অফিস:\n"
            + "\n".join(sb._fmt_contact(r, False) for r in shown)
            + f"\n\n{label} এলাকার সব অফিসের ঠিকানা: {builtin_data.PUBLIC_PAGE['contacts']}\n\n{VISIT}")


def _looks_like_place_answer(text: str, found: dict[str, Any], words: int) -> bool:
    """A short answer to "where exactly?" that we could not place — not a new question ("বই কোথায় পাব?",
    "প্রোগ্রাম কবে?"), which the usual flow must answer."""
    from . import social_bot

    sb = _sb()
    plain = sb._n(text)
    if "?" in text or "？" in text or found["where"] or words > 3:
        return False
    if social_bot.is_acknowledgement(text) or social_bot.find_name(text):
        return False  # "ok", "ধন্যবাদ", "আমার নাম …" answer something else
    if re.search(r"test|টেস্ট|পরীক্ষা|মন্তব্য|remark|comment|আচ্ছা|ঠিক আছে|পরে জানা|pore jana|later", plain, re.I):
        return False
    if sb._BOOK.search(plain) or sb._PROGRAM.search(plain) or sb._REGISTER.search(plain) or sb._LINK_ASK.search(plain):
        return False
    return not (_forms_of(text) & sb._ASK_WORDS) or found["contact"]


def _abroad(rows: list[dict[str, str]]) -> bool:
    return bool(rows) and all("বিদেশ" in (r.get("type") or "") for r in rows)


def reply(db: Session, contact: models.SocialContact, text: str) -> Optional[str]:
    """The office answer for this message, or None (then the usual flow answers).
    Handles: the answer to our "which area?" question, and a contact question about a place with many offices."""
    from . import social_bot

    if not text or social_bot.find_phone(text)[0]:
        return None
    state = contact.bot_state or {}
    pending = state.get("office_ask") or {}
    words = len(_sb()._words(text))

    # 1) the guest answers our "which area?" / "where do you live?" question
    if pending and _fresh(pending.get("at"), PENDING_FOR):
        all_rows = _rows(db)
        keys = set(pending.get("keys") or [])
        candidates = [r for r in all_rows if _key(r) in keys] or all_rows
        label = pending.get("label") or ""
        found = _match(db, text)
        if found["exact"]:  # they named one office ("উত্তরা সেন্টার")
            return _give(contact, found["exact"][0], label or _label(found["exact"], text), found["exact"][1:])
        if pending.get("kind") == "narrow":
            inside = _narrow(candidates, text)
            if inside:
                return _give(contact, inside[0], label or _label(inside, text), inside[1:])
        if found["places"]:  # a place (another / a wider one): maybe several offices there too
            return _settle(contact, found["places"], text)
        if pending.get("kind") == "narrow" and _looks_like_place_answer(text, found, words):
            return _unsure(contact, candidates, label or _label(candidates, text))
        _set(contact, office_ask=None)  # they wrote about something else: the usual flow answers
        if pending.get("kind") == "invite":
            return None

    # 2) a contact question about a place with several offices: ask where exactly
    found = _match(db, text)
    if not (found["contact"] or found["where"]):
        return None
    if found["exact"]:
        if len(found["exact"]) == 1:
            return _give(contact, found["exact"][0], _label(found["exact"], text), head="ঠিকানা ও নম্বর:")
        return None  # "মিরপুর সেন্টার / শাখা" matching a few: the usual list of those named offices
    if found["places"] and _abroad(found["places"]):
        return None  # "কানাডায় কেন্দ্র আছে?": the centres of that country (the usual list)
    if found["places"]:  # "ঢাকার শান্তিনগরে অফিস কোথায়" is specific already; "ঢাকায়" → where exactly?
        return _settle(contact, found["places"], text)
    return None


# ── now and then: "where do you live?" (to suggest a visit) ──────────────

# a program answer stays short: no "where do you live?" added to it
_NO_INVITE_MODES = {"calm", "handoff", "action", "records", "cancelled", "error", "restricted", "care", "directory", "schedule"}


def _place_known(contact: models.SocialContact) -> bool:
    state = contact.bot_state or {}
    if state.get("office_seen"):
        return True
    if str((contact.workflow_data or {}).get("district") or "").strip():
        return True
    guest = contact.guest
    return bool(guest and str((guest.profile or {}).get("district") or (guest.profile or {}).get("address") or "").strip())


def maybe_invite(db: Session, contact: models.SocialContact, reply_text: str, mode: str, asked_contact: bool) -> str:
    """The reply, with "where do you live? (to suggest the nearest office)" added now and then."""
    from . import social_ai

    state = contact.bot_state or {}
    invite = dict(state.get("office_invite") or {})
    since = int(invite.get("since") or 0) + 1
    in_window = _fresh(invite.get("at"), INVITE_WINDOW)
    count = int(invite.get("count") or 0) if in_window else 0
    # the reply itself already asks where they live ("কোন জেলায় থাকেন / কোন শহরের কোর্সে…?"): not a second time
    # (real-model run 11 Dec 2026: two "which district" questions in one reply)
    asks_place = bool(re.search(r"(কোন|কোথায়|kon|kothay)[^।?\n]{0,40}(জেলা|শহর|এলাকা|অঞ্চল|থাকেন|district|city|area)",
                                reply_text or "", re.I))
    due = (not reply_text or mode in _NO_INVITE_MODES or asked_contact or state.get("office_ask")
           or _place_known(contact) or not _rows(db) or asks_place
           or social_ai._PHONE.search(reply_text)  # it gives an office number already
           or (state.get("contact_ask") or {}).get("refused"))  # "number dibo na" → no other personal question either
    if due or since < INVITE_EVERY or count >= INVITE_MAX or not state.get("said_something"):
        _set(contact, office_invite={**invite, "since": since, "count": count})
        return reply_text
    _set(contact, office_invite={"count": count + 1, "since": 0, "at": _now_iso()},
         office_ask={"keys": [], "label": "", "kind": "invite", "at": _now_iso()})
    return reply_text.rstrip() + "\n\n" + INVITE
