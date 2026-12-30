"""Bangla text that comes out of files unreadable, made readable again.

Two common problems in files from Bangladesh:
  * Bijoy / ANSI fonts (SutonnyMJ and the other "...MJ" fonts): the file stores Latin letters ("Avwg evsjvq") that
    only look Bangla in that font. `bijoy_to_unicode` turns them into real Unicode Bangla ("আমি বাংলায়").
  * PDFs keep letters in the order they are drawn, so ি / ে / ৈ come out BEFORE their consonant ("িক" for "কি").
    `fix_visual_order` puts them back.

The Bijoy tables and the re-ordering below are adapted from bijoy2unicode (MIT License, (c) Rajib Biswas,
https://github.com/mad-fox/bijoy2unicode).
"""
from __future__ import annotations

import re

# ── Bijoy -> Unicode ─────────────────────────────────────────────────────

_PRE = [
    (r" +", " "), ("yy", "y"), ("vv", "v"), ("­­", "­"), ("y&", "y"), ("„&", "„"),
    ("‡u", "u‡"), ("wu", "uw"), (" ,", ","), (r" \|", "|"), (r"\\ ", ""), (r" \\", ""), (r"\\", ""),
    ("\n +", "\n"), (" +\n", "\n"), ("\n{3,}", "\n\n"),
]

# order matters: "Av" before "A", "„„" before "„"
_MAP = [
    ("Av", "আ"), ("A", "অ"), ("B", "ই"), ("C", "ঈ"), ("D", "উ"), ("E", "ঊ"), ("F", "ঋ"), ("G", "এ"), ("H", "ঐ"),
    ("I", "ও"), ("J", "ঔ"),
    ("K", "ক"), ("L", "খ"), ("M", "গ"), ("N", "ঘ"), ("O", "ঙ"), ("P", "চ"), ("Q", "ছ"), ("R", "জ"), ("S", "ঝ"),
    ("T", "ঞ"), ("U", "ট"), ("V", "ঠ"), ("W", "ড"), ("X", "ঢ"), ("Y", "ণ"), ("Z", "ত"), ("_", "থ"), ("`", "দ"),
    ("a", "ধ"), ("b", "ন"), ("c", "প"), ("d", "ফ"), ("e", "ব"), ("f", "ভ"), ("g", "ম"), ("h", "য"), ("i", "র"),
    ("j", "ল"), ("k", "শ"), ("l", "ষ"), ("m", "স"), ("n", "হ"), ("o", "ড়"), ("p", "ঢ়"), ("q", "য়"), ("r", "ৎ"),
    ("s", "ং"), ("t", "ঃ"), ("u", "ঁ"),
    ("0", "০"), ("1", "১"), ("2", "২"), ("3", "৩"), ("4", "৪"), ("5", "৫"), ("6", "৬"), ("7", "৭"), ("8", "৮"), ("9", "৯"),
    ("•", "ঙ্"), ("v", "া"), ("w", "ি"), ("x", "ী"), ("y", "ু"), ("z", "ু"), ("“", "ু"), ("–", "ু"), ("~", "ূ"),
    ("ƒ", "ূ"), ("‚", "ূ"), ("„„", "ৃ"), ("„", "ৃ"), ("…", "ৃ"), ("†", "ে"), ("‡", "ে"), ("ˆ", "ৈ"), ("‰", "ৈ"),
    ("Š", "ৗ"), (r"\|", "।"), (r"\&", "্‌"),
    (r"\^", "্ব"), ("‘", "্তু"), ("’", "্থ"), ("‹", "্ক"), ("Œ", "্ক্র"), ("”", "চ্"), ("—", "্ত"), ("˜", "দ্"),
    ("™", "দ্"), ("š", "ন্"), ("›", "ন্"), ("œ", "্ন"), ("Ÿ", "্ব"), ("¡", "্ব"), ("¢", "্ভ"), ("£", "্ভ্র"),
    ("¤", "ম্"), ("¥", "্ম"), ("¦", "্ব"), ("§", "্ম"), ("¨", "্য"), ("©", ""), ("ª", "্র"), ("«", "্র"),
    ("¬", "্ল"), ("­", "্ল"), ("®", "ষ্"), ("¯", "স্"), ("°", "ক্ক"), ("±", "ক্ট"), ("²", "ক্ষ্ণ"), ("³", "ক্ত"),
    ("´", "ক্ম"), ("µ", "ক্র"), ("¶", "ক্ষ"), ("·", "ক্স"), ("¸", "গু"), ("¹", "জ্ঞ"), ("º", "গ্দ"), ("»", "গ্ধ"),
    ("¼", "ঙ্ক"), ("½", "ঙ্গ"), ("¾", "জ্জ"), ("¿", "্ত্র"), ("À", "জ্ঝ"), ("Á", "জ্ঞ"), ("Â", "ঞ্চ"), ("Ã", "ঞ্ছ"),
    ("Ä", "ঞ্জ"), ("Å", "ঞ্ঝ"), ("Æ", "ট্ট"), ("Ç", "ড্ড"), ("È", "ণ্ট"), ("É", "ণ্ঠ"), ("Ê", "ণ্ড"), ("Ë", "ত্ত"),
    ("Ì", "ত্থ"), ("Í", "ত্ম"), ("Î", "ত্র"), ("Ï", "দ্দ"), ("Ð", "-"), ("Ñ", "-"), ("Ò", '"'), ("Ó", '"'),
    ("Ô", "'"), ("Õ", "'"), ("Ö", "্র"), ("×", "দ্ধ"), ("Ø", "দ্ব"), ("Ù", "দ্ম"), ("Ú", "ন্ঠ"), ("Û", "ন্ড"),
    ("Ü", "ন্ধ"), ("Ý", "ন্স"), ("Þ", "প্ট"), ("ß", "প্ত"), ("à", "প্প"), ("á", "প্স"), ("â", "ব্জ"), ("ã", "ব্দ"),
    ("ä", "ব্ধ"), ("å", "ভ্র"), ("æ", "ম্ন"), ("ç", "ম্ফ"), ("è", "্ন"), ("é", "ল্ক"), ("ê", "ল্গ"), ("ë", "ল্ট"),
    ("ì", "ল্ড"), ("í", "ল্প"), ("î", "ল্ফ"), ("ï", "শু"), ("ð", "শ্চ"), ("ñ", "শ্ছ"), ("ò", "ষ্ণ"), ("ó", "ষ্ট"),
    ("ô", "ষ্ঠ"), ("õ", "ষ্ফ"), ("ö", "স্খ"), ("÷", "স্ট"), ("ø", "স্ন"), ("ù", "স্ফ"), ("ú", "্প"), ("û", "হু"),
    ("ü", "হৃ"), ("ý", "হ্ন"), ("þ", "হ্ম"), ("ÿ", "ক্ষ"),
]

