"""A question-answer list a staff member gives to the AI chat → knowledge base Q&A, WORD FOR WORD.

Bug 22 Dec 2026: the model rewrote a pasted list of nine as one short document — answers were lost, a phone number was
misread, and the guest AI could not answer the very questions the person had given. So the CODE reads the list from the
person's own message; the model only names the topic. "এটি কোথায় অবস্থিত?" is saved with its topic in front, or it would
answer that question about anything.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Optional

from sqlalchemy.orm import Session

from .. import knowledge, models
from ..ai_time import bn

_LEAD = r"^[\s*#>•–-]*(?:[0-9০-৯]{1,3}\s*[.)।:-]\s*)?"
_Q = re.compile(_LEAD + r"(?:(?:প্রশ্ন|question|pro?shno|prosno)\s*(?:নং\s*)?[0-9০-৯]*\s*[:：.)।–-]|q\s*[0-9]*\s*[:：])\s*(.*)$", re.I)
_A = re.compile(r"^[\s*#>•–-]*(?:(?:উত্তর|answer|utt?or)\s*[0-9০-৯]*\s*[:：.)।–-]|(?:ans|a)\s*[:：])\s*(.*)$", re.I)
_INLINE_A = re.compile(r"\s+(?=(?:উত্তর|answer|ans|utt?or)\s*[:：])", re.I)
# "eta nolej base e rakho: proshno: … uttor: …" in one line (test 30 Dec 2026: "not a question and answer")
_INLINE_Q = re.compile(r"[ \t]+(?=(?:প্রশ্ন|question|pro?shno|prosno)\s*[:：])", re.I)
_NUMBERED = re.compile(_LEAD + r"(.+\?)\s*$")
_ONLY_MARK = re.compile(r"^(?:[0-9০-৯]{1,3}\s*[.)।:]?|[-_=*–—\s]{3,})$")
# the person's own words to the AI under the list ("e Q&A gulo database e add koro"), never part of the last answer
_ORDER = re.compile(r"(?=.*(?:q\s*&?\s*a\b|database|knowledge|ডাটাবে[সজ]|ডেটাবে[সজ]|নলেজ|প্রশ্নোত্তর|egulo|segulo|gulo\b|এগুলো|সেগুলো))"
                    r"(?=.*(?:\badd\b|\bsave\b|jog|যোগ|সেভ|অ্যাড|রাখ|rakh))", re.I)


def parse(text: str) -> list[dict[str, str]]:
    """[{question, answer}] as written. "প্রশ্ন: / উত্তর:" (Q: / A:) labels; without labels, lines that end in "?" with
    the answer under them — then only a list of two or more, so an ordinary question is never read as one."""
    lines = [ln.replace("**", "").rstrip() for ln in (text or "").splitlines()]
    if not any(_Q.match(ln) for ln in lines):
        lines = [part for ln in lines for part in _INLINE_Q.split(ln)]
    labelled = any(_Q.match(ln) for ln in lines)
    head = _Q if labelled else _NUMBERED
    pairs: list[dict[str, Any]] = []
    for line in lines:
        m = head.match(line)
        if m:
            first, *rest = _INLINE_A.split(m.group(1), maxsplit=1) if labelled else [m.group(1)]
            pairs.append({"q": first.strip(), "a": [], "labelled": False})
            if not rest:
                continue
            line = rest[0]
        if not pairs or _ONLY_MARK.match(line.strip()):
            continue
        cur = pairs[-1]
        a = _A.match(line) if not cur["labelled"] else None
        if a:  # what stood between the question and "উত্তর:" is the rest of the question
            cur["q"] = " ".join([cur["q"], *(x.strip() for x in cur["a"])]).strip()
            cur["a"], cur["labelled"] = [a.group(1)], True
        else:
            cur["a"].append(line)
    if pairs:
        tail = pairs[-1]["a"]
        while tail and (not tail[-1].strip() or (len(tail) > 1 and len(tail[-1]) < 160 and _ORDER.search(tail[-1]))):
            tail.pop()
    out = [{"question": p["q"], "answer": "\n".join(p["a"]).strip()} for p in pairs]
    out = [p for p in out if len(p["question"]) > 1 and p["answer"]]
    return out if labelled or len(out) > 1 else []


def given(said: Iterable[str]) -> list[dict[str, str]]:
    """The newest list in the person's own messages (`said` = newest first)."""
    return next((p for p in map(parse, said) if p), [])


def with_topic(question: str, topic: str) -> str:
    words = [w for w in knowledge.normalize(topic).split() if len(w) > 3]
    have = knowledge.normalize(question)
    return question if any(w in have for w in words) else f"{topic}: {question}"


