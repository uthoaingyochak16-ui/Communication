"""The AI builds the inbox agent's knowledge by itself, a person approves (11 Dec 2026, the user's request: "AI-ke diye
social inbox-er AI agent-er database banano, create, change korar feature … je topic gulo new pabe and repeat request
topic-er database toiri korbe … admin-er review option rakhba, jate dekha jay AI ki baniyeche").

  1. TOPICS (`topics`): questions the agent could not answer (ai_unanswered, "new topics") and questions guests ask again
     and again (the AI logs of the last `days` days, grouped by their words; at least `min_repeats` times) — a topic
     already answered well by an approved Q&A is left out.
  2. EVIDENCE (`evidence`): how STAFF answered those very questions in the inbox (the best source), the Q&A entries,
     sheet rows and website pages that match.
  3. DRAFT (`draft`): one model call writes ONE knowledge entry from the evidence only — a NEW entry, or a CHANGE to an
     existing one (the old answer is outdated / incomplete) — or nothing when the evidence cannot answer it.
  4. Saved for REVIEW, never used before a person approves: a new entry is a Q&A with status "pending"; a change is the
     entry's `pending_change` (the old answer stays in use until approved). Numbers / links not in the evidence are
     marked "যাচাইহীন" for the reviewer.
  5. REVIEW (routers/knowledge_builder.py, UI AI এজেন্ট → AI-কে শেখানো → AI-এর বানানো নলেজ): approve, edit then
     approve, or reject; an approved answer to an unanswered question closes it.

What the builder did is kept in AppSetting `knowledge_builder_drafts` (the reviewer sees why: how many times asked,
the guests' words, the sources). Settings in `knowledge_builder` (on by default; every `every_hours`, at most
`max_per_run` drafts — each draft is one AI call). Guests' names / phones never go into an entry (the model is told,
and the guests' words are masked first).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import job_lock, models
from .models import bd_now

logger = logging.getLogger(__name__)

SETTINGS_KEY = "knowledge_builder"
DRAFTS_KEY = "knowledge_builder_drafts"
DEFAULTS = {"enabled": True, "every_hours": 24, "min_repeats": 3, "max_per_run": 8, "days": 30}
MAX_KEPT = 400
SEEN_DAYS = 14  # a topic looked at (drafted or not) is not looked at again for this long, unless asked more since
SOURCE = "ai_builder"
_running = threading.Event()

SYSTEM = "You maintain the knowledge base of an inbox AI agent. Reply with JSON only."
PROMPT = """Quantum Foundation (Quantum Method, Bangladesh) answers guests in Messenger / WhatsApp / Instagram with an AI
agent that answers from a knowledge base of question → answer entries. Guests asked about the TOPIC below{times}.

GUESTS' WORDS (masked):
{samples}

EXISTING ENTRY ON THIS TOPIC:
{existing}

EVIDENCE (how our staff answered these guests, and our data that matches — the ONLY facts you may use):
{evidence}

Write ONE knowledge entry so the agent can answer this topic next time:
- "new" when no existing entry covers it; "change" when the existing entry is wrong / outdated / incomplete according to
  the EVIDENCE (then write the full corrected entry); "none" when the EVIDENCE cannot answer it or the existing entry is
  already right.
- the answer in Bangla, short and complete, ONLY facts found in the EVIDENCE (fees, dates, places, phones, links exactly
  as written there); never a guest's name / phone; no greeting.
- question = how guests ask it (Bangla); keywords = other words / Banglish spellings guests use, comma separated.

