"""Files for the Social AI knowledge base: read the text out of a file, then turn it into Q&A entries.

Supported: PDF, Word (.docx), Excel (.xlsx), PowerPoint (.pptx), OpenDocument text (.odt), CSV / TSV, plain text,
Markdown, HTML and JSON. Office files are zip + XML and are read with the standard library; PDF needs `pypdf`.

What the AI gets:
  * question / answer files (a table with question + answer columns, "প্রশ্ন: … উত্তর: …" text, a JSON list of
    {question, answer}) become one entry per pair,
  * any other file is cut into passages of a few paragraphs; each passage is one entry whose "question" is the
    file title + the passage's first line, so retrieval can find it.
The full text is stored with the file so staff can read and correct exactly what the AI learned.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import re
import zipfile
from html.parser import HTMLParser
from typing import Any, Optional
from xml.etree import ElementTree

from sqlalchemy.orm import Session

from . import bangla_text, models, social_ai_knowledge

MAX_BYTES = 15 * 1024 * 1024
MAX_TEXT = 2_000_000
PASSAGE_CHARS = 900
EXTENSIONS = {
    "pdf", "docx", "xlsx", "pptx", "odt", "csv", "tsv", "txt", "md", "markdown", "html", "htm", "json",
}


class FileReadError(ValueError):
    """The file cannot be read; the message is shown to the user."""


def extension(filename: str) -> str:
    return (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()


# ── reading ──────────────────────────────────────────────────────────────


def _decode(data: bytes) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    head = data[:4000]
    if len(head) >= 4 and head.count(b"\x00") > len(head) // 4:  # UTF-16 without a BOM (Excel "Unicode Text")
        little = head[1::2].count(b"\x00") >= head[0::2].count(b"\x00")
        return data.decode("utf-16-le" if little else "utf-16-be", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        # a UTF-8 file with a few broken bytes stays UTF-8: cp1252 would turn every Bangla letter into "à¦…" junk
        text = data.decode("utf-8", errors="replace")
        multibyte = sum(1 for ch in text[:20000] if ord(ch) > 127 and ch != "�")
        if text.count("�") <= max(3, len(text) // 200) and multibyte > 10 * text.count("�"):
            return text
        # UTF-16 Bangla has no zero bytes (০৯xx): accept it when it reads as Bangla / plain text
        for enc in ("utf-16-le", "utf-16-be"):
            if len(data) % 2:
                break
            try:
                candidate = data.decode(enc)
            except UnicodeDecodeError:
                continue
            sample = candidate[:3000]
            good = sum(1 for ch in sample if "ঀ" <= ch <= "৿" or ch.isascii() or ch in "‌‍‘’“”")
            if sample and good / len(sample) > 0.95:
                return candidate
        return data.decode("cp1252", errors="replace")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _run_font(run) -> str:
    """The Latin font of one Word / PowerPoint run (w:rFonts ascii / hAnsi, a:latin typeface)."""
    for el in run.iter():
        if _local(el.tag) in ("rFonts", "latin"):
            for key, value in el.attrib.items():
                if _local(key) in ("ascii", "hAnsi", "typeface") and value:
                    return value
    return ""


def _xml_text(xml: bytes, paragraph_tag: str, text_tag: str, tab_tag: str = "", default_font: str = "") -> list[str]:
    """The paragraphs of an Office XML part (namespace-agnostic). Runs in a Bijoy font (SutonnyMJ …) are turned
    into Unicode Bangla, so old Bangla documents read correctly."""
    root = ElementTree.fromstring(xml)
    paragraphs = []
    for node in root.iter():
        if _local(node.tag) != paragraph_tag:
            continue
        parts = []
        for child in node.iter():
            name = _local(child.tag)
            if name == "r":
                text = "".join(t.text or "" for t in child.iter() if _local(t.tag) == text_tag)
                if text and bangla_text.is_bijoy_font(_run_font(child) or default_font):
                    text = bangla_text.bijoy_to_unicode(text)
                parts.append(text)
            elif tab_tag and name == tab_tag:
                parts.append("\t")
        line = "".join(parts).strip()
        if line:
            paragraphs.append(line)
    return paragraphs


def _zip(data: bytes) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise FileReadError("ফাইলটি খোলা গেল না — ঠিক ফরম্যাটে সেভ করা আছে কি না দেখুন (পুরনো .doc/.xls/.ppt হলে .docx/.xlsx/.pptx করে নিন)।") from exc


_MAX_PART = 60 * 1024 * 1024  # one unpacked XML part (a "zip bomb" is refused)


def _read(z: zipfile.ZipFile, name: str) -> bytes:
    if z.getinfo(name).file_size > _MAX_PART:
        raise FileReadError("ফাইলের ভেতরের অংশ অস্বাভাবিক বড় — ফাইলটি পড়া হলো না।")
    return z.read(name)


def _docx_default_font(z: zipfile.ZipFile) -> str:
    """The document's default Latin font (styles.xml: docDefaults, else the first style that names one)."""
    if "word/styles.xml" not in z.namelist():
        return ""
    root = ElementTree.fromstring(_read(z, "word/styles.xml"))
    for el in root.iter():
        if _local(el.tag) in ("docDefaults", "style"):
            font = _run_font(el)
            if font:
                return font
    return ""


