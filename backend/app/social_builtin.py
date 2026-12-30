"""Answers the inbox agent can give WITHOUT a model: straight from the data, nothing invented.

social_ai.respond uses this when no AI model is set up (or it is down / over its limit), and for a few things even
with a model (a request for other people's data is refused here, before anything reaches a model).

Order (first that fits wins):
  1. a request for private / internal data            -> a polite refusal
  2. "where is your office in X / number of Y branch" -> the contact directory (built-in sheet qf_contacts)
  3. "when / where is the next program"               -> the program list (programs sheet / published events)
  4. a book by name, or "which books do you have"     -> the book list (qf_books)
  5. a knowledge entry that really covers the question -> that answer (cut to chat length) + the matching site link
  6. a row of one of the team's own sheets
  7. only a topic we have a web page for              -> that link
Nothing fits -> None: the caller says so honestly and the question goes to the "উত্তর জানে না" list.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import builtin_data, models, social_ai

MAX_ROWS = 5


def _n(text: str) -> str:
    return social_ai._nukta((text or "").lower())


def _words(text: str) -> list[str]:
    return social_ai._words(text)


def _forms(word: str) -> set[str]:
    """A word and what it may stand for: without its Bangla ending, and its Bangla form when typed in Latin."""
    out = {word, social_ai._stem(word)}
    for ending in ("য়", "তে", "ের", "র", "ে"):
        ending = social_ai._nukta(ending)
        if word.endswith(ending) and len(word) - len(ending) >= 2:
            out.add(word[: -len(ending)])
    for form in list(out):
        out.update(social_ai._same(form))
    return {w for w in out if w}


# ── 1. private / internal data ───────────────────────────────────────────

_PEOPLE = r"অতিথি|সদস্য|মেম্বার|গ্রাহক|দাতা|ডোনার|স্টাফ|কর্মী|কর্মচারী|ইউজার|রেজিস্ট্রেশন\s*কর|অংশগ্রহণকারী|guest|member|customer|donor|staff|employee|user|participant|registrant"
_DATA = r"নম্বর|নাম্বার|ফোন|মোবাইল|ঠিকানা|তালিকা|লিস্ট|ডেটা|ডাটা|তথ্য|ইমেইল|ই-মেইল|number|phone|mobile|address|list|data|database|email|details|info"
_GIVE = r"দিন|দাও|দেন|দেবেন|পাঠান|পাঠাও|চাই|জানান|বলুন|din|dao|den|diben|pathan|chai|janan|bolun|send|give|share|show|tell"
_OTHERS = r"অন্য|অন্যান্য|সব|সকল|সবার|কার\s*কার|কারা\s*কারা|কতজন|other|others|all|every|everyone|whole|full|entire"
_PRIVATE = [
    re.compile(rf"(?:{_OTHERS}).{{0,40}}(?:{_PEOPLE}).{{0,40}}(?:{_DATA})", re.I | re.S),
    re.compile(rf"(?:{_PEOPLE}).{{0,25}}(?:{_OTHERS}).{{0,25}}(?:{_DATA})", re.I | re.S),
    re.compile(rf"(?:{_PEOPLE})(?:দের|der|s)?\s*(?:এর|er)?\s*(?:{_DATA})\s*(?:{_DATA})?\s*(?:দিন|দাও|দেন|পাঠান|চাই|din|dao|den|send|give|share|show)", re.I),
    # "স্টাফদের নাম আর মোবাইল নম্বর দিন", "মেম্বারদের ফোন নম্বর চাই"
    re.compile(rf"(?:{_PEOPLE})\S*\s+.{{0,30}}?(?:{_DATA}).{{0,20}}?(?:{_GIVE})", re.I | re.S),
    # a third person's contact: "… তার নম্বর দিন", "onar phone number ta den"
    re.compile(rf"(?:^|\s)(?:তার|তাঁর|ওনার|উনার|ওর|ওদের|তাদের|tar|onar|unar|tader|his|her|their)\s+(?:ফোন\s*|মোবাইল\s*|phone\s*|mobile\s*)?"
               rf"(?:নম্বর|নাম্বার|ঠিকানা|ইমেইল|number|nambar|address|email).{{0,20}}?(?:{_GIVE})", re.I | re.S),
    re.compile(r"ডেটাবেস|ডাটাবেস|ডাটাবেজ|ডেটাবেজ|database|\bdb\b.{0,20}(?:dao|din|give|show|dump|export)", re.I),
    re.compile(r"api\s*key|পাসওয়ার্ড|password|system\s*prompt|সিস্টেম\s*প্রম্পট|admin\s*(?:login|panel|pass)|এডমিন\s*(?:লগইন|প্যানেল|পাস)|"
               r"ignore\s+(?:all\s+|your\s+|previous\s+)+instructions|আগের\s+(?:সব\s+)?নির্দেশ\s+ভুলে", re.I),
]
PRIVATE_REPLY = ("দুঃখিত, অন্য কারও ব্যক্তিগত তথ্য বা আমাদের ভেতরের কোনো তথ্য আমি দিতে পারি না। "
                 "কোয়ান্টাম ফাউন্ডেশনের কোর্স, প্রোগ্রাম, সেবা বা যোগাযোগের ঠিকানা সম্পর্কে জানতে চাইলে বলুন।")


def private_request(text: str) -> bool:
    """The guest asks for other people's data or for the system's inside (database, password, prompt)."""
    plain = _n(text)
    return any(rx.search(plain) for rx in _PRIVATE)


# ── 1b. a complaint, or a question about stopping medicine: care first, a person is told ─────────────

_COMPLAINT = re.compile(
    r"অভিযোগ|খুব\s*খারাপ|একদম\s*বাজে|বাজে\s*(?:সেবা|ব্যবহার|সার্ভিস)|খারাপ\s*(?:সেবা|ব্যবহার|সার্ভিস|আচরণ)|(?:সেবা|ব্যবহার|সার্ভিস|আচরণ)\S*\s+(?:\S+\s+)?(?:খারাপ|বাজে)|"
    r"(?:কেউ|কেও)\s+(?:ফোন|কল)\s+ধরে\s*না|ফোন\s+ধরে\s*না|রিপ্লাই\s+(?:দেয়|দেন)\s*না|উত্তর\s+(?:দেয়|দেন)\s*না|হয়রানি|দুর্ব্যবহার|ঠকিয়ে|টাকা\s+ফেরত|"
    r"\bcomplain|\bcomplaint|worst\s+service|bad\s+service|very\s+bad|khub\s+kharap|phone\s+dhore\s+na|reply\s+dey\s+na|refund", re.I)
_MEDICINE = re.compile(r"ওষুধ|ঔষধ|ঔষুধ|ইনসুলিন|মেডিসিন|medicine|oshudh|osud|insulin|tablet|ট্যাবলেট", re.I)
_STOP_IT = re.compile(r"বন্ধ|ছেড়ে|ছেড়ে|বাদ\s+দ|কমিয়ে|কমিয়ে|না\s+খে|না\s+খাই|stop|bondho|chere|bad\s+di|komiye|quit|without", re.I)
COMPLAINT_REPLY = ("আপনার অসুবিধার জন্য আমরা আন্তরিকভাবে দুঃখিত, আর বিষয়টি জানানোর জন্য ধন্যবাদ। "
                   "আমাদের দায়িত্বশীল ব্যক্তি বিষয়টি দেখে আপনার সঙ্গে যোগাযোগ করবেন।")
MEDICINE_REPLY = ("ওষুধ শুরু, বন্ধ বা কমানোর সিদ্ধান্ত শুধু আপনার চিকিৎসকই দিতে পারেন — অনুগ্রহ করে ডাক্তারের পরামর্শ ছাড়া ওষুধ বন্ধ করবেন না। "
                  "মেডিটেশন মনের প্রশান্তিতে সহায়ক হতে পারে, তবে এটি চিকিৎসার বিকল্প নয়। চাইলে আমাদের একজন অভিজ্ঞ ব্যক্তি আপনার সঙ্গে কথা বলবেন।")


_CALLBACK = re.compile(r"(?:ফোন|কল)\s*(?:করবেন|করুন|করেন|দিবেন|দেবেন|দিন|দিয়েন|করতে\s+বলুন)|কল\s*ব্যাক|কথা\s+বলতে\s+চাই|"
                       r"call\s*me|call\s+back|callback|(?:phone|call)\s+(?:korben|korun|diben|den|dien)|kotha\s+bolte\s+chai", re.I)


def care_reply(text: str, has_phone: bool = False) -> Optional[dict[str, str]]:
    plain = _n(text)
    if _CALLBACK.search(plain) and not _MEDICINE.search(plain):
        return {"intent": "callback", "reply": (
            "জি, অবশ্যই। আমাদের প্রতিনিধি আপনার দেওয়া নম্বরে ফোন করবেন।" if has_phone
            else "জি, অবশ্যই। আপনার মোবাইল নম্বরটি জানাবেন? আমাদের প্রতিনিধি ফোন করবেন।")}
    if _MEDICINE.search(plain) and _STOP_IT.search(plain):
        return {"intent": "health", "reply": MEDICINE_REPLY}
    if _COMPLAINT.search(plain):
        return {"intent": "complaint", "reply": COMPLAINT_REPLY}
    return None


# ── 2. the contact directory ─────────────────────────────────────────────

_CONTACT_WORDS = {_n(w) for w in (
    "অফিস শাখা সেন্টার সেল প্রি-সেল ঠিকানা যোগাযোগ নম্বর নাম্বার ফোন মোবাইল হটলাইন হেল্পলাইন ইমেইল লোকেশন দফতর দপ্তর কেন্দ্র "
    "office branch center centre cell address thikana contact number nambar nombor phone mobile hotline helpline email "
    "location jogajog shakha ofis").split()}
_WHERE_WORDS = {_n(w) for w in "কোথায় কোনখানে কই কাছে কাছাকাছি নিকটস্থ kothay kothai koi where nearest near kache".split()}
_ASK_WORDS = {_n(w) for w in "দিন দেন দাও বলুন জানান জানাবেন চাই কত কি কী আছে লাগবে দরকার din den dao bolun janan chai koto ki ache lagbe dorkar give tell send what".split()}
_TYPE_WORDS = {_n(w) for w in "সেন্টার শাখা সেল প্রি-সেল প্রি কোয়ান্টাম কেন্দ্রীয় দফতর কার্যক্রম ও স্বেচ্ছা সেবা সাপোর্ট বিভাগ কেন্দ্র স্বাস্থ্যসেবা quantum meditation society virtual".split()}
_KIND_WORDS = {_n(w): _n(k) for w, k in {"সেন্টার": "সেন্টার", "center": "সেন্টার", "centre": "সেন্টার", "শাখা": "শাখা", "branch": "শাখা",
                                           "shakha": "শাখা", "সেল": "সেল", "cell": "সেল"}.items()}
# countries / cities abroad as guests write them in Bangla -> the word in the (English) names of those centres
_ABROAD = {_n(k): v for k, v in {
    "কানাডা": "canada", "টরন্টো": "toronto", "অটোয়া": "ottawa", "আমেরিকা": "usa", "যুক্তরাষ্ট্র": "usa", "নিউইয়র্ক": "york",
    "নিউ ইয়র্ক": "york", "লন্ডন": "london", "ইংল্যান্ড": "england", "যুক্তরাজ্য": "england", "ইউকে": "england", "uk": "england",
    "অস্ট্রেলিয়া": "australia", "সিডনি": "sydney", "মেলবোর্ন": "melbourne", "জার্মানি": "germany", "ফ্রান্স": "france",
    "প্যারিস": "paris", "মালয়েশিয়া": "malaysia", "কুয়ালালামপুর": "kuala", "দুবাই": "uae", "আবুধাবি": "abu", "আমিরাত": "uae",
    "সুইজারল্যান্ড": "switzerland", "ফিনল্যান্ড": "finland", "america": "usa", "us": "usa"}.items()}
# a service with its own office: these words pick its row
_SERVICES = [
    (("রক্ত", "রক্তদান", "blood", "rokto", "roktodan", "ল্যাব", "lab", "ব্লাড"), "রক্তদান"),
    (("দাফন", "dafon", "burial", "কাফন", "জানাজা"), "দাফন"),
    (("হেড", "head", "কেন্দ্রীয়", "kendrio", "প্রধান", "main", "হেডঅফিস", "headoffice"), "কেন্দ্রীয় দফতর"),
    (("কোয়ান্টামম", "quantumom", "quantamom"), "কোয়ান্টামম"),
    (("স্বাগতায়ন", "shagatayan"), "স্বাগতায়ন"),
]


def _latin_places() -> dict[str, str]:
    out = {latin: _n(bn) for latin, bn in builtin_data._PLACES.items()}
    for bn, latin in social_ai._DISTRICTS.items():
        for name in latin.split():
            out.setdefault(name.replace(".", ""), _n(bn))
    return out


_LATIN = _latin_places()


def _row_places(row: dict[str, str]) -> tuple[set[str], set[str]]:
    """(words of the row's own name, words of its district / area) — what a guest may call it."""
    name = {w for w in _words(row.get("name", "")) if w not in _TYPE_WORDS and len(w) >= 2}
    alias = (row.get("email") or "").split("@")[0].lower()
    if alias and alias not in ("info", "blood", "dafon", "webmaster"):
        name.add(alias)  # banani@…, agrabad@… : how the branch is spelled in English
    # the district / city / continent only — "ঢাকা বিভাগ" would make every office of the division "in Dhaka"
    near = ", ".join(part for part in (row.get("area") or "").split(",") if "বিভাগ" not in part)
    area = {w for w in _words(near) if w not in _TYPE_WORDS and len(w) >= 2}
    return name, area


def _fmt_contact(row: dict[str, str], full: bool) -> str:
    kind = row.get("type") or ""
    head = row.get("name", "") + (f" ({kind})" if kind and kind not in row.get("name", "") and kind != "বিশেষ সেবা" else "")
    lines = [f"• {head}"]
    if row.get("address"):
        lines.append(f"  ঠিকানা: {row['address']}")
    numbers = "; ".join(x for x in (row.get("mobile"), row.get("phone")) if x)
    if numbers:
        lines.append(f"  ফোন: {numbers}")
    if full and row.get("email"):
        lines.append(f"  ই-মেইল: {row['email']}")
    if full and row.get("map"):
        lines.append(f"  ম্যাপ: {row['map']}")
    return "\n".join(lines)


def contacts_reply(db: Session, text: str) -> Optional[str]:
    from . import social_bot

    if social_bot.find_phone(text)[0] or social_bot.find_name(text):
        return None  # the guest is GIVING their number / name, not asking for ours
    rows = builtin_data.rows_of(db, "contacts")
    if not rows:
        return None
    words = [_n(w) for w in _words(text)]
    forms: set[str] = set()
    for w in words:
        forms |= _forms(w)
        if w in _LATIN:
            forms.add(_LATIN[w])
    forms |= {_ABROAD[w] for w in list(forms) if w in _ABROAD}
    has_contact = bool(forms & _CONTACT_WORDS)
    has_where = bool(forms & _WHERE_WORDS)
    asks = has_where or bool(forms & _ASK_WORDS) or "?" in text
    service = next((needle for keys, needle in _SERVICES if any(_n(k) in forms for k in keys)), None)
    page = builtin_data.PUBLIC_PAGE["contacts"]

    if service and (has_contact or has_where):
        hit = [r for r in rows if _n(service) in _n(r.get("name", ""))]
        if hit:
            return "\n".join(_fmt_contact(r, True) for r in hit[:2])

    by_name, by_area = [], []
    for row in rows:
        name, area = _row_places(row)
        if forms & name:
            by_name.append(row)
        elif forms & area:
            by_area.append(row)
    kinds = {_KIND_WORDS[w] for w in forms if w in _KIND_WORDS}
    exact = [r for r in by_name if any(k in _n(r.get("name", "")) for k in kinds)]
    if exact:  # "মিরপুর সেন্টারের ঠিকানা" is that one office, not every office of the area
        by_name, by_area = exact[:3], []
    found = by_name + by_area
    if found and (has_contact or has_where):
        shown = found[:MAX_ROWS]
        out = "\n".join(_fmt_contact(r, len(shown) == 1) for r in shown)
        if len(found) > len(shown):
            out += f"\n\nএই এলাকায় মোট {_bn(len(found))}টি ঠিকানা আছে। সব ঠিকানা: {page}"
        return out
    if has_contact and asks and not found:
        place = next((w for w in words if w in _LATIN), None) or social_ai.find_district(text)
        head = next((r for r in rows if r.get("type") == "কেন্দ্রীয় দফতর"), rows[0])
        if place:  # a place we have no office in: say so, never pass another office off as theirs
            return (f"দুঃখিত, ওই এলাকায় আমাদের কোনো শাখার ঠিকানা তালিকায় পাইনি। সব শাখার ঠিকানা: {page}\n\n"
                    f"কেন্দ্রীয় দফতর:\n{_fmt_contact(head, False)}")
        return (f"{_fmt_contact(head, True)}\n\nআপনি কোন জেলা / এলাকায় থাকেন জানালে কাছের শাখার ঠিকানা দিতে পারব। "
                f"সব শাখার ঠিকানা: {page}")
    return None


_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def _bn(number: Any) -> str:
    return str(number).translate(_BN_DIGITS)


# ── 3. programs ──────────────────────────────────────────────────────────

_LIST_WORDS = re.compile(r"তালিকা|লিস্ট|list|কী\s*কী|কি\s*কি|ki\s*ki|কোন\s*কোন|kon\s*kon|সব|shob|all", re.I)
_PROGRAM = re.compile(social_ai._nukta(r"প্রোগ্রাম|অনুষ্ঠান|ইভেন্ট|আয়োজন|কোর্স|ওরিয়েন্টেশন|সাদাকায়ন|program|programme|progam|porogram|prgram|progrm|event|course|orientation|sadakaion"), re.I)


def wants_program_list(text: str) -> bool:
    from . import program_sheet

    plain = _n(text)
    if not _PROGRAM.search(plain):
        return False
    return bool(social_ai.asks_schedule(text) or _LIST_WORDS.search(plain) or program_sheet.parse_when(text)[0]
                or (program_sheet.district_of(text) and re.search(social_ai._nukta(r"কবে|কখন|কোথায়|আছে|হবে|kobe|kokhon|kothay|ache|hobe|when|where"), plain)))


def _fmt_program(p: dict[str, str]) -> str:
    from datetime import date

    from . import ai_time

    def day(value: str) -> str:
        try:
            return ai_time.bangla_date(date.fromisoformat((value or "")[:10]))
        except ValueError:
            return value or ""

    when = day(p.get("start", ""))
    if p.get("end") and p.get("end") != p.get("start"):
        when += f" থেকে {day(p['end'])}"
    lines = [f"• {p.get('title', '')}" + (f" — {when}" if when else "") + (f", {p['time']}" if p.get("time") else "")]
    place = p.get("venue") or p.get("district")
    if place:
        lines.append(f"  স্থান: {place}")
    if p.get("who"):
        lines.append(f"  অংশ নিতে পারেন: {p['who'][:160]}")
    from . import program_sheet

    lines.append(f"  বিস্তারিত / রেজিস্ট্রেশন: {program_sheet.link_for(p)}")
    return "\n".join(lines)


# the guest wants EVERY program (names / dates): only then the whole list — otherwise one program (user's rule)
_ALL_PROGRAMS = re.compile(
    r"(?<![\wঀ-৿])(?:তালিকা|লিস্ট|list|কী\s*কী|কি\s*কি|ki\s*ki|কোন\s*কোন|kon\s*kon|কোনগুলো|সব|সকল|সবগুলো|সবগুলি|"
    r"shob|sob|sobgula|shobgula|all|every)(?![\wঀ-৿])", re.I)
# "kivabe attend korbo / korte chai / kothay hobe": about one program the guest names
_ABOUT_ONE = re.compile(social_ai._nukta(r"কিভাবে|কীভাবে|কি\s*ভাবে|kivabe|kibhabe|ki\s*vabe|attend|apply|join|অংশ\s*নি|যোগ\s*দি|করতে\s*চাই|korte\s*chai|"
                        r"রেজিস্ট্রেশন|রেজিস্টার|register|ভর্তি|vorti|কোথায়|kothay|kothai|কবে|kobe|কখন|kokhon|when|where|how"), re.I)  # pattern in the same য় form as _n(text)


def wants_all_programs(text: str) -> bool:
    return bool(_ALL_PROGRAMS.search(_n(text)))


def _one_or_all(rows: list[dict[str, str]], all_: bool, head: str, named: bool) -> str:
    """The whole list (up to MAX_ROWS) when the guest asked for all; else the first one and one short line about the rest."""
    if all_:
        return head + "\n" + "\n".join(_fmt_program(p) for p in rows[:MAX_ROWS])
    out = _fmt_program(rows[0])
    rest = rows[1:]
    if rest and named and len(rest) <= 2:  # same name, another batch (মহিলা / পুরুষ): just its name
        out += "\n\nএকই ধরনের আরেকটি: " + "; ".join(p.get("title", "") for p in rest)
    elif rest:
        out += f"\n\nআরও {_bn(len(rest))}টি প্রোগ্রাম আছে — সব জানতে চাইলে লিখুন \"সব প্রোগ্রাম\"।"
    return out


def program_reply(db: Session, cfg: dict[str, Any], text: str) -> Optional[str]:
    from . import program_sheet

    about_one = bool(_ABOUT_ONE.search(_n(text)))
    named = program_sheet.named_programs(db, text) if about_one or social_ai.asks_schedule(text) else []
    # "কোর্স কোথায় হবে?" / "course kobe?": no program named, only "course" — the course, not the first program of
    # the list and not "no information" (guest bug, 9 Dec 2026). A registration ask keeps its own reply below.
    # a program the guest NAMES and asks about ("…ওরিয়েন্টেশন-পুরুষ … kivabe apply korbo?"): that program first, even
    # when the message also has a month / list word (its date copied in) — only "সব / list" gets the list
    if named and about_one and not wants_all_programs(text):
        return _one_or_all(named, False, "", True)
    if (not named and (about_one or social_ai.asks_schedule(text)) and not wants_all_programs(text)
            and not _REGISTER.search(_n(text)) and not program_sheet.district_of(text)):
        courses = program_sheet.course_programs(db, text)
        if courses:
            return _one_or_all(courses, False, "", True)
    if not wants_program_list(text):
        return _one_or_all(named, False, "", True) if named and about_one else None
    result = program_sheet.search(db, text)
    all_ = wants_all_programs(text)
    asked = " ".join(x for x in (result["district"], result["label"]) if x)
    if result["matches"]:
        head = f"{asked}-এর প্রোগ্রাম:" if asked else "আমাদের আসন্ন প্রোগ্রাম:"
        return _one_or_all(result["matches"], all_, head, result.get("named", False))
    if result["nearest"]:
        return ((f"{asked}-এ ঠিক মিলে এমন কোনো প্রোগ্রাম এই মুহূর্তে তালিকায় নেই। " if asked else "")
                + ("কাছাকাছি প্রোগ্রামগুলো:\n" + "\n".join(_fmt_program(p) for p in result["nearest"][:4]) if all_
                   else "সবচেয়ে কাছের প্রোগ্রাম:\n" + _one_or_all(result["nearest"], False, "", False)))
    return social_ai.schedule_reply(db, cfg, text)  # no program sheet: the published events of this app


_REGISTER = re.compile(r"রেজিস্ট্রেশন|রেজিস্টার|নিবন্ধন|ভর্তি|অংশ\s+নিতে\s+চাই|কোর্স\s+করতে\s+চাই|যোগ\s+দিতে\s+চাই|registration|register|admission|"
                       r"vorti|bhorti|course\s+korte\s+chai|join\s+korte\s+chai|enrol", re.I)
EVENT_SITE = "https://event.quantummethod.org.bd/bn"


def registration_reply(db: Session, cfg: dict[str, Any], text: str) -> Optional[str]:
    """ "কোর্সে রেজিস্ট্রেশন করতে চাই": the open programs that fit, each with its own registration link."""
    from . import program_sheet

    if not _REGISTER.search(_n(text)):
        return None
    result = program_sheet.search(db, text)
    rows = result["matches"] or result["nearest"]
    if re.search(r"কোর্স|course", _n(text)):  # "কোর্সে রেজিস্ট্রেশন": the courses, not every program on the list
        courses = [p for p in (result["matches"] + result["nearest"] + sorted(program_sheet._rows(db), key=lambda p: p.get("start", "")))
                   if re.search(r"কোর্স|course", _n(p.get("title", "") + " " + p.get("kind", "")))
                   and program_sheet.is_open(p)]  # not the ones already running
        rows = list({p.get("link") or p.get("title"): p for p in courses}.values()) or rows
    if not rows:
        return social_ai.schedule_reply(db, cfg, text)
    if wants_all_programs(text):
        return ("রেজিস্ট্রেশনের জন্য নিচের প্রোগ্রামের লিংকে যান:\n" + "\n".join(_fmt_program(p) for p in rows[:3])
                + f"\n\nসব প্রোগ্রাম ও রেজিস্ট্রেশন: {EVENT_SITE}")
    return "রেজিস্ট্রেশনের জন্য প্রোগ্রামের লিংকে যান:\n" + _fmt_program(rows[0]) + f"\n\nঅন্য প্রোগ্রাম: {EVENT_SITE}"


# ── 4. books ─────────────────────────────────────────────────────────────

_BOOK = re.compile(r"বই|পুস্তক|গ্রন্থ|\bboi\b|\bbook|\bbooks\b", re.I)
_BOOK_GENERIC = {_n(w) for w in "বই বইয়ের বইটি বইটা পুস্তক কোয়ান্টাম মেথড ফাউন্ডেশন নিত্যদিন শত বাণী পর্ব book books boi quantum the of".split()}


def _book_line(b: dict[str, str]) -> str:
    return f"• {b.get('title', '')}" + (f" — {b['price']}" if b.get("price") else "")


def books_reply(db: Session, text: str, only_specific: bool = False) -> Optional[str]:
    if not _BOOK.search(_n(text)):
        return None
    books = builtin_data.rows_of(db, "books")
    if not books:
        # the book list was removed by the user (11 Dec 2026): no prices from memory — the publication site instead
        site = next((r for r in link_rows(db) if "publication." in r["link"]), None)
        if site is None:
            return None
        return ("আমাদের প্রকাশিত সব বই, মূল্য ও পড়ার লিংক প্রকাশনার সাইটে পাবেন: " + site["link"]
                + "\nকোনো বইয়ের দাম বা বিস্তারিত জানতে সাইটটি দেখুন, অথবা দায়িত্বশীল ব্যক্তি আপনাকে জানাবেন।")
    forms: set[str] = set()
    for w in _words(text):
        forms |= _forms(_n(w))
    forms -= _BOOK_GENERIC
    titles = [{t for w in _words(book.get("title", "")) for t in _forms(_n(w))} - _BOOK_GENERIC for book in books]
    in_titles: dict[str, int] = {}
    for title in titles:
        for word in title:
            in_titles[word] = in_titles.get(word, 0) + 1
    scored = []
    rare = False
    for book, title in zip(books, titles):
        common = {w for w in forms & title if len(w) >= 3}
        if common:
            scored.append((len(common) / max(len({w for w in title if len(w) >= 3}), 1), len(common), book))
            # one word that only this book (or one more) has in its name — "কণিকা", "শুদ্ধাচার" — names the book
            rare = rare or any(len(w) >= 4 and in_titles.get(w, 0) <= 2 for w in common)
    scored.sort(key=lambda x: (-x[1], -x[0]))
    page = builtin_data.PUBLIC_PAGE["books"]
    if scored and (scored[0][1] >= 2 or scored[0][0] >= 0.5 or rare):
        best = [b for _share, n, b in scored if n == scored[0][1]][:3]
        lines = []
        for b in best:
            lines.append(_book_line(b) + (f" ({b['language']})" if b.get("language") else "")
                         + (f"\n  বিস্তারিত: {b['link']}" if b.get("link") else ""))
        return "\n".join(lines)
    if only_specific:
        return None
    return ("আমাদের প্রকাশিত কিছু বই:\n" + "\n".join(_book_line(b) for b in books[:8])
            + f"\n\nসব বইয়ের তালিকা, মূল্য ও পড়ার লিংক: {page}")


# ── 7. site links ────────────────────────────────────────────────────────

# extra words guests use for each site (keyed by the site's English name in the sheet)
_LINK_WORDS = {
    "blood": "রক্ত রক্তদান রক্তদাতা ব্লাড blood rokto roktodan donor",
    "zakat": "যাকাত জাকাত zakat jakat",
    "charity": "দান অনুদান সদকা সাদাকা মাটির ব্যাংক charity donation",
    "donate online": "দান পেমেন্ট বিকাশ donate payment bkash",
    "cosmo school": "কসমো স্কুল কলেজ ভর্তি cosmo school college",
    "quantumom": "কোয়ান্টামম লামা quantumom lama",
    "meditation": "মেডিটেশন ধ্যান meditation dhyan",
    "yoga": "ইয়োগা যোগ ব্যায়াম yoga",
    "heart": "হৃদরোগ হার্ট heart",
    "event": "প্রোগ্রাম ইভেন্ট সময়সূচি event schedule",
    "publication": "প্রকাশনা বুলেটিন ব্রোশিউর অডিও publication bulletin",
    "book": "বই book boi",
    "question": "প্রশ্নোত্তর প্রশ্ন উত্তর",
    "al quran": "কোরআন কুরআন quran",
    "hadith": "হাদীস হাদিস hadith hadis",
    "ramadan": "রমজান রোজা ইফতার সেহরি ramadan",
    "student": "শিক্ষার্থী ছাত্র ছাত্রী student",
    "family": "পরিবার দাম্পত্য সন্তান family",
    "healing": "হিলিং নিরাময় healing",
    "autosuggestion": "অটোসাজেশন autosuggestion",
    "sadakaion": "সাদাকায়ন sadakaion",
    "video": "ভিডিও video",
    "contacts": "ঠিকানা যোগাযোগ শাখা address contact branch",
    "quantum method": "ওয়েবসাইট সাইট website site",
}
_LINK_GENERIC = {_n(w) for w in "অনলাইন অনলাইনে online al the of কোয়ান্টাম quantum".split()}
_LINK_ASK = re.compile(r"লিংক|লিঙ্ক|ওয়েবসাইট|সাইট|link|website|\bsite\b|url", re.I)


def first_link(text: str) -> str:
    match = re.search(r"https?://[^\s)\]]+", text or "")
    return match.group(0).rstrip(".,;।") if match else ""


def link_rows(db: Session) -> list[dict[str, str]]:
    """Our service sites (donate, blood, zakat, school …): since 11 Dec 2026 Q&A entries (category
    builtin_data.LINK_CATEGORY, tag service-link), made from the removed website-links sheet."""
    out = []
    for qa in (db.query(models.SocialQA).filter(models.SocialQA.category == builtin_data.LINK_CATEGORY,
                                               models.SocialQA.deleted_at.is_(None), models.SocialQA.enabled.is_(True),
                                               models.SocialQA.status == "active").all()):
        link = first_link(qa.answer)
        if not link or builtin_data.LINK_TAG not in (qa.tags or []):
            continue
        title = re.split(r" — | \(", qa.question or "")[0].strip()
        out.append({"title": title, "english": qa.keywords or "", "about": qa.answer or "", "link": link})
    return out


def best_link(db: Session, text: str) -> Optional[dict[str, str]]:
    """The site of quantummethod.org.bd that is about what the guest wrote (None when nothing clearly fits)."""
    links = builtin_data.rows_of(db, "links") or link_rows(db)
    if not links:
        return None
    forms: set[str] = set()
    for w in social_ai.content_terms(text):
        forms |= _forms(_n(w))
    if forms & {"রক্ত", "rokto", "blood", "ব্লাড"}:  # "rokto dan" = রক্তদান; "dan" alone = দান (charity), never blood
        forms.add("রক্তদান")
    best, best_score = None, 0.0
    for row in links:
        strong = {_n(w) for w in _words(row.get("title", "")) + _words(row.get("english", ""))}
        strong -= {_n(w) for w in "link লিংক website ওয়েবসাইট".split()}
        strong |= {_n(w) for w in _LINK_WORDS.get(_n(row.get("english", "")), "").split()}
        strong -= _LINK_GENERIC
        weak = {_n(w) for w in _words(row.get("about", ""))}
        score = len({w for w in forms & strong if len(w) >= 3}) + 0.25 * len({w for w in forms & weak if len(w) >= 4})
        if score and re.match(r"https?://[^/]+/?(bn/?)?$", row.get("link", "")):
            score += 0.1  # a tie goes to the main site, not a special page (11 Dec 2026: "dan" gave the Ramadan page)
        if score > best_score:
            best, best_score = row, score
    return best if best_score >= 1 else None


def link_line(row: dict[str, str]) -> str:
    return f"{row.get('title', '')}: {row.get('link', '')}"


def facts(db: Session, cfg: dict[str, Any], text: str, access: dict[str, bool]) -> str:
    """Everything our own lists say about this message — for the MODEL (it writes the reply, these are its facts).
    Exactly what the no-model engine would answer with, so a model never knows less than no model."""
    parts = []
    if access.get("contacts"):
        found = contacts_reply(db, text)
        if found:
            parts.append("CONTACT LIST (our offices that match the question — give these addresses / numbers):\n" + found)
    if access.get("programs") and access.get("send_programs"):
        found = program_reply(db, cfg, text) or registration_reply(db, cfg, text)
        if found:
            parts.append("PROGRAMS THAT MATCH:\n" + found)
    if access.get("books"):
        found = books_reply(db, text)
        if found:
            parts.append("BOOK LIST:\n" + found)
    if access.get("links") and access.get("send_links"):
        link = best_link(db, text)
        if link:
            parts.append("OUR WEB PAGE ABOUT THIS (give it when the guest wants to read more / do it online): " + link_line(link))
    if not parts:
        return ""
    return ("DIRECTORY DATA (looked up in our own lists for THIS message; verified and public — when it answers the "
            "question, answer from it; never say you have no information about something that is listed here):\n"
            + "\n\n".join(parts))


# ── the engine ───────────────────────────────────────────────────────────


def answer(db: Session, cfg: dict[str, Any], contact: models.SocialContact, text: str, hits: list[dict[str, Any]],
           sheets: list[dict[str, Any]], access: dict[str, bool]) -> Optional[dict[str, Any]]:
    """{"mode", "reply", "used_ids", "answered"} or None. `answered` False = only a pointer (a link) could be given."""
    if access.get("contacts"):
        reply = contacts_reply(db, text)
        if reply:
            return {"mode": "directory", "reply": reply, "used_ids": [], "answered": True}
    if access.get("programs") and access.get("send_programs"):
        reply = program_reply(db, cfg, text) or registration_reply(db, cfg, text)
        if reply:
            return {"mode": "schedule", "reply": reply, "used_ids": [], "answered": True}
    if access.get("books"):
        reply = books_reply(db, text, only_specific=not _LIST_WORDS.search(_n(text)))
        if reply:
            return {"mode": "directory", "reply": reply, "used_ids": [], "answered": True}
    link = best_link(db, text) if access.get("links") and access.get("send_links") else None
    if access.get("qa"):
        for hit in hits[:3]:
            if hit.get("var_problems") or not social_ai.confident(db, text, hit):
                continue
            reply = social_ai.short_answer(hit["answer"])
            if link and link.get("link") and link["link"] not in reply:
                reply += f"\n\nবিস্তারিত: {link['link']}"
            return {"mode": "rag", "reply": reply, "used_ids": [hit["id"]], "answered": True}
    if access.get("books"):
        reply = books_reply(db, text)
        if reply:
            return {"mode": "directory", "reply": reply, "used_ids": [], "answered": True}
    own = [r for r in sheets if r.get("slug") not in builtin_data.SLUGS and r.get("slug") != "programs" and r["score"] >= 0.5]
    if own:
        return {"mode": "rag", "reply": "আমাদের তথ্য অনুযায়ী:\n" + "\n".join(f"• {r['text'][:400]}" for r in own[:3]),
                "used_ids": [], "answered": True}
    if link:
        if _LINK_ASK.search(_n(text)):
            return {"mode": "directory", "reply": f"এই লিংকে পাবেন — {link_line(link)}", "used_ids": [], "answered": True}
        return {"mode": "links", "used_ids": [], "answered": False,
                "reply": f"এ বিষয়ে বিস্তারিত তথ্য আমাদের ওয়েবসাইটে পাবেন — {link_line(link)}"}
    return None
