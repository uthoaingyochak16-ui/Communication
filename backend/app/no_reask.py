"""Never ask a guest again for what their profile already has — enforced on the reply itself.

The prompt says so, but the model still copies knowledge texts like "আপনার নাম ও মোবাইল নম্বর জানালে তিনি যোগাযোগ
করবেন". So every reply (model, fallback, ready texts) passes through `clean()` before it is sent: a clause that asks for
a detail we have is replaced by "we will contact you on the number you gave" (or asks only for what is missing).
Regression cases: backend/regression/check_no_reask.py.
"""
from __future__ import annotations

import re
from typing import Callable

_FIELDS = {
    # "জেলার নাম" / "প্রোগ্রামের নাম" are not the guest's name
    "name": re.compile(r"(?<!জেলার )(?<!এলাকার )(?<!প্রোগ্রামের )(?<!কোর্সের )নাম(?=$|[\s,।?!]|টি|টা|ও|এবং)|\bnam\b|\bname\b", re.I),
    "phone": re.compile(r"(?<!ব্যাচ )(?<!আইডি )(?<!রেজিস্ট্রেশন )(?:নম্বর|নাম্বার)|নং|মোবাইল|হোয়াটসঅ্যাপ|ফোন\s*নম্বর|\bnumber\b|\bnambar\b|\bmobile\b|\bphone\b", re.I),
    "district": re.compile(r"জেলা|এলাকা|শহর|জায়গা|জায়গা|কোথায়\s+থাকেন|কোথায়\s+থাকেন|ঠিকানা|লোকেশন|\bdistrict\b|\bjela\b|\bzila\b|"
                          r"\belaka\b|\bshohor\b|\bcity\b|\barea\b|\blocation\b|\bkothay\s+thaken\b|where\s+do\s+you\s+live", re.I),
    "email": re.compile(r"ই-?মেইল|\bemail\b|\be-mail\b", re.I),
    "age": re.compile(r"বয়স|বয়স|\bage\b|\bboyos\b|\bboyosh\b", re.I),
    "profession": re.compile(r"পেশা|কী\s+করেন|কি\s+করেন|\bprofession\b|\bpesha\b|\boccupation\b", re.I),
}
# asking / requesting verbs (Bangla, Banglish, English)
_ASK = re.compile(
    r"জানালে|জানান|জানাবেন|জানাতে|জানাবে|দিলে|দিন|দেবেন|দিবেন|দেন\b|পাঠান|পাঠালে|পাঠাবেন|লিখুন|লিখে\s+দিন|লিখবেন|শেয়ার|"
    r"বলুন|বলবেন|বললে|প্রয়োজন|দরকার|লাগবে|কী\s?\?|কি\s?\?|"
    r"\bjanan\b|\bjanaben\b|\bdin\b|\bdiben\b|\bdile\b|\bshare\b|\bsend\b|\bprovide\b|\bgive\b|\bplease\b",
    re.I,
)
# the clause says we HAVE it (not asking): keep
_HAVE = re.compile(r"আছে|পেয়েছি|পেয়েছি|দিয়েছেন|দেওয়া|দেয়া|সংরক্ষিত|রেখেছি|got|have\s+your", re.I)
_LABEL = {"name": "নাম", "phone": "মোবাইল নম্বর", "district": "জেলা", "email": "ই-মেইল", "age": "বয়স", "profession": "পেশা"}
CONTACT_LINE = "আমাদের দায়িত্বশীল ব্যক্তি আপনার দেওয়া নম্বরে যোগাযোগ করবেন"


# a sentence that only makes sense after the question before it ("তা জানালে …", "জানালে …", "তাহলে …")
_LEANS_ON_QUESTION = re.compile(r"^(?:(?:তা|এটা|সেটা|এটি|সেটি|এ\s+তথ্য|এই\s+তথ্য)\s+)?(?:জানালে|জানাতে\s+পারলে|বললে|দিলে|পেলে)|^তাহলে",
                                re.I)
# the question is about the guest's own place ("আপনি কোন জেলায় থাকেন", "আপনার এলাকা", "where do you live")
_ABOUT_GUEST = re.compile(r"আপনি|আপনার|আপনাদের|থাকেন|apni|apnar|thaken|\byou\b|\byour\b", re.I)
_PROMISE = re.compile(r"যোগাযোগ|ফোন\s+করব|কল\s+করব|jogajog|contact", re.I)


def _asked(clause: str) -> set[str]:
    if len(re.findall(r"[\d০-৯]", clause)) >= 5:  # it gives a number (our office phone), it does not ask for one
        return set()
    if _HAVE.search(clause):
        return set()
    question = clause.rstrip().endswith("?")
    if not (_ASK.search(clause) or question):
        return set()
    found = {f for f, rx in _FIELDS.items() if rx.search(clause)}
    if "district" in found and not _ABOUT_GUEST.search(clause):
        found.discard("district")  # a place question that is not about where the guest lives
    return found


