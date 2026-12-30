"""The software's documentation (Settings → সফটওয়্যার ডকুমেন্টেশন, and the AI chat widget's "how / where" answers).

One Markdown file per feature in backend/app/docs/, with a small header:

    ---
    title: করণীয় (Tasks)
    section: অতিথি ও লিড
    order: 20
    route: /admin/tasks
    perm: tasks.view, tasks.manual_entry      (any of them; empty = everyone signed in; "super" = Super Admin only)
    keywords: task, lead, করণীয়, লিড
    summary: এক লাইনে কী
    ---
    # …the page…

Dynamic: a new / changed file is picked up without a restart (files are re-read when they change), each person
sees only the pages of the features they can use, and the same text answers the AI chat widget. Keep the docs in
step with the code (CLAUDE.md → "Documentation").
"""
from __future__ import annotations

import math
import os
import re
import threading
from dataclasses import dataclass, field
from typing import Any, Optional

DOCS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs")

# the order of the sections in the side list
SECTION_ORDER = [
    "শুরু করুন", "অতিথি ও লিড", "প্রোগ্রাম ও শিট", "ইনবক্স", "AI", "রিপোর্ট ও পারফরম্যান্স",
    "টিম ও যোগাযোগ", "ইউজার, গ্রুপ ও অনুমতি", "সেটিংস", "সিস্টেম (সুপার এডমিন)",
]

_lock = threading.Lock()
_cache: dict[str, Any] = {"stamp": None, "docs": []}
_WORD = re.compile(r"[a-z0-9ঀ-৿]+")


@dataclass
class Doc:
    slug: str
    title: str
    section: str
    order: int
    body: str
    route: str = ""
    perms: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    summary: str = ""

    def brief(self) -> dict[str, Any]:
        return {"slug": self.slug, "title": self.title, "section": self.section, "order": self.order,
                "route": self.route, "summary": self.summary}

    def full(self) -> dict[str, Any]:
        return {**self.brief(), "body": self.body, "keywords": self.keywords}


def _parse(slug: str, text: str) -> Optional[Doc]:
    text = text.replace("\r\n", "\n").lstrip("﻿")
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---", 4)
    if end < 0:
        return None
    head, body = text[4:end], text[end + 4:].lstrip("\n")
    meta: dict[str, str] = {}
    for line in head.split("\n"):
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip().lower()] = value.strip()
    if not meta.get("title") or not meta.get("section"):
        return None
    try:
        order = int(meta.get("order") or 100)
    except ValueError:
        order = 100
    split = lambda v: [x.strip() for x in (v or "").split(",") if x.strip()]  # noqa: E731
    return Doc(slug=slug, title=meta["title"], section=meta["section"], order=order, body=body.rstrip() + "\n",
               route=meta.get("route", ""), perms=split(meta.get("perm")), keywords=split(meta.get("keywords")),
               summary=meta.get("summary", ""))


def _stamp() -> tuple:
    try:
        names = sorted(n for n in os.listdir(DOCS_DIR) if n.endswith(".md"))
    except OSError:
        return ()
    return tuple((n, os.path.getmtime(os.path.join(DOCS_DIR, n))) for n in names)


def all_docs() -> list[Doc]:
    """Every doc, re-read whenever a file was added / changed / removed."""
    stamp = _stamp()
    with _lock:
        if _cache["stamp"] == stamp:
            return list(_cache["docs"])
    docs = []
    for name, _mtime in stamp:
        try:
            with open(os.path.join(DOCS_DIR, name), encoding="utf-8") as fh:
                doc = _parse(name[:-3], fh.read())
        except OSError:
            doc = None
        if doc is not None:
            docs.append(doc)
    rank = {s: i for i, s in enumerate(SECTION_ORDER)}
    docs.sort(key=lambda d: (rank.get(d.section, len(rank)), d.order, d.title))
    with _lock:
        _cache.update(stamp=stamp, docs=docs)
    return list(docs)