def _live(db: Session) -> dict[str, models.SocialQA]:
    """normalised question → the entry the AI uses now, or one waiting for approval."""
    rows = db.query(models.SocialQA).filter(models.SocialQA.deleted_at.is_(None)).order_by(models.SocialQA.id).all()
    return {knowledge.normalize(r.question): r for r in rows if r.status == "pending" or knowledge.usable(r)}


def saved_already(db: Session, pairs: list[dict[str, str]]) -> bool:
    answers = {knowledge.normalize(r.answer) for r in _live(db).values()}
    return all(knowledge.normalize(p["answer"]) in answers for p in pairs)


def needs_bangla(pairs: list[dict[str, str]]) -> list[str]:
    """The questions written in Banglish. The guest AI searches with Bangla phrases: saved only as "baccha niye asa jabe?"
    the answer was never found (real-model test 30 Dec 2026: taught, and the guest was told "not sure")."""
    from ..social_ai import is_english

    return [p["question"] for p in pairs if not re.search(r"[\u0980-\u09FF]", p["question"]) and not is_english(p["question"])]


def plan(db: Session, pairs: list[dict[str, str]], topic: str, bangla: Optional[list[str]] = None) -> dict[str, Any]:
    """The card: every pair, new or a change of the same question (old answer shown). Reads only. `bangla` = the
    needs_bangla() questions in Bangla letters, same order: kept as search words, the person's own words stay as written."""
    live = _live(db)
    items = [{"question": with_topic(p["question"], topic), "answer": p["answer"]} for p in pairs]
    also = dict(zip(needs_bangla(pairs), bangla or []))
    for p, item in zip(pairs, items):
        if also.get(p["question"]):
            item["keywords"] = also[p["question"]]
    room = max(80, 3400 // len(items) - 60)
    lines = [f"বিষয়: {topic}", f"{bn(len(items))}টি প্রশ্নোত্তর — আপনার লেখা হুবহু সেভ হবে:"]
    for i, item in enumerate(items, 1):
        old = live.get(knowledge.normalize(item["question"]))
        same = old is not None and knowledge.normalize(old.answer) == knowledge.normalize(item["answer"])
        mark = "" if old is None else " (আগে থেকেই আছে)" if same else f" (#{old.id} বদলাবে, এখন আছে: {old.answer[:80]})"
        answer = item["answer"] if len(item["answer"]) <= room else item["answer"][:room] + " … (পুরোটাই সেভ হবে)"
        spelled = f"\n(বাংলায় খোঁজার জন্য: {item['keywords']})" if item.get("keywords") else ""
        lines.append(f"{bn(i)}. {item['question']}{mark}{spelled}\n→ {answer}")
    return {"title": f"প্রশ্নোত্তর: {bn(len(items))}টি — {topic}"[:200], "preview": "\n\n".join(lines),
            "plan": {"topic": topic, "items": items}}


def apply(db: Session, user: models.User, data: dict[str, Any], can_approve: bool) -> str:
    """Save them all or none (the caller commits / rolls back)."""
    live, count = _live(db), {"added": 0, "changed": 0, "same": 0, "waiting": 0}
    reason = "AI চ্যাটে দেওয়া প্রশ্নোত্তর"
    for item in data["items"]:
        key = knowledge.normalize(item["question"])
        old: Optional[models.SocialQA] = live.get(key)
        if old is None:
            old = live[key] = knowledge.create_qa(db, {**item, "category": data["topic"][:60]}, user,
                                                  can_approve=can_approve, reason=reason)
            count["added" if old.status == "active" else "waiting"] += 1
            continue
        change = {"answer": item["answer"], **({"keywords": item["keywords"]} if item.get("keywords") and not old.keywords else {}), **({"status": "active"} if can_approve and old.status == "pending" else {})}
        _, outcome = knowledge.update_qa(db, old, change, user, can_approve=can_approve, reason=reason)
        waiting = outcome == "proposed" or old.status == "pending"
        count["waiting" if waiting else "same" if outcome == "unchanged" else "changed"] += 1
    said = [f"{bn(n)}টি {word}" for n, word in (
        (count["added"], "যোগ হয়েছে"), (count["changed"], "বদলেছে"), (count["same"], "আগে থেকেই ছিল"),
        (count["waiting"], "অনুমোদনের অপেক্ষায় — অনুমোদন না দেওয়া পর্যন্ত অতিথি-AI এগুলো বলবে না")) if n]
    return "প্রশ্নোত্তর: " + ", ".join(said) + "।"