def _docx(data: bytes) -> str:
    with _zip(data) as z:
        parts = ["word/document.xml"] + sorted(n for n in z.namelist() if re.match(r"word/(header|footer)\d*\.xml$", n))
        default_font = _docx_default_font(z)
        lines: list[str] = []
        for name in parts:
            if name in z.namelist():
                lines += _xml_text(_read(z, name), "p", "t", "tab", default_font)
    return "\n".join(lines)


def _odt(data: bytes) -> str:
    with _zip(data) as z:
        root = ElementTree.fromstring(_read(z, "content.xml"))
    lines = []
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1] in ("p", "h"):
            line = "".join(node.itertext()).strip()
            if line:
                lines.append(line)
    return "\n".join(lines)


def _pptx(data: bytes) -> str:
    with _zip(data) as z:
        slides = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                        key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
        out = []
        for index, name in enumerate(slides, 1):
            lines = _xml_text(_read(z, name), "p", "t")
            if lines:
                out.append(f"স্লাইড {index}\n" + "\n".join(lines))
    return "\n\n".join(out)


def _xlsx_rows(data: bytes) -> list[list[str]]:
    """Every non-empty row of every sheet (cells as text)."""
    with _zip(data) as z:
        names = z.namelist()
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ElementTree.fromstring(_read(z, "xl/sharedStrings.xml"))
            for si in root:
                shared.append("".join(t.text or "" for t in si.iter() if t.tag.rsplit("}", 1)[-1] == "t"))
        rows: list[list[str]] = []
        sheets = sorted((n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n)),
                        key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
        for name in sheets:
            root = ElementTree.fromstring(_read(z, name))
            for row in root.iter():
                if row.tag.rsplit("}", 1)[-1] != "row":
                    continue
                cells: dict[int, str] = {}
                for cell in row:
                    if cell.tag.rsplit("}", 1)[-1] != "c":
                        continue
                    ref = cell.get("r", "")
                    letters = re.match(r"[A-Z]+", ref)
                    col = 0
                    for ch in (letters.group(0) if letters else ""):
                        col = col * 26 + (ord(ch) - 64)
                    col = col - 1 if col else len(cells)
                    kind = cell.get("t")
                    value = ""
                    for child in cell:
                        tag = child.tag.rsplit("}", 1)[-1]
                        if tag == "v" and child.text is not None:
                            value = shared[int(child.text)] if kind == "s" and child.text.isdigit() and int(child.text) < len(shared) else child.text
                        elif tag == "is":
                            value = "".join(t.text or "" for t in child.iter() if t.tag.rsplit("}", 1)[-1] == "t")
                    if value.strip():
                        cells[col] = value.strip()
                if cells:
                    rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
    return rows