_POST = [
    (r"([০-৯])ঃ", r"\1:"), (" ঃ", ":"), ("\nঃ", "\n:"), (r"\]ঃ", "]:"), (r"\[ঃ", "[:"), ("  ", " "), ("অা", "আ"),
    ("্‌্‌", "্‌"), ("্্", "্"),
]

_HALANT = "্"
_PRE_KAR = set("িৈে")
_POST_KAR = set("াোৌৗুূীৃ")
_KAR = _PRE_KAR | _POST_KAR
_CONSONANT = set("কখগঘঙচছজঝঞটঠডঢণতথদধনপফবভমযরলশষসহড়ঢ়য়ৎংঃঁ")


def _sub_all(text: str, table) -> str:
    for src, dst in table:
        text = re.sub(src, dst, text)
    return text


def _rearrange(s: str) -> str:
    """Bijoy stores letters in visual order: reph (র্), pre-kars and halant + kar come out in the wrong place."""
    at = lambda i: s[i] if 0 <= i < len(s) else ""  # noqa: E731
    # reph (র্) typed after the consonant cluster: move it before
    i = 0
    while i < len(s):
        if i < len(s) - 1 and at(i) == "র" and at(i + 1) == _HALANT and at(i - 1) == _HALANT:
            j = 1
            while i - j >= 0:
                if at(i - j) in _CONSONANT and at(i - j - 1) == _HALANT:
                    j += 2
                elif j == 1 and at(i - j) in _KAR:
                    j += 1
                else:
                    break
            s = s[:i - j] + at(i) + at(i + 1) + s[i - j:i] + s[i + 2:]
            i += 1
            continue
        i += 1
    s = s.replace("্্", "্")
    i = 0
    while i < len(s):
        if (i < len(s) - 1 and at(i) == "র" and at(i + 1) == _HALANT and at(i - 1) != _HALANT and at(i + 2) == _HALANT):
            j = 1
            while i - j >= 0:
                if at(i - j) in _CONSONANT and at(i - j - 1) == _HALANT:
                    j += 2
                elif j == 1 and at(i - j) in _KAR:
                    j += 1
                else:
                    break
            s = s[:i - j] + at(i) + at(i + 1) + s[i - j:i] + s[i + 2:]
            i += 1
            continue
        # kar + halant + consonant -> halant + consonant + kar
        if i > 0 and at(i) == _HALANT and (at(i - 1) in _KAR or at(i - 1) == "ঁ") and i < len(s) - 1:
            s = s[:i - 1] + at(i) + at(i + 1) + at(i - 1) + s[i + 2:]
        # র + halant + kar -> kar + র + halant
        if (i > 0 and i < len(s) - 1 and at(i) == _HALANT and at(i - 1) == "র" and at(i - 2) != _HALANT
                and at(i + 1) in _KAR):
            s = s[:i - 1] + at(i + 1) + at(i - 1) + at(i) + s[i + 2:]
        # pre-kar written before its consonant cluster: move it after (and ে + া = ো, ে + ৗ = ৌ)
        if i < len(s) - 1 and at(i) in _PRE_KAR and not at(i + 1).isspace():
            head = s[:i]
            j = 1
            while i + j < len(s) - 1 and at(i + j) in _CONSONANT:
                if at(i + j + 1) == _HALANT:
                    j += 2
                else:
                    break
            head += s[i + 1:i + j + 1]
            extra = 0
            if at(i) == "ে" and at(i + j + 1) == "া":
                head += "ো"
                extra = 1
            elif at(i) == "ে" and at(i + j + 1) == "ৗ":
                head += "ৌ"
                extra = 1
            else:
                head += at(i)
            s = head + s[i + j + extra + 1:]
            i += j
        # chandrabindu after the kar
        if i < len(s) - 1 and at(i) == "ঁ" and at(i + 1) in _POST_KAR:
            s = s[:i] + at(i + 1) + at(i) + s[i + 2:]
        i += 1
    return s


