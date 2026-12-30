"""What a guest's message IS: their name, where they live, or a remark / their need — read from the words AND from
what we asked last (the chat flow).

    agent: "আপনার নাম?"            guest: "Mitu"                    → name
    agent: "কোন এলাকায় থাকেন?"     guest: "Mirpur 10"               → place (area Mirpur 10, district ঢাকা)
    agent: "কোন এলাকায় থাকেন?"     guest: "Testing" / "pore bolbo"  → a remark, never a place
    guest (unasked): "Ami Karim, Chittagong theke bolchi. Fee koto?"  → name Karim, district চট্টগ্রাম, the rest a question
    guest: "Name: Salma\\nLocation: Mirpur, Dhaka\\nRemarks: ghum hoy na" → each labelled part where it belongs

`understand()` never calls a model; social_bot merges its result with the model's extraction (which gets the same
three fields) and saves name / district / area to the guest's profile. A remark is understood as the guest's need (the
agent answers it) but is NOT written into the staff "বিস্তারিত" field — staff write that themselves.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from typing import Any, Optional

from sqlalchemy.orm import Session

_LABEL = r"[ \t]*(?:[:\-–=]|ঃ)[ \t]*"
# also "১. নাম: …", "নাম. …", "নাম৷ …", "Name.Sandi" (live chats, 30 Dec 2026)
_FIELD_NAME = re.compile(r"(?im)^\s*(?:[\d০-৯]{1,2}\s*[.)/।]\s*)?(?:full\s*name|name|নাম|পূর্ণ\s*নাম|nam)[ \t]*(?:[:\-–=.৷।]|ঃ)[ \t]*(.+)$")
_FIELD_PLACE = re.compile(
    r"(?im)^\s*(?:location|address|area|city|district|zila|jela|thana|upazila|ঠিকানা|এলাকা|জেলা|শহর|থানা|উপজেলা|বাসা|"
    r"thikana|elaka|basa|lives?\s*in)" + _LABEL + r"(.+)$")
_FIELD_REMARK = re.compile(
    r"(?im)^\s*(?:remarks?|description|details?|note|message|problem|issue|comment|বিস্তারিত|মন্তব্য|সমস্যা|বিবরণ|"
    r"নোট|প্রশ্ন|জানতে\s*চাই|query)" + _LABEL + r"(.+)$")
# "Mirpur e thaki", "মিরপুরে থাকি", "dhaka te basa", "Sylhet theke bolchi", "from Khulna", "I live in Uttara"
_PLACE_PHRASES = [
    re.compile(r"(?i)(?:^|[\s,।.])((?:[\wঀ-৿'’\-]+\s+){0,2}?[\wঀ-৿'’\-]+?)(?:\s*-?\s*(?:e|te|y|য়|এ|তে|ে))?\s+"
               r"(?:thaki|thake|থাকি|থাকেন|থাকে|basa|বাসা|bari|বাড়ি|বাড়ি)(?=$|[\s,।.!?])"),
    re.compile(r"(?i)(?:^|[\s,।.])((?:[\wঀ-৿'’\-]+\s+){0,2}?[\wঀ-৿'’\-]+)\s+(?:theke|থেকে)\s+"
               r"(?:bolchi|বলছি|bolsi|likhchi|লিখছি)"),
    re.compile(r"(?i)\b(?:i\s+live\s+in|i\s+am\s+from|i'm\s+from|from|living\s+in)\s+([A-Za-z][\w'’\- ]{1,40}?)(?=$|[,.!?]|\s+and\b)"),
]
# "ami Karim", "Ami Karim bolchi", "This is Karim", "Karim here", "আমি করিম বলছি"
_SELF_INTRO = [
    re.compile(r"(?i)^\s*(?:ami|আমি|this\s+is|i\s+am|i'm|im)\s+([\wঀ-৿ .'’\-]{2,40}?)\s*(?:bolchi|বলছি|bolsi|here)?\s*(?=$|[,।.!?\n])"),
    re.compile(r"(?i)^\s*([\wঀ-৿ .'’\-]{2,30}?)\s+(?:bolchi|বলছি|here|speaking)\s*(?=$|[,।.!?\n])"),
]
# a sentence about themselves, never a name: "amar matha betha kore", "ami student", "ami chakri kori"
_NOT_A_NAME = {
    "kore", "kori", "korchi", "korbo", "hoy", "hoi", "hocche", "hoyeche", "lage", "lagche", "ache", "achi", "nai", "pari", "jai",
    "jabo", "thaki", "pori", "পড়ি", "পড়ি", "করে", "করি", "করছি", "করব", "হয়", "হয়", "হচ্ছে", "লাগে", "লাগছে", "আছে", "আছি", "নাই",
    "পারি", "যাই", "যাব", "থাকি", "student", "teacher", "doctor", "engineer", "housewife", "business", "businessman", "job",
    "chakri", "chhatro", "chatro", "chatri", "chhatri", "ছাত্র", "ছাত্রী", "শিক্ষক", "শিক্ষিকা", "ডাক্তার", "গৃহিণী", "চাকরি",
    "চাকরিজীবী", "ব্যবসায়ী", "ব্যবসায়ী", "শিক্ষার্থী", "problem", "somossa", "সমস্যা", "betha", "ব্যথা", "ব্যাথা", "ghum", "ঘুম",
    "matha", "মাথা", "pet", "পেট", "mon", "মন", "valo", "ভালো", "kharap", "খারাপ", "tension", "টেনশন",
    # what they suffer from (bug 29 Dec 2026: "ঘুমের সমস্যায় ভুগছি" was saved as the name)
    "problam", "problems", "দুশ্চিন্তা", "চিন্তা", "dushchinta", "duschinta", "অনিদ্রা", "কষ্ট", "koshto", "অসুস্থ", "osustho", "রোগ",
    "মানসিক", "manoshik", "manosik", "চাপ", "stress", "স্ট্রেস", "depression", "ডিপ্রেশন", "anxiety", "হতাশা", "hotasha", "অস্থির",
    "অস্থিরতা", "অশান্তি", "oshanti", "ভয়", "রাগ", "মাইগ্রেন", "migraine", "ডায়াবেটিস", "diabetes", "প্রেশার", "pressure", "ওষুধ",
}
_TIDY = re.compile(r"(?i)^(?:[\s,;:।.!?\-–]|\b(?:and|ar|আর|এবং|o)\b)+|(?:[\s,;:।\-–]|\b(?:and|ar|আর|এবং)\b)+$")
_NOT_A_PLACE = {"ekhane", "okhane", "এখানে", "ওখানে", "বাসায়", "basay", "bari", "বাড়ি", "বাড়ি", "ghore", "ঘরে", "kothay",
                "কোথায়", "কোথায়", "ami", "আমি", "amra", "আমরা", "eka", "একা", "pore", "পরে", "ekhon", "এখন"}


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip(" \t,;:।.-–")


def place_of(db: Optional[Session], text: str) -> dict[str, str]:
    """{"district", "area"} a piece of text names: a district by its name (also Banglish / misspelt), or an area that one
    of our offices lists (মিরপুর → ঢাকা). Empty when it names no place we know."""
    from . import social_ai

    text = _clean(text)
    if not text or len(text.split()) > 6:
        return {}
    district = social_ai.find_district(text) or ""
    if not district and db is not None:
        district = _district_from_offices(db, text)
    if not district:
        # a place our library knows but cannot pin to one district ("মেডিকেল বাইপাস", "কালীগঞ্জ"): read as a place,
        # not a topic — saved as the area; the agent asks which district when it needs one
        return {"district": "", "area": text} if social_ai.known_place(text) else {}
    return {"district": district, "area": text if _norm(text) != _norm(district) else ""}


def _norm(value: str) -> str:
    return re.sub(r"\W+", "", (value or "").lower())


def _district_from_offices(db: Session, text: str) -> str:
    """An area (Mirpur, Uttara, Zindabazar …) → the district of the offices listed there."""
    from . import office_finder, social_ai

    try:
        found = office_finder._match(db, text)
    except Exception:  # noqa: BLE001 - no built-in office list: only district names are known
        return ""
    rows = found["exact"] or found["places"]
    if not rows:
        return ""
    votes = Counter(d for d in (social_ai.find_district(f"{r.get('area', '')} {r.get('address', '')}") for r in rows) if d)
    return votes.most_common(1)[0][0] if votes else ""


def _a_name(value: str) -> Optional[str]:
    from . import social_ai, social_bot

    value = _clean(value)
    if not value or social_ai.find_district(value) and len(value.split()) <= 2:
        return None
    if _sentence_about_self(value):
        return None
    return social_bot._clean_name(value)


def _sentence_about_self(value: str) -> bool:
    """"amar matha betha kore", "ami student", "আমার ঘুম হয় না": about themselves, not their name."""
    words = [re.sub(r"[^\w\u0980-\u09ff]", "", w).lower() for w in (value or "").split()]
    if not words:
        return False
    if words[0] in ("amar", "আমার", "my") and not any(w in ("nam", "naam", "নাম", "name") for w in words[1:3]):
        return True
    return any(_about_self(_n(w)) for w in words)


def _tidy(value: str) -> str:
    """What is left after the name / place were taken out, without stray commas and joining words."""
    value = re.sub(r"\s+([,;:।.!?])", r"\1", re.sub(r"\s+", " ", value or "")).strip()
    value = re.sub(r"(?:(?<=^)|(?<=[,;:।.!?]))\s*[,;:।.]+", "", value).strip()
    prev = None
    while prev != value:
        prev = value
        value = _TIDY.sub("", value).strip()
    return value


def _n(value: str) -> str:
    """Lower case without the nukta / joiners (য় typed as য + ় or as one letter is the same word)."""
    value = unicodedata.normalize("NFC", value or "")  # splits the one-letter য় / ড় / ঢ়, so the mark can go
    return value.lower().replace("\u09bc", "").replace("\u200d", "").replace("\u200c", "")


_NOT_NAME_WORDS = {_n(w) for w in _NOT_A_NAME}
_CASE_ENDING = re.compile(r"(?:ের|টা|টি|তে|কে|য়|র|ে|er|ay|te|ta|y|e)$".replace("\u09bc", ""))
_DOING = re.compile(r"(?:ছি|ছে|ছেন|[gkrtc]chi|cche|tesi|techi)$")  # "ভুগছি", "পাচ্ছি", "হচ্ছে", "vugchi", "hocche"


def _about_self(word: str) -> bool:
    """A word (through _n) no name has: a listed one, also with its ending ("ঘুমের", "সমস্যায়"), or "I am doing …"."""
    if word in _NOT_NAME_WORDS or _DOING.search(word):
        return True
    stem = _CASE_ENDING.sub("", word)
    # a short stem is too often a real name: "Peter" (pet), "Mony" (mon)
    return len(stem) >= (4 if stem.isascii() else 3) and stem in _NOT_NAME_WORDS


# a greeting line ("ওয়ালাইকুম আস সালাম", "Assalamu alaikum", "hi") — never a name (bug 18 Dec 2026)
_GREETING_WORDS = {_n(w) for w in (
    "আসসালামু", "আসসালামুআলাইকুম", "আসসালামু-আলাইকুম", "আসসালামুয়ালাইকুম", "আস্সালামু", "আলাইকুম", "ওয়ালাইকুম",
    "ওয়ালাইকুমুস", "ওয়া", "আস", "সালাম", "রাহমাতুল্লাহ", "ওয়ারাহমাতুল্লাহ", "সালামু", "assalamu", "assalamualaikum",
    "asalamualaikum", "alaikum", "walaikum", "walaikumussalam", "wa", "as", "salam", "slm", "hi", "hello", "hey", "হ্যালো",
    "হাই", "নমস্কার", "namaskar", "আদাব", "adab", "শুভ", "সকাল", "good", "morning", "evening", "জি", "ji", "জ্বি")}
# who the guest IS (bug 18 Dec 2026: "আমি কোয়ান্টাম গ্র্যাজুয়েট" was saved as the name) — (pattern, label, kind):
# kind "role" = their place in Quantum (profile "role"), "profession" = their work (profile "profession")
_QUANTUM = r"(?:quantum|kowantam|কোয়ান্টাম|কোয়ান্টাম|কোয়ান্টাম)"
_ROLES = [(re.compile(_n(p), re.I), label, kind) for p, label, kind in (
    (_QUANTUM + r"\s*(?:graduate|gradute|gradu?yet|গ্র্যাজুয়েট|গ্রাজুয়েট|গ্র্যাজুয়েট)", "কোয়ান্টাম গ্র্যাজুয়েট", "role"),
    (r"(?:graduate|গ্র্যাজুয়েট|গ্রাজুয়েট|গ্র্যাজুয়েট)", "গ্র্যাজুয়েট", "role"),
    (_QUANTUM + r"\s*(?:associate|asosiyet|অ্যাসোসিয়েট|এসোসিয়েট|অ্যাসোসিয়েট)", "কোয়ান্টাম অ্যাসোসিয়েট", "role"),
    (r"(?:pro\s*-?\s*master|প্রো\s*-?\s*মাস্টার|প্রোমাস্টার)", "কোয়ান্টাম প্রোমাস্টার", "role"),
    (_QUANTUM + r"\s*(?:member|volunteer|সদস্য|স্বেচ্ছাসেবী|স্বেচ্ছাসেবক|ভলান্টিয়ার)", "কোয়ান্টাম সদস্য / স্বেচ্ছাসেবী", "role"),
    (r"(?:student|chhatro|chatro|chhatri|chatri|ছাত্র|ছাত্রী|শিক্ষার্থী)", "শিক্ষার্থী", "profession"),
    (r"(?:teacher|shikkhok|shikkhika|শিক্ষক|শিক্ষিকা)", "শিক্ষক", "profession"),
    (r"(?:doctor|daktar|ডাক্তার|চিকিৎসক)", "ডাক্তার", "profession"),
    (r"(?:engineer|ইঞ্জিনিয়ার|ইঞ্জিনিয়ার|প্রকৌশলী)", "ইঞ্জিনিয়ার", "profession"),
    (r"(?:housewife|homemaker|grihini|গৃহিণী|গৃহিনী)", "গৃহিণী", "profession"),
    (r"(?:businessman|business\s*kori|byabsa\s*kori|bebsa\s*kori|byabsayi|ব্যবসায়ী|ব্যবসায়ী|ব্যবসা\s*করি)", "ব্যবসায়ী", "profession"),
    (r"(?:chakri\s*kori|chakrijibi|job\s*kori|service\s*holder|চাকরি\s*করি|চাকরিজীবী|চাকুরীজীবী|চাকরী\s*করি)", "চাকরিজীবী", "profession"),
    (r"(?:nurse|নার্স)", "নার্স", "profession"),
    (r"(?:lawyer|advocate|উকিল|আইনজীবী)", "আইনজীবী", "profession"),
    (r"(?:farmer|krishok|কৃষক)", "কৃষক", "profession"),
    (r"(?:retired|অবসরপ্রাপ্ত|অবসরে)", "অবসরপ্রাপ্ত", "profession"),
    (r"(?:banker|ব্যাংকার)", "ব্যাংকার", "profession"),
)]
_SELF_WORDS = {_n(w) for w in ("ami", "আমি", "i", "am", "i'm", "im", "ekjon", "একজন", "a", "an", "amar", "আমার", "pesha",
                                "পেশা", "profession", "occupation", "hisebe", "হিসেবে", "hishebe")}
# words that are never part of a person's name (bug 18 Dec 2026: "আমি যা বুঝলাম; …" gave the name "যা বুঝলাম")
_FUNCTION_WORDS = {_n(w) for w in (
    "যা", "যে", "যেটা", "যেটুকু", "কি", "কী", "কেন", "কেমন", "কোন", "কোথায়", "এই", "ঐ", "ওই", "সেই", "এটা", "ওটা", "সেটা", "তাই",
    "তো", "জন্য", "মতো", "মত", "শুধু", "না", "নাই", "নেই", "নয়", "নই", "হ্যাঁ", "টা", "টি", "এখন", "পরে", "আপাতত", "কিন্তু", "তবে",
    "বুঝলাম", "বুঝি", "বুঝতে", "বুঝেছি", "জানি", "জানতে", "জানাবো", "জানাব", "চাই", "চাচ্ছি", "ভাবছি", "মনে", "পারছি", "পারি",
    "পারবো", "করতে", "করবো", "বলবো", "দিবো", "নিবো", "ধন্যবাদ", "কোর্স", "কোর্সে", "মেথড", "প্রোগ্রাম", "অনলাইন", "অফলাইন",
    "ja", "je", "ki", "keno", "kemon", "kon", "kothay", "ei", "oi", "sei", "eta", "ota", "seta", "tai", "jonno", "moto",
    "shudhu", "na", "nai", "noy", "ekhon", "pore", "apatoto", "kintu", "tobe", "bujhlam", "bujlam", "bujhi", "jani",
    "jante", "janabo", "chai", "chacchi", "vabchi", "pari", "parchi", "korte", "korbo", "bolbo", "dibo", "nibo",
    "thanks", "thank", "course", "program", "online", "offline", "what", "which", "this", "that", "just", "only", "think",
    "understand", "want", "need", "please", "plz", "কোয়ান্টাম", "quantum")}
_PHONE_TEXT = re.compile(r"\+?[০-৯\d][০-৯\d\s-]{7,}[০-৯\d]")
_CONTACT_LABEL = re.compile(r"(?i)(?:মোবাইল|মবাইল|মোবাইল|ফোন|নম্বর|নাম্বার|নং|\b(?:phone|mobile|mobail|number|num|no|contact|whatsapp)\b\.?)\s*[:\-–=]*")  # whole words: "no" is also in "Khanom"
_LIVE_WORDS = re.compile(r"(?i)(?:thaki|thake|থাকি|থাকেন|থাকে|basa|বাসা|bari|বাড়ি|বাড়ি)")
_PLACE_SUFFIX = re.compile(r"(?:\s*-?\s*(?:e|te|y|য়|এ|তে|ে|র|er))$", re.I)


def is_greeting(value: str) -> bool:
    words = [_n(w) for w in re.findall(r"[\w\u0980-\u09ff'’]+", value or "")]
    return bool(words) and all(w in _GREETING_WORDS for w in words)


def role_of(value: str) -> Optional[tuple[str, str, str]]:
    """(label, kind, the matched words) when the text says who the guest is: "আমি কোয়ান্টাম গ্র্যাজুয়েট", "ami student"."""
    text = _n(value)
    for pattern, label, kind in _ROLES:
        m = pattern.search(text)
        if m:
            return label, kind, m.group(0)
    return None


def _role_statement(segment: str) -> Optional[tuple[str, str, str]]:
    """(label, kind, what is left) when the segment says who they are: a self word before the role ("আমি একজন শিক্ষক",
    "ami student") or the segment is only the role ("কোয়ান্টাম গ্র্যাজুয়েট")."""
    found = role_of(segment)
    if not found:
        return None
    label, kind, matched = found
    text = _n(segment)
    at = text.find(matched)
    before = [w for w in re.findall(r"[\w\u0980-\u09ff'’]+", text[:at])]
    if before and not all(w in _SELF_WORDS for w in before[-3:]) and not any(w in _SELF_WORDS for w in before):
        return None
    # someone they WENT to, not who they are ("আমি ডাক্তার … এর পেশেন্ট", "ami onek doctor dekhaisi"): live chats, 29 Dec 2026
    if label in ("ডাক্তার", "আইনজীবী", "নার্স") and not re.match(r"\s*(?:$|[,;।.]|hisebe|হিসেবে)", text[at + len(matched):]):
        return None
    # cut the self words + the role out of the original text (same length: _n only drops marks, so map by words)
    words = segment.split()
    keep, dropped = [], 0
    role_words = len(matched.split())
    for w in words:
        nw = _n(re.sub(r"[^\w\u0980-\u09ff'’]", "", w))
        if dropped < role_words and (nw in _SELF_WORDS or (nw and nw in matched)):
            if nw and nw in matched:
                dropped += 1
            continue
        keep.append(w)
    return label, kind, " ".join(keep)


def _names_a_place(db: Optional[Session], value: str) -> bool:
    """A name candidate that is a place: a district (any of its words) or an office's own area name."""
    from . import social_ai

    if social_ai.find_district(value):
        return True
    if db is None:
        return False
    from . import office_finder

    try:
        found = office_finder._match(db, value)
    except Exception:  # noqa: BLE001
        return False
    return bool(found["exact"] or (found["places"] and len(value.split()) <= 2))