def clean(reply: str, known: Callable[[str], bool]) -> str:
    """`known(field)` -> whether the profile has it. Returns the reply without requests for known details."""
    if not reply:
        return reply
    # links are kept whole: "…/register?q=12" was cut at its "?" and got a space put in ("register? q=12" — dead link)
    links: list[str] = []

    def _hold(match: "re.Match[str]") -> str:
        links.append(match.group(0))
        return f"\x00{len(links) - 1}\x00"

    reply = re.sub(r"https?://[^\s<>\"'\u0980-\u09ff]+", _hold, reply)
    out_text = _clean(reply, known)
    return re.sub(r"\x00(\d+)\x00", lambda m: links[int(m.group(1))], out_text)


# "নাম, মোবাইল নম্বর এবং কোন ব্যাচে …": a name / phone in a list that goes on with something else
_IN_LIST = re.compile(r"(?<!জেলার )(?<!এলাকার )(?<!প্রোগ্রামের )(?<!কোর্সের )(?<![\u0980-\u09ff])(?:(?:পূর্ণ|পুরো)\s+)?"
                      r"(?:(?P<name>নাম)|(?:(?:মোবাইল|ফোন|হোয়াটসঅ্যাপ)\s*)?(?:নম্বর|নাম্বার)|মোবাইল)"
                      r"\s*(?:,\s*(?:ও|এবং|আর)?|ও|এবং|আর)\s+(?!জানা|দিন|দেবেন|দিবেন|দিলে|পাঠা|লিখ|বল|শেয়ার)")


# The guest sees only our text — no buttons, and a link shows only if we write the full URL. So "নিচের বাটনে ক্লিক করুন",
# "এই লিংকে ক্লিক করুন" (with no URL in the sentence) point at something that is not there (user report 29 Dec 2026).
_PHANTOM_BUTTON = re.compile(r"বাটন|button", re.I)
_PHANTOM_LINK = re.compile(
    r"(?:নিচ(?:ের|ে)?|নীচ(?:ের|ে)?|নিম্ন(?:ের)?|উপর(?:ের|ে)?|পরের|এই|below|above|following)\s*"
    r"[^।?!\n]{0,24}?(?:লি[ংঙ]?ক|link|অপশন|option)", re.I)
_HAS_URL = re.compile(r"https?://", re.I)


def strip_phantom_links(text: str) -> str:
    """Drop a sentence that tells the guest to click a 'button' or 'the link below/above' but carries no URL — a UI
    element guest channels never render. A sentence with a real https:// link stays. "" when the whole reply was that."""
    if not text:
        return text
    kept = [s for s in re.split(r"(?<=[।?!\n])", text)
            if _HAS_URL.search(s) or not (_PHANTOM_BUTTON.search(s) or _PHANTOM_LINK.search(s))]
    return "".join(kept).strip()


# A cold "I have no data / info / answer on this" line makes the guest feel they are talking to a bot and lose interest
# (user request 29 Dec 2026). It is replaced by a warm line (a real "we don't have X" answer — হোস্টেল নেই, আসন নেই — stays).
_COLD_NO_DATA = re.compile(
    r"(?:তথ্য|ডেটা|ইনফরমেশন|information|data|আইডিয়া|ধারণা|উত্তর|জবাব)[^।?!\n]{0,22}?(?:নেই|নাই|পাইনি|পাচ্ছি\s*না|nei|nai|painai|pacchi\s*na)"
    r"|আমার\s*কাছে[^।?!\n]{0,18}?(?:নেই|নাই)"
    r"|(?:উত্তর|জবাব)[^।?!\n]{0,18}?(?:দিতে\s*পারছি\s*না|দিতে\s*পারব\s*না)"
    r"|(?:জানা\s*নেই|জানি\s*না|জানা\s*নাই|অজানা|jani\s*na|jana\s*nei|jana\s*nai|data\s*nei|tottho\s*nei|idea\s*nei)",
    re.I)


# what is not an answer by itself: a question, a promise, a thank-you, an offer
_NOT_ANSWER = re.compile(r"\?|জানালে|চাইলে|জানাবেন|প্রতিনিধি|সহকর্মী|দায়িত্বশীল|সালামু|ধন্যবাদ|দুঃখিত|স্বাগত|সাহায্য|তথ্য নিয়েছি")
_COLD_SPAN = re.compile(rf"\s*(?:(?:আমাদের|আমার|কাছে|এখন|কোনো|কোন|নিশ্চিত|নির্দিষ্ট|বিস্তারিত)\s+)*(?:{_COLD_NO_DATA.pattern})(?=[।!\s]*$)", re.I)
_GENERIC_NO_DATA = re.compile(r"এ(?:ই|র)?\s*(?:বিষয়ে|বিষয়টি|ব্যাপারে|বাইরে)|আমার\s*কাছে|জানি\s*না")


