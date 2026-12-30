"""AI এজেন্ট: the access control board, what the team taught the agent (lessons), the questions it could not answer,
and the built-in data (contact list, books, website links) with its refresh.

    /api/social/ai/access        the board: which data the agent may read, which things it may do (inbox + comments)
    /api/social/ai/lessons       "AI-কে শেখান": when a guest says THIS, do THAT
    /api/social/ai/unanswered    questions the agent could not answer; an answer written here becomes knowledge
    /api/social/ai/builtin       built-in data: status, auto-update switch, refresh now
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import ai_access, ai_learning, ai_review, builtin_data, models
from ..database import get_db
from ..models import bd_now
from ..permissions import require_perm

router = APIRouter(prefix="/api/social/ai", tags=["social-ai"])


# ── access control board ─────────────────────────────────────────────────


@router.get("/access")
def get_access(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    return ai_access.board(db)


@router.put("/access")
def put_access(payload: dict[str, Any], db: Session = Depends(get_db),
               _me: models.User = Depends(require_perm("ai.access_board"))):
    """{switch key: true / false}; only the keys sent are changed."""
    ai_access.save(db, {k: v for k, v in payload.items() if k in ai_access.DEFAULTS})
    comment = {k: v for k, v in payload.items() if k.startswith("comment_")}
    if comment:
        ai_access.save_comment_switches(db, comment)
    return ai_access.board(db)


# ── lessons ──────────────────────────────────────────────────────────────


class LessonIn(BaseModel):
    situation: str = Field(default="", max_length=1500)
    instruction: str = Field(default="", max_length=2000)
    reply: str = Field(default="", max_length=1900)
    wrong_reply: str = Field(default="", max_length=2000)
    scope: str = Field(default="all", pattern="^(inbox|comment|all|assistant)$")  # chat AND comments unless chosen
    enabled: bool = True
    source_log_id: Optional[int] = None
    kind: str = Field(default="lesson", pattern="^(lesson|skill|memory|rule)$")
    title: str = Field(default="", max_length=200)
    steps: str = Field(default="", max_length=4000)
    source: str = Field(default="manual", pattern="^(manual|log|unanswered)$")
    # Step 5: when it is in force ("YYYY-MM-DD" / ISO; empty = always)
    valid_from: Optional[str] = Field(default=None, max_length=40)
    valid_to: Optional[str] = Field(default=None, max_length=40)
    # one way to save (19 Dec 2026): a sure same-topic entry is updated; a maybe = 409 with the candidates, then the
    # person picks: replace_id (that one is updated, history kept) or keep_both (a separate entry)
    replace_id: Optional[int] = None
    keep_both: bool = False


class LessonPatch(BaseModel):
    situation: Optional[str] = Field(default=None, max_length=1500)
    instruction: Optional[str] = Field(default=None, max_length=2000)
    reply: Optional[str] = Field(default=None, max_length=1900)
    scope: Optional[str] = Field(default=None, pattern="^(inbox|comment|all|assistant)$")
    enabled: Optional[bool] = None
    title: Optional[str] = Field(default=None, max_length=200)
    steps: Optional[str] = Field(default=None, max_length=4000)
    status: Optional[str] = Field(default=None, pattern="^(active|pending)$")  # active = a person checked this memory
    valid_from: Optional[str] = Field(default=None, max_length=40)  # "" = clear (always in force)
    valid_to: Optional[str] = Field(default=None, max_length=40)


def _lesson(db: Session, lesson_id: int) -> models.AiLesson:
    row = db.query(models.AiLesson).filter(models.AiLesson.id == lesson_id, models.AiLesson.deleted_at.is_(None)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="শেখানো নিয়মটি পাওয়া যায়নি")
    return row


@router.get("/lessons")
def list_lessons(kind: str = Query("", pattern="^(|lesson|skill|memory|rule)$"), db: Session = Depends(get_db),
                 _me: models.User = Depends(require_perm("knowledge.view"))):
    """What the team taught the agent. kind: skill (procedures) | lesson (rules / right answers) | memory (picked up
    from staff replies); empty = all."""
    query = db.query(models.AiLesson).filter(models.AiLesson.deleted_at.is_(None))
    if kind:
        query = query.filter(models.AiLesson.kind == kind)
    rows = query.order_by(models.AiLesson.id.desc()).limit(1000).all()
    return [ai_learning.lesson_out(r) for r in rows]


def _lesson_data(payload: "LessonIn") -> dict:
    data = payload.model_dump(exclude={"replace_id", "keep_both"})
    if data["kind"] == "skill" and len(data["situation"].strip()) < 2:
        data["situation"] = data["title"]  # no "when to use" given: the skill's own name says it
    if data["kind"] == "rule":
        data["situation"] = data["situation"] or data["instruction"][:120]
    return data


RULE_PERM_TEXT = ("স্থায়ী নিয়ম সব অতিথির উত্তরে লাগে — যোগ / বদল / বন্ধ করতে knowledge.approve অনুমতি লাগে "
                  "(বা Super Admin)। লাগলে এডমিনের সাথে যোগাযোগ করুন।")


def _need_rule_perm(db: Session, me: models.User, *kinds: Optional[str]) -> None:
    """A standing rule is in force for every guest (user's choice, 21 Dec 2026); what the staff assistant is taught
    is in force for every staff member (pass its scope)."""
    if {"rule", ai_learning.ASSISTANT} & set(kinds) and not ai_learning.may_teach_rules(db, me):
        raise HTTPException(status_code=403, detail=RULE_PERM_TEXT)


@router.post("/lessons/check")
def check_lesson(payload: LessonIn, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.edit"))):
    """Before saving: which existing entry this would update (sure) or may replace (ask). Nothing is saved."""
    data = _lesson_data(payload)
    near = ai_learning.similar(db, data["kind"], data)
    sure = near[0] if near and near[0]["score"] >= ai_learning.SAME_SURE else None
    return {"updates": sure, "similar": near, "sure_score": ai_learning.SAME_SURE}


@router.post("/lessons")
def add_lesson(payload: LessonIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    replaced = db.get(models.AiLesson, payload.replace_id) if payload.replace_id else None
    _need_rule_perm(db, me, payload.kind, payload.scope, *((replaced.kind, replaced.scope) if replaced else ()))
    try:
        out = ai_learning.save_instruction(db, _lesson_data(payload), me, replace_id=payload.replace_id,
                                           keep_both=payload.keep_both)
    except ai_learning.NeedsChoice as exc:
        raise HTTPException(status_code=409, detail={"message": "একই বিষয়ে আগের নির্দেশ আছে — বদলে দেবেন, না আলাদা রাখবেন?",
                                                     "similar": exc.similar}) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return {**ai_learning.lesson_out(out["row"]), "save_status": out["status"], "replaced": out["replaced"]}


@router.get("/lessons/usage")
def lessons_usage(days: int = 14, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.view"))):
    """How often each rule / workflow / lesson matched, was used and still went to staff (the viewer's inbox scope)."""
    from .. import ai_lesson_usage

    return {"days": max(1, min(days, 90)), "usage": {str(k): v for k, v in ai_lesson_usage.usage(db, me, days).items()}}


@router.get("/lessons/{lesson_id}/usage")
def lesson_usage(lesson_id: int, days: int = 14, db: Session = Depends(get_db),
                 me: models.User = Depends(require_perm("knowledge.view"))):
    """One item: numbers, the sentence, samples and the replies that still went to staff (masked; with social.view)."""
    from .. import ai_lesson_usage, permissions

    texts = bool(me.is_super_admin or permissions.is_legacy_admin(me) or permissions.has_perm(db, me, "social.view"))
    return ai_lesson_usage.report(db, me, _lesson(db, lesson_id), days, with_texts=texts)


@router.get("/lessons/{lesson_id}/history")
def lesson_history(lesson_id: int, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    return ai_learning.history(db, lesson_id)


class RestoreIn(BaseModel):
    change_id: int


@router.post("/lessons/{lesson_id}/restore")
def restore_lesson(lesson_id: int, payload: RestoreIn, db: Session = Depends(get_db),
                   me: models.User = Depends(require_perm("knowledge.edit"))):
    _need_rule_perm(db, me, _lesson(db, lesson_id).kind, _lesson(db, lesson_id).scope)
    try:
        row = ai_learning.restore(db, lesson_id, payload.change_id, me)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    db.commit()
    return ai_learning.lesson_out(row)


@router.patch("/lessons/{lesson_id}")
def edit_lesson(lesson_id: int, payload: LessonPatch, db: Session = Depends(get_db),
                me: models.User = Depends(require_perm("knowledge.edit"))):
    row = _lesson(db, lesson_id)
    _need_rule_perm(db, me, row.kind, row.scope, payload.scope)
    try:
        ai_learning.update_lesson(db, row, payload.model_dump(exclude_unset=True), me)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return ai_learning.lesson_out(row)


@router.delete("/lessons/{lesson_id}")
def delete_lesson(lesson_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("knowledge.edit"))):
    row = _lesson(db, lesson_id)
    _need_rule_perm(db, me, row.kind, row.scope)
    ai_learning.delete_lesson(db, row, me)  # soft, with history: nothing taught is erased
    db.commit()
    return {"ok": True}


class LessonTest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@router.post("/lessons/test")
def test_lessons(payload: LessonTest, db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    """Which lessons this guest message would bring up, and whether one of them answers it outright."""
    found = ai_learning.match(db, payload.text, top=5)
    direct = ai_learning.direct(found)
    return {"matches": found, "direct_id": direct["id"] if direct else None,
            "direct_score": ai_learning.DIRECT_SCORE, "hint_score": ai_learning.HINT_SCORE}


# ── unanswered questions ─────────────────────────────────────────────────


def _unanswered(db: Session, row_id: int) -> models.AiUnanswered:
    row = db.query(models.AiUnanswered).filter(models.AiUnanswered.id == row_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="প্রশ্নটি পাওয়া যায়নি")
    return row


@router.get("/unanswered")
def list_unanswered(status: str = Query("open", pattern="^(open|answered|ignored|all)$"), limit: int = Query(200, ge=1, le=1000),
                    db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    """Guest questions the agent could not answer, most asked first. (A plain list, as before, for status=open.)"""
    query = db.query(models.AiUnanswered)
    if status != "all":
        query = query.filter(models.AiUnanswered.status == status)
    rows = query.order_by(models.AiUnanswered.count.desc(), models.AiUnanswered.last_at.desc()).limit(limit).all()
    # what a staff member already answered to that very question in the inbox (a ready draft for the answer)
    return [{**ai_learning.unanswered_out(r), "suggestion": ai_learning.staff_suggestion(db, r.question) if r.status == "open" else ""}
            for r in rows]


@router.get("/unanswered/count")
def count_unanswered(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("social.view"))):
    return {"open": db.query(models.AiUnanswered).filter(models.AiUnanswered.status == "open").count()}


class AnswerIn(BaseModel):
    answer: str = Field(min_length=1, max_length=20000)
    keywords: str = Field(default="", max_length=500)
    category: str = Field(default="", max_length=60)


@router.post("/unanswered/{row_id}/answer")
def answer_unanswered(row_id: int, payload: AnswerIn, db: Session = Depends(get_db),
                      me: models.User = Depends(require_perm("knowledge.edit"))):
    """The answer becomes a knowledge entry (the agent uses it at once) and the question is closed."""
    row = _unanswered(db, row_id)
    try:
        result = ai_learning.answer(db, row, payload.answer, me, payload.keywords, payload.category)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.commit()
    return {**result, "item": ai_learning.unanswered_out(row)}


class SkillIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    steps: str = Field(min_length=2, max_length=4000)
    situation: str = Field(default="", max_length=1500)  # other ways guests ask for it (the question itself is added)
    instruction: str = Field(default="", max_length=2000)
    reply: str = Field(default="", max_length=1900)


@router.post("/unanswered/{row_id}/skill")
def teach_process(row_id: int, payload: SkillIn, db: Session = Depends(get_db),
                  me: models.User = Depends(require_perm("knowledge.edit"))):
    """Not every question has one fixed answer: teach the PROCESS instead (what to ask, what to check, what to do).
    It becomes a skill the agent follows step by step; the question is closed."""
    row = _unanswered(db, row_id)
    situation = " / ".join(x for x in (row.question, payload.situation.strip()) if x)[:1500]
    try:
        skill = ai_learning.save_instruction(db, {**payload.model_dump(), "situation": situation, "kind": "skill",
                                                  "source": "unanswered"}, me)["row"]
    except ai_learning.NeedsChoice as exc:
        raise HTTPException(status_code=409, detail="একই বিষয়ে আগের স্কিল আছে: " + ", ".join(
            f"#{s['id']} {s['title'] or s['situation'][:60]}" for s in exc.similar) + " — সেটি খুলে বদলান") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    row.status, row.lesson_id, row.answered_by, row.answered_at = "answered", skill.id, me.id, bd_now()
    db.commit()
    return {"lesson": ai_learning.lesson_out(skill), "item": ai_learning.unanswered_out(row)}


@router.post("/unanswered/{row_id}/{action}")
def mark_unanswered(row_id: int, action: str, db: Session = Depends(get_db),
                    _me: models.User = Depends(require_perm("knowledge.edit"))):
    if action not in ("ignore", "reopen"):
        raise HTTPException(status_code=404, detail="অজানা কাজ")
    row = _unanswered(db, row_id)
    row.status = "ignored" if action == "ignore" else "open"
    db.commit()
    return ai_learning.unanswered_out(row)


# ── feedback, memory, how the agent is doing ─────────────────────────────


class FeedbackIn(BaseModel):
    value: str = Field(pattern="^(good|bad|none)$")


@router.post("/logs/{log_id}/feedback")
def log_feedback(log_id: int, payload: FeedbackIn, db: Session = Depends(get_db),
                 me: models.User = Depends(require_perm("social.view"))):
    """A staff member's verdict on one reply of the agent (counted in the improvement page)."""
    log = db.query(models.SocialAiLog).filter(models.SocialAiLog.id == log_id).first()
    if log is None:
        raise HTTPException(status_code=404, detail="লগটি পাওয়া যায়নি")
    from .. import social_access

    contact = db.get(models.SocialContact, log.contact_id)
    if contact is not None:
        social_access.check_contact(db, me, contact)  # only for a conversation this person may open
    log.feedback, log.feedback_by = (None if payload.value == "none" else payload.value), me.id
    db.commit()
    return {"id": log.id, "feedback": log.feedback}


# ── উত্তর যাচাই ও স্কোরকার্ড (ai_review.py) ────────────────────────────────


class ReviewIn(BaseModel):
    verdict: str = Field(pattern="^(good|bad|none)$")
    category: str = ""
    note: str = Field("", max_length=2000)


@router.get("/review")
def review_queue(status: str = Query("todo", pattern="^(todo|done|all)$"),
                 pick: str = Query("flagged", pattern="^(flagged|random|newest)$"),
                 days: int = Query(14, ge=1, le=365), tests: bool = False, limit: int = Query(20, ge=1, le=100),
                 db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    """Real AI replies to mark pass / fail (flagged first, or a random sample) — only conversations this person may open."""
    return ai_review.queue(db, me, status=status, pick=pick, days=days, include_tests=tests, limit=limit)


@router.post("/review/{log_id}")
def review_save(log_id: int, payload: ReviewIn, db: Session = Depends(get_db),
                me: models.User = Depends(require_perm("social.view"))):
    try:
        return ai_review.save(db, me, log_id, payload.verdict, payload.category, payload.note)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/scorecard")
def review_scorecard(days: int = Query(30, ge=1, le=365), tests: bool = False, db: Session = Depends(get_db),
                     me: models.User = Depends(require_perm("social.view"))):
    """How the agent is doing: hand-offs and why, what happened after replies, reviewed pass rate, top failures, per week."""
    return ai_review.scorecard(db, me, days=days, include_tests=tests)


@router.get("/improve")
def improvement(days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db),
                _me: models.User = Depends(require_perm("social.view"))):
    """How the agent is doing over time: replies answered / not answered, hand-offs, errors, what it was taught."""
    return ai_learning.improvement(db, days)


@router.get("/learning-settings")
def get_learning_settings(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    return ai_learning.settings(db)


@router.put("/learning-settings")
def put_learning_settings(payload: dict[str, Any], db: Session = Depends(get_db),
                          _me: models.User = Depends(require_perm("knowledge.edit"))):
    return ai_learning.save_settings(db, payload)


@router.get("/guest-memory")
def guest_memory(limit: int = Query(100, ge=1, le=300), db: Session = Depends(get_db),
                 me: models.User = Depends(require_perm("social.view"))):
    """The agent's running notes on each conversation (who the guest is, what they want, what is still open) — only
    for the conversations this person may open."""
    from .. import social_access

    query = db.query(models.SocialContact).filter(~models.SocialContact.external_id.like("aitest-%"))
    visible = social_access.visible_clause(db, me)
    if visible is not None:
        query = query.filter(visible)
    out = []
    for contact in query.order_by(models.SocialContact.last_message_at.desc().nullslast()).limit(limit * 3).all():
        state = contact.bot_state or {}
        memory = str(state.get("memory") or "").strip()
        if not memory:
            continue
        out.append({"contact_id": contact.id, "name": contact.name or contact.profile_name or "অতিথি", "channel": contact.channel,
                    "memory": memory, "intent": state.get("last_intent") or "",
                    "skill_id": (state.get("skill") or {}).get("id"),
                    "last_message_at": contact.last_message_at.isoformat() if contact.last_message_at else None})
        if len(out) >= limit:
            break
    return out


# ── the trainer chat: tell the agent what to do in plain words ───────────


class TrainerTurn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    text: str = Field(max_length=16000)  # ai_trainer.TURN_CHARS: the server's own `next` comes back here


class TrainerIn(BaseModel):
    message: str = Field(min_length=1, max_length=6000)
    history: list[TrainerTurn] = Field(default_factory=list, max_length=40)
    model: str = Field(default="", max_length=120)


@router.get("/trainer/models")
async def trainer_models(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.edit"))):
    """The trainer's model menu: `groups` / `default` = the same menu as the AI chat (every switched-on key → the
    models this person may use, each with a "good for" hint); `models` / `current` = the old single-key list.
    The key itself is never returned."""
    from .. import ai_trainer

    menu = ai_trainer.model_menu(db, _me)
    if menu is not None:
        return {"configured": bool(menu["groups"]), "current": (menu["default"] or {}).get("model", ""),
                "models": [], **menu}
    out = await ai_trainer.list_models(db)
    from .. import ai_models
    from .agent import _resolved_config

    provider = _resolved_config(db)["provider"]
    group = {"key_id": "", "provider": provider, "label": ai_models.PROVIDER_LABELS.get(provider, provider),
             "models": [{"id": m["id"], "name": m["label"], **ai_models.hint(m["id"], m["label"])} for m in out["models"]]}
    return {**out, "groups": [group] if group["models"] else [],
            "default": {"key_id": "", "model": out["current"]} if out["current"] else None}


@router.post("/trainer/chat")
async def trainer_chat(payload: TrainerIn, db: Session = Depends(get_db),
                       me: models.User = Depends(require_perm("knowledge.edit"))):
    """One turn: the administrator's instruction → the manager model saves rules / lessons / skills / answers with its
    tools (under this administrator's own permissions), tests them, and reports."""
    from .. import ai_trainer
    from ..vault import scan_text

    out = await ai_trainer.chat(db, me, payload.message, [t.model_dump() for t in payload.history], payload.model.strip())
    out["reply"] = scan_text(out["reply"])[0]
    return out


class TrainerAttachment(BaseModel):
    name: str = Field(default="", max_length=200)
    kind: str = Field(default="document", max_length=20)
    text: str = Field(default="", max_length=20000)


class TrainerRoundIn(BaseModel):
    model: str = Field(default="", max_length=120)
    key_id: str = Field(default="", max_length=64)  # an entry of the AI key list (the model menu); "" = the main key
    turns: list[TrainerTurn] = Field(default_factory=list, max_length=60)
    current: str = Field(min_length=1, max_length=16000)
    round: int = Field(default=1, ge=1, le=16)
    # files from the administrator's computer, already read to text by POST /trainer/attach (round 1 only)
    attachments: list[TrainerAttachment] = Field(default_factory=list, max_length=5)
    chat_id: str = Field(default="", max_length=40)  # the saved AI-chat conversation: its older part's summary goes along


@router.post("/trainer/attach")
async def trainer_attach(file: UploadFile = File(...), db: Session = Depends(get_db),
                         me: models.User = Depends(require_perm("knowledge.edit"))):
    """A file for the trainer chat (picture → AI description, audio / video → transcript, document → text) — the same
    reading as the AI chat's 📎 (app/agent/attachments.py); nothing is stored."""
    from ..agent import attachments

    data = await file.read(attachments.MAX_UPLOAD + 1)
    try:
        return await attachments.read_upload(db, me, file.filename or "", file.content_type or "", data)
    except attachments.AttachError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/trainer/round")
async def trainer_round(payload: TrainerRoundIn, db: Session = Depends(get_db),
                        me: models.User = Depends(require_perm("knowledge.edit"))):
    """One round of the trainer's tool loop (the page calls it again with `next` until `done`): each request stays
    short, however long the whole job takes."""
    from .. import ai_trainer
    from ..vault import scan_text

    out = await ai_trainer.chat_round(db, me, payload.model.strip(), [t.model_dump() for t in payload.turns],
                                      payload.current, payload.round, payload.key_id.strip(),
                                      attachments=[a.model_dump() for a in payload.attachments], chat_id=payload.chat_id)
    out["say"] = scan_text(out["say"])[0]
    return out


# ── built-in data ────────────────────────────────────────────────────────


@router.get("/builtin")
def builtin_status(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.view"))):
    return builtin_data.status(db)


class BuiltinSettings(BaseModel):
    auto_update: bool


@router.put("/builtin")
def builtin_settings(payload: BuiltinSettings, db: Session = Depends(get_db),
                     _me: models.User = Depends(require_perm("knowledge.edit"))):
    builtin_data.save_settings(db, auto_update=payload.auto_update)
    return builtin_data.status(db)


@router.post("/builtin/sync")
async def builtin_sync(db: Session = Depends(get_db), _me: models.User = Depends(require_perm("knowledge.edit"))):
    """Refresh the contact list, the books and the website links from quantummethod.org.bd now. Rows a person edited
    or deleted are left exactly as they are."""
    result = await builtin_data.sync(db)
    return {"result": result, **builtin_data.status(db)}