def is_name(db: Optional[Session], value: str, place_ok: bool = False) -> Optional[str]:
    """The cleaned name when the text can be a person's name — never a place, a greeting, who they are (a role / work)
    or a phrase ("যা বুঝলাম"); else None. Used for every name the code or the model picks. `place_ok`: the guest
    said it IS their name ("আমার নাম Bhola Mia") or answered our name question only — a name may be a place's too."""
    if not value or is_greeting(value) or role_of(value):
        return None
    name = social_bot_clean(value) if place_ok else _a_name(value)
    if not name:
        return None
    words = [_n(re.sub(r"[^\w\u0980-\u09ff'’]", "", w)) for w in name.split()]
    if any(w in _FUNCTION_WORDS for w in words if w):
        return None
    if not place_ok and _names_a_place(db, name):
        return None
    return name


def social_bot_clean(value: str) -> Optional[str]:
    from . import social_bot

    value = _clean(value)
    return None if not value or _sentence_about_self(value) else social_bot._clean_name(value)


def _place_in(db: Optional[Session], segment: str) -> Optional[tuple[dict[str, str], str]]:
    """(place, the words it took) for a sentence about where they live ("আমি ওয়ারীতে … থাকি", "Mirpur e thaki")."""
    for pattern in _PLACE_PHRASES:
        m = pattern.search(segment)
        if not m:
            continue
        candidate = re.sub(r"(?i)^(?:ami|আমি|amra|আমরা|i)\s+", "", _clean(m.group(1)))
        if candidate and candidate.lower() not in _NOT_A_PLACE:
            place = place_of(db, candidate)
            if place:
                return place, m.group(0)
    if _LIVE_WORDS.search(segment):
        # the place may be further from "থাকি": try each word (without its "-e / -তে" ending)
        for word in re.findall(r"[\w\u0980-\u09ff'’\-]+", segment):
            bare = _PLACE_SUFFIX.sub("", word)
            if len(bare) < 3 or bare.lower() in _NOT_A_PLACE or _n(bare) in _FUNCTION_WORDS or _n(bare) in _SELF_WORDS:
                continue
            place = place_of(db, bare)
            if place:
                return {"district": place["district"], "area": place.get("area") or ""}, word
    return None