JSON only:
{{"action": "new" | "change" | "none", "question": "...", "answer": "...", "keywords": "...", "category": "...",
  "why": "<one line, Bangla: why this entry / what changed>", "missing": "<what the evidence does not say, Bangla, or empty>"}}"""


# ── settings and what was done ──────────────────────────────────────────


def _get(db: Session, key: str) -> dict[str, Any]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    try:
        data = json.loads(row.value) if row and row.value else {}
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def _set(db: Session, key: str, label: str, data: dict[str, Any]) -> None:
    payload = json.dumps(data, ensure_ascii=False, default=str)
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    if row is None:
        db.add(models.AppSetting(key=key, label=label, category="ai", is_secret=False, value=payload))
    else:
        row.value = payload


def settings(db: Session) -> dict[str, Any]:
    stored = _get(db, SETTINGS_KEY)
    out = {**DEFAULTS, **{k: stored[k] for k in DEFAULTS if k in stored}}
    out["enabled"] = bool(out["enabled"])
    for key, low, high in (("every_hours", 1, 168), ("min_repeats", 2, 50), ("max_per_run", 1, 30), ("days", 1, 180)):
        try:
            out[key] = max(low, min(high, int(out[key])))
        except (TypeError, ValueError):
            out[key] = DEFAULTS[key]
    out["last_run"] = stored.get("last_run")
    out["last_result"] = stored.get("last_result") or {}
    return out


def save_settings(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    stored = _get(db, SETTINGS_KEY)
    for key in DEFAULTS:
        if key in data:
            stored[key] = data[key]
    _set(db, SETTINGS_KEY, "AI-এর নলেজ বানানো", stored)
    db.flush()
    return settings(db)


def _drafts(db: Session) -> dict[str, Any]:
    data = _get(db, DRAFTS_KEY)
    data.setdefault("items", [])
    data.setdefault("seen", {})
    return data


def _save_drafts(db: Session, data: dict[str, Any]) -> None:
    items = data.get("items") or []
    if len(items) > MAX_KEPT:  # the oldest decided ones go first
        decided = [i for i in items if i.get("status") != "pending"]
        drop = {id(i) for i in decided[: len(items) - MAX_KEPT]}
        items = [i for i in items if id(i) not in drop]
    cutoff = (bd_now() - timedelta(days=SEEN_DAYS * 4)).isoformat()
    data["seen"] = {k: v for k, v in (data.get("seen") or {}).items() if str(v.get("at", "")) >= cutoff}
    data["items"] = items
    _set(db, DRAFTS_KEY, "AI-এর বানানো নলেজ (রিভিউ)", data)


# ── 1. topics ────────────────────────────────────────────────────────────


def _words(text: str) -> set[str]:
    from . import social_ai

    return {w for w in social_ai._words(text) if len(w) > 1}


def _similar(a: set[str], b: set[str]) -> bool:
    """The same question in other words: most words shared (by the shorter one), at least 3 of them."""
    if not a or not b:
        return False
    shared = len(a & b)
    return shared / len(a | b) >= 0.5 or (shared >= 3 and shared / min(len(a), len(b)) >= 0.75)


def topics(db: Session, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """[{key, question, samples, count, inbound_ids, unanswered_id, existing_id, failed}] — the most asked first."""
    from . import ai_learning, social_ai

    since = bd_now() - timedelta(days=cfg["days"])
    groups: list[dict[str, Any]] = []

    def add(text: str, inbound_id: Optional[int], failed: bool, count: int = 1, unanswered_id: Optional[int] = None) -> None:
        text = re.sub(r"\s+", " ", text or "").strip()
        if not ai_learning.worth_keeping(text):
            return
        words = _words(text)
        for group in groups:
            if any(_similar(words, seen) for seen in group["words"]):
                group["u_count" if unanswered_id else "l_count"] += count
                group["failed"] = group["failed"] or failed
                if inbound_id and len(group["inbound_ids"]) < 6:
                    group["inbound_ids"].append(inbound_id)
                if text not in group["samples"] and len(group["samples"]) < 6:
                    group["samples"].append(text)
                    group["words"].append(words)
                group["unanswered_id"] = group["unanswered_id"] or unanswered_id
                return
        groups.append({"key": ai_learning.norm(text), "question": text, "samples": [text], "words": [words],
                       "u_count": count if unanswered_id else 0, "l_count": 0 if unanswered_id else count,
                       "inbound_ids": [inbound_id] if inbound_id else [], "failed": failed, "unanswered_id": unanswered_id})

    for row in (db.query(models.AiUnanswered).filter(models.AiUnanswered.status == "open")
                .order_by(models.AiUnanswered.count.desc(), models.AiUnanswered.last_at.desc()).limit(200)):
        add(row.question, None, True, int(row.count or 1), row.id)
    logs = (db.query(models.SocialAiLog).filter(models.SocialAiLog.created_at >= since)
            .order_by(models.SocialAiLog.id.desc()).limit(3000).all())
    for log in logs:
        if log.mode in ("smalltalk", "workflow", "action", "notify", "why_contact"):
            continue
        add(log.guest_text or "", log.inbound_message_id, log.mode in ("fallback", "handoff") or bool(log.handoff))
    out = []
    for group in groups:
        # an unanswered question is counted on its row AND in the logs: the larger number, not the sum
        group["count"] = max(group.pop("u_count"), group.pop("l_count"))
        new_topic = bool(group["unanswered_id"])
        if not new_topic and group["count"] < cfg["min_repeats"]:
            continue
        hit = social_ai.retrieve(db, group["question"], 1, 0.2)
        existing = hit[0] if hit else None
        if existing and existing["score"] >= 0.55 and not group["failed"]:
            continue  # an approved entry already answers it, and the agent did not fail on it
        group["existing_id"] = existing["id"] if existing and existing["score"] >= 0.35 else None
        group.pop("words")
        out.append(group)
    out.sort(key=lambda g: (bool(g["unanswered_id"]), g["count"]), reverse=True)
    return out


# ── 2. evidence ──────────────────────────────────────────────────────────


def staff_answers(db: Session, inbound_ids: list[int], limit: int = 4) -> list[str]:
    """What a staff member wrote right after these guest messages (not the AI's own replies)."""
    out: list[str] = []
    for mid in inbound_ids:
        inbound = db.get(models.SocialMessage, mid) if mid else None
        if inbound is None:
            continue
        nxt = (db.query(models.SocialMessage)
               .filter(models.SocialMessage.contact_id == inbound.contact_id, models.SocialMessage.id > inbound.id)
               .order_by(models.SocialMessage.id).limit(4).all())
        for m in nxt:
            if m.direction == "in":
                break
            if m.direction == "out" and (m.sent_by or "") not in ("ai", "bot") and m.sender not in ("bot",) and (m.body or "").strip():
                text = str(m.body).strip()
                if not text.startswith("[") and text not in out:
                    out.append(text[:800])
                break
        if len(out) >= limit:
            break
    return out


def evidence(db: Session, topic: dict[str, Any]) -> str:
    from . import site_library, social_ai, social_rag

    parts: list[str] = []
    staff = staff_answers(db, topic.get("inbound_ids") or [])
    if staff:
        parts.append("STAFF ANSWERED THESE GUESTS:\n" + "\n".join(f"- {s}" for s in staff))
    question = topic["question"]
    qa = social_ai.retrieve(db, question, 3, 0.15)
    if qa:
        parts.append("OUR Q&A:\n" + "\n".join(f"- [#{h['id']}] {h['question']} → {h['answer'][:600]}" for h in qa))
    try:
        rows = social_rag.sheet_rows(db, question, 6, 0.15)
    except Exception:  # noqa: BLE001
        rows = []
    if rows:
        parts.append("OUR SHEETS:\n" + "\n".join(f"- ({r.get('sheet')}) {str(r.get('text'))[:400]}" for r in rows))
    try:
        pages = site_library.search(db, question, 4, 0.25)
    except Exception:  # noqa: BLE001
        pages = []
    if pages:
        parts.append("OUR WEBSITE PAGES:\n" + "\n".join(f"- {site_library.line(p['data'])}" for p in pages))
    return "\n\n".join(parts)


# ── 3. draft ─────────────────────────────────────────────────────────────


async def draft(db: Session, topic: dict[str, Any], proof: str) -> Optional[dict[str, Any]]:
    """The model's entry for this topic, or None (nothing to write / the model could not)."""
    from . import social_ai

    if not proof.strip():
        return None
    existing = db.get(models.SocialQA, topic["existing_id"]) if topic.get("existing_id") else None
    old = f"#{existing.id}\nQ: {existing.question}\nA: {existing.answer}" if existing else "(none)"
    samples = "\n".join(f"- {social_ai.mask_contacts(s)[:300]}" for s in topic["samples"][:6])
    times = f" {topic['count']} times" if topic.get("count", 1) > 1 else ""
    message = PROMPT.format(times=times, samples=samples, existing=old, evidence=proof[:9000])
    try:
        raw = await social_ai._llm(db, SYSTEM, message, [], {**social_ai.load_config(db), "timeout_seconds": 60}, max_tokens=1500, json_mode=True)
    except Exception as exc:  # noqa: BLE001
        logger.warning("knowledge builder draft failed: %s", type(exc).__name__)
        return None
    data = social_ai._parse_json(raw or "") or {}
    action = str(data.get("action") or "").strip().lower()
    answer = str(data.get("answer") or "").strip()
    if action not in ("new", "change") or not answer:
        return None
    if action == "change" and existing is None:
        action = "new"
    if action == "new" and existing is not None and social_ai.retrieve(db, answer, 1, 0.9):
        return None
    return {"action": action, "existing_id": existing.id if existing and action == "change" else None,
            "question": str(data.get("question") or topic["question"]).strip()[:1000],
            "answer": answer[:4000], "keywords": str(data.get("keywords") or "").strip()[:500],
            "category": str(data.get("category") or "AI-এর বানানো").strip()[:60] or "AI-এর বানানো",
            "why": str(data.get("why") or "").strip()[:300], "missing": str(data.get("missing") or "").strip()[:300],
            "unverified": social_ai.ungrounded_facts(answer, proof + "\n" + "\n".join(topic["samples"]))}


# ── 4. save for review ───────────────────────────────────────────────────


def save(db: Session, topic: dict[str, Any], entry: dict[str, Any], proof: str) -> dict[str, Any]:
    """A pending Q&A (new) or a pending change on the existing one — never used before a person approves."""
    from . import knowledge

    now = bd_now().isoformat(timespec="seconds")
    reason = "AI: " + (entry["why"] or f"অতিথিরা {topic['count']} বার জিজ্ঞেস করেছেন")
    fields = {"question": entry["question"], "answer": entry["answer"], "keywords": entry["keywords"], "category": entry["category"]}
    if entry["action"] == "change":
        row = db.get(models.SocialQA, entry["existing_id"])
        before = knowledge.snap_qa(row)
        changed = {k: v for k, v in fields.items() if v and v != before.get(k)}
        row.pending_change = {"data": changed, "reason": reason[:1000], "by": None, "at": now, "source": SOURCE}
        knowledge.record(db, "qa", row.id, row.version, "propose", before, {**before, **changed}, None, reason, SOURCE)
        old = {"question": row.question, "answer": row.answer}
    else:
        row = knowledge.create_qa(db, {**fields, "status": "pending", "tags": ["ai-built"]}, None, can_approve=False,
                                  reason=reason, source=SOURCE)
        old = None
    db.flush()
    return {"qa_id": row.id, "kind": entry["action"], "status": "pending", "topic": topic["question"][:300],
            "count": int(topic.get("count") or 1), "samples": topic["samples"][:6], "new_topic": bool(topic.get("unanswered_id")),
            "unanswered_id": topic.get("unanswered_id"), "why": entry["why"], "missing": entry["missing"],
            "unverified": entry["unverified"], "sources": _source_names(proof), "old": old, "at": now}


def _source_names(proof: str) -> list[str]:
    names = {"STAFF ANSWERED": "স্টাফের উত্তর", "OUR Q&A": "প্রশ্নোত্তর", "OUR SHEETS": "শিট", "OUR WEBSITE": "ওয়েবসাইট"}
    return [label for key, label in names.items() if key in proof]


# ── the run ──────────────────────────────────────────────────────────────


async def run(db: Session, force: bool = False) -> dict[str, Any]:
    """One pass: topics → evidence → drafts for review. Returns counts."""
    from . import social_ai

    cfg = settings(db)
    result = {"topics": 0, "drafted": 0, "new": 0, "change": 0, "no_data": 0, "at": bd_now().isoformat(timespec="seconds")}
    if not social_ai.llm_status(db)["configured"]:
        result["error"] = "AI মডেল সেট করা নেই"
        return result
    store = _drafts(db)
    pending_keys = {i.get("key") for i in store["items"] if i.get("status") == "pending"}
    recent = (bd_now() - timedelta(days=SEEN_DAYS)).isoformat()
    found = topics(db, cfg)
    result["topics"] = len(found)
    done = 0
    for topic in found:
        if done >= cfg["max_per_run"]:
            break
        seen = store["seen"].get(topic["key"]) or {}
        if topic["key"] in pending_keys:
            continue
        if not force and str(seen.get("at", "")) >= recent and int(seen.get("count", 0)) >= int(topic["count"]):
            continue
        done += 1
        proof = evidence(db, topic)
        entry = await draft(db, topic, proof)
        store["seen"][topic["key"]] = {"at": bd_now().isoformat(timespec="seconds"), "count": topic["count"]}
        if entry is None:
            result["no_data"] += 1
            continue
        item = save(db, topic, entry, proof)
        item["key"] = topic["key"]
        store["items"].insert(0, item)
        result["drafted"] += 1
        result[entry["action"]] += 1
        db.flush()
    _save_drafts(db, store)
    stored = _get(db, SETTINGS_KEY)
    stored.update(last_run=result["at"], last_result=result)
    _set(db, SETTINGS_KEY, "AI-এর নলেজ বানানো", stored)
    db.commit()
    return result


def run_in_background(force: bool = True) -> bool:
    """The "এখনই খুঁজুন" button: one pass in a thread (the page shows it running). False when one is running."""
    if _running.is_set():
        return False
    _running.set()

    def work() -> None:
        from .database import SessionLocal

        try:
            with SessionLocal() as db:
                asyncio.run(run(db, force=force))
        except Exception:  # noqa: BLE001
            logger.exception("knowledge builder run")
        finally:
            _running.clear()

    threading.Thread(target=work, daemon=True, name="knowledge-builder").start()
    return True


def running() -> bool:
    return _running.is_set()


@job_lock.single(job_lock.KNOWLEDGE_BUILDER)
def scheduled() -> None:
    """The scheduler (every hour): a pass when switched on and `every_hours` have passed since the last one."""
    from .database import SessionLocal

    if _running.is_set():
        return
    try:
        with SessionLocal() as db:
            cfg = settings(db)
            if not cfg["enabled"]:
                return
            last = cfg.get("last_run")
            if last and bd_now() - datetime.fromisoformat(str(last)) < timedelta(hours=cfg["every_hours"]):
                return
            _running.set()
            try:
                asyncio.run(run(db))
            finally:
                _running.clear()
    except Exception:  # noqa: BLE001
        logger.exception("knowledge builder job")


# ── 5. review ────────────────────────────────────────────────────────────


def items(db: Session, status: str = "pending") -> list[dict[str, Any]]:
    """The builder's drafts with the entry as it is now (for the review page)."""
    out = []
    for item in _drafts(db)["items"]:
        row = db.get(models.SocialQA, item.get("qa_id")) if item.get("qa_id") else None
        state = item.get("status") or "pending"
        if state == "pending" and row is not None:
            if item.get("kind") == "change" and not row.pending_change:
                state = "decided"
            elif item.get("kind") == "new" and row.status != "pending":
                state = "approved" if row.status == "active" else "rejected"
        if row is None or row.deleted_at:
            state = "removed" if state == "pending" else state
        if status != "all" and state != status:
            continue
        proposal = (row.pending_change or {}).get("data") if row is not None and item.get("kind") == "change" else None
        out.append({**item, "status": state,
                    "entry": None if row is None else {"id": row.id, "question": row.question, "answer": row.answer,
                                                       "keywords": row.keywords or "", "category": row.category or "",
                                                       "status": row.status, "proposal": proposal}})
    return out


def counts(db: Session) -> dict[str, int]:
    out: dict[str, int] = {"pending": 0, "approved": 0, "rejected": 0}
    for item in items(db, "all"):
        out[item["status"]] = out.get(item["status"], 0) + 1
    return out


def decide(db: Session, qa_id: int, user: models.User, approve: bool, edits: Optional[dict[str, Any]] = None,
           reason: str = "") -> dict[str, Any]:
    """Approve (optionally after editing) or reject one draft."""
    from fastapi import HTTPException

    from . import knowledge

    store = _drafts(db)
    item = next((i for i in store["items"] if i.get("qa_id") == qa_id and i.get("status") == "pending"), None)
    row = db.get(models.SocialQA, qa_id)
    if item is None or row is None or row.deleted_at:
        raise HTTPException(status_code=404, detail="এই খসড়াটি আর অপেক্ষায় নেই")
    edits = {k: str(v).strip() for k, v in (edits or {}).items() if k in ("question", "answer", "keywords", "category") and v is not None}
    if edits and approve:
        if item.get("kind") == "change":
            data = dict((row.pending_change or {}).get("data") or {})
            data.update({k: v for k, v in edits.items() if v})
            row.pending_change = {**(row.pending_change or {}), "data": data}
        else:
            before = knowledge.snap_qa(row)
            for key, value in edits.items():
                if value or key in ("keywords", "category"):
                    setattr(row, key, value)
            knowledge.record(db, "qa", row.id, row.version, "update", before, knowledge.snap_qa(row), user,
                             "রিভিউয়ে সম্পাদনা", SOURCE)
    knowledge.approve_qa(db, row, user, approve, reason or ("AI-এর খসড়া অনুমোদন" if approve else "AI-এর খসড়া বাতিল"))
    item.update(status="approved" if approve else "rejected", decided_by=user.id, decided_at=bd_now().isoformat(timespec="seconds"),
                edited=bool(edits))
    if approve and item.get("unanswered_id"):
        unanswered = db.get(models.AiUnanswered, item["unanswered_id"])
        if unanswered is not None and unanswered.status == "open":
            unanswered.status, unanswered.qa_id, unanswered.answered_by, unanswered.answered_at = "answered", row.id, user.id, bd_now()
    _save_drafts(db, store)
    db.flush()
    return item
