"""How a website-library row is laid out for people and for the AI (user, 13 Dec 2026: "data sajano thik nai").

The site's APIs give English slugs ("uncategorized", "orientation & programs", "blood_donation_program"): those become
Bangla labels / readable words here, and every row says what kind of thing the link opens (লেখা / ভিডিও / অডিও …).
"""
from __future__ import annotations

import re

# the site's category slugs → a Bangla label ("" = says nothing: uncategorized / others / select category)
CATEGORY_BN = {
    "uncategorized": "", "others": "", "other": "", "select category": "", "feelings-category": "",
    "feelings": "অনুভূতি", "cosmodrome": "কসমোড্রোম (মহাপ্রয়াণ)", "orientation & programs": "ওরিয়েন্টেশন ও প্রোগ্রাম",
    "bangladesh": "বাংলাদেশ", "attitude": "দৃষ্টিভঙ্গি", "event": "অনুষ্ঠান", "life style": "জীবনযাপন",
    "lifestyle": "জীবনযাপন", "health": "স্বাস্থ্য", "international": "আন্তর্জাতিক", "short_clip": "ছোট ভিডিও",
    "center/branches/cell": "সেন্টার / শাখা / সেল", "science": "বিজ্ঞান", "quantum": "কোয়ান্টাম", "meditation": "মেডিটেশন",
    "blood": "রক্তদান", "happy family": "সুখী পরিবার", "animation": "অ্যানিমেশন", "quantum cosmo school": "কোয়ান্টাম কসমো স্কুল",
    "economy": "অর্থনীতি", "quantum voluntary blood donation": "কোয়ান্টাম স্বেচ্ছা রক্তদান", "special program": "বিশেষ প্রোগ্রাম",
    "bulletin": "বুলেটিন", "quantum method": "কোয়ান্টাম মেথড", "documentary": "প্রামাণ্যচিত্র", "religion": "ধর্ম",
    "yoga": "যোগব্যায়াম", "quanta": "কোয়ান্টা", "sports": "খেলাধুলা", "success": "সাফল্য", "audio": "অডিও",
    "quantumom": "কোয়ান্টামম", "student": "শিক্ষার্থী", "ict": "তথ্যপ্রযুক্তি", "heart": "হৃদরোগ",
    "quantum foundation": "কোয়ান্টাম ফাউন্ডেশন", "family": "পরিবার", "we owe them": "আমরা তাদের কাছে ঋণী",
    "wisdom of the wise": "জ্ঞানীদের কথা", "zakat": "যাকাত", "charity": "দান", "ramadan": "রমজান", "publication": "প্রকাশনা",
    "book": "বই", "books": "বই", "brochures": "ব্রোশিওর", "brochure": "ব্রোশিওর", "healing": "হিলিং",
    "we remember": "স্মরণে", "tutorial": "শেখার ভিডিও", "spirituality": "আধ্যাত্মিকতা", "spiritual": "আধ্যাত্মিকতা",
    "gurujee’s program": "গুরুজীর প্রোগ্রাম", "gurujee's program": "গুরুজীর প্রোগ্রাম", "gurujee's article": "গুরুজীর লেখা",
    "inner peace": "প্রশান্তি", "wallpaper": "ওয়ালপেপার", "wallpapers": "ওয়ালপেপার", "konica": "কনিকা",
    "career": "ক্যারিয়ার", "self development": "আত্মউন্নয়ন", "success in student life": "শিক্ষাজীবনে সাফল্য",
    "politics": "রাজনীতি", "service": "সেবা", "law of success": "সাফল্যের সূত্র", "laws of success": "সাফল্যের সূত্র",
    "quantum healing": "কোয়ান্টাম হিলিং", "quantum bayam": "কোয়ান্টাম ব্যায়াম", "book - souvenir": "বই / স্মরণিকা",
    "book-souvenir": "বই / স্মরণিকা", "quantaion": "কোয়ান্টায়ন", "heart club": "হার্ট ক্লাব", "quantum heartclub": "হার্ট ক্লাব",
    "quantum safari": "কোয়ান্টাম সাফারি", "salvation": "মুক্তি", "sure shots to failure": "ব্যর্থতার নিশ্চিত পথ",
    "gurujees_speech": "গুরুজীর আলোচনা", "akheri doa": "আখেরি দোয়া", "5 quantum laws of prosperity": "প্রাচুর্যের ৫ সূত্র",
    "quantum ict": "কোয়ান্টাম আইসিটি", "news": "খবর", "media": "মিডিয়া",
}

