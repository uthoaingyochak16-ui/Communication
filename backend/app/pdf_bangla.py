"""Unicode Bangla PDFs whose copy-paste text is broken.

Word (and some other tools) write a wrong glyph -> letter table (ToUnicode) for Bangla fonts such as Kalpurush,
Nikosh, Vrinda: every PDF reader then gets "হকায়ান্টা  হ থড" for "কোয়ান্টাম মেথড". The font itself is embedded
in the PDF, with its own character table (cmap) and its conjunct / vowel-sign rules (GSUB) — so the right table can
be rebuilt from it: base glyphs from the cmap, conjuncts and ya-/ra-phala from the ligature rules. The text then
comes out in the order the glyphs are drawn (ি / ে / ৈ before their letter, reph after it), which is put back into
the order Bangla is typed in.

Every page is read both ways and the one that looks like valid Bangla wins, so a PDF that was already fine never
gets worse. Needs fontTools (MIT); without it the old reading is used.
"""
from __future__ import annotations

import io
import logging
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)

HASANT = "্"
_CONS = "[ক-হড়ঢ়য়ৎ]"
_CLUSTER = rf"(?:{_CONS}়?{HASANT}(?:‌|‍)?)*{_CONS}়?"
_PRE = re.compile(rf"([িেৈ])({_CLUSTER})")
# reph is drawn after its cluster (and after the cluster's vowel signs): "বতর্মান" -> "বর্তমান", "কোসের্র" -> "কোর্সের"
_REPH = re.compile(rf"({_CLUSTER}[া-ৌৗঁ]*)র{HASANT}(?!{HASANT})")
# a few Bijoy (SutonnyMJ) glyphs mixed into Unicode text by Word: "কৃতÑ তা" -> "কৃতজ্ঞতা"
_BIJOY_BITS = {"Ñ": "জ্ঞ"}
# a word cut after ু / ূ / ৃ by the PDF's glyph spacing: "ভূ মিকা"
_SPLIT = re.compile(r"(?<![^\s])([ঀ-৿]*[ুূৃ]) ([ঀ-৿]+)")
_SIGN = "[া-ৌৗঁ-ঃ়্]"
_VOWEL_SIGN = "[া-ৌৗ]"
# a vowel sign / hasant starting a word, two vowel signs in a row, a vowel sign on a vowel letter
_BAD = re.compile(rf"(?:^|[\s।,.!?;:()\"'\-]){_SIGN}|{_VOWEL_SIGN}{_VOWEL_SIGN}|[অ-ঔ]{_VOWEL_SIGN}", re.MULTILINE)


def _glyph_texts(font_bytes: bytes) -> dict[int, str]:
    """glyph id -> the letters it stands for, from the font's cmap and GSUB ligature / single substitutions."""
    from fontTools.ttLib import TTFont

    font = TTFont(io.BytesIO(font_bytes), lazy=True)
    order = font.getGlyphOrder()
    gid = {name: i for i, name in enumerate(order)}
    text: dict[str, str] = {}
    for code, name in (font.getBestCmap() or {}).items():
        if name not in text:
            text[name] = chr(code)
    # A subset font keeps only the letters drawn on their own: ঞ that only appears inside জ্ঞ has no cmap entry.
    # Bangla fonts store the base letters in Unicode order, so a glyph between two known letters with the same
    # glyph-to-letter distance is the letter in between (জ = 71, ঝ = 72 -> 73 = ঞ).
    known = sorted((gid[n], ord(t)) for n, t in text.items() if n in gid and len(t) == 1 and 0x0980 <= ord(t) <= 0x09FF)
    for (g1, c1), (g2, c2) in zip(known, known[1:]):
        if 1 < g2 - g1 <= 12 and c2 - g2 == c1 - g1:
            for g in range(g1 + 1, g2):
                name = order[g]
                if name not in text and 0x0980 <= g + (c1 - g1) <= 0x09FF:
                    text[name] = chr(g + (c1 - g1))
    if "GSUB" in font:
        gsub = font["GSUB"].table
        feats: dict[int, set[str]] = {}
        for rec in gsub.FeatureList.FeatureRecord:
            for li in rec.Feature.LookupListIndex:
                feats.setdefault(li, set()).add(rec.FeatureTag)
        subs = []
        for li, lookup in enumerate(gsub.LookupList.Lookup):
            for sub in lookup.SubTable:
                if lookup.LookupType == 7:
                    sub = sub.ExtSubTable
                subs.append((sub, feats.get(li, set())))
        for _ in range(8):  # until nothing new can be explained
            changed = False
            for sub, tags in subs:
                below = bool(tags & {"blwf", "pstf", "vatu"})  # ya-phala / ra-phala written after the letter
                kind = type(sub).__name__
                if kind == "SingleSubst":
                    for src, dst in sub.mapping.items():
                        if src in text and dst not in text:
                            text[dst] = text[src]
                            changed = True
                elif kind == "LigatureSubst":
                    for first, ligs in sub.ligatures.items():
                        for lig in ligs:
                            parts = [first, *lig.Component]
                            if lig.LigGlyph in text or not all(p in text for p in parts):
                                continue
                            joined = "".join(text[p] for p in parts)
                            if below and len(joined) == 2 and joined[1] == HASANT:
                                joined = HASANT + joined[0]
                            text[lig.LigGlyph] = joined
                            changed = True
            if not changed:
                break
    out = {gid[name]: t for name, t in text.items() if name in gid}
    # a glyph still unexplained would come out as a random Latin letter ("Ĵ", "Õ"): leave it out instead
    for g in range(len(order)):
        out.setdefault(g, "")
    return out


