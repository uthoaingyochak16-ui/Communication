"""Guest needs analysis (user, 19 Dec 2026): what guests ask about, which problems they want advice for, and which
age group / gender / district has which problem — one report from the database, in the asker's own scope.

Sources (read only, never changed):
  - CRM guests (`customers`, `permissions.customer_scope_clause`): age, `customer_problem`, location, extra_data gender;
  - Social Inbox guests (`social_contacts` the person may open): profile age / gender / district, `details`, and the
    guest's own incoming messages in the period (`social_messages`, direction "in");
  - open AI-unanswered questions (what the AI could not answer).
A Social Inbox contact linked to a CRM guest (`customer_id`) is counted once (its missing fields fill the CRM ones).

Problem kinds are found by words (Bangla + Banglish + English); text no kind matches is still reported through its most
frequent words (`other_words`), so nothing is hidden. The numbers are counts, never guesses: every share says out of how
many, and `coverage` says how many guests have an age / problem / gender at all.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from . import insights, models

# kind -> words. A Latin word must start a word (insights._has); Bangla matches anywhere.
PROBLEMS: dict[str, tuple[str, ...]] = {
    "মানসিক চাপ / টেনশন": ("টেনশন", "tension", "stress", "স্ট্রেস", "চাপ", "দুশ্চিন্তা", "dushchinta", "চিন্তা", "chinta",
                          "অস্থির", "osthir", "anxiety", "উদ্বেগ", "ভয়", "voy", "bhoy", "fear", "panic"),
    "বিষণ্ণতা / মন খারাপ": ("depression", "ডিপ্রেশন", "বিষণ্ণ", "হতাশ", "hotash", "mon kharap", "মন খারাপ", "একাকী", "eka",
                           "lonely", "কান্না", "kanna", "আত্মহত্যা", "suicide", "মরে যেতে"),
    "রাগ / মেজাজ": ("রাগ", "rag", "anger", "angry", "মেজাজ", "mejaj", "খিটখিটে", "irritat"),
    "ঘুম": ("ঘুম", "ghum", "sleep", "insomnia", "অনিদ্রা"),
    "শারীরিক রোগ / স্বাস্থ্য": ("রোগ", "rog", "অসুখ", "osukh", "অসুস্থ", "health", "স্বাস্থ্য", "ব্যথা", "betha", "pain",
                               "ডায়াবেটিস", "diabet", "প্রেশার", "pressure", "হার্ট", "heart", "মাথাব্যথা", "migraine",
                               "মাইগ্রেন", "গ্যাস্ট্রিক", "gastric", "ওজন", "ojon", "weight", "ক্যান্সার", "cancer",
                               "অ্যাজমা", "asthma", "হাঁপানি", "চিকিৎসা", "treatment", "doctor", "ডাক্তার"),
    "পড়াশোনা / মনোযোগ": ("পড়াশোনা", "পড়া", "porashona", "pora", "study", "exam", "পরীক্ষা", "porikkha", "মনোযোগ",
                          "monojog", "concentration", "focus", "মুখস্থ", "result", "রেজাল্ট", "স্মৃতি", "memory"),
    "পরিবার / সম্পর্ক": ("পরিবার", "poribar", "family", "সংসার", "songsar", "স্বামী", "shami", "স্ত্রী", "stri", "wife",
                         "husband", "বিয়ে", "biye", "marriage", "সম্পর্ক", "somporko", "relationship", "ডিভোর্স",
                         "divorce", "সন্তান", "sontan", "বাচ্চা", "baccha", "child", "শ্বশুর", "ঝগড়া", "jhogra"),
    "চাকরি / ক্যারিয়ার": ("চাকরি", "chakri", "job", "career", "ক্যারিয়ার", "বেকার", "bekar", "interview", "ইন্টারভিউ",
                          "promotion", "অফিসে", "boss"),
    "টাকা / ব্যবসা": ("ব্যবসা", "bebsa", "business", "ঋণ", "rin", "loan", "দেনা", "dena", "অভাব", "ovab", "আর্থিক",
                      "financial", "income", "আয়", "লোকসান", "loss"),
    "আসক্তি / বদভ্যাস": ("আসক্ত", "addict", "নেশা", "nesha", "ধূমপান", "smok", "সিগারেট", "cigarette", "মোবাইল আসক্তি",
                         "porn", "পর্ন", "drug", "মাদক", "গেম", "gaming"),
    "আত্মবিশ্বাস / ব্যক্তিত্ব": ("আত্মবিশ্বাস", "confidence", "হীনমন্যতা", "inferior", "লজ্জা", "lojja", "shy",
                               "ব্যক্তিত্ব", "personality", "সিদ্ধান্ত", "decision"),
    "আধ্যাত্মিক / জীবনের অর্থ": ("আধ্যাত্ম", "spiritual", "নামাজ", "namaz", "ইবাদত", "প্রশান্তি", "শান্তি চাই",
                                 "peace", "জীবনের মানে", "purpose", "অর্থহীন"),
}
# words that make a message a request for advice / a way out ("ki korbo", "upay", "poramorsho")
ADVICE = ("কী করব", "কি করব", "ki korbo", "ki kori", "কি করি", "উপায়", "upay", "upai", "পরামর্শ", "poramorsho",
          "poramorso", "suggest", "advice", "সমাধান", "somadhan", "solution", "help", "সাহায্য", "sahajjo", "কীভাবে",
          "kivabe", "how to", "মুক্তি", "mukti", "দূর করব", "dur korbo", "কমাব", "komabo", "ভালো হব", "valo hobo")
AGE_BANDS = ((0, 17, "১৮-এর কম"), (18, 24, "১৮–২৪"), (25, 34, "২৫–৩৪"), (35, 44, "৩৫–৪৪"), (45, 54, "৪৫–৫৪"),
             (55, 200, "৫৫+"))
UNKNOWN = "জানা নেই"
_STOP = set("""এবং আমার আমি আমাকে আমাদের কিন্তু একটা একটি করে করতে হয় হচ্ছে থেকে জন্য সাথে নিয়ে আছে নেই না কি কী
এই সেই তার তাকে যে যা ও আর বা খুব অনেক বেশি কম কোন কোনো ছিল হবে হয়ে দিয়ে দিতে চাই চাচ্ছি সমস্যা problem
the and for with have has from this that your amar ami ache nai kintu kore korte jonno theke ekta onek khub""".split())
MAX_GUESTS = 60_000
MAX_MESSAGES = 12_000


def _mask(text: str) -> str:
    """A phone number or e-mail in a guest's words never reaches the report."""
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "…", text)
    return re.sub(r"[+০-৯\d][০-৯\d\s-]{7,}[০-৯\d]", "…", text)


