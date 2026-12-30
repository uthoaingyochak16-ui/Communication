"""Social Inbox AI agent: settings (workflow, restrictions, hand-off, ready answers, privacy), the Q&A knowledge base
(and loading data into it), training (test chat, unanswered questions), and the AI log.

The model credential is NOT handled here: it is the AI provider configured in Settings,
read server-side only. `GET /status` says whether one is configured, never what it is.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import knowledge, models, social_access, social_ai, social_ai_files, social_ai_knowledge, social_live, social_prompt
from ..models import bd_now
from ..database import get_db
from ..permissions import require_perm

router = APIRouter(prefix="/api/social/ai", tags=["social-ai"])


# ── settings ─────────────────────────────────────────────────────────────


def _config_out(db: Session) -> dict[str, Any]:
    return {
        "config": social_ai.load_config(db), "llm": social_ai.llm_status(db),
        "field_options": list(social_ai.WORKFLOW_FIELDS),
        # for the "restore default" buttons and the placeholder legend
        "defaults": {
            "prompt": social_prompt.DEFAULT_PROMPT, "placeholders": list(social_ai.PLACEHOLDERS),
            "emergency": social_ai.DEFAULT_CONFIG["emergency"],
            "small_talk": social_ai.default_small_talk(),
        },
    }


@router.get("/config")
def get_config(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    return _config_out(db)


@router.put("/config")
def put_config(payload: dict[str, Any], db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    social_ai.save_config(db, payload)
    return _config_out(db)


@router.get("/live-data")
def get_live_data(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    """Exactly the LIVE_DATA block the AI is given right now (published events + the manager's notes)."""
    return {"text": social_live.build_live_data(db, social_ai.load_config(db))}


@router.get("/status")
def get_status(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    cfg = social_ai.load_config(db)
    return {**social_ai.llm_status(db), "enabled": cfg["enabled"], "channels": cfg["channels"]}


# ── Q&A knowledge base ───────────────────────────────────────────────────


class QaIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    answer: str = Field(min_length=1, max_length=social_ai_knowledge.MAX_ANSWER)
    keywords: str = Field(default="", max_length=500)
    category: str = Field(default="", max_length=60)
    enabled: bool = True


class QaPatch(BaseModel):
    question: Optional[str] = Field(default=None, min_length=2, max_length=1000)
    answer: Optional[str] = Field(default=None, min_length=1, max_length=social_ai_knowledge.MAX_ANSWER)
    keywords: Optional[str] = Field(default=None, max_length=500)
    category: Optional[str] = Field(default=None, max_length=60)
    enabled: Optional[bool] = None


class QaBulk(BaseModel):
    items: list[QaIn] = Field(min_length=1, max_length=500)


class QaOut(BaseModel):
    id: int
    question: str
    answer: str
    keywords: str
    category: str
    enabled: bool
    hit_count: int
    updated_at: Optional[Any] = None


def _qa_out(row: models.SocialQA) -> dict[str, Any]:
    return {
        "id": row.id, "question": row.question, "answer": row.answer, "keywords": row.keywords or "",
        "category": row.category or "", "enabled": bool(row.enabled), "hit_count": int(row.hit_count or 0),
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _qa_or_404(db: Session, qa_id: int) -> models.SocialQA:
    row = db.query(models.SocialQA).filter(models.SocialQA.id == qa_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Q&A পাওয়া যায়নি")
    return row


@router.get("/qa")
def list_qa(
    q: str = "", enabled: Optional[bool] = None, limit: int = Query(500, ge=1, le=2000),
    db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view")),
):
    query = db.query(models.SocialQA).filter(models.SocialQA.deleted_at.is_(None))
    if enabled is not None:
        query = query.filter(models.SocialQA.enabled.is_(enabled))
    term = q.strip()
    if term:
        like = f"%{term}%"
        query = query.filter(or_(
            models.SocialQA.question.ilike(like), models.SocialQA.answer.ilike(like),
            models.SocialQA.keywords.ilike(like), models.SocialQA.category.ilike(like),
        ))
    return [_qa_out(row) for row in query.order_by(models.SocialQA.id.desc()).limit(limit).all()]


@router.post("/qa")
def create_qa(payload: QaIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.manage"))):
    try:
        row = knowledge.create_qa(db, payload.model_dump(), me, can_approve=True, source="api")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    db.commit()
    db.refresh(row)
    return _qa_out(row)


@router.post("/qa/bulk")
def bulk_create_qa(payload: QaBulk, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.manage"))):
    """Add many Q&A pairs at once (e.g. pasted from a spreadsheet). Exact duplicate questions are skipped."""
    existing = {row[0].strip().lower() for row in db.query(models.SocialQA.question).all()}
    created = skipped = 0
    for item in payload.items:
        question = item.question.strip()
        if question.lower() in existing:
            skipped += 1
            continue
        existing.add(question.lower())
        try:
            knowledge.create_qa(db, item.model_dump(), me, can_approve=True, source="import")
        except ValueError:
            skipped += 1
            continue
        created += 1
    db.commit()
    return {"created": created, "skipped": skipped}


@router.patch("/qa/{qa_id}")
def update_qa(qa_id: int, payload: QaPatch, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    row = _qa_or_404(db, qa_id)
    data = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    try:
        knowledge.update_qa(db, row, data, _me, can_approve=True, reason="পুরনো প্রশ্নোত্তর পেজ থেকে", source="api")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    db.commit()
    db.refresh(row)
    return _qa_out(row)


@router.delete("/qa/{qa_id}")
def delete_qa(qa_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    knowledge.delete_qa(db, _qa_or_404(db, qa_id), _me, "মুছে ফেলা হলো", source="api")  # soft: restorable
    db.commit()
    return {"ok": True}


class QaTest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)


@router.post("/qa/test")
def test_retrieval(payload: QaTest, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    """What the agent would be handed for this guest message (no model call)."""
    cfg = social_ai.load_config(db)
    hits = social_ai.retrieve(db, payload.query, cfg["rag"]["top_k"], cfg["rag"]["min_score"])
    return {"hits": hits, "min_score": cfg["rag"]["min_score"]}


# ── loading data into the knowledge base ─────────────────────────────────


@router.get("/knowledge/summary")
def knowledge_summary(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    rows = (db.query(models.SocialQA.category, models.SocialQA.enabled, func.count(models.SocialQA.id))
            .filter(models.SocialQA.deleted_at.is_(None))
            .group_by(models.SocialQA.category, models.SocialQA.enabled).all())
    categories: dict[str, dict[str, int]] = {}
    for category, enabled, count in rows:
        item = categories.setdefault(category or "", {"enabled": 0, "disabled": 0})
        item["enabled" if enabled else "disabled"] += count
    shipped = social_ai.KNOWLEDGE_FILE.exists()
    return {
        "total": sum(c["enabled"] + c["disabled"] for c in categories.values()),
        "categories": [{"category": k, **v} for k, v in sorted(categories.items(), key=lambda kv: -(kv[1]["enabled"] + kv[1]["disabled"]))],
        "shipped_available": shipped,
    }


@router.post("/knowledge/load-shipped")
def load_shipped(db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.manage"))):
    """The organisation's knowledge taken over from the earlier assistant (existing questions are skipped)."""
    return social_ai_knowledge.load_shipped(db, me.id)


class TextImport(BaseModel):
    text: str = Field(min_length=3, max_length=3_000_000)
    category: str = Field(default="", max_length=60)


@router.post("/knowledge/import-text")
def import_text(payload: TextImport, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.manage"))):
    """A document written as "প্রশ্ন: … উত্তর: …" (or Q: / A:) pairs becomes Q&A entries."""
    pairs = social_ai_knowledge.parse_qa_text(payload.text)
    if not pairs:
        raise HTTPException(status_code=400, detail='কোনো প্রশ্ন-উত্তর পাওয়া যায়নি। প্রতিটি জোড়া "প্রশ্ন:" ও "উত্তর:" দিয়ে শুরু করুন।')
    return {**social_ai_knowledge.add_entries(db, pairs, payload.category.strip(), me.id), "found": len(pairs)}


class CategoryAction(BaseModel):
    category: str = Field(default="", max_length=60)
    action: str = Field(pattern="^(enable|disable|delete)$")


@router.post("/knowledge/category")
def category_action(payload: CategoryAction, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    """Switch a whole category on / off, or delete it (soft: every entry can be restored; each change is logged)."""
    rows = db.query(models.SocialQA).filter(models.SocialQA.category == payload.category, models.SocialQA.deleted_at.is_(None)).all()
    for row in rows:
        if payload.action == "delete":
            knowledge.delete_qa(db, row, _me, f"বিভাগ মোছা: {payload.category}", source="api")
        else:
            knowledge.update_qa(db, row, {"enabled": payload.action == "enable"}, _me, can_approve=True,
                                reason=f"বিভাগ {'চালু' if payload.action == 'enable' else 'বন্ধ'}", source="api")
    count = len(rows)
    db.commit()
    return {"changed": count}


# ── training: test chat and unanswered questions ─────────────────────────

TEST_THUMB_CHARS = 400_000  # the browser's small picture of a test file (data: JPEG); a bigger one is dropped, never refused
TEST_PREFIX = "aitest-"  # the staff member's private test conversation (never sent anywhere, hidden from the inbox)


def _test_contact(db: Session, me: models.User, create: bool = True) -> Optional[models.SocialContact]:
    external_id = f"{TEST_PREFIX}{me.id}"
    contact = (db.query(models.SocialContact)
               .filter(models.SocialContact.channel == "messenger", models.SocialContact.external_id == external_id).first())
    if contact is None and create:
        contact = models.SocialContact(channel="messenger", external_id=external_id, profile_name="AI টেস্ট", bot_state={})
        db.add(contact)
        db.flush()
    return contact


def _test_messages(db: Session, contact: Optional[models.SocialContact]) -> list[dict[str, Any]]:
    if contact is None:
        return []
    rows = (db.query(models.SocialMessage).filter(models.SocialMessage.contact_id == contact.id)
            .order_by(models.SocialMessage.created_at.asc(), models.SocialMessage.id.asc()).limit(200).all())
    return [{"id": r.id, "direction": r.direction, "body": r.body, "created_at": r.created_at,
             **({"files": [{"name": a.get("name"), "kind": "document" if a.get("type") == "file" else a.get("type"),
                            "size": a.get("size") or 0, **({"thumb": a["thumb"]} if a.get("thumb") else {})}
                           for a in r.attachments if isinstance(a, dict)]}
                if r.attachments else {})} for r in rows]


class TestChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def _test_profile(contact: Optional[models.SocialContact]) -> dict[str, Any]:
    """What the AI has learned about the test guest so far (what it should not ask again)."""
    if contact is None:
        return {}
    data = {"নাম": contact.name, "ফোন": contact.phone}
    for key, value in (contact.workflow_data or {}).items():
        if not str(key).startswith("_") and key not in ("name", "phone"):
            data[str(key)] = value
    state = contact.bot_state or {}
    if state.get("needs_agent"):
        data["স্টাফ দরকার"] = state.get("handoff_reason") or "হ্যাঁ"
    return {k: v for k, v in data.items() if v not in (None, "", [], {})}


@router.get("/test-chat")
def get_test_chat(db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    contact = _test_contact(db, me, create=False)
    return {"messages": _test_messages(db, contact), "profile": _test_profile(contact)}


@router.post("/test-chat")
async def test_chat(payload: TestChatIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    """Talk to the AI as a guest would. Uses the saved settings even while the AI is switched off; nothing is
    sent to Messenger / WhatsApp."""
    contact = _test_contact(db, me)
    text = payload.text.strip()
    return await _test_turn(db, contact, text, text)


@router.post("/test-chat/file")
async def test_chat_file(file: UploadFile = File(...), text: str = Form(default="", max_length=2000),
                         thumb: str = Form(default="", max_length=TEST_THUMB_CHARS),
                         db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    """A file in the test chat, as if a GUEST sent it (picture / voice / video / document → the same steps and the
    same honest replies as a real guest's file, app/test_chat_files.py). The file itself is not stored."""
    from .. import social_bot, test_chat_files

    data = await file.read(test_chat_files.MAX_UPLOAD + 1)
    caption = (text or "").strip()
    try:
        got = await test_chat_files.read(db, file.filename or "", file.content_type or "", data, caption)
    except test_chat_files.TestFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    contact = _test_contact(db, me)
    shown = caption or f"[{test_chat_files.KIND_BN[got['kind']]}: {got['name']}]"
    item = test_chat_files.attachment(got, len(data), thumb)
    if got["reply"]:  # no model / switch off / not understood: the honest reply a guest gets, the agent is not asked
        social_bot.store_message(db, contact, direction="in", sender="customer", body=shown, attachments=[item])
        social_bot.store_message(db, contact, direction="out", sender="bot", body=got["reply"], status="sent")
        db.commit()
        return {"reply": got["reply"], "mode": "handoff", "error": "", "handoff": True, "violations": [],
                "regenerated": False, "latency_ms": 0, "usage": {}, "hits": [], "file": _test_file_out(got),
                "messages": _test_messages(db, contact), "profile": _test_profile(contact)}
    out = await _test_turn(db, contact, got["text"], shown, [item])
    return {**out, "file": _test_file_out(got)}


def _test_file_out(got: dict[str, Any]) -> dict[str, Any]:
    from .. import test_chat_files

    return {"name": got["name"], "kind": got["kind"], "kind_label": test_chat_files.KIND_BN[got["kind"]],
            "understood": got["note"][:600], "why": got["why"]}


async def _test_turn(db: Session, contact: models.SocialContact, text: str, shown: str,
                     attachments: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    """One guest message in the test chat: `text` = what the agent reads, `shown` = what the test chat shows."""
    from .. import social_bot

    social_bot.store_message(db, contact, direction="in", sender="customer", body=shown, attachments=attachments)
    db.flush()
    cfg = social_ai.load_config(db)
    # the same steps a real guest's message goes through (social_bot.process_inbound): name / phone are picked out
    # of the message and saved, then the AI answers with the reply settings — so "asks again for what it knows" shows here
    auto = social_bot.load_automation(db)
    state = dict(contact.bot_state or {})
    extracted: dict[str, Any] = {"name": None, "phone": None, "invalid_phone": False, "details": ""}
    words = text if not attachments else (shown if not shown.startswith("[") else "")  # lead data: only the guest's own words
    if words and auto["auto_extract"] and not social_bot.is_greeting_only(words, auto["greeting_keywords"]):
        try:
            extracted = await social_bot.extract_lead(db, words, list(state.get("last_asked") or []), auto)
        except Exception:  # noqa: BLE001 - as in the real path, never blocks the reply
            pass
        if extracted["name"]:
            contact.name = extracted["name"]
        if extracted["phone"]:
            contact.phone = extracted["phone"]
            state["phone_from_user"] = True
            contact.bot_state = state
    if words:
        social_bot.save_place(db, contact, words, list(state.get("last_asked") or []))  # as process_inbound: no "which area?" again
        social_ai.save_guest_facts(contact, extracted.get("facts"), words)
    outcome = await social_ai.respond(db, contact, text, cfg, extracted=extracted,
                                      invalid_phone_message=auto["messages"]["invalid_phone"], auto=auto)
    if outcome.reply:
        social_bot.store_message(db, contact, direction="out", sender="bot", body=outcome.reply, status="sent")
    for message in contact.messages:
        message.read_at = message.read_at or bd_now()
    db.commit()
    used = set(outcome.used_ids)
    return {
        "reply": outcome.reply, "mode": outcome.mode, "error": outcome.error, "handoff": outcome.handoff,
        "violations": outcome.violations, "regenerated": outcome.regenerated, "latency_ms": outcome.latency_ms,
        "usage": outcome.usage,
        "hits": [{**{k: h[k] for k in ("id", "question", "score")}, "used": h["id"] in used} for h in outcome.hits],
        "messages": _test_messages(db, contact),
        "profile": _test_profile(contact),
    }


class TestRewindIn(BaseModel):
    from_id: int = Field(ge=1)


@router.post("/test-chat/rewind")
def rewind_test_chat(payload: TestRewindIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    """Edit a question in the test chat (user's request, 18 Dec 2026): that message and everything after it go, the page
    then sends the edited text. Only the person's own private test chat (aitest-<id>), never a real guest's."""
    contact = _test_contact(db, me, create=False)
    if contact is None:
        raise HTTPException(status_code=404, detail="টেস্ট চ্যাট নেই")
    start = (db.query(models.SocialMessage)
             .filter(models.SocialMessage.contact_id == contact.id, models.SocialMessage.id == payload.from_id).first())
    if start is None or start.direction != "in":
        raise HTTPException(status_code=404, detail="মেসেজটি পাওয়া যায়নি")
    rows = (db.query(models.SocialMessage).filter(models.SocialMessage.contact_id == contact.id).all())
    gone = [r for r in rows if (r.created_at, r.id) >= (start.created_at, start.id)]
    for row in gone:
        db.delete(row)
    db.commit()
    return {"removed": len(gone), "messages": _test_messages(db, contact), "profile": _test_profile(contact)}


@router.delete("/test-chat")
def reset_test_chat(db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    contact = _test_contact(db, me, create=False)
    if contact is not None:
        db.delete(contact)
        db.commit()
    return {"ok": True}


@router.get("/unanswered-from-log")
def unanswered(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db),
               _me: models.User = Depends(require_perm("social.view"))):
    """Guest questions the AI could not answer from the knowledge base (fallback / hand-off / no matching entry),
    newest first and each text once: teach the AI by adding a Q&A for them."""
    rows = (db.query(models.SocialAiLog)
            .filter(or_(models.SocialAiLog.mode.in_(("fallback", "handoff", "error", "general"))))
            .order_by(models.SocialAiLog.id.desc()).limit(limit * 4).all())
    out, seen = [], set()
    for row in rows:
        text = (row.guest_text or "").strip()
        if not text or text.lower() in seen or (row.mode == "general" and not social_ai.looks_like_question(text)):
            continue
        seen.add(text.lower())
        out.append({"id": row.id, "contact_id": row.contact_id, "text": text, "mode": row.mode, "reply": row.reply or "",
                    "created_at": row.created_at.isoformat() if row.created_at else None})
        if len(out) >= limit:
            break
    return out


# ── AI log ───────────────────────────────────────────────────────────────


@router.get("/logs")
def list_logs(
    contact_id: Optional[int] = None, limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view")),
):
    query = db.query(models.SocialAiLog)
    if contact_id:
        query = query.filter(models.SocialAiLog.contact_id == contact_id)
    rows = query.order_by(models.SocialAiLog.id.desc()).limit(limit).all()
    qa_ids = {int(i) for row in rows for i in (row.qa_ids or [])}
    questions = (
        {r.id: r.question for r in db.query(models.SocialQA.id, models.SocialQA.question).filter(models.SocialQA.id.in_(qa_ids)).all()}
        if qa_ids else {}
    )
    return [
        {
            "id": row.id, "contact_id": row.contact_id, "inbound_message_id": row.inbound_message_id,
            "reply_message_id": row.reply_message_id, "mode": row.mode, "guest_text": row.guest_text or "",
            "reply": row.reply or "", "qa_ids": row.qa_ids or [], "qa_scores": row.qa_scores or {},
            "used_qa_ids": row.used_qa_ids or [],
            "qa": [{"id": int(i), "question": questions.get(int(i), "(মুছে ফেলা হয়েছে)"), "score": (row.qa_scores or {}).get(str(i))}
                   for i in (row.qa_ids or [])],
            "workflow_step": row.workflow_step or "", "failed_attempts": row.failed_attempts or 0,
            "bypassed": bool(row.bypassed), "violations": row.violations or [], "regenerated": bool(row.regenerated),
            "handoff": bool(row.handoff), "model": row.model or "", "latency_ms": row.latency_ms or 0,
            "error": row.error or "", "created_at": row.created_at.isoformat() if row.created_at else None,
            "feedback": row.feedback or "",
            # tokens of the AI calls for this reply (None = answered without a model)
            "usage": row.usage or None,
        }
        for row in rows
    ]


# ── knowledge files (PDF, Word, Excel, PowerPoint, CSV, text, HTML, JSON) ─


def _file_out(row: models.SocialKnowledgeFile, with_text: bool = False) -> dict[str, Any]:
    out = {
        "id": row.id, "filename": row.filename, "title": row.title or row.filename, "category": row.category or "",
        "content_type": row.content_type or "", "size_bytes": int(row.size_bytes or 0), "kind": row.kind or "document",
        "entry_count": int(row.entry_count or 0), "enabled": bool(row.enabled), "note": row.note or "",
        "chars": len(row.text or ""),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
    if with_text:
        out["text"] = row.text or ""
    return out


def _file_or_404(db: Session, file_id: int) -> models.SocialKnowledgeFile:
    row = db.query(models.SocialKnowledgeFile).filter(models.SocialKnowledgeFile.id == file_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="ফাইল পাওয়া যায়নি")
    return row


@router.get("/knowledge/files")
def list_files(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    rows = (db.query(models.SocialKnowledgeFile).filter(models.SocialKnowledgeFile.deleted_at.is_(None))
            .order_by(models.SocialKnowledgeFile.id.desc()).all())
    if sum(social_ai_files.repair_bangla(db, r) for r in rows):  # old Bijoy-font files: readable Bangla now
        db.commit()
    return {"items": [_file_out(r) for r in rows], "extensions": sorted(social_ai_files.EXTENSIONS),
            "max_mb": social_ai_files.MAX_BYTES // (1024 * 1024)}


@router.post("/knowledge/files")
async def upload_file(
    file: UploadFile = File(...), category: str = Form(""), title: str = Form(""),
    db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.manage")),
):
    """Read the file, keep its text (to read / correct later) and turn it into Q&A entries for the AI."""
    data = await file.read(social_ai_files.MAX_BYTES + 1)
    filename = (file.filename or "file").strip()[:255]
    try:
        read = social_ai_files.read_file(filename, data, markdown=True)  # its shape kept: headings, lists, tables
    except social_ai_files.FileReadError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    row = models.SocialKnowledgeFile(
        filename=filename, title=(title.strip() or filename.rsplit(".", 1)[0])[:200], category=category.strip()[:60],
        content_type=(file.content_type or "")[:120], size_bytes=len(data), text=read["text"], note=read["note"],
        enabled=True, created_by=me.id,
    )
    db.add(row)
    db.flush()
    social_ai_files.index_file(db, row, read["qa"])
    db.commit()
    db.refresh(row)
    return _file_out(row, with_text=True)


@router.post("/knowledge/files/{file_id}/replace")
async def replace_file(
    file_id: int, file: UploadFile = File(...),
    db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.manage")),
):
    """Give the file again (e.g. a PDF read before the Bangla repair existed, or a corrected copy): its text is read
    anew and the AI's entries from it are rebuilt; title, category and on / off stay."""
    row = _file_or_404(db, file_id)
    data = await file.read(social_ai_files.MAX_BYTES + 1)
    filename = (file.filename or row.filename).strip()[:255]
    try:
        read = social_ai_files.read_file(filename, data, markdown=True)
    except social_ai_files.FileReadError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    row.filename, row.size_bytes, row.text, row.note = filename, len(data), read["text"], read["note"]
    row.content_type = (file.content_type or row.content_type or "")[:120]
    row.updated_at = bd_now()
    social_ai_files.index_file(db, row, read["qa"])
    db.commit()
    return get_file(file_id, db, me)


@router.get("/knowledge/files/{file_id}")
def get_file(file_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    """The file's text and the entries the AI made from it."""
    row = _file_or_404(db, file_id)
    if social_ai_files.repair_bangla(db, row):
        db.commit()
    entries = (db.query(models.SocialQA).filter(models.SocialQA.file_id == file_id, models.SocialQA.deleted_at.is_(None))
               .order_by(models.SocialQA.id.asc()).limit(2000).all())
    return {**_file_out(row, with_text=True), "entries": [_qa_out(e) for e in entries]}


class FilePatch(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    category: Optional[str] = Field(default=None, max_length=60)
    text: Optional[str] = Field(default=None, max_length=social_ai_files.MAX_TEXT)
    enabled: Optional[bool] = None


@router.patch("/knowledge/files/{file_id}")
def update_file(file_id: int, payload: FilePatch, db: Session = Depends(get_db),
                _me: models.User = Depends(require_perm("social.manage"))):
    """Correct the text / title / category (the AI's entries are rebuilt) or switch the whole file on / off."""
    row = _file_or_404(db, file_id)
    rebuild = False
    if payload.title is not None and payload.title.strip() != row.title:
        row.title, rebuild = payload.title.strip(), True
    if payload.category is not None and payload.category.strip() != (row.category or ""):
        row.category, rebuild = payload.category.strip(), True
    if payload.text is not None and payload.text.strip() != (row.text or ""):
        row.text, rebuild = payload.text.strip(), True
        row.note = ""
    if payload.enabled is not None and payload.enabled != bool(row.enabled):
        row.enabled = payload.enabled
        db.query(models.SocialQA).filter(models.SocialQA.file_id == file_id).update(
            {models.SocialQA.enabled: payload.enabled, models.SocialQA.updated_at: bd_now()}, synchronize_session=False)
    if rebuild:
        social_ai_files.index_file(db, row)
    row.updated_at = bd_now()
    db.commit()
    return get_file(file_id, db, _me)


@router.delete("/knowledge/files/{file_id}")
def delete_file(file_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.manage"))):
    row = _file_or_404(db, file_id)
    # soft: the file and the entries made from it can be restored; the deletion is in the audit log
    now = bd_now()
    db.query(models.SocialQA).filter(models.SocialQA.file_id == file_id, models.SocialQA.deleted_at.is_(None)).update(
        {models.SocialQA.deleted_at: now, models.SocialQA.updated_at: now}, synchronize_session=False)
    row.deleted_at = now
    knowledge.record(db, "file", row.id, 1, "delete", {"filename": row.filename, "title": row.title, "entries": row.entry_count},
                     None, _me, "ফাইল মোছা হলো")
    db.commit()
    return {"ok": True}


# ── learning from the Social Inbox: what guests really ask, and how staff answered ─

INBOX_CATEGORY = "ইনবক্স থেকে শেখা"


@router.get("/knowledge/inbox-questions")
def inbox_questions(
    limit: int = Query(150, ge=1, le=500), only_new: bool = False,
    db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view")),
):
    """Questions guests asked in the Social Inbox (each text once, most asked first) with the reply a staff member
    gave right after it, and the knowledge entry the AI would use today (score). Staff turn them into Q&A entries
    or add the guest's wording to an existing entry, so the AI learns the way guests actually write."""
    from collections import Counter

    query = db.query(models.SocialContact.id).filter(~models.SocialContact.external_id.like(f"{TEST_PREFIX}%"))
    visible = social_access.visible_clause(db, _me)
    if visible is not None:  # only conversations this person may open (guests looked after by others stay hidden)
        query = query.filter(visible)
    contacts = {c.id for c in query.all()}
    rows = (db.query(models.SocialMessage.id, models.SocialMessage.contact_id, models.SocialMessage.direction,
                     models.SocialMessage.sent_by, models.SocialMessage.body, models.SocialMessage.created_at)
            .filter(models.SocialMessage.contact_id.in_(contacts or {-1}))
            .order_by(models.SocialMessage.contact_id, models.SocialMessage.created_at, models.SocialMessage.id).all())
    # replies sent again and again are templates (greeting, "give your name"), not answers to a question
    templates = {body.strip() for body, n in Counter((r.body or "").strip() for r in rows if r.direction == "out").items() if n >= 3}
    found: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(rows):
        text = re.sub(r"\s+", " ", (row.body or "")).strip()
        if row.direction != "in" or len(text) < 6 or len(text) > 400 or not social_ai.looks_like_question(text):
            continue
        answer = ""
        for later in rows[index + 1:index + 6]:
            if later.contact_id != row.contact_id or later.direction == "in":
                break
            body = (later.body or "").strip()
            if later.sent_by == "user" and body and body not in templates and len(body) >= 15:
                answer = body
                break
        key = text.lower()
        item = found.setdefault(key, {"question": text, "count": 0, "answer": "", "contact_id": row.contact_id,
                                      "last_at": None})
        item["count"] += 1
        item["answer"] = item["answer"] or answer
        item["contact_id"] = row.contact_id
        item["last_at"] = row.created_at.isoformat() if row.created_at else item["last_at"]
    known_threshold = max(social_ai.load_config(db)["rag"]["min_score"] * 2, 0.45)
    out = []
    for item in found.values():
        hits = social_ai.retrieve(db, item["question"], 1, 0.05)
        best = hits[0] if hits else None
        item["match"] = ({"id": best["id"], "question": best["question"], "answer": best["answer"][:400], "score": best["score"]}
                         if best else None)
        item["known"] = bool(best and best["score"] >= known_threshold)
        if only_new and item["known"]:
            continue
        out.append(item)
    out.sort(key=lambda i: (i["known"], -i["count"], i["question"]))
    return {"items": out[:limit], "total": len(out), "category": INBOX_CATEGORY, "threshold": known_threshold}


class AddWording(BaseModel):
    wording: str = Field(min_length=2, max_length=300)


@router.post("/qa/{qa_id}/wording")
def add_wording(qa_id: int, payload: AddWording, db: Session = Depends(get_db),
                _me: models.User = Depends(require_perm("social.manage"))):
    """Teach an existing entry another way guests ask the same thing (added to its keywords)."""
    row = _qa_or_404(db, qa_id)
    wording = re.sub(r"\s+", " ", payload.wording).strip()
    current = [w.strip() for w in (row.keywords or "").split("/") if w.strip()]
    if wording.lower() not in {w.lower() for w in current}:
        current.append(wording)
    joined = " / ".join(current)
    while len(joined) > 500 and len(current) > 1:  # the oldest wordings make room
        current.pop(0)
        joined = " / ".join(current)
    knowledge.update_qa(db, row, {"keywords": joined[:500]}, _me, can_approve=True, reason="ইনবক্স থেকে শেখা: নতুন প্রশ্নের ধরন",
                        source="inbox-learn")
    db.commit()
    return _qa_out(row)