def understand(db: Optional[Session], text: str, asked: Optional[set[str] | list[str]] = None) -> dict[str, Any]:
    """{"name", "name_sure", "district", "area", "role", "role_kind", "remark", "how"}: what the message tells about the
    guest. `asked` = what OUR last message asked (social_ai.asked_last: name / phone / district / email). Each line is
    read on its own (bug 18 Dec 2026: "ওয়ালাইকুম আস সালাম। মনোয়ারা ইয়াসমিন। …" gave the greeting as the name).
    `name_sure` = the guest said it IS their name (a label or "আমার নাম …"): only that may replace a saved name.
    `how` explains each pick (for the AI log)."""
    from . import social_ai, social_bot

    asked = set(asked or ())
    out: dict[str, Any] = {"name": None, "name_sure": False, "district": "", "area": "", "role": "", "role_kind": "",
                           "remark": "", "how": []}
    raw = social_bot.join_title((text or "").replace("\u200c", "")).strip()  # some keyboards put an invisible mark inside Bangla words
    if not raw or raw.startswith("["):
        return out
    rest = raw

    # 1) labelled lines ("Name: …", "Location: …", "Remarks: …") — a form the guest filled / pasted
    for pattern, kind in ((_FIELD_NAME, "name"), (_FIELD_PLACE, "place"), (_FIELD_REMARK, "remark")):
        for m in pattern.finditer(raw):
            value = _clean(m.group(1))
            if kind == "name" and not out["name"]:
                out["name"] = is_name(db, value, place_ok=True)
                if out["name"]:
                    out["name_sure"] = True
                    out["how"].append("নাম: লেবেল দেওয়া লাইন")
            elif kind == "place" and not out["district"]:
                place = place_of(db, value)
                out["district"], out["area"] = place.get("district", ""), place.get("area", "") or (value if not place else "")
                if not place:
                    out["area"] = value  # a written address we cannot map is still where they live
                out["how"].append("ঠিকানা: লেবেল দেওয়া লাইন")
            elif kind == "remark":
                out["remark"] = (out["remark"] + " " + value).strip()
                out["how"].append("মন্তব্য: লেবেল দেওয়া লাইন")
            rest = rest.replace(m.group(0), " ")

    # 2) the rest, line by line / sentence by sentence
    has_phone = bool(_PHONE_TEXT.search(social_bot.normalize_digits(raw)))
    segments = [x for x in (s.strip() for s in re.split(r"\n+|(?<=[।!?])\s*|(?<=\.)\s+", rest)) if x]
    form_like = has_phone or len(segments) >= 2 and any(place_of(db, _clean(x)) for x in segments if len(x.split()) <= 6)
    remarks: list[str] = []

    def take_place(place: dict[str, str], why: str) -> None:
        area = re.sub(r"(?i)^(?:ami|আমি|i\s+am|i'm)\s+|\s+(?:theke|থেকে)$", "", place.get("area", ""))  # "আমি সিলেট থেকে"
        out["district"], out["area"] = place["district"], area
        out["how"].append(why)

    for seg in segments:
        seg = _PHONE_TEXT.sub(" ", social_bot.normalize_digits(seg)) if has_phone else seg
        seg = _CONTACT_LABEL.sub(" ", seg) if has_phone else seg
        plain = _clean(seg)
        if not plain or is_greeting(plain) or social_bot.is_acknowledgement(plain):
            continue
        question = social_ai.looks_like_question(plain)
        words = len(plain.split())
        # who they are
        if not out["role"] and not question:
            said = _role_statement(plain)
            if said:
                out["role"], out["role_kind"], plain = said[0], said[1], _clean(said[2])
                out["how"].append(f"পরিচয়: “{out['role']}”")
                if not plain:
                    continue
        # where they live: said in a sentence, or a short answer when we asked / in a form-like message
        if not out["district"]:
            found = _place_in(db, plain)
            if found:
                take_place(found[0], f"জায়গা: “{found[1].strip(' ,।.')}”")
                plain = _clean(plain.replace(found[1], " ", 1))
            elif ("district" in asked or form_like) and words <= 6 and not question:
                place = place_of(db, plain)
                if place:
                    take_place(place, "জায়গা: আমরা কোথায় থাকেন জিজ্ঞেস করেছিলাম, উত্তরে জায়গার নাম"
                               if "district" in asked else "জায়গা: আলাদা লাইনে জায়গার নাম")
                    continue
                if "district" in asked and "name" not in asked and not form_like:
                    # "Testing", "pore bolbo", "ok": not a place we know — a remark, never saved as where they live
                    out["how"].append("আমরা জায়গা জিজ্ঞেস করেছিলাম, কিন্তু উত্তরে কোনো জায়গা নেই — মন্তব্য হিসেবে ধরা হলো")
        if not plain:
            continue
        # their name: "আমার নাম …", "ami Karim", or a short line when we asked / in a form-like message
        if not out["name"] and not question:
            name, span, how = social_bot.find_name(plain), "", "নাম: “আমার নাম …”"
            name = is_name(db, name, place_ok=True) if name else None
            if name:
                out["name_sure"] = True
                for pattern in social_bot._NAME_PATTERNS:
                    m = pattern.search(plain)
                    if m and name in m.group(0):
                        span = m.group(0)[: m.group(0).find(name) + len(name)]
                        break
            else:
                for pattern in _SELF_INTRO:
                    m = pattern.match(plain)
                    if m:
                        first = re.split(r"[,;।.!?\n]", m.group(1))[0]
                        name = is_name(db, first)
                        if name:
                            how, span = "নাম: নিজের পরিচয় দিয়েছেন", m.group(0)
                            break
            if not name and ("name" in asked or form_like) and words <= 6:
                first = re.split(r"[,;]", plain)[0]
                if len(first.split()) <= 5:
                    name = is_name(db, first, place_ok="name" in asked and "district" not in asked)
                    if name:
                        how, span = ("নাম: আমরা নাম জিজ্ঞেস করেছিলাম" if "name" in asked else "নাম: আলাদা লাইনে নাম"), first
            if name:
                out["name"] = name
                out["how"].append(how)
                plain = _clean(plain.replace(span, " ", 1) if span else re.sub(re.escape(name), " ", plain, count=1))
        # 3) what is left is their remark / need ("amar ghum hoy na", "course fee koto?") — understood, not stored
        left = _tidy(plain)
        if left and not social_bot.is_acknowledgement(left) and not is_greeting(left) and len(left) >= 3:
            remarks.append(left)
    if remarks:
        joined = " ".join(remarks)
        out["remark"] = (out["remark"] + " " + joined).strip() if out["remark"] else joined
    return out


def summary(found: dict[str, Any]) -> str:
    """One line for the AI log: what was understood."""
    parts = []
    if found.get("name"):
        parts.append(f"নাম = {found['name']}")
    if found.get("district") or found.get("area"):
        parts.append("জায়গা = " + ", ".join(x for x in (found.get("area"), found.get("district")) if x))
    if found.get("role"):
        parts.append(f"{'পেশা' if found.get('role_kind') == 'profession' else 'পরিচয়'} = {found['role']}")
    if found.get("remark"):
        parts.append(f"মন্তব্য / প্রয়োজন = “{found['remark'][:80]}”")
    return " · ".join(parts)