def problems_of(text: str) -> list[str]:
    t = (text or "").lower()
    return [kind for kind, words in PROBLEMS.items() if t.strip() and insights._has(t, words)]


def asks_advice(text: str) -> bool:
    return insights._has((text or "").lower(), ADVICE)


def age_band(value: Any) -> str:
    try:
        age = int(str(value).strip().split()[0].translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")))
    except (ValueError, IndexError, TypeError):
        return UNKNOWN
    if not 5 <= age <= 110:
        return UNKNOWN
    return next(label for lo, hi, label in AGE_BANDS if lo <= age <= hi)


def gender_of(value: Any) -> str:
    t = str(value or "").strip().lower()
    if not t:
        return UNKNOWN
    if t in ("m", "male", "man", "পুরুষ", "purush", "ছেলে") or t.startswith(("male", "পুরুষ")):
        return "পুরুষ"
    if t in ("f", "female", "woman", "নারী", "মহিলা", "nari", "mohila", "মেয়ে") or t.startswith(("female", "নারী", "মহিলা")):
        return "নারী"
    return UNKNOWN


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[\u0980-\u09FF]{3,}|[a-z]{4,}", (text or "").lower()) if w not in _STOP]


def _table(cross: dict[str, Counter], order: list[str], top: int = 3) -> list[dict]:
    rows = []
    for key in order:
        c = cross.get(key)
        if not c:
            continue
        people = c.pop("__people__", 0)
        rows.append({"group": key, "guests_with_problem": people,
                     "top": [{"problem": k, "count": v, "share": insights._pct(v, people)} for k, v in c.most_common(top)]})
    return rows


def report(db: Session, me: models.User, start: datetime, end: datetime) -> dict:
    # ── 1. guests (profile facts are about every guest in scope; the period is for the messages) ──
    people: dict[str, dict] = {}
    for c in (insights.customers_q(db, me).with_entities(
            models.Customer.id, models.Customer.age, models.Customer.customer_problem, models.Customer.location,
            models.Customer.extra_data).limit(MAX_GUESTS)):
        extra = c.extra_data if isinstance(c.extra_data, dict) else {}
        people[f"c{c.id}"] = {"age": c.age, "problem": c.customer_problem or "", "place": c.location or "",
                              "gender": extra.get("gender") or extra.get("লিঙ্গ") or ""}
    contact_people: dict[int, str] = {}
    for s in (insights.contacts_q(db, me).with_entities(
            models.SocialContact.id, models.SocialContact.customer_id, models.SocialContact.profile,
            models.SocialContact.details).limit(MAX_GUESTS)):
        prof = s.profile if isinstance(s.profile, dict) else {}
        key = f"c{s.customer_id}" if s.customer_id and f"c{s.customer_id}" in people else f"s{s.id}"
        p = people.setdefault(key, {"age": None, "problem": "", "place": "", "gender": ""})
        p["age"] = p["age"] or prof.get("age")
        p["gender"] = p["gender"] or prof.get("gender") or ""
        p["place"] = p["place"] or prof.get("district") or prof.get("address") or ""
        if s.details and s.details not in p["problem"]:
            p["problem"] = (p["problem"] + "\n" + s.details).strip()
        contact_people[s.id] = key

    by_age: dict[str, Counter] = defaultdict(Counter)
    by_gender: dict[str, Counter] = defaultdict(Counter)
    by_district: dict[str, Counter] = defaultdict(Counter)
    problem_people, age_counts, gender_counts = Counter(), Counter(), Counter()
    other_words, have = Counter(), Counter()
    for key, p in people.items():
        band, gender = age_band(p["age"]), gender_of(p["gender"])
        district = insights.district_of(p["place"]) or UNKNOWN
        age_counts[band] += 1
        gender_counts[gender] += 1
        have["age"] += band != UNKNOWN
        have["gender"] += gender != UNKNOWN
        have["district"] += district != UNKNOWN
        kinds = problems_of(p["problem"])
        have["problem"] += bool(p["problem"].strip())
        if p["problem"].strip() and not kinds:
            other_words.update(set(_words(p["problem"])))
        for kind in kinds:
            problem_people[kind] += 1
        if kinds:
            for cross, group in ((by_age, band), (by_gender, gender), (by_district, district)):
                cross[group]["__people__"] += 1
                cross[group].update(kinds)

    # ── 2. what guests write in the period: topics, problems, advice requests ──
    topic_counts, msg_problems, advice_problems = Counter(), Counter(), Counter()
    advice_msgs, scanned = 0, 0
    examples: dict[str, list[str]] = defaultdict(list)
    ids = list(contact_people)
    for part in insights._chunks(ids, 500):
        if scanned >= MAX_MESSAGES:
            break
        rows = (db.query(models.SocialMessage.contact_id, models.SocialMessage.body)
                .filter(models.SocialMessage.contact_id.in_(part), models.SocialMessage.direction == "in",
                        models.SocialMessage.created_at >= start, models.SocialMessage.created_at < end)
                .order_by(models.SocialMessage.created_at.desc()).limit(MAX_MESSAGES - scanned).all())
        for _cid, body in rows:
            scanned += 1
            text = (body or "").strip()
            if not text:
                continue
            low = text.lower()
            for topic, words in insights.TOPICS.items():
                if insights._has(low, words):
                    topic_counts[topic] += 1
            kinds = problems_of(text)
            msg_problems.update(kinds)
            if asks_advice(text):
                advice_msgs += 1
                advice_problems.update(kinds)
                for kind in kinds:
                    if len(examples[kind]) < 2:
                        examples[kind].append(_mask(text)[:140])

    unanswered = []
    if insights.permissions.has_perm(db, me, "social.view"):
        uq = db.query(models.AiUnanswered).filter(models.AiUnanswered.status == "open")
        if insights.scope_kind(db, me) != "all":
            uq = uq.filter(models.AiUnanswered.contact_id.in_(ids or [-1]))
        unanswered = [{"question": u.question[:160], "count": u.count}
                      for u in uq.order_by(models.AiUnanswered.count.desc()).limit(10)]

    total = len(people)
    with_problem = sum(1 for p in people.values() if problems_of(p["problem"]))
    age_order = [label for _lo, _hi, label in AGE_BANDS] + [UNKNOWN]
    return {
        "coverage": {"guests": total, "with_age": have["age"], "with_gender": have["gender"],
                     "with_district": have["district"], "with_problem_text": have["problem"],
                     "with_known_problem": with_problem, "messages_read": scanned, "message_cap": MAX_MESSAGES},
        "problems_of_guests": [{"problem": k, "guests": v, "share": insights._pct(v, with_problem)}
                               for k, v in problem_people.most_common()],
        "other_problem_words": [{"word": w, "guests": n} for w, n in other_words.most_common(15) if n > 1],
        "age_groups": [{"group": b, "guests": age_counts[b]} for b in age_order if age_counts.get(b)],
        "problems_by_age": _table(by_age, age_order),
        "genders": [{"group": g, "guests": n} for g, n in gender_counts.most_common()],
        "problems_by_gender": _table(by_gender, ["নারী", "পুরুষ", UNKNOWN]),
        "problems_by_district": sorted(_table(by_district, list(by_district)),
                                       key=lambda r: -r["guests_with_problem"])[:12],
        "asked_topics": [{"topic": k, "messages": v, "share": insights._pct(v, scanned)} for k, v in topic_counts.most_common()],
        "problems_in_messages": [{"problem": k, "messages": v} for k, v in msg_problems.most_common()],
        "advice_requests": {"messages": advice_msgs, "share": insights._pct(advice_msgs, scanned),
                            "by_problem": [{"problem": k, "messages": v, "examples": examples.get(k, [])}
                                           for k, v in advice_problems.most_common()]},
        "top_unanswered": unanswered,
        "how": "সমস্যার ধরন শব্দ দেখে গোনা (বাংলা / Banglish / English); বয়স, লিঙ্গ, জেলা অতিথির প্রোফাইল থেকে — "
               "প্রোফাইলে না থাকলে 'জানা নেই'। অতিথির হিসাব সব সময়ের, মেসেজের হিসাব বাছাই করা সময়ের।",
    }