def can_read(doc: Doc, user, perms: set[str]) -> bool:
    if not doc.perms or getattr(user, "is_super_admin", False):
        return True
    if "super" in doc.perms:
        return False
    if "admin" in doc.perms and getattr(user, "role", "") == "admin":
        return True
    return any(p in perms for p in doc.perms)


def permission_reference() -> Doc:
    """A page built from the code itself: every permission, what it gives and what happens without it — always
    complete, whatever permission is added later."""
    from .permission_docs import doc_for
    from .permissions import PERMISSIONS

    lines = ["# অনুমতির পূর্ণ তালিকা", "",
             "এই পেজ সফটওয়্যারের অনুমতির তালিকা থেকে নিজে তৈরি হয় — নতুন অনুমতি যোগ হলে এখানে নিজেই আসে। "
             "রোলে কোন অনুমতি থাকবে তা ঠিক করেন সুপার এডমিন (বাম মেনু → অনুমতি)।", ""]
    category = None
    for key, label, cat in PERMISSIONS:
        if cat != category:
            category = cat
            lines += ["", f"## {cat}", "", "| অনুমতি | কী | না থাকলে |", "|---|---|---|"]
        info = doc_for(key)
        allows = "; ".join(info["allows"]) if info["allows"] else label
        lines.append(f"| `{key}` | **{label}** — {allows} | {info['without'] or '—'} |")
    return Doc(slug="permissions-reference", title="অনুমতির পূর্ণ তালিকা", section="ইউজার, গ্রুপ ও অনুমতি", order=90,
               body="\n".join(lines) + "\n", route="/admin/roles",
               keywords=["permission", "অনুমতি", "পারমিশন", "role", "রোল", "কী দেয়"],
               summary="প্রতিটি অনুমতি কী দেয় ও না থাকলে কী হয় (সফটওয়্যার থেকে নিজে তৈরি)")


def visible(db, user) -> list[Doc]:
    from .permissions import get_effective_permissions, is_ungrouped_new_user

    if is_ungrouped_new_user(db, user):
        return []
    perms = get_effective_permissions(db, user)
    docs = [d for d in all_docs() if can_read(d, user, perms)]
    try:
        reference = permission_reference()
        rank = {s: i for i, s in enumerate(SECTION_ORDER)}
        docs.append(reference)
        docs.sort(key=lambda d: (rank.get(d.section, len(rank)), d.order, d.title))
    except Exception:  # noqa: BLE001 - the generated page must never break the documentation
        pass
    return docs


def get(db, user, slug: str) -> Optional[Doc]:
    return next((d for d in visible(db, user) if d.slug == slug), None)


def _tokens(text: str) -> list[str]:
    return _WORD.findall((text or "").lower())


# words of the asking itself ("কীভাবে … করব?"): they say nothing about WHICH page. Counted like any other word they put
# the long AI guides above the করণীয় guide for "লিড কীভাবে এসাইন করব" (28 Dec 2026)
_ASKING = set(_tokens("কিভাবে কেমনে করব করবো করি করুন করবেন দেব দেবো দিব দিবো দেখব দেখবো পাব পাবো যাব যায় চাই লাগবে কোথা কই "
                      "korbo korb kori korben dibo debo dekhbo pabo jabo jay chai lagbe kothai koi kemne"))


# one act, many spellings that share no beginning: মুছব / মোছা / ডিলিট / delete / muche
_DELETE = ("মুছ", "মোছ", "ডিলিট", "রিমুভ", "delete", "remove", "muche", "mucho", "muchb")


def _query_words(query: str) -> list[list[str]]:
    """Each real word of the question with its other forms: without a Bangla ending, and Banglish ↔ Bangla."""
    from . import social_ai

    skip = _ASKING | social_ai._STOP | social_ai._QUESTION_WORDS
    words = [w for w in dict.fromkeys(_tokens(query)) if len(w) > 1]
    return [list(dict.fromkeys([w, social_ai._stem(w), *(s for s in social_ai._same(w) if len(s) > 1),
                                *(_DELETE if w.startswith(_DELETE) else ())]))
            for w in [w for w in words if w not in skip] or words]