def _pdf(data: bytes) -> tuple[str, str]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - installed with the backend
        raise FileReadError("PDF পড়ার অংশটি সার্ভারে নেই (pypdf)।") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:  # noqa: BLE001
                raise FileReadError("PDF-টি পাসওয়ার্ড দিয়ে লক করা — লক খুলে আবার দিন।") from exc
        pages = [_pdf_page(page) for page in reader.pages]
        # Unicode Bangla fonts with a broken letter table (Word + Kalpurush / Nikosh …): read again from the font
        try:
            from . import pdf_bangla

            pages = pdf_bangla.page_texts(reader, pages) or pages
        except Exception:  # noqa: BLE001 - the plain reading stays
            logging.getLogger(__name__).exception("Bangla PDF repair failed; using the plain text")
    except FileReadError:
        raise
    except Exception as exc:  # noqa: BLE001 - a broken PDF
        raise FileReadError("PDF-টি পড়া গেল না (ফাইলটি নষ্ট হতে পারে)।") from exc
    text = "\n\n".join(p for p in pages if p)
    note = ""
    if not text.strip():
        note = "এই PDF-এ লেখা নেই, শুধু ছবি (স্ক্যান করা)। লেখাটি নিচে টাইপ / পেস্ট করে সংরক্ষণ করুন।"
    elif _looks_garbled(text):
        note = ("PDF-এর কিছু বাংলা লেখা ঠিকমতো পড়া যায়নি। নিচের লেখা দেখে ঠিক করুন, "
                "অথবা ইউনিকোড বাংলায় লেখা ফাইল (Word / ইউনিকোড PDF) দিন।")
    return text, note


def _pdf_fonts(page) -> list[str]:
    try:
        fonts = page["/Resources"].get_object().get("/Font") or {}
        return [str(f.get_object().get("/BaseFont") or "") for f in fonts.get_object().values()]
    except Exception:  # noqa: BLE001 - odd resources: no font names
        return []


def _pdf_page(page) -> str:
    """One page's text: a Bijoy-font page (SutonnyMJ …) turned into Unicode Bangla, and ি / ে / ৈ that a PDF
    keeps in front of their letter put back behind it."""
    text = (page.extract_text() or "").strip()
    if not text:
        return text
    if any(bangla_text.is_bijoy_font(f) for f in _pdf_fonts(page)) and bangla_text.looks_bijoy(text):
        return bangla_text.bijoy_to_unicode(text)
    return bangla_text.fix_visual_order(text)


def _looks_garbled(text: str) -> bool:
    """Bangla that is still in Bijoy encoding (Latin letters instead of Bangla)."""
    return bangla_text.looks_bijoy(text)


