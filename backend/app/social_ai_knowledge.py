"""Loading knowledge into the Social AI agent's Q&A table (social_qa).

* the knowledge shipped in data/social_ai_knowledge.json (taken over from the social-ai-assistant project:
  the "হাজারো প্রশ্নের জবাব" document and its Q&A sheet), loaded once from the command line (backend folder):

      python -m app.social_ai_knowledge

  or from AI এজেন্ট → সোশ্যাল AI → ডেটা লোড. Questions that already exist are skipped, so it is safe to repeat.
* any document written as question / answer pairs ("প্রশ্ন: … উত্তর: …" or "Q: … A: …"), see parse_qa_text.
"""
from __future__ import annotations

import json
import re
from typing import Optional

from sqlalchemy.orm import Session

from . import models, social_ai

MAX_ANSWER = 20000
FOREIGN_HOSTS = ("yogafoundation.com.bd",)

_MARK = re.compile(r"^\s*(প্রশ্ন|উত্তর|question|answer|q|a|প্র|উ)\s*[:：।.)\-]\s*", re.IGNORECASE)
_QUESTION_MARKS = {"প্রশ্ন", "question", "q", "প্র"}


def parse_qa_text(text: str) -> list[dict[str, str]]:
    """Question / answer pairs from a document. A line starting with "প্রশ্ন:" (or "Q:") opens a question and
    "উত্তর:" (or "A:") its answer; following lines belong to the part above them. The same question written
    twice (an answer split over several places) becomes one entry."""
    pairs: list[dict[str, str]] = []
    part, question, answer = None, [], []

    def flush():
        q, a = " ".join(question).strip(), "\n".join(answer).strip()
        if q and a:
            pairs.append({"question": q[:1000], "answer": a})

    for line in (text or "").splitlines():
        match = _MARK.match(line)
        if match:
            rest = line[match.end():].strip()
            if match.group(1).lower() in _QUESTION_MARKS:
                flush()
                part, question, answer = "q", [rest] if rest else [], []
            else:
                part = "a"
                if rest:
                    answer.append(rest)
            continue
        if not line.strip():
            continue
        if part == "q":
            question.append(line.strip())
        elif part == "a":
            answer.append(line.strip())
    flush()
    merged: dict[str, dict[str, str]] = {}
    for pair in pairs:
        key = pair["question"].lower()
        if key in merged:
            merged[key]["answer"] += "\n" + pair["answer"]
        else:
            merged[key] = dict(pair)
    return list(merged.values())


def add_entries(db: Session, items: list[dict[str, str]], category: str = "", user_id: Optional[str] = None) -> dict[str, int]:
    """Insert Q&A entries; a question that already exists (same text) is skipped."""
    existing = {row[0].strip().lower() for row in db.query(models.SocialQA.question).all()}
    created = skipped = 0
    for item in items:
        question = str(item.get("question") or "").strip()[:1000]
        answer = str(item.get("answer") or "").strip()[:MAX_ANSWER]
        if len(question) < 2 or not answer or question.lower() in existing:
            skipped += 1
            continue
        existing.add(question.lower())
        from . import knowledge

        user = db.get(models.User, user_id) if user_id else None
        try:
            knowledge.create_qa(db, {"question": question, "answer": answer, "keywords": str(item.get("keywords") or "")[:500],
                                     "category": (str(item.get("category") or "") or category)[:60]},
                                user, can_approve=True, source="import")
        except ValueError:
            skipped += 1
            continue
        created += 1
    db.commit()
    return {"created": created, "skipped": skipped}


def load_shipped(db: Session, user_id: Optional[str] = None) -> dict[str, int]:
    data = json.loads(social_ai.KNOWLEDGE_FILE.read_text(encoding="utf-8"))
    # entries that still carry the earlier project's own links are not ours to tell a guest
    items = [i for i in data.get("qa", []) if not any(host in str(i.get("answer") or "") for host in FOREIGN_HOSTS)]
    return add_entries(db, items, user_id=user_id)


if __name__ == "__main__":
    from .database import SessionLocal

    with SessionLocal() as session:
        print("loaded:", load_shipped(session))