# the most common tag words → Bangla, so a tag reads (and is found) in Bangla too
WORD_BN = {
    "attitude": "দৃষ্টিভঙ্গি", "bangladesh": "বাংলাদেশ", "meditation": "মেডিটেশন", "gurujee": "গুরুজী", "health": "স্বাস্থ্য",
    "success": "সাফল্য", "student": "শিক্ষার্থী", "history": "ইতিহাস", "healing": "হিলিং", "corona": "করোনা",
    "peace": "প্রশান্তি", "family": "পরিবার", "charity": "দান", "blood": "রক্তদান", "sadakaion": "সাদাকায়ন",
    "marriage": "বিয়ে", "love": "ভালবাসা", "yoga": "যোগব্যায়াম", "zakat": "যাকাত", "ramadan": "রমজান", "religion": "ধর্ম",
    "islam": "ইসলাম", "anger": "রাগ", "fear": "ভয়", "pain": "ব্যথা", "migraine": "মাইগ্রেন", "career": "ক্যারিয়ার",
    "parenting": "সন্তান প্রতিপালন", "visualization": "মনছবি", "goal": "লক্ষ্য", "prayer": "নামাজ", "namaz": "নামাজ",
    "faith": "বিশ্বাস", "gratitude": "শুকরিয়া", "confidence": "আত্মবিশ্বাস", "concentration": "মনোযোগ", "focus": "মনোযোগ",
    "depression": "বিষণ্নতা", "stress": "টেনশন", "tension": "টেনশন", "anxiety": "দুশ্চিন্তা", "insomnia": "অনিদ্রা",
    "sleep": "ঘুম", "heart": "হৃদরোগ", "cancer": "ক্যান্সার", "diet": "খাবার", "food": "খাবার", "children": "শিশু",
    "child": "শিশু", "study": "পড়াশোনা", "education": "শিক্ষা", "donation": "দান", "donor": "দাতা", "quran": "কোরআন",
    "fasting": "রোজা", "dua": "দোয়া", "autosuggestion": "অটোসাজেশন", "affirmation": "অটোসাজেশন", "science": "বিজ্ঞান",
    "sports": "খেলাধুলা", "economy": "অর্থনীতি", "environment": "পরিবেশ", "manners": "শুদ্ধাচার", "manner": "শুদ্ধাচার",
    "etiquette": "শুদ্ধাচার", "happiness": "সুখ", "addiction": "মাদকাসক্তি", "smoking": "ধূমপান", "routine": "রুটিন",
    "discipline": "শৃঙ্খলা", "honesty": "সততা", "empathy": "সমমর্মিতা", "wisdom": "প্রজ্ঞা", "spiritual": "আধ্যাত্মিক",
    "quantum": "কোয়ান্টাম", "cosmo": "কসমো", "school": "স্কুল", "humanity": "মানবতা", "service": "সেবা", "volunteer": "স্বেচ্ছাসেবক",
}

# শুদ্ধাচার chapters: the second part of its private tag ("manner_workplace_as-a-head") → the chapter's name on the site
MANNER_CHAPTER = {
    "hospitality": "আপ্যায়নে–আতিথেয়তায়", "speech-programs": "আলোচনা-অনুষ্ঠানে", "ibadat": "ইবাদতে", "workplace": "কর্মক্ষেত্রে",
    "domestic-environment": "ঘরোয়া পরিবেশে", "doctor-patient": "ডাক্তার রোগী শুশ্রূষা", "daily-shopping": "দৈনন্দিন কেনাকাটায়",
    "daily-life": "দৈনন্দিন জীবনে", "self-care": "নিজের যত্নায়নে", "holy-books": "পবিত্র ধর্মবাণীতে", "family": "পরিবারে",
    "tech-mobile-phone": "প্রযুক্তি ব্যবহারে: মোবাইল ফোন", "tech-tv-computers": "প্রযুক্তি ব্যবহারে: টিভি ও কম্পিউটার",
    "tech-internet": "প্রযুক্তি ব্যবহারে: ইন্টারনেট", "education": "প্রসঙ্গ : শিক্ষা", "phone": "ফোনালাপে",
    "travelling": "ভ্রমণে-যানবাহনে", "communal-manners": "সঙ্ঘাচার", "social-environment": "সামাজিক পরিমণ্ডলে",
}


def manner_chapter(private_tags) -> str:
    text = str(private_tags or "")
    for part in re.findall(r"manner_([a-z\-]+)", text):
        if part in MANNER_CHAPTER:
            return MANNER_CHAPTER[part]
    return ""


KIND = {  # what the link opens, by section (Bangla label of site_library.SECTION_BN)
    "ভিডিও": "ভিডিও", "গুরুজীর আলোচনা": "ভিডিও / আলোচনা", "মেডিটেশন (অডিও)": "অডিও", "ছবি / গ্যালারি": "ছবি",
    "প্রকাশনা (ডাউনলোড)": "ডাউনলোড", "বই / বুলেটিন": "বই", "অনুভূতি": "লেখা / ভিডিও",
}

_SPLIT = re.compile(r"[;,]")
_NOISE = {"manner", "site", "news", "featured", "category", "others", "other", "quantum-in-media"}


def category(value: str) -> str:
    """The site's category as a Bangla label (a Bangla one stays as it is)."""
    v = str(value or "").strip()
    if not v:
        return ""
    if re.search(r"[\u0980-\u09FF]", v):
        return v
    return CATEGORY_BN.get(v.lower(), v.replace("_", " ").replace("-", " "))


def tags(value: str) -> str:
    """Readable topic words: "blood_donation_program; conference" → "রক্তদান, blood donation program, conference"."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in _SPLIT.split(str(value or "")):
        words = [w for w in re.split(r"[_\-\s]+", raw.strip().lower()) if w and w not in _NOISE and not w.isdigit()]
        if not words:
            continue
        for w in words:
            bn = WORD_BN.get(w)
            if bn and bn not in seen:
                seen.add(bn)
                out.append(bn)
        phrase = " ".join(words)
        if phrase not in seen:
            seen.add(phrase)
            out.append(phrase)
    return ", ".join(out)[:300]


def kind(section: str) -> str:
    return KIND.get(section, "লেখা")