class _Html(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _html(data: bytes) -> str:
    parser = _Html()
    parser.feed(_decode(data))
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", "".join(parser.parts))).strip()


# ── the document's shape as Markdown (knowledge base files) ────────────────
# Only what the in-app viewer shows (frontend components/MarkdownView.jsx): # headings, **bold**, - / 1. lists,
# | tables |. Bangla in a Bijoy font is turned into Unicode run by run, as in the plain reader.


def _cell(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("|", "／")).strip()


def md_table(rows: list[list[str]]) -> str:
    """Rows (the first = the header) as a Markdown table."""
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    lines = []
    for i, r in enumerate(rows):
        cells = [_cell(str(c)) for c in r] + [""] * (width - len(r))
        lines.append("| " + " | ".join(cells) + " |")
        if i == 0:
            lines.append("|" + " --- |" * width)
    return "\n".join(lines)


def _docx_styles(z: zipfile.ZipFile) -> dict[str, str]:
    """style id → style name, lower case ("Heading1" → "heading 1"; a Bangla Word names them the same way)."""
    if "word/styles.xml" not in z.namelist():
        return {}
    out = {}
    for el in ElementTree.fromstring(_read(z, "word/styles.xml")).iter():
        if _local(el.tag) == "style":
            sid = next((v for k, v in el.attrib.items() if _local(k) == "styleId"), "")
            name = next((v for c in el if _local(c.tag) == "name" for k, v in c.attrib.items() if _local(k) == "val"), "")
            if sid:
                out[sid] = (name or sid).lower()
    return out


def _docx_numbering(z: zipfile.ZipFile) -> dict[tuple[str, str], bool]:
    """(numId, level) → True when that list level is numbered (1. 2. …), False for bullets."""
    if "word/numbering.xml" not in z.namelist():
        return {}
    root = ElementTree.fromstring(_read(z, "word/numbering.xml"))
    val = lambda el: next((v for k, v in el.attrib.items() if _local(k) == "val"), "")  # noqa: E731
    abstract: dict[str, dict[str, bool]] = {}
    for el in root:
        if _local(el.tag) == "abstractNum":
            aid = next((v for k, v in el.attrib.items() if _local(k) == "abstractNumId"), "")
            levels = {}
            for lvl in el:
                if _local(lvl.tag) == "lvl":
                    ilvl = next((v for k, v in lvl.attrib.items() if _local(k) == "ilvl"), "0")
                    fmt = next((val(c) for c in lvl if _local(c.tag) == "numFmt"), "bullet")
                    levels[ilvl] = fmt not in ("bullet", "none", "")
            abstract[aid] = levels
    out = {}
    for el in root:
        if _local(el.tag) == "num":
            nid = next((v for k, v in el.attrib.items() if _local(k) == "numId"), "")
            aid = next((val(c) for c in el if _local(c.tag) == "abstractNumId"), "")
            for ilvl, numbered in abstract.get(aid, {}).items():
                out[(nid, ilvl)] = numbered
    return out


def _flag(el, name: str) -> bool:
    """<w:b/> / <w:b w:val="true"/> is on; w:val="0" / "false" is off."""
    for c in el:
        if _local(c.tag) == name:
            v = next((v for k, v in c.attrib.items() if _local(k) == "val"), "true")
            return v.lower() not in ("0", "false", "off", "none")
    return False


def _docx_runs(p, default_font: str) -> str:
    out = []
    for r in p.iter():
        name = _local(r.tag)
        if name == "tab":
            out.append(" ")
        if name != "r":
            continue
        text = "".join(t.text or "" for t in r if _local(t.tag) == "t")
        if not text:
            continue
        if bangla_text.is_bijoy_font(_run_font(r) or default_font):
            text = bangla_text.bijoy_to_unicode(text)
        rpr = next((c for c in r if _local(c.tag) == "rPr"), None)
        if rpr is not None and _flag(rpr, "b") and text.strip():
            lead, core, tail = re.match(r"^(\s*)(.*?)(\s*)$", text, re.S).groups()
            text = f"{lead}**{core}**{tail}"
        out.append(text)
    return re.sub(r"\*\*\*\*", "", "".join(out)).strip()


def _docx_md(data: bytes) -> str:
    with _zip(data) as z:
        default_font = _docx_default_font(z)
        styles, numbering = _docx_styles(z), _docx_numbering(z)
        root = ElementTree.fromstring(_read(z, "word/document.xml"))
        body = next((el for el in root.iter() if _local(el.tag) == "body"), root)
        out: list[str] = []
        numbers: dict[tuple[str, str], int] = {}

        def paragraph(p) -> str:
            text = _docx_runs(p, default_font)
            if not text:
                return ""
            ppr = next((c for c in p if _local(c.tag) == "pPr"), None)
            style, num = "", None
            if ppr is not None:
                for c in ppr:
                    if _local(c.tag) == "pStyle":
                        style = styles.get(next((v for k, v in c.attrib.items() if _local(k) == "val"), ""), "")
                    elif _local(c.tag) == "numPr":
                        val = {_local(x.tag): next((v for k, v in x.attrib.items() if _local(k) == "val"), "") for x in c}
                        if val.get("numId") not in (None, "", "0"):
                            num = (val["numId"], val.get("ilvl") or "0")
            m = re.match(r"(?:heading|শিরোনাম)\s*(\d)", style)
            if style in ("title",) or m:
                level = 1 if style == "title" else min(int(m.group(1)), 6)
                return "#" * level + " " + text.replace("**", "")
            if style == "subtitle":
                return "## " + text.replace("**", "")
            if num or style.startswith("list"):
                level = int(num[1]) if num and num[1].isdigit() else 0
                if num and numbering.get(num):
                    numbers[num] = numbers.get(num, 0) + 1
                    return "  " * level + f"{numbers[num]}. {text}"
                return "  " * level + f"- {text}"
            return text

        for el in body:
            tag = _local(el.tag)
            if tag == "p":
                line = paragraph(el)
                if line:
                    out.append(line)
            elif tag == "tbl":
                rows = []
                for tr in el:
                    if _local(tr.tag) != "tr":
                        continue
                    rows.append([" ".join(filter(None, (_docx_runs(p, default_font) for p in tc.iter() if _local(p.tag) == "p")))
                                 for tc in tr if _local(tc.tag) == "tc"])
                table = md_table(rows)
                if table:
                    out.append(table)
            elif tag == "sdt":  # a content control (title page, table of contents) holds plain paragraphs
                out += [x for x in (paragraph(p) for p in el.iter() if _local(p.tag) == "p") if x]
    # a blank line between blocks, list items / table rows together
    joined: list[str] = []
    kind = lambda x: "-" if re.match(r"^\s*-\s", x) else ("1" if re.match(r"^\s*\d+\.\s", x) else "")  # noqa: E731
    for line in out:
        if joined and not (kind(line) and kind(line) == kind(joined[-1])):
            joined.append("")
        joined.append(line)
    return "\n".join(joined)


def _pptx_md(data: bytes) -> str:
    with _zip(data) as z:
        slides = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                        key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
        out = []
        for index, name in enumerate(slides, 1):
            root = ElementTree.fromstring(_read(z, name))
            title, lines = "", []
            for sp in root.iter():
                if _local(sp.tag) != "sp":
                    continue
                is_title = any(_local(e.tag) == "ph" and next((v for k, v in e.attrib.items() if _local(k) == "type"), "")
                               in ("title", "ctrTitle") for e in sp.iter())
                for p in sp.iter():
                    if _local(p.tag) != "p":
                        continue
                    text = "".join(t.text or "" for t in p.iter() if _local(t.tag) == "t").strip()
                    if not text:
                        continue
                    if is_title and not title:
                        title = text
                    else:
                        lvl = next((int(v) for e in p if _local(e.tag) == "pPr" for k, v in e.attrib.items()
                                    if _local(k) == "lvl" and v.isdigit()), 0)
                        lines.append("  " * lvl + f"- {text}")
            if title or lines:
                out.append(f"## স্লাইড {index}" + (f": {title}" if title else "") + ("\n\n" + "\n".join(lines) if lines else ""))
    return "\n\n".join(out)


def _odt_md(data: bytes) -> str:
    with _zip(data) as z:
        root = ElementTree.fromstring(_read(z, "content.xml"))
    body = next((el for el in root.iter() if _local(el.tag) == "text" and len(el)), root)
    out: list[str] = []

    def walk(el, depth: int = 0) -> None:
        for node in el:
            tag = _local(node.tag)
            text = re.sub(r"\s+", " ", "".join(node.itertext())).strip()
            if tag == "h" and text:
                level = next((v for k, v in node.attrib.items() if _local(k) == "outline-level"), "1")
                out.append("#" * min(int(level) if level.isdigit() else 1, 6) + " " + text)
            elif tag == "p" and text:
                out.append("  " * max(depth - 1, 0) + "- " + text if depth else text)
            elif tag in ("list", "list-item", "section"):
                walk(node, depth + (1 if tag == "list" else 0))
            elif tag == "table":
                rows = [[re.sub(r"\s+", " ", "".join(c.itertext())).strip() for c in tr if _local(c.tag) == "table-cell"]
                        for tr in node.iter() if _local(tr.tag) == "table-row"]
                table = md_table(rows)
                if table:
                    out.append(table)

    walk(body)
    return "\n\n".join(out)


class _HtmlMd(HTMLParser):
    """HTML → Markdown: headings, paragraphs, bold, list items, tables."""

    def __init__(self):
        super().__init__()
        self.out: list[str] = []
        self.line: list[str] = []
        self.skip = 0
        self.row: Optional[list[str]] = None
        self.cell: Optional[list[str]] = None
        self.table: list[list[str]] = []
        self.prefix = ""

    def _flush(self):
        text = re.sub(r"\s+", " ", "".join(self.line)).strip()
        self.line = []
        if text and text not in ("**", "****"):
            self.out.append(self.prefix + text)
        self.prefix = ""

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        elif self.skip:
            return
        elif tag == "table":
            self._flush()
            self.table = []
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = []
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._flush()
            self.prefix = "#" * int(tag[1]) + " "
        elif tag == "li":
            self._flush()
            self.prefix = "- "
        elif tag in ("p", "div", "section", "article", "ul", "ol", "br"):
            if self.cell is None:
                self._flush()
        elif tag in ("b", "strong"):
            (self.cell if self.cell is not None else self.line).append("**")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self.skip:
            self.skip -= 1
        elif self.skip:
            return
        elif tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append("".join(self.cell).replace("**", ""))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.table.append(self.row)
            self.row = None
        elif tag == "table":
            table = md_table(self.table)
            if table:
                self.out.append(table)
            self.table = []
        elif tag in ("b", "strong"):
            (self.cell if self.cell is not None else self.line).append("**")
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6", "li", "p", "div", "section", "article") and self.cell is None:
            self._flush()

    def handle_data(self, data):
        if not self.skip:
            (self.cell if self.cell is not None else self.line).append(data)


def _html_md(data: bytes) -> str:
    parser = _HtmlMd()
    parser.feed(_decode(data))
    parser._flush()
    lines = [re.sub(r"\*\*\s*\*\*", "", x).strip() for x in parser.out]
    joined: list[str] = []
    for line in lines:
        if not line:
            continue
        if joined and not (line.startswith("- ") and joined[-1].startswith("- ")):
            joined.append("")
        joined.append(line)
    return "\n".join(joined)


_Q_HEAD = {"question", "questions", "q", "প্রশ্ন", "প্রশ্নসমূহ"}
_A_HEAD = {"answer", "answers", "a", "উত্তর", "জবাব"}
_C_HEAD = {"category", "বিভাগ", "ক্যাটাগরি"}
_K_HEAD = {"keywords", "keyword", "কিওয়ার্ড", "শব্দ"}


def _rows_to_qa(rows: list[list[str]]) -> Optional[list[dict[str, str]]]:
    """A table whose header has question + answer columns → Q&A items (None when it is not such a table)."""
    if not rows:
        return None
    head = [c.strip().lower().lstrip("﻿") for c in rows[0]]

    def col(names):
        return next((i for i, h in enumerate(head) if h in names), -1)

    q, a, c, k = col(_Q_HEAD), col(_A_HEAD), col(_C_HEAD), col(_K_HEAD)
    if q < 0 or a < 0:
        return None
    items = []
    for row in rows[1:]:
        cell = lambda i: row[i].strip() if 0 <= i < len(row) else ""  # noqa: E731
        if len(cell(q)) >= 2 and cell(a):
            items.append({"question": cell(q), "answer": cell(a), "category": cell(c)[:60], "keywords": cell(k)[:500]})
    return items


def read_file(filename: str, data: bytes, markdown: bool = False) -> dict[str, Any]:
    """{text, qa: [items] | None, note} — raises FileReadError with a message for the user.
    `markdown`: keep the document's shape as Markdown (headings, bold, lists, tables) — the knowledge base's files
    (user, 14 Dec 2026: the file must look in the database the way it is edited); others get plain text."""
    if not data:
        raise FileReadError("ফাইলটি খালি।")
    if len(data) > MAX_BYTES:
        raise FileReadError("ফাইল ১৫ MB-এর বেশি বড় — ভাগ করে দিন।")
    ext = extension(filename)
    if ext not in EXTENSIONS:
        raise FileReadError(f'".{ext or "?"}" ফাইল পড়া যায় না। PDF, Word (.docx), Excel (.xlsx), PowerPoint (.pptx), '
                            "CSV, TXT, Markdown, HTML বা JSON দিন।")
    try:
        return _read_by_type(ext, data, markdown)
    except FileReadError:
        raise
    except (ElementTree.ParseError, KeyError, ValueError, IndexError, zipfile.BadZipFile, UnicodeError) as exc:
        # a damaged / hand-made Office file: say so instead of failing with a server error
        raise FileReadError("ফাইলের ভেতরের গঠন ঠিক নেই — ফাইলটি খুলে আবার সেভ করে দিন।") from exc


def _read_by_type(ext: str, data: bytes, markdown: bool = False) -> dict[str, Any]:
    note = ""
    qa: Optional[list[dict[str, str]]] = None
    if ext == "pdf":
        text, note = _pdf(data)
    elif ext == "docx":
        text = _docx_md(data) if markdown else _docx(data)
    elif ext == "odt":
        text = _odt_md(data) if markdown else _odt(data)
    elif ext == "pptx":
        text = _pptx_md(data) if markdown else _pptx(data)
    elif ext == "xlsx":
        rows = _xlsx_rows(data)
        qa = _rows_to_qa(rows)
        text = md_table(rows) if markdown else "\n".join("\t".join(r) for r in rows)
    elif ext in ("csv", "tsv"):
        raw = _decode(data)
        dialect = "excel-tab" if ext == "tsv" or ("\t" in raw.split("\n", 1)[0] and "," not in raw.split("\n", 1)[0]) else "excel"
        rows = [r for r in csv.reader(io.StringIO(raw), dialect=dialect) if any(c.strip() for c in r)]
        qa = _rows_to_qa(rows)
        text = md_table(rows) if markdown else "\n".join("\t".join(r) for r in rows)
    elif ext in ("html", "htm"):
        text = _html_md(data) if markdown else _html(data)
    elif ext == "json":
        raw = _decode(data)
        try:
            parsed = json.loads(raw)
        except ValueError as exc:
            raise FileReadError("JSON ফাইলটি ঠিক নেই।") from exc
        items = parsed.get("qa") if isinstance(parsed, dict) else parsed
        if isinstance(items, list) and items and all(isinstance(i, dict) and i.get("question") and i.get("answer") for i in items):
            qa = [{"question": str(i["question"]), "answer": str(i["answer"]), "category": str(i.get("category") or "")[:60],
                   "keywords": str(i.get("keywords") or "")[:500]} for i in items]
            text = "\n\n".join(f"প্রশ্ন: {i['question']}\nউত্তর: {i['answer']}" for i in qa)
        else:
            text = json.dumps(parsed, ensure_ascii=False, indent=2)
    else:
        text = _decode(data)
    text = text.replace("\r\n", "\n").replace("\x00", "").strip()
    # Excel's plain "CSV" saves every Bangla letter as "?": nothing to recover — say how to save it instead
    if (ext in ("csv", "tsv", "txt") and not note and len(re.findall(r"\?{3,}", text)) >= 3
            and not re.search("[ঀ-৿]", text)):
        note = 'ফাইলে বাংলা লেখার জায়গায় "???" — Excel-এ "CSV UTF-8 (Comma delimited)" হিসেবে সেভ করে আবার দিন।'
    if bangla_text.looks_bijoy(text):  # any file type: Bangla still in Bijoy encoding becomes Unicode Bangla
        text = bangla_text.bijoy_to_unicode(text)
    text = text[:MAX_TEXT]
    if not text and not note:
        note = "ফাইলে কোনো লেখা পাওয়া যায়নি।"
    return {"text": text, "qa": qa, "note": note}


# ── turning text into entries ────────────────────────────────────────────


def passages(text: str, limit: int = PASSAGE_CHARS) -> list[str]:
    """Paragraph groups of about `limit` characters (a very long paragraph is split at sentence ends)."""
    blocks: list[str] = []
    text = re.sub(r"(?m)^(#{1,6} [^\n]+)\n\s*\n(?=\S)", r"\1\n", text or "")
    for para in re.split(r"\n\s*\n|\n(?=\s*(?:[-•*]|\d+[.)]|স্লাইড \d+))", text):
        para = para.strip()
        while len(para) > limit * 1.5:
            cut = max(para.rfind(mark, 0, limit) for mark in ("। ", ". ", "? ", "! ", "\n"))
            cut = cut + 1 if cut > limit // 3 else limit
            blocks.append(para[:cut].strip())
            para = para[cut:].strip()
        if para:
            blocks.append(para)
    out: list[str] = []
    current = ""
    for block in blocks:
        if current and len(current) + len(block) > limit:
            out.append(current)
            current = block
        else:
            current = f"{current}\n\n{block}" if current else block
    if current:
        out.append(current)
    return [p for p in out if len(p.strip()) >= 20]


def build_items(title: str, text: str, qa: Optional[list[dict[str, str]]]) -> tuple[str, list[dict[str, str]]]:
    """(kind, items) for a file's text."""
    if qa:
        return "qa", qa
    pairs = social_ai_knowledge.parse_qa_text(text)
    if len(pairs) >= 2:
        return "qa", pairs
    items = []
    for index, passage in enumerate(passages(text), 1):
        first = re.sub(r"\s+", " ", passage.split("\n", 1)[0]).strip()[:140]
        items.append({"question": f"{title} — {first}" if first else f"{title} (অংশ {index})",
                      "answer": passage, "keywords": title[:200]})
    return "document", items


def index_file(db: Session, row: models.SocialKnowledgeFile, qa: Optional[list[dict[str, str]]] = None) -> int:
    """(Re)build the Q&A entries of one file from its stored text. Returns how many were made."""
    from .models import bd_now

    now = bd_now()
    db.query(models.SocialQA).filter(models.SocialQA.file_id == row.id, models.SocialQA.deleted_at.is_(None)).update(
        {models.SocialQA.deleted_at: now, models.SocialQA.updated_at: now}, synchronize_session=False)
    kind, items = build_items(row.title or row.filename, row.text or "", qa)
    category = (row.category or row.title or row.filename)[:60]
    seen: set[str] = set()
    for item in items:
        question = str(item.get("question") or "").strip()[:1000]
        answer = str(item.get("answer") or "").strip()[:social_ai_knowledge.MAX_ANSWER]
        if len(question) < 2 or not answer or question.lower() in seen:
            continue
        seen.add(question.lower())
        db.add(models.SocialQA(
            question=question, answer=answer, keywords=str(item.get("keywords") or "")[:500],
            category=(str(item.get("category") or "") or category)[:60], enabled=bool(row.enabled),
            file_id=row.id, created_by=row.created_by, data_class="static", status="active", version=1,
        ))
    row.kind = kind
    row.entry_count = len(seen)
    return row.entry_count


def repair_bangla(db: Session, row: models.SocialKnowledgeFile) -> bool:
    """A file read before Bijoy conversion existed: its stored text becomes Unicode Bangla and the AI re-learns it."""
    if not row.text or not bangla_text.looks_bijoy(row.text):
        return False
    row.text = bangla_text.bijoy_to_unicode(row.text)
    index_file(db, row)
    return True