def _cmap_stream(mapping: dict[int, str]) -> bytes:
    lines = ["/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap",
             "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
             "/CMapName /QFRebuilt def", "/CMapType 2 def", "1 begincodespacerange", "<0000> <FFFF>", "endcodespacerange"]
    items = sorted(mapping.items())
    for i in range(0, len(items), 100):
        chunk = items[i:i + 100]
        lines.append(f"{len(chunk)} beginbfchar")
        # an unexplained glyph becomes a zero-width space (removed in _tidy), not a random letter
        lines += [f"<{g:04X}> <{''.join(f'{ord(c):04X}' for c in (t or chr(0x200B)))}>" for g, t in chunk]
        lines.append("endbfchar")
    lines += ["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"]
    return "\n".join(lines).encode()


def _rebuild_tables(reader: Any) -> dict[int, Any]:
    """{id(font dict): rebuilt ToUnicode stream} for the embedded Bangla Type0 fonts of the document."""
    from pypdf.generic import DecodedStreamObject

    rebuilt: dict[int, Any] = {}
    seen: set[int] = set()
    for page in reader.pages:
        try:
            fonts = page["/Resources"].get_object()["/Font"].get_object()
        except Exception:  # noqa: BLE001 - a page without fonts
            continue
        for ref in fonts.values():
            font = ref.get_object()
            if id(font) in seen:
                continue
            seen.add(id(font))
            if font.get("/Subtype") != "/Type0":
                continue
            try:
                desc = font["/DescendantFonts"][0].get_object()
                if str(desc.get("/CIDToGIDMap", "/Identity")) != "/Identity":
                    continue
                file2 = desc["/FontDescriptor"].get_object().get("/FontFile2")
                if file2 is None:
                    continue
                mapping = _glyph_texts(file2.get_object().get_data())
                if not any("ঀ" <= ch <= "৿" for t in mapping.values() for ch in t):
                    continue
                stream = DecodedStreamObject()
                stream.set_data(_cmap_stream(mapping))
                rebuilt[id(font)] = (font, stream)
            except Exception:  # noqa: BLE001 - one odd font must not stop the file
                logger.debug("could not rebuild a PDF font table", exc_info=True)
    return rebuilt


def typed_order(text: str) -> str:
    """Drawing order -> typing order: \u09BF / \u09C7 / \u09C8 after their letter (e+aa = o, e+au-mark = au),
    reph (ra + hasant) before its cluster, and the stray Bijoy glyphs Word mixes in."""
    text = _PRE.sub(lambda m: m.group(2) + m.group(1), text)
    text = text.replace("\u09C7\u09BE", "\u09CB").replace("\u09C7\u09D7", "\u09CC")
    text = _REPH.sub(lambda m: "\u09B0" + HASANT + m.group(1), text)
    for odd, letters in _BIJOY_BITS.items():
        text = re.sub(rf"(?<=[\u0980-\u09FF]){odd} ?", letters, text)
    return text


def join_split_words(texts: list[str]) -> list[str]:
    """Join a word the PDF's glyph spacing cut after u / uu / ri-kar where the joined word is written whole elsewhere
    in the document (a real gap between two words stays: the joined form is written nowhere)."""
    words: dict[str, int] = {}
    for t in texts:
        for w in re.findall("[\u0980-\u09FF]+", t):
            words[w] = words.get(w, 0) + 1

    def join(m: re.Match) -> str:
        whole = m.group(1) + m.group(2)
        return whole if words.get(whole, 0) > 0 else m.group(0)

    return [_SPLIT.sub(join, t) for t in texts]


def _tidy(text: str) -> str:
    """Layout extraction keeps the page's spacing: one space between words, no trailing spaces."""
    text = text.replace(chr(0x200B), "")
    text = re.sub(r"[ \t ]{2,}", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def badness(text: str) -> float:
    """Broken-Bangla signs per Bangla letter: a vowel sign starting a word, sign pile-ups, ি / ে before a letter."""
    letters = len(re.findall("[ঀ-৿]", text))
    if letters < 20:
        return 0.0
    return len(_BAD.findall(text)) / letters


def page_texts(reader: Any, plain: list[str]) -> Optional[list[str]]:
    """Each page re-read with the rebuilt font tables, where that reads better than `plain`; None = nothing to do."""
    try:
        import fontTools  # noqa: F401
    except ImportError:
        return None
    tables = _rebuild_tables(reader)
    if not tables:
        return None
    originals = {}
    for key, (font, stream) in tables.items():
        originals[key] = font.get("/ToUnicode")
    from pypdf.generic import NameObject

    try:
        for font, stream in tables.values():
            font[NameObject("/ToUnicode")] = stream
        out, better = [], 0
        for page, old in zip(reader.pages, plain):
            try:
                new = _tidy(typed_order(page.extract_text(extraction_mode="layout") or ""))
            except Exception:  # noqa: BLE001
                new = ""
            if new and badness(new) + 0.002 < badness(old):
                out.append(new)
                better += 1
            else:
                out.append(old)
        return join_split_words(out) if better else None
    finally:  # the reader is the caller's: leave its fonts as they were
        for key, (font, _stream) in tables.items():
            if originals[key] is not None:
                font[NameObject("/ToUnicode")] = originals[key]
