"""Chat message → workflow template (+ params), without an LLM.

1. The message must ask to DO something (send / email / remind …: templates.SEND_WORDS).
2. Keyword hits against each enabled template's trigger_keywords (Bengali, Banglish, English).
3. Fuzzy fallback (difflib) on template names, for typos.
4. Event param: whole-name, word-boundary match against events the user can see.
Returns None when nothing fits — the chat then answers as before (RAG / navigation).
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from .. import models, permissions
from .templates import SEND_WORDS

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


@dataclass
class Match:
    template: models.WorkflowTemplate
    score: float
    params: dict = field(default_factory=dict)


def _has(text: str, word: str) -> bool:
    word = word.lower()
    if re.fullmatch(r"[a-z0-9 \-]+", word):
        return re.search(rf"(?<![a-z0-9]){re.escape(word)}", text) is not None
    return word in text


def _has_word(text: str, word: str) -> bool:
    """A whole word ("pathan" must not match inside "pathano" = 'sent'); a plural -s / -es is allowed."""
    word = word.lower()
    if re.fullmatch(r"[a-z0-9 \-]+", word):
        return re.search(rf"(?<![a-z0-9]){re.escape(word)}(?:e?s)?(?![a-z0-9])", text) is not None
    return word in text


# a clear order ("…পাঠাও", "send …", "remind me") starts a task even when written as a question
_COMMANDS = ("পাঠাও", "পাঠান", "pathao", "pathan", "pathau", "send", "remind me", "মনে করিয়ে দাও", "mone koriye dao")
# asking ABOUT something ("কয়টা বাকি?", "kon gulo pathano baki?") must not start a task
_QUESTION = ("?", "কয়টা", "কতটি", "কত ", "কতজন", "কোনগুলো", "কোন ", "কি ", "কী ", "কেন", "কবে",
             "koyta", "kon ", "kongulo", "kon gulo", "koto", "kobe", "keno", "how many", "which", "what", "when", "why")


def wants_action(text: str) -> bool:
    if not any(_has_word(text, w) for w in SEND_WORDS):
        return False
    if any(q in f"{text} " for q in _QUESTION):
        return any(_has_word(text, w) for w in _COMMANDS)
    return True


def match(db: Session, user: models.User, message: str) -> Match | None:
    text = (message or "").lower().translate(BN_DIGITS)
    if not wants_action(text):
        return None
    best: Match | None = None
    templates = db.query(models.WorkflowTemplate).filter(models.WorkflowTemplate.enabled.is_(True)).all()
    for t in templates:
        hits = sum(1 for k in (t.trigger_keywords or []) if _has(text, k))
        score = float(hits)
        if not hits:
            ratio = difflib.SequenceMatcher(None, text, (t.name or "").lower()).ratio()
            score = ratio if ratio >= 0.6 else 0
        if score and (best is None or score > best.score):
            best = Match(t, score)
    if best is None:
        return None
    if "event_id" in (best.template.params_schema or {}):
        event = match_event(db, user, text)
        if event is not None:
            best.params["event_id"] = event.id
    return best


def match_event(db: Session, user: models.User, text: str):
    q = permissions.scope_projects(db.query(models.Project), db, user).order_by(models.Project.created_at.desc()).limit(500)
    found = []
    for p in q.all():
        for name in (p.name, f"{p.title_part1 or ''} {p.title_part2 or ''}".strip()):
            n = (name or "").strip().lower()
            if n and re.search(rf"(?<![\w]){re.escape(n)}(?![\w])", text):
                found.append((len(n), p))
    if not found:
        return None
    found.sort(key=lambda x: -x[0])
    return found[0][1]
