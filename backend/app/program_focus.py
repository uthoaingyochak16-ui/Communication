"""The program this chat is about — so a follow-up keeps the thread (guest bug, 27 Nov 2026).

After the agent showed ONE program ("• কোয়ান্টাম ইয়োগা ওরিয়েন্টেশন-পুরুষ — …"), the guest asks short follow-ups:
"kothai hobe?", "kobe?", "kivabe apply korbo?", "fee koto?", "ke program ta koraben?", "ar kono program ache?", "ha".
Before, each was searched again on its own (or glued to earlier messages): the whole program block came back again,
"fee koto?" got the Quantum Method COURSE fee, "ar kono program?" got a website link.

* `remember` (called for every reply, `social_ai._finish`): a reply that shows exactly one program (one "• title"
  line of a program in the list) makes it the chat's program; a reply with a list of programs clears it.
* `reply_for`: a follow-up that names nothing else → only the part asked, about THAT program, from the list.
  What the list does not have (fee, who runs it) is said honestly, with the program's link, and goes to
  "উত্তর জানে না" for the team.
* `prompt_line`: the same program for the model's prompt.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import models
from .models import bd_now

KEY = "program_focus"
KEEP = timedelta(hours=12)


def _n(text: str) -> str:
    from . import social_ai

    return social_ai._nukta((text or "").lower())


def _rx(pattern: str) -> re.Pattern:
    from . import social_ai

    return re.compile(social_ai._nukta(pattern), re.I)  # never lower-cased: "\S" must stay "\S"


_WHERE = _rx(r"কোথায়|কোথায়|কোথা\s*হবে|কই|kothay|kothai|kothy|koi\s+hobe|স্থান|ভেন্যু|venue|where|location|লোকেশন|ঠিকানা|thikana")
_WHEN = _rx(r"কবে|কখন|কয়টায়|কয়টায়|kobe|kokhon|koytay|koitay|তারিখ|tarikh|date|সময়|সময়|somoy|time|when")
_HOW = _rx(r"কিভাবে|কীভাবে|কি\s*ভাবে|kivabe|kibhabe|ki\s*vabe|রেজিস্ট্রেশন|রেজিস্টার|register|registration|apply|এপ্লাই|attend|"
           r"ভর্তি|vorti|লিংক|লিঙ্ক|link|join|অংশ\s*নি|যোগ\s*দি")
_FEE = _rx(r"(?<![\u0980-\u09ffA-Za-z])(?:ফি|fee|খরচ|khoroch|khorch|টাকা|taka|দাম|dam|cost|price)(?![\u0980-\u09ffA-Za-z])|কত\s*লাগ|koto\s*lag")
_RUNS = _rx(r"(?:কে|কারা|ke|kara)\s+(?:\S+\s+){0,3}(?:করাবেন|করাবে|নেবেন|নিবেন|পরিচালনা|কন্ডাক্ট|koraben|korabe|korabo|neben|niben|nibe|"
            r"conduct|porichalona)|প্রশিক্ষক|ট্রেইনার|trainer|instructor|who\s+(?:will\s+)?(?:conduct|teach|run)")
_WHO_CAN = _rx(r"কারা\s+(?:অংশ|যেতে|আসতে)|কে\s+(?:অংশ|যেতে)|kara\s+(?:jete|ashte|ongsho)|who\s+can|মহিলারা|ছেলেরা|মেয়েরা|পুরুষরা")
_OTHERS = _rx(r"(?:আর|অন্য|আরও|আরো|ar|aro|onno|other|another|more)\s*(?:কোনো|কোন|কি|কী|kono|ki|any)?\s*(?:প্রোগ্রাম|কোর্স|program|course)")
_YES = _rx(r"^\s*(?:হ্যাঁ|হ্যা|হা|জি|জ্বি|জী|ha|haa|hya|hae|ji|jee|jii|yes|yeah)\s*[.!।]*\s*$")
# words that carry no subject of their own in a follow-up ("eta kothay hobe?", "oi program er fee koto bhai?")
_FILLER = {_n(w) for w in (
    "এটা এটি ওটা ওটি এই ওই সেটা টা টি এর এ জন্য জন্যে কি কী কত হবে আছে লাগবে করব করবো করতে চাই বলবেন জানাবেন একটু ভাই আপু "
    "স্যার প্লিজ প্রোগ্রাম প্রোগ্রামটা প্রোগ্রামে কোর্স আর আমি আমার আমাদের আপনি আপনারা হয় হচ্ছে "
    "eta eti ota oita oi ei seta ta ti er e jonno jonne ki koto hobe ache acha ase lagbe korbo korte chai bolben janaben "
    "ektu vai bhai apu sir plz please pls program programta programe course ar ami amar amader apni apnara hoy hocche "
    "the this that it is for of a an what how much will be do i we").split()}


def _rows(db: Session) -> list[dict[str, str]]:
    from . import program_sheet

    return [p for p in program_sheet.open_rows(db) if p.get("title")]  # not the ones already running


def _shown(db: Session, reply: str) -> Optional[list[dict[str, str]]]:
    """The programs a reply shows as "• title …" lines (None = it shows no program at all)."""
    bullets = [line[2:].split(" — ")[0].strip() for line in (reply or "").splitlines() if line.startswith("• ")]
    if not bullets:
        return None
    by_title = {_n(p["title"]).strip(): p for p in _rows(db)}
    found = [by_title[_n(b)] for b in bullets if _n(b) in by_title]
    return found if found else None


def remember(db: Session, contact: models.SocialContact, reply: str) -> None:
    shown = _shown(db, reply)
    if shown is None:
        return  # this reply is about something else: the chat's program stays (until it gets old)
    state = dict(contact.bot_state or {})
    if len(shown) == 1:
        p = shown[0]
        state[KEY] = {k: p.get(k, "") for k in ("title", "start", "end", "time", "venue", "district", "who", "link", "fee")}
        state[KEY]["at"] = bd_now().isoformat(timespec="seconds")
    else:
        state.pop(KEY, None)  # a list: no single program to follow up on
    contact.bot_state = state


def current(contact: models.SocialContact) -> Optional[dict[str, str]]:
    focus = (contact.bot_state or {}).get(KEY)
    if not isinstance(focus, dict) or not focus.get("title"):
        return None
    try:
        if bd_now() - datetime.fromisoformat(str(focus.get("at"))) > KEEP:
            return None
    except ValueError:
        return None
    return focus


def prompt_line(contact: models.SocialContact) -> str:
    focus = current(contact)
    if not focus:
        return ""
    from . import program_sheet

    return ("PROGRAM BEING DISCUSSED IN THIS CHAT (a short follow-up — where / when / how / fee / who — is about THIS "
            "program unless the guest names another; answer only the part asked): " + program_sheet._line(focus))


def _left_over(text: str, focus: dict[str, str]) -> list[str]:
    """The words of the message that are not a follow-up word, a filler, or the program's own name."""
    from . import social_ai

    plain = _n(text)
    for rx in (_WHERE, _WHEN, _HOW, _FEE, _RUNS, _WHO_CAN, _OTHERS):
        plain = rx.sub(" ", plain)
    title = {_n(w) for w in social_ai._words(focus.get("title", ""))}
    return [w for w in social_ai._words(plain) if w not in _FILLER and w not in title and not w.isdigit() and len(w) >= 2]