def warm_no_data(text: str, warm: str) -> str:
    """Replace a cold "no data / no answer on this" sentence with the warm line `warm` (a human, caring tone). Keeps a
    real "we don't have X" answer and anything else; collapses several cold sentences into one warm line."""
    if not text or not warm:
        return text
    out: list[str] = []
    changed = False
    parts = re.split(r"(?<=[।?!\n])", text)
    # the rest already answers: "এ বিষয়ে নিশ্চিত করে বলতে পারছি না" in the middle of it made a right answer look wrong
    # (real-model test 30 Dec 2026) → a general line goes; one that names what is missing keeps its subject, warmer
    answered = any(len(s.strip()) >= 25 and not _COLD_NO_DATA.search(s) and not _NOT_ANSWER.search(s) for s in parts)
    for s in parts:
        # "ফি / স্থান … আমাদের তালিকায় নেই" names a specific missing field — keep it (it is informative), warm only the
        # generic "এ বিষয়ে তথ্য নেই / আমার কাছে ডেটা নেই"
        if _COLD_NO_DATA.search(s) and not _HAS_URL.search(s) and "তালিকা" not in s:
            if answered:
                if _GENERIC_NO_DATA.search(s):
                    changed = True
                else:
                    out.append(_COLD_SPAN.sub(" এখনই নিশ্চিত করে বলতে পারছি না", s, count=1))
                    changed = True
            elif not changed:
                out.append(s[:len(s) - len(s.lstrip())] + warm)
                changed = True
        else:
            out.append(s)
    res = "".join(out).strip()
    return res if res else warm


def _without_known(clause: str, known: Callable[[str], bool]) -> str:
    """The clause without the name / phone we have; what else it asks or tells stays ("কোন ব্যাচ", "১০০ টাকা লাগে")."""
    out = _IN_LIST.sub(lambda m: "" if known("name" if m.group("name") else "phone") else m.group(0), clause)
    return re.sub(r"আপনার(?=\s+(?:কোন|কবে|কোথায়|কত)\s)", "আপনি", out) if out != clause else clause


def _clean(reply: str, known: Callable[[str], bool]) -> str:
    sentences = re.findall(r"\s*[^।?!;\n]*[।?!;]?\n?", reply)
    sentences = [x for x in sentences if x]
    said_contact = CONTACT_LINE in reply
    out: list[str] = []
    dropped = False  # the sentence before was a question we took out
    for idx, sentence in enumerate(sentences):
        lead = sentence[:len(sentence) - len(sentence.lstrip())]
        body = sentence.strip()
        if not body:
            out.append(sentence)
            continue
        # "আপনি কোন জেলায় থাকেন? তা জানালে … জানাতে পারব।": the question went, so its "তা জানালে" goes too —
        # left alone it was a broken sentence (guest bug 11 Dec 2026)
        if dropped and _LEANS_ON_QUESTION.match(body):
            dropped = False
            continue
        dropped = False
        end = body[-1] if body[-1] in "।?!;" else ""
        core = body[:-1] if end else body
        # "X, অথবা Y" / "X or Y": each choice on its own; a plain list ("নাম, ফোন ও জেলা") stays one clause
        parts = re.split(r"(,?\s+অথবা\s+|,?\s+or\s+)", core)
        kept: list[str] = []
        changed = False
        for i in range(0, len(parts), 2):
            clause = parts[i]
            asked = _asked(clause + (end if i == len(parts) - 1 else ""))
            missing = [f for f in ("name", "phone", "district", "email") if f in asked and not known(f)]
            if not asked or len(missing) == len(asked):
                kept.append(clause)
                continue
            changed = True
            shorter = _without_known(clause, known)
            if shorter != clause and _asked(shorter + (end if i == len(parts) - 1 else "")) <= set(missing):
                kept.append(shorter)  # the whole sentence went before, with the fee it told (28 Dec 2026)
                continue
            if missing:
                kept.append("আপনার " + " ও ".join(_LABEL[f] for f in missing) + " জানাবেন")
                continue
            if "phone" not in asked and "name" not in asked:
                continue  # district / e-mail we have: the question just goes
            rest = " ".join(x for j, x in enumerate(sentences) if j != idx) + " ".join(
                parts[j] for j in range(0, len(parts), 2) if j != i)
            if said_contact or _PROMISE.search(rest) or not known("phone"):
                continue  # the reply already says we will get in touch (or we have no number to call)
            kept.append(CONTACT_LINE)
            said_contact = True
        if not changed:
            out.append(sentence)
            continue
        kept = [k.strip(" ,") for k in kept if k.strip(" ,")]
        if not kept:
            dropped = True
            continue
        text = " অথবা ".join(kept)
        out.append(lead + text + ("।" if end in ("?", "") or end == "।" else end))
    text = "".join(out).strip()
    if not text:
        return CONTACT_LINE + "।" if known("phone") else reply.strip()
    text = re.sub(r"(?<=\S)[ \t]{2,}", " ", text)  # (the indent of a list line stays)
    return re.sub(r"([।?!])(?=\S)", r"\1 ", text).replace(" \n", "\n")