_REPH = re.compile("((?:[ক-হড়-য়]়?্)*[ক-হড়-য়]়?)([া-ৄৗ]?)")


def bijoy_to_unicode(text: str) -> str:
    if not text:
        return text
    text = _sub_all(text, _PRE)
    text = _sub_all(text, _MAP)
    text = _REPH.sub(lambda m: "র্" + m.group(1) + m.group(2), text).replace("", "র্")
    text = _rearrange(text)
    return _sub_all(text, _POST)


# ── detection ────────────────────────────────────────────────────────────

_BIJOY_ODD = set("†‡ˆ‰Š‹Œ‘’“”•–—˜™š›œŸ¡¢£¤¥¦§¨©ª«¬®¯°±²³´µ¶·¸¹º»¼½¾¿ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖ×ØÙÚÛÜÝÞßàáâãäåæçèéêëìíîïðñòóôõö÷øùúûüýþ­")
# very common Bangla words as Bijoy stores them (এবং, করে, করা, হবে, আছে, থেকে, না, জন্য, আমাদের, করুন)
_BIJOY_WORDS = re.compile(r"(?<![A-Za-z])(Avwg|Avcwb|Avcbvi|evsjv|wK|Ki‡Z|n‡j|‡Kvb|†Kvb|Zv‡`i|Ges|K‡i|Kiv|n‡e|Av‡Q|‡_‡K|†_‡K|Rb¨|Avgv‡`i|Kiyb|n‡q|Avi|wb‡q|‡h|†h)(?![A-Za-z])")
_BANGLA = re.compile(r"[ঀ-৿]")


def looks_bijoy(text: str) -> bool:
    """Bijoy text: almost no real Bangla letters, but Bijoy's tell-tale signs (‡ w ¨ Ö …, common Bijoy words)."""
    sample = (text or "")[:6000]
    letters = sum(1 for ch in sample if not ch.isspace())
    if letters < 20:
        return False
    if len(_BANGLA.findall(sample)) / letters > 0.3:
        return False  # already Unicode Bangla
    odd = sum(1 for ch in sample if ch in _BIJOY_ODD) / letters
    words = len(_BIJOY_WORDS.findall(sample)) * 1000 / max(len(sample), 1)
    return odd > 0.03 or words >= 4 or (odd > 0.01 and words >= 1)


def is_bijoy_font(name: str) -> bool:
    """The Bijoy (ANSI) fonts: SutonnyMJ and the other names ending in "MJ". "...OMJ" fonts are Unicode."""
    name = re.sub(r"^[A-Z]{6}\+", "", (name or "").strip().lstrip("/"))  # PDF subset prefix "ABCDEF+"
    name = re.split(r"[,-]", name)[0].replace(" ", "").lower()
    if name.endswith("omj"):
        return False
    return name.endswith("mj") or name.startswith("sutonny")


# ── PDF visual order ─────────────────────────────────────────────────────

_C = "[ক-হড়-য়]"
_MISPLACED = re.compile(rf"(?<![ক-হড়-য়়্])([িেৈ])({_C}়?(?:্{_C}়?)*)")


def fix_visual_order(text: str) -> str:
    """ি / ে / ৈ in front of their consonant (PDF drawing order) moved behind it; ে…া -> ো, ে…ৗ -> ৌ.
    Only when most of the text is like that, so correct text is never touched."""
    if not text:
        return text
    pre = len(re.findall("[িেৈ]", text))
    bad = len(_MISPLACED.findall(text))
    if pre < 5 or bad / pre < 0.5:
        return text

    def swap(m: re.Match) -> str:
        return m.group(2) + m.group(1)

    text = _MISPLACED.sub(swap, text)
    return text.replace("\u09c7\u09be", "\u09cb").replace("\u09c7\u09d7", "\u09cc")