def search(db, user, query: str, limit: int = 8) -> list[dict[str, Any]]:
    """Docs that match the words of `query`, with a short excerpt. The title counts most, then keywords / summary, then
    the text; a word few docs have counts more than one that is everywhere."""
    words = _query_words(query)
    if not words:
        return []
    docs = [(d, *(" " + " ".join(_tokens(x)) for x in (d.title, " ".join(d.keywords) + " " + d.summary, d.body)))
            for d in visible(db, user)]
    scores = [0.0] * len(docs)
    for forms in words:
        hits = [next((n for n, text in ((5, title), (3, keys), (1, body)) if any(f" {f}" in text for f in forms)), 0)
                for _doc, title, keys, body in docs]
        rare = math.log(1 + len(docs) / max(1, sum(1 for h in hits if h)))
        scores = [s + h * rare for s, h in zip(scores, hits)]
    # the title or a keyword of two words or more, said as it is ("আমার AI কী"): its small words count too
    asked = " " + " ".join(_tokens(query)) + " "
    scores = [n + 8 * any(f" {' '.join(p)} " in asked for x in (d[0].title, *d[0].keywords) if len(p := _tokens(x)) > 1)
              for n, d in zip(scores, docs)]
    ranked = sorted((x for x in zip(scores, (d[0] for d in docs)) if x[0]), key=lambda x: -x[0])
    return [{**doc.brief(), "score": round(score, 2), "excerpt": excerpt(doc, words)} for score, doc in ranked[:limit]]


def excerpt(doc: Doc, words: list[list[str]], size: int = 1500) -> str:
    """The parts of the doc that talk about the words (best first, while they fit), else its beginning. A word few parts
    have counts more; a list longer than `size` is read point by point, so the right point is not cut off."""
    parts = [p.strip() for p in re.split(r"\n(?=#{1,3} |\|)|\n\s*\n", doc.body) if p.strip()]
    parts = [q.strip() for p in parts for q in (re.split(r"\n(?=- )", p) if len(p) > size else [p])]
    found = [{i for i, forms in enumerate(words) if any(f in p.lower() for f in forms)} for p in parts]
    title = doc.title.lower()  # the subject is in every part: it decides nothing
    rare = {w: math.log(1 + len(parts) / n) * (0.2 if any(f in title for f in words[w]) else 1)
            for w in range(len(words)) if (n := sum(1 for f in found if w in f))}
    # a word in the point's own label (its first words) counts half more
    scores = [sum(rare[w] * (1.5 if any(x in p[:60].lower() for x in words[w]) else 1) for w in f) for f, p in zip(found, parts)]
    order = sorted((i for i, score in enumerate(scores) if score), key=lambda i: -scores[i])
    if not order:
        return doc.body[:size]
    best = order[0]
    after = next((i for i in range(best + 1, len(parts)) if parts[i].startswith("#")), len(parts))
    out = parts[best][:size]
    for i in [*range(best + 1, after), *order[1:]]:  # the rest of its section up to 2/3, then the other hits
        room = size * 2 // 3 if best < i < after else size
        if parts[i] not in out and len(out) + len(parts[i]) + 2 <= room:
            out += "\n\n" + parts[i]
    return out


def context_for_ai(db, user, question: str, limit: int = 2) -> str:
    """The doc text an AI chat answer about the software should rest on ('' when no doc fits)."""
    hits = search(db, user, question, limit=limit)
    if not hits:
        return ""
    blocks = []
    for hit in hits:
        doc = get(db, user, hit["slug"])
        if doc is None:
            continue
        blocks.append(f"### {doc.title} (পেজ: {doc.route or '—'})\n{hit['excerpt']}")
    return ("SOFTWARE DOCUMENTATION (how this software works — answer 'where / how' questions from this, and say "
            "which page to open):\n" + "\n\n".join(blocks)) if blocks else ""