def _when(p: dict[str, str]) -> str:
    from . import social_builtin

    one = social_builtin._fmt_program({"title": "", "start": p.get("start", ""), "end": p.get("end", ""), "time": p.get("time", "")})
    return one.split(" — ", 1)[1].splitlines()[0] if " — " in one else ""


def reply_for(db: Session, contact: models.SocialContact, text: str) -> Optional[dict[str, Any]]:
    """{"reply", "unknown"} for a follow-up about the chat's program; None = not a follow-up about it."""
    focus = current(contact)
    if not focus or not (text or "").strip():
        return None
    from . import program_sheet

    plain = _n(text)
    title, link = focus["title"], program_sheet.link_for(focus)
    if _YES.match(plain):
        last = (db.query(models.SocialMessage).filter(models.SocialMessage.contact_id == contact.id,
                                                      models.SocialMessage.direction == "out")
                .order_by(models.SocialMessage.id.desc()).first())
        after = (last.body or "").split(title)[-1] if last is not None else ""
        # our own name / number request ("নাম ও নম্বর জানাবেন?") is not what "ha" agrees to: it still means the program
        asked = [q for q in re.split(r"(?<=[?？])", re.sub(r"[^\n?？]*(?:নাম|নম্বর|নাম্বার)[^\n?？]*[?？]", "", after)) if "?" in q]
        if last is None or title not in (last.body or "") or asked:
            return None  # "ha" answers another question we asked after the program
        return {"reply": f"জি, {title}-এ অংশ নিতে এই লিংকে রেজিস্ট্রেশন করুন: {link}" if link
                else f"জি, {title}-এর রেজিস্ট্রেশনের তথ্য আমাদের দায়িত্বশীল ব্যক্তি জানাবেন।", "unknown": False}
    named = program_sheet.named_programs(db, text)
    if named and not any(p.get("title") == title for p in named):
        return None  # another program is named: the normal search answers
    if _OTHERS.search(plain):
        others = list({_n(p["title"]).strip(): p for p in sorted(_rows(db), key=lambda p: p.get("start", ""), reverse=True)
                       if _n(p.get("title")) != _n(title)}.values())  # one line per program name (its earliest date)
        others.sort(key=lambda p: p.get("start", ""))
        if not others:
            return {"reply": "এই মুহূর্তে তালিকায় আর কোনো প্রোগ্রাম নেই।", "unknown": False}
        lines = [f"• {p['title']} — {_when(p)}" for p in others[:5]]
        return {"reply": "আরও প্রোগ্রাম:\n" + "\n".join(lines) + "\n\nকোনোটির বিস্তারিত জানতে প্রোগ্রামের নাম লিখুন।",
                "unknown": False}
    asks = {k for k, rx in (("where", _WHERE), ("when", _WHEN), ("how", _HOW), ("fee", _FEE), ("runs", _RUNS),
                            ("who", _WHO_CAN)) if rx.search(plain)}
    if not asks or _left_over(text, focus):
        return None  # not a bare follow-up: something else is asked
    out, unknown = [], False
    if "when" in asks:
        out.append(f"তারিখ: {_when(focus)}")
    if "where" in asks:
        out.append(f"স্থান: {focus['venue']}" if focus.get("venue") else "স্থান: তালিকায় দেওয়া নেই")
        unknown = unknown or not focus.get("venue")
    if "who" in asks and focus.get("who"):
        out.append(f"অংশ নিতে পারেন: {focus['who']}")
    if "fee" in asks:
        out.append(f"ফি: {focus['fee']}" if focus.get("fee") else "ফি-এর তথ্য আমাদের তালিকায় নেই")
        unknown = unknown or not focus.get("fee")
    if "runs" in asks:
        out.append("কে পরিচালনা করবেন সেই তথ্য আমাদের তালিকায় নেই")
        unknown = True
    if "how" in asks or unknown:
        out.append(f"রেজিস্ট্রেশন ও বিস্তারিত: {link}" if link else "রেজিস্ট্রেশনের তথ্য আমাদের দায়িত্বশীল ব্যক্তি জানাবেন")
    if not out:
        return None
    return {"reply": f"{title}\n" + "\n".join(out), "unknown": unknown}
