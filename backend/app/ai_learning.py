"""How the AI agent gets better from its own mistakes.

* LESSONS (ai_lessons): the team teaches the agent — "when a guest says / asks THIS, do THAT" — from a wrong reply in
  the log, from the test chat, or by hand. Every inbound message is matched against the lessons:
    - a lesson with a ready `reply` that clearly matches is the answer itself (no model needed);
    - other matching lessons go into the model's instructions for that reply ("LESSONS FROM THE TEAM").
* UNANSWERED QUESTIONS (ai_unanswered): whatever the agent could not answer is kept once per question with a count.
  When a person writes the answer it becomes a knowledge entry and the question is closed — and the agent answers
  it from then on.

Matching uses the same word / spelling / Banglish features as the knowledge search (social_ai._features).
"""
from __future__ import annotations

import re
from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import models
from .models import bd_now

DIRECT_SCORE = 0.62  # a lesson's ready reply is sent as is from this similarity on
ASSISTANT = "assistant"  # scope of what is taught to the staff AI chat; "all" = guest chat + comments, never this one
HINT_SCORE = 0.3  # from here a lesson is shown to the model as guidance
_cache: dict[str, Any] = {"key": None, "rows": []}
_SPLIT = re.compile(r"\s*(?:\n|/|\|)\s*")


# ── lessons ──────────────────────────────────────────────────────────────


def lesson_out(row: models.AiLesson) -> dict[str, Any]:
    return {"id": row.id, "kind": row.kind or "lesson", "title": row.title or "", "steps": row.steps or "",
            "source": row.source or "manual", "status": row.status or "active",
            "situation": row.situation, "instruction": row.instruction or "", "reply": row.reply or "",
            "wrong_reply": row.wrong_reply or "", "scope": row.scope or "inbox", "enabled": bool(row.enabled),
            "hit_count": int(row.hit_count or 0), "source_log_id": row.source_log_id,
            "valid_from": row.valid_from.isoformat() if row.valid_from else None,
            "valid_to": row.valid_to.isoformat() if row.valid_to else None, "window_state": _window_state(row),
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None}


def _window_state(row: models.AiLesson) -> str:
    from . import validity

    return validity.state(row)


def clean_lesson(data: dict[str, Any], partial: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, limit in (("situation", 1500), ("instruction", 2000), ("reply", 1900), ("wrong_reply", 2000), ("title", 200),
                       ("steps", 4000)):
        if key in data and data[key] is not None:
            out[key] = str(data[key]).strip()[:limit]
    if "scope" in data and data["scope"] in ("inbox", "comment", "all", ASSISTANT):
        out["scope"] = data["scope"]
    if data.get("kind") in ("lesson", "skill", "memory", "rule"):
        out["kind"] = data["kind"]
    if data.get("status") in ("active", "pending"):
        out["status"] = data["status"]
    if data.get("source") in ("manual", "staff_reply", "log", "unanswered", "builtin"):
        out["source"] = data["source"]
    if "enabled" in data and data["enabled"] is not None:
        out["enabled"] = bool(data["enabled"])
    from . import validity

    for key in WINDOW_FIELDS:  # "" / None = always (a window can be added, changed or cleared later)
        if key in data:
            out[key] = validity.parse(data[key], end_of_day=key == "valid_to") if data[key] else None
    validity.check_window(out.get("valid_from"), out.get("valid_to"))
    if not partial:
        if len(out.get("situation", "")) < 2:
            raise ValueError("কোন পরিস্থিতিতে / অতিথি কী বললে — তা লিখুন")
        if out.get("kind") == "skill":
            if not out.get("title"):
                raise ValueError("স্কিলের একটি নাম দিন")
            if not out.get("steps"):
                raise ValueError("ধাপগুলো লিখুন (প্রতি লাইনে একটি ধাপ)")
        elif not out.get("instruction") and not out.get("reply"):
            raise ValueError("AI কী করবে (নির্দেশ) অথবা সঠিক উত্তর — অন্তত একটি লিখুন")
    elif "situation" in out and len(out["situation"]) < 2:
        raise ValueError("পরিস্থিতি খালি রাখা যাবে না")
    return out


def create_lesson(db: Session, data: dict[str, Any], user: Optional[models.User], reason: str = "") -> models.AiLesson:
    """A new entry, as is. Teaching goes through save_instruction (same topic = update); this is its last step and the
    path of the shipped examples / staff-reply memory."""
    clean = clean_lesson(data)
    # default: the chat AND the comment agent read it (user, 19 Dec 2026: the comment agent ignored chat rules)
    row = models.AiLesson(created_by=user.id if user else None, updated_by=user.id if user else None,
                          source_log_id=data.get("source_log_id") if isinstance(data.get("source_log_id"), int) else None,
                          scope=clean.pop("scope", "all"), enabled=clean.pop("enabled", True), **clean)
    db.add(row)
    db.flush()
    _history(db, row, "create", None, user, reason)
    return row


def update_lesson(db: Session, row: models.AiLesson, data: dict[str, Any], user: Optional[models.User],
                  reason: str = "") -> models.AiLesson:
    before = snapshot(row)
    clean = clean_lesson(data, partial=True)
    for key, value in clean.items():
        setattr(row, key, value)
    if not (row.instruction or row.reply or row.steps):
        raise ValueError("AI কী করবে (নির্দেশ / ধাপ) অথবা সঠিক উত্তর — অন্তত একটি লিখুন")
    row.updated_by = user.id if user else row.updated_by
    row.updated_at = bd_now()
    if snapshot(row) != before:
        _history(db, row, "update", before, user, reason)
    return row


def delete_lesson(db: Session, row: models.AiLesson, user: Optional[models.User], reason: str = "") -> models.AiLesson:
    """Soft delete with an audit row: nothing taught is ever erased (it can be brought back)."""
    before = snapshot(row)
    row.deleted_at, row.updated_at = bd_now(), bd_now()
    row.updated_by = user.id if user else row.updated_by
    _history(db, row, "delete", before, user, reason)
    return row


# ── history (knowledge_changes, entity "lesson": every version of every instruction, restorable) ──────────

SNAPSHOT_FIELDS = ("kind", "title", "situation", "instruction", "reply", "steps", "scope", "enabled", "status",
                   "valid_from", "valid_to")
WINDOW_FIELDS = ("valid_from", "valid_to")  # Step 5: when the entry is in force (empty = always)


def snapshot(row: models.AiLesson) -> dict[str, Any]:
    def value(k: str) -> Any:
        v = getattr(row, k)
        if k == "enabled":
            return bool(v)
        if k in WINDOW_FIELDS:
            return v.isoformat() if v else ""
        return v or ""

    return {k: value(k) for k in SNAPSHOT_FIELDS}


def _history(db: Session, row: models.AiLesson, action: str, before: Optional[dict], user: Optional[models.User],
             reason: str = "") -> None:
    from . import knowledge

    version = db.query(models.KnowledgeChange).filter(models.KnowledgeChange.entity == "lesson",
                                                      models.KnowledgeChange.entity_id == row.id).count() + 1
    knowledge.record(db, "lesson", row.id, version, action, before, None if action == "delete" else snapshot(row), user,
                     reason=reason, source="teach")


def history(db: Session, lesson_id: int) -> list[dict[str, Any]]:
    rows = (db.query(models.KnowledgeChange).filter(models.KnowledgeChange.entity == "lesson",
                                                    models.KnowledgeChange.entity_id == lesson_id)
            .order_by(models.KnowledgeChange.id.desc()).limit(100).all())
    names = {u.id: u.name or u.username for u in db.query(models.User).filter(
        models.User.id.in_({r.user_id for r in rows if r.user_id})).all()} if rows else {}
    return [{"id": r.id, "version": r.version, "action": r.action, "before": r.before, "after": r.after,
             "reason": r.reason or "", "by": names.get(r.user_id, ""),
             "at": r.created_at.isoformat() if r.created_at else None} for r in rows]


def restore(db: Session, lesson_id: int, change_id: int, user: Optional[models.User], reason: str = "") -> models.AiLesson:
    """Bring back one earlier version (a deleted entry comes back too)."""
    change = db.query(models.KnowledgeChange).filter(models.KnowledgeChange.id == change_id,
                                                     models.KnowledgeChange.entity == "lesson",
                                                     models.KnowledgeChange.entity_id == lesson_id).first()
    row = db.get(models.AiLesson, lesson_id)
    version = (change.after or change.before) if change else None
    if row is None or not version:
        raise ValueError("এই সংস্করণ পাওয়া যায়নি")
    before = None if row.deleted_at else snapshot(row)
    from . import validity

    for key in SNAPSHOT_FIELDS:
        if key in version:
            setattr(row, key, (validity.parse(version[key]) if version[key] else None) if key in WINDOW_FIELDS else version[key])
    row.deleted_at, row.updated_at = None, bd_now()
    row.updated_by = user.id if user else row.updated_by
    _history(db, row, "restore", before, user, reason or f"সংস্করণ {change.version} ফেরানো হলো")
    return row


# ── ONE way to save an instruction (19 Dec 2026, user: "notun instruction dile ager ta update hoy na, pashe notun
#    add hoy — AI sob mix kore felে") ─────────────────────────────────────────────────────────────────────────
# Same topic is found by meaning-ish features (words, Banglish map, sound key: social_ai._features) AND the text shape.
# Sure → the old entry is UPDATED (history kept). Maybe → nothing is saved: the caller is told "this may replace X"
# and decides (a person in the UI, the trainer model with replace_id / keep_both). Never two live entries silently.

SAME_SURE = 0.78
SAME_MAYBE = 0.33
_FAMILY = {"rule": ("rule",), "lesson": ("lesson", "memory"), "memory": ("lesson", "memory"), "skill": ("skill",)}


class NeedsChoice(Exception):
    """A similar entry exists and it is not sure it is the same topic: ask (replace it, or keep both)."""

    def __init__(self, similar: list[dict[str, Any]]):
        super().__init__("একই বিষয়ে আগের নির্দেশ থাকতে পারে")
        self.similar = similar


def topic_text(kind: str, data: Any) -> str:
    get = (lambda k: str((data.get(k) if isinstance(data, dict) else getattr(data, k, "")) or ""))
    if kind == "rule":
        return get("instruction") or get("situation")
    if kind == "skill":
        return f"{get('title')} {get('situation')}"
    return get("situation")


def _likeness(a: str, b: str) -> float:
    """0..1: how much two instructions are about the same thing. Meaning = the features of their CONTENT words only
    (words, Banglish map, sound key — rule verbs like "দেবে না" / "করবে" are shared by every rule and say nothing);
    the plain text shape counts only when it is nearly the same text. Calibrated 19 Dec 2026 on the live rules:
    the two salam rules 0.79-0.85, "3 lines" vs "exactly 3 sentences" 0.56, unrelated rules <= 0.24."""
    from difflib import SequenceMatcher

    from . import social_ai

    na, nb = norm(a), norm(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    shape = SequenceMatcher(None, na, nb).ratio()

    def feats(text: str) -> dict:
        return social_ai._features(" ".join(_own_words(text)))

    fa, fb = feats(a), feats(b)
    meaning = _cos(fa, fb) if fa and fb else 0.0
    # a lesson's WHEN often lists variants ("ফি কত / fee koto"): the best pair of variants counts
    parts_a = [p for p in _SPLIT.split(a) if len(p.strip()) >= 2]
    parts_b = [p for p in _SPLIT.split(b) if len(p.strip()) >= 2]
    if len(parts_a) > 1 or len(parts_b) > 1:
        # a pair counts only when each side has most of the other's own words ("course fee koto" is not "fee komano
        # jabe": one shared word is not the same question)
        pa = [(feats(p), _own_words(p)) for p in parts_a[:12]]
        pb = [(feats(p), _own_words(p)) for p in parts_b[:12]]
        meaning = max([meaning if len(parts_a) == len(parts_b) == 1 else 0.0]
                      + [_cos(x, y) for x, wx in pa for y, wy in pb if x and y and _covers(x, wy) and _covers(y, wx)])
    return max(meaning, shape if shape >= 0.85 else 0.0)


def _same_ai(scope: Any) -> Any:
    """The entries of the same AI as this scope: the staff assistant's own, or the guest AI's."""
    return models.AiLesson.scope == ASSISTANT if scope == ASSISTANT else models.AiLesson.scope != ASSISTANT


def similar(db: Session, kind: str, data: dict[str, Any], exclude_id: Optional[int] = None, top: int = 3) -> list[dict[str, Any]]:
    """Live entries of the same family that look like the same topic, best first: [{id, kind, title, text, score}]."""
    want = topic_text(kind, data)
    if len(norm(want)) < 2:
        return []
    found = []
    query = db.query(models.AiLesson).filter(models.AiLesson.deleted_at.is_(None),
                                             models.AiLesson.kind.in_(_FAMILY.get(kind, (kind,))),
                                             _same_ai(data.get("scope")))
    for row in query.order_by(models.AiLesson.id.desc()).limit(1500).all():
        if row.id == exclude_id:
            continue
        score = _likeness(want, topic_text(row.kind or "lesson", row))
        if score >= SAME_MAYBE:
            found.append({"id": row.id, "kind": row.kind, "title": row.title or "", "scope": row.scope or "all",
                          "text": (row.instruction or row.steps or row.reply or "")[:400],
                          "situation": (row.situation or "")[:300], "score": round(score, 3)})
    found.sort(key=lambda r: -r["score"])
    return found[:top]


def save_instruction(db: Session, data: dict[str, Any], user: Optional[models.User], replace_id: Optional[int] = None,
                     keep_both: bool = False, reason: str = "") -> dict[str, Any]:
    """Every place that teaches the agent saves here (rules / lessons pages, trainer, AI chat, Hermes, Social Inbox).
    Returns {"status": "added" | "updated" | "replaced", "row", "replaced": {old entry} | None}; raises NeedsChoice
    when a similar entry may be the same topic (nothing saved), ValueError on bad input."""
    kind = data.get("kind") if data.get("kind") in _FAMILY else "lesson"
    data = {**data, "kind": kind}
    if kind == "rule" and len(str(data.get("situation") or "").strip()) < 2:
        data["situation"] = str(data.get("instruction") or "")[:120]
    if kind == "skill" and len(str(data.get("situation") or "").strip()) < 2:
        data["situation"] = str(data.get("title") or "")
    clean_lesson(data)  # validate before anything is looked up
    target = None
    if replace_id:
        target = db.query(models.AiLesson).filter(models.AiLesson.id == int(replace_id),
                                                  models.AiLesson.deleted_at.is_(None)).first()
        if target is None:
            raise ValueError("যে নির্দেশটি বদলাতে বলা হলো সেটি আর নেই")
        if (target.scope == ASSISTANT) != (data.get("scope") == ASSISTANT):
            raise ValueError("একটি সহকারীর, অন্যটি Social Agent-এর নির্দেশ — একটি দিয়ে অন্যটি বদলানো যায় না")
    elif not keep_both:
        near = similar(db, kind, data)
        if near and near[0]["score"] >= SAME_SURE:
            target = db.get(models.AiLesson, near[0]["id"])
        elif near:
            raise NeedsChoice(near)
    if target is None:
        row = create_lesson(db, data, user, reason)
        return {"status": "added", "row": row, "replaced": None}
    old = lesson_out(target)
    changes = {k: v for k, v in data.items() if k in ("kind", "title", "situation", "instruction", "reply", "steps",
                                                       "scope", "status", "enabled") and v not in (None, "")}
    if target.kind != kind:  # a lesson became a rule (or back): the old text must not linger in the other fields
        changes.update({k: data.get(k) or "" for k in ("instruction", "reply", "steps", "title")})
    update_lesson(db, target, changes, user, reason or f"একই বিষয়ের নতুন নির্দেশে বদলানো হলো (আগে: {old['instruction'] or old['reply'] or old['title']})"[:900])
    return {"status": "replaced" if replace_id else "updated", "row": target, "replaced": old}


def choice_text(similar_rows: list[dict[str, Any]]) -> str:
    """What a model is told when it must choose (trainer / AI chat tools)."""
    lines = [f"- #{s['id']} ({s['kind']}, likeness {s['score']}): {s['text'] or s['situation']}"[:400] for s in similar_rows]
    return ("NOT SAVED YET — an existing entry may be the same topic:\n" + "\n".join(lines)
            + "\nIf it is the same topic, call the same tool again with \"replace_id\": <id> (the old one is updated, its "
              "history kept). If it is really a different topic, call it again with \"keep_both\": true.")


ABSORBED_KEY = "ai_instructions_one_place"


def absorb_old_instructions(db: Session) -> int:
    """Once: the two free-text instruction boxes that lived outside the one store — AI settings "অতিরিক্ত নির্দেশনা"
    (social_ai config `voice`, chat only) and the comment agent's "Organisation rules" (social_post_ai `instructions`,
    comments only) — become standing rules with that scope; the boxes are emptied (the text is in the rule + its
    history). Returns how many rules were made."""
    import json

    if db.query(models.AppSetting).filter(models.AppSetting.key == ABSORBED_KEY).first() is not None:
        return 0
    from . import social_ai, social_post_ai

    made = 0
    cfg_row = db.query(models.AppSetting).filter(models.AppSetting.key == social_ai.AI_KEY).first()
    stored = {}
    try:
        stored = json.loads(cfg_row.value) if cfg_row and cfg_row.value else {}
    except ValueError:
        stored = {}
    voice = str((stored or {}).get("voice") or "").strip() if isinstance(stored, dict) else ""
    if voice:
        create_lesson(db, {"kind": "rule", "situation": "কথা বলার ধরন (আগের AI সেটিংস থেকে)", "instruction": voice[:2000],
                           "scope": "inbox", "source": "manual"}, None, "AI সেটিংসের 'অতিরিক্ত নির্দেশনা' থেকে আনা")
        stored["voice"] = ""
        cfg_row.value = json.dumps(stored, ensure_ascii=False)
        made += 1
    post_row = db.query(models.AppSetting).filter(models.AppSetting.key == social_post_ai.KEY).first()
    try:
        post = json.loads(post_row.value) if post_row and post_row.value else {}
    except ValueError:
        post = {}
    rules_text = str((post or {}).get("instructions") or "").strip() if isinstance(post, dict) else ""
    if rules_text:
        create_lesson(db, {"kind": "rule", "situation": "কমেন্টের নিয়ম (আগের কমেন্ট সেটিংস থেকে)", "instruction": rules_text[:2000],
                           "scope": "comment", "source": "manual"}, None, "কমেন্ট এজেন্টের 'Organisation rules' থেকে আনা")
        post["instructions"] = ""
        post_row.value = json.dumps(post, ensure_ascii=False, default=str)
        made += 1
    db.add(models.AppSetting(key=ABSORBED_KEY, label="AI instructions in one place", category="internal", is_secret=False,
                             value=str(made)))
    db.commit()
    return made


def lesson_window(lesson: models.AiLesson) -> Any:
    """The lesson's validity window, kept in the cached index (checked at match time: exact, Step 5)."""
    from types import SimpleNamespace

    return SimpleNamespace(valid_from=lesson.valid_from, valid_to=lesson.valid_to)


def _index(db: Session) -> list[dict[str, Any]]:
    from . import social_ai

    base = db.query(models.AiLesson).filter(models.AiLesson.deleted_at.is_(None), models.AiLesson.enabled.is_(True))
    key = tuple(str(x) for x in base.with_entities(func.count(models.AiLesson.id), func.max(models.AiLesson.id),
                                                   func.max(models.AiLesson.updated_at)).one())
    if _cache["key"] == key:
        return _cache["rows"]
    rows = []
    for lesson in base.limit(2000).all():
        if lesson.kind == "rule":
            continue  # a standing rule is always in force: it is not matched against the message (see rules())
        parts = [part for part in _SPLIT.split(lesson.situation or "") if len(part.strip()) >= 2]
        pairs = [(social_ai._features(part), _own_words(part)) for part in parts]
        pairs = [(v, w) for v, w in pairs if v]
        variants = [v for v, _ in pairs]
        if variants:
            rows.append({"id": lesson.id, "situation": lesson.situation, "instruction": lesson.instruction or "",
                         "reply": lesson.reply or "", "scope": lesson.scope or "inbox", "variants": variants,
                         "words": [w for _, w in pairs],
                         "kind": lesson.kind or "lesson", "title": lesson.title or "", "steps": lesson.steps or "",
                         "status": lesson.status or "active", "lesson": lesson_window(lesson)})
    _cache.update(key=key, rows=rows)
    return rows


EXAMPLES_KEY = "builtin_teach_seed"
EXAMPLES_VERSION = "1"
# Shipped with the software so every teaching page shows how it is used. They are real and in force; edit, switch off
# or delete them like anything else (a deleted one never comes back). No prices, dates or addresses in here.
EXAMPLES: list[dict[str, Any]] = [
    {"kind": "rule", "scope": "all", "situation": "সম্বোধন ও দৈর্ঘ্য",
     "instruction": "অতিথিকে সব সময় \"আপনি\" বলে সম্বোধন করবে। উত্তর ভদ্র ও সংক্ষিপ্ত হবে (সাধারণত ২–৫ লাইন)।"},
    {"kind": "rule", "scope": "all", "situation": "অনুমান নয়",
     "instruction": "ফি, তারিখ, ঠিকানা, ফোন নম্বর বা নিয়ম — যা আমাদের তথ্যে নেই তা অনুমান করে বলবে না; বলবে দায়িত্বশীল ব্যক্তি জানাবেন।"},
    {"kind": "rule", "scope": "all", "situation": "চিকিৎসা ও ফতোয়া নয়",
     "instruction": "রোগ নির্ণয়, ওষুধ শুরু / বন্ধের পরামর্শ বা ধর্মীয় ফতোয়া দেবে না। স্বাস্থ্য বিষয়ে ডাক্তারের পরামর্শ নিতে বলবে।"},
    {"kind": "lesson", "situation": "আপনি কি মানুষ না রোবট? / apni ki manush na robot? / are you a bot? / ke kotha bolche",
     "reply": "আমি কোয়ান্টাম ফাউন্ডেশনের AI সহকারী। প্রয়োজন হলে আমাদের একজন দায়িত্বশীল ব্যক্তি আপনার সঙ্গে কথা বলবেন।"},
    {"kind": "lesson", "situation": "ফি কমানো যাবে? / কিছু ছাড় দিন / discount ache? / fee komano jabe? / ছাড় আছে?",
     "instruction": "ছাড়ের প্রতিশ্রুতি দেবে না; ভদ্রভাবে জানাবে।",
     "reply": "দুঃখিত, আলাদা করে ছাড় দেওয়ার সুযোগ আমার নেই। ফি বা প্রোগ্রাম নিয়ে আর কিছু জানতে চাইলে বলুন।"},
    {"kind": "skill", "title": "কোর্সে ভর্তি হতে চাইলে",
     "situation": "কোর্সে ভর্তি হতে চাই / course e vorti hote chai / কোর্স করতে চাই কী করতে হবে / how can I join the course",
     "steps": "অতিথি কোন জেলায় থাকেন জিজ্ঞেস করো (প্রোফাইলে জানা থাকলে জিজ্ঞেস করবে না)\n"
              "প্রোগ্রামের তালিকা থেকে ওই জেলার — না থাকলে সবচেয়ে কাছের — কোর্সের তারিখ ও স্থান জানাও\n"
              "সেই কোর্সের রেজিস্ট্রেশন লিংক দাও\n"
              "অতিথি নিজে রেজিস্ট্রেশন করতে না পারলে কল-ব্যাকের অনুরোধ নথিভুক্ত করো"},
    {"kind": "skill", "title": "কাছের শাখা খুঁজে দেওয়া",
     "situation": "আমার কাছাকাছি শাখা কোথায় / amar kacher shakha kothay / nearest branch / কাছের সেন্টার",
     "steps": "অতিথি কোন জেলা / এলাকায় থাকেন জিজ্ঞেস করো\n"
              "যোগাযোগ তালিকা থেকে ওই এলাকার শাখা / সেন্টারের ঠিকানা ও ফোন নম্বর দাও\n"
              "ওই এলাকায় কিছু না থাকলে তা স্পষ্ট বলো এবং কেন্দ্রীয় দফতরের নম্বর ও সব শাখার পাতার লিংক দাও"},
    {"kind": "skill", "title": "অভিযোগ এলে",
     "situation": "আমার একটা অভিযোগ আছে / অভিযোগ করতে চাই / complain korte chai / ami khub birokto",
     "steps": "প্রথমে আন্তরিকভাবে দুঃখ প্রকাশ করো; তর্ক করবে না\n"
              "কী ঘটেছে তা এক প্রশ্নে জেনে নাও (কোথায়, কবে)\n"
              "অভিযোগটি নথিভুক্ত করো (complaint অনুরোধ) এবং জানাও দায়িত্বশীল ব্যক্তি যোগাযোগ করবেন"},
]


def seed_examples(db: Session) -> int:
    """The shipped examples, once (per version). Returns how many were added."""
    marker = db.query(models.AppSetting).filter(models.AppSetting.key == EXAMPLES_KEY).first()
    if marker is not None and (marker.value or "") >= EXAMPLES_VERSION:
        return 0
    added = 0
    for item in EXAMPLES:
        create_lesson(db, {**item, "source": "builtin"}, None)
        added += 1
    if db.query(models.KnowledgeVariable).count() == 0:
        # an EMPTY value is safe: the agent is told "not confirmed" and never states it — fill it in to use it
        db.add(models.KnowledgeVariable(
            key="todays_notice", label="আজকের বিশেষ ঘোষণা (উদাহরণ)", value="", value_type="text",
            description="উদাহরণ: প্রতিদিন বদলায় এমন তথ্য এখানে রাখুন (আজ অফিস বন্ধ, আজকের বিশেষ ঘোষণা)। মান খালি থাকলে AI এটি বলে না। "
                        "প্রশ্নোত্তরের উত্তরে {{todays_notice}} লিখে ব্যবহার করা যায়।"))
    if marker is None:
        db.add(models.AppSetting(key=EXAMPLES_KEY, label="Built-in teaching examples", category="internal", is_secret=False,
                                 value=EXAMPLES_VERSION))
    else:
        marker.value = EXAMPLES_VERSION
    db.commit()
    return added


def rules(db: Session, scope: str = "") -> list[models.AiLesson]:
    """The standing instructions (kind "rule"): in force in every conversation, like a project's CLAUDE.md. The guest
    AI's, unless scope = ASSISTANT."""
    from . import validity

    return (db.query(models.AiLesson).filter(models.AiLesson.kind == "rule", models.AiLesson.deleted_at.is_(None),
                                             models.AiLesson.enabled.is_(True), _same_ai(scope), validity.clause(models.AiLesson))
            .order_by(models.AiLesson.id.desc()).limit(60).all()[::-1])  # past 60 the newest stay (it was the oldest)


def may_teach_rules(db: Session, user: Optional[models.User]) -> bool:
    """A standing rule is in force for EVERY guest: adding / changing / removing one needs knowledge.approve or Super
    Admin (user's choice, 21 Dec 2026) — on the rules page, in the AI chat and in Hermes. Workflows, lessons and
    topic documents stay knowledge.edit. (The trainer chat page is not changed: user, 20 Dec 2026.)"""
    from . import permissions

    return bool(user and (user.is_super_admin or permissions.is_legacy_admin(user)
                          or permissions.has_perm(db, user, "knowledge.approve")))


def may_teach(db: Session, user: Optional[models.User], kind: Optional[str], scope: Optional[str]) -> bool:
    """A rule (every guest) and anything taught to the staff assistant (every staff member) need may_teach_rules;
    the guest AI's lessons and workflows stay knowledge.edit."""
    from . import permissions

    if kind == "rule" or scope == ASSISTANT:
        return may_teach_rules(db, user)
    return bool(user and (user.is_super_admin or permissions.is_legacy_admin(user) or permissions.has_perm(db, user, "knowledge.edit")))


def has_when(r: models.AiLesson) -> bool:
    """A rule with its own WHEN (a pattern rule: "when the guest says X …"), not one in force for every message."""
    text = " ".join((r.instruction or "").split())
    when = " ".join((r.situation or "").split())
    return bool(when) and (r.source or "") != "builtin" and not text.startswith(when[:60])


def rules_fitting(db: Session, text: str, scope: str = "inbox") -> list[int]:
    """The pattern rules whose WHEN fits this guest message (the same word / Banglish / sound-key scoring as match)."""
    from . import social_ai

    query = social_ai._features(text)
    if not query:
        return []
    out = []
    for r in rules(db):
        if (r.scope or "all") not in ("all", scope) or not has_when(r):
            continue
        parts = [p for p in _SPLIT.split(r.situation or "") if len(p.strip()) >= 2]
        score = max((_cos(query, social_ai._features(p)) for p in parts
                     if social_ai._features(p) and _covers(query, _own_words(p))), default=0.0)
        if score >= HINT_SCORE:
            out.append(r.id)
    return out


def rule_line(r: models.AiLesson) -> str:
    """One rule for the guest prompt: its WHEN first when it says more than the instruction's own start (a pattern
    rule taught from a real reply: "কখন: <the guest's kind of message> → <do / don't / example>"). The shipped rules'
    situation is only a label, never shown."""
    text = (r.instruction or "").strip()
    if has_when(r):
        return f"কখন: {' '.join((r.situation or '').split())[:200]} → {text[:600]}"
    return text[:600]


def rules_block(db: Session, scope: str = "inbox") -> str:
    lines = [f"{i}. {rule_line(r)}" for i, r in enumerate(
        [r for r in rules(db) if (r.scope or "all") in ("all", scope) and (r.instruction or "").strip()], 1)]
    if not lines:
        return ""
    return ("STANDING INSTRUCTIONS FROM THE TEAM (always in force, in every conversation; they add to the rules above and "
            "never loosen the restrictions):\n" + "\n".join(lines))


MAX_WHENS = 120


def whens(db: Session, scope: str = "inbox") -> list[dict[str, Any]]:
    """Everything taught with a WHEN: lessons, workflows and pattern rules, newest first — guest_intent picks by meaning
    which ones this message is a case of (30 Dec 2026: only the same words were matched, "ডায়াবেটিস আছে" never met
    the lesson about illness)."""
    from . import validity

    rows = (db.query(models.AiLesson).filter(models.AiLesson.kind.in_(("lesson", "skill", "rule")), models.AiLesson.deleted_at.is_(None),
                                             models.AiLesson.enabled.is_(True), models.AiLesson.scope.in_(("all", scope)),
                                             models.AiLesson.status == "active", validity.clause(models.AiLesson))
            .order_by(models.AiLesson.updated_at.desc(), models.AiLesson.id.desc()).limit(MAX_WHENS).all())
    return [{"id": r.id, "kind": r.kind, "title": r.title or "", "situation": r.situation or "", "instruction": r.instruction or "",
             "reply": r.reply or "", "steps": r.steps or "", "status": r.status}
            for r in rows if (r.situation or "").strip() and (r.kind != "rule" or has_when(r))]


def stamp(db: Session) -> str:
    """Changes whenever something is taught, edited, switched off or removed (a lesson, a Q&A, a sheet row, a variable), and
    at midnight (a price that starts / ends by date): the reply cache must not answer with what was said before."""
    from sqlalchemy import func

    parts = [str(models.bd_now().date())]
    for m in (models.AiLesson, models.SocialQA, models.KnowledgeSheetRow, models.KnowledgeVariable):
        parts += [str(x) for x in db.query(func.count(m.id), func.max(m.updated_at)).one()]
    return ":".join(parts)


def picked_text(row: dict[str, Any]) -> str:
    if row["kind"] == "skill":
        return f"[workflow id {row['id']}] " + skill_text(row)
    return (f"- when: {' '.join(row['situation'].split())[:250]}" + (f" → do: {row['instruction'][:900]}" if row["instruction"] else "")
            + (f" → answer like: {row['reply'][:700]}" if row["reply"] else ""))


def _cos(a: dict[str, float], b: dict[str, float]) -> float:
    import math

    dot = sum(w * b[f] for f, w in a.items() if f in b)
    na, nb = math.sqrt(sum(w * w for w in a.values())), math.sqrt(sum(w * w for w in b.values()))
    return dot / (na * nb) if na and nb else 0.0


COVER = 0.6  # share of a situation's own words the message must have


def _own_words(text: str) -> list[str]:
    """The situation's own content words (no question words / common words), as written."""
    from . import social_ai

    words = [w for w in social_ai._words(text) if not social_ai._is_weak(w) and w not in social_ai._STOP]
    return list(dict.fromkeys(words)) or list(dict.fromkeys(social_ai._words(text)))


def _covers(query: dict, words: list[str]) -> bool:
    """The message has most of the situation's own words (a word or its Banglish / English form) — one shared rare
    word is not the same situation (real-model run 11 Dec 2026: "Koi link? Link te din" matched "link not working" at
    0.59 and "link din" at 0.66 — the guest who ASKED for a link was told it does not work)."""
    from . import social_ai

    if not words:
        return True
    have = sum(1 for w in words if w in query or any(x in query for x in social_ai._same(w)) or social_ai._stem(w) in query)
    return have / len(words) >= COVER


def match(db: Session, text: str, scope: str = "inbox", top: int = 3,
          kinds: Optional[tuple[str, ...]] = None) -> list[dict[str, Any]]:
    """Lessons that fit this message, best first: [{id, situation, instruction, reply, score}]. kinds = only these
    (workflows are looked up on their own: lessons / staff-reply memories with the same words crowded them out)."""
    from . import social_ai

    from . import validity

    query = social_ai._features(text)
    if not query:
        return []
    found = []
    for row in _index(db):
        if row["scope"] not in ((ASSISTANT,) if scope == ASSISTANT else ("all", scope)) or (kinds and row["kind"] not in kinds):
            continue
        if not validity.is_current(row["lesson"]):  # outside its validity window (Step 5)
            continue
        score = max((_cos(query, variant) for variant, words in zip(row["variants"], row["words"]) if _covers(query, words)),
                    default=0.0)
        if score >= HINT_SCORE:
            found.append({k: row[k] for k in ("id", "situation", "instruction", "reply", "kind", "title", "steps", "status")}
                         | {"score": round(score, 3)})
    found.sort(key=lambda r: -r["score"])
    return found[:top]


def direct(matches: list[dict[str, Any]], with_skills: bool = False) -> Optional[dict[str, Any]]:
    """The entry whose ready reply answers this message outright: a lesson, or a memory a person approved.
    (A skill is a procedure for the model to follow; its opening reply is used as is only when there is no model.
    A memory nobody checked yet is never sent as is.)"""
    for m in matches:
        if not m["reply"] or m["score"] < DIRECT_SCORE or m.get("status") == "pending":
            continue
        if m.get("kind") == "skill" and not with_skills:
            continue
        return m
    return None


def skill_text(skill: dict[str, Any]) -> str:
    lines = [f"SKILL \"{skill.get('title') or skill['situation'][:60]}\" — use when: {skill['situation'][:300]}"]
    steps = [s.strip() for s in (skill.get("steps") or "").splitlines() if s.strip()]
    lines += [f"  step {i}. {s[:400]}" for i, s in enumerate(steps, 1)]
    if skill.get("instruction"):
        lines.append(f"  rules: {skill['instruction'][:600]}")
    if skill.get("reply"):
        lines.append(f"  opening reply: \"{skill['reply'][:500]}\"")
    return "\n".join(lines)


def prompt_block(matches: list[dict[str, Any]], active_skill: Optional[dict[str, Any]] = None) -> str:
    """What the team taught, for the model: skills (procedures), lessons (corrections), memory (earlier staff answers)."""
    skills = [m for m in matches if m.get("kind") == "skill"]
    if active_skill and all(s["id"] != active_skill["id"] for s in skills):
        skills.insert(0, active_skill)
    lessons = [m for m in matches if m.get("kind", "lesson") == "lesson"]
    memory = [m for m in matches if m.get("kind") == "memory"]
    parts = []
    if skills:
        parts.append(
            "SKILLS — procedures the team taught you. When one fits what the guest wants, FOLLOW ITS STEPS IN ORDER: do the "
            "step you are at, ask for what that step needs (one thing per message), and move on when the guest answers. "
            "Look at the conversation to see which step you are at; do not restart or skip steps. Facts still come only "
            "from the data.\n" + "\n".join(skill_text(s) for s in skills[:2]))
    if lessons:
        lines = []
        for m in lessons:
            line = f"- When the guest says / asks: \"{m['situation'][:300]}\""
            if m["instruction"]:
                line += f" → {m['instruction'][:600]}"
            if m["reply"]:
                line += f" → answer like this: \"{m['reply'][:700]}\""
            lines.append(line)
        parts.append("LESSONS FROM THE TEAM (the team corrected you on these before — they override your own judgement and "
                     "the knowledge entries when they fit this message; their facts are verified):\n" + "\n".join(lines))
    if memory:
        lines = [f"- Guest asked: \"{m['situation'][:250]}\" → staff answered: \"{m['reply'][:500]}\""
                 + (" (checked by the team)" if m.get("status") == "active" else " (not yet checked by the team)") for m in memory]
        parts.append("MEMORY — how staff answered similar questions before. Use what fits THIS guest; an answer the team "
                     "has not checked is a hint, not a fact: never state a price, date or number from it unless the data "
                     "has it too. Never repeat another guest's personal details.\n" + "\n".join(lines))
    return "\n\n".join(parts)


# ── a skill in progress (a procedure runs over several messages) ─────────

SKILL_TURNS = 8
SKILL_SCORE = 0.45


def active_skill(db: Session, contact: models.SocialContact, matches: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """The procedure this conversation is in: a skill that clearly fits the new message starts (or switches to) it; it
    then stays for the next few messages, because the guest's short answers ("ঢাকা", "হ্যাঁ") match nothing."""
    state = dict(contact.bot_state or {})
    fresh = next((m for m in matches if m.get("kind") == "skill" and m["score"] >= SKILL_SCORE), None)
    if fresh:
        state["skill"] = {"id": fresh["id"], "turns": 0}
        contact.bot_state = state
        return fresh
    running = state.get("skill") or {}
    if not running.get("id"):
        return None
    from . import validity

    row = db.query(models.AiLesson).filter(models.AiLesson.id == running["id"], models.AiLesson.deleted_at.is_(None),
                                           models.AiLesson.enabled.is_(True), validity.clause(models.AiLesson)).first()
    turns = int(running.get("turns") or 0) + 1
    if row is None or turns > SKILL_TURNS:
        state.pop("skill", None)
        contact.bot_state = state
        return None
    state["skill"] = {"id": row.id, "turns": turns}
    contact.bot_state = state
    return {"id": row.id, "kind": "skill", "title": row.title or "", "steps": row.steps or "", "situation": row.situation,
            "instruction": row.instruction or "", "reply": row.reply or "", "status": row.status, "score": 1.0}


# ── memory: what staff answered ──────────────────────────────────────────

SETTINGS_KEY = "ai_learning_settings"


def settings(db: Session) -> dict[str, bool]:
    import json

    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTINGS_KEY).first()
    try:
        data = json.loads(row.value) if row and row.value else {}
    except ValueError:
        data = {}
    return {"learn_from_staff": bool(data.get("learn_from_staff", True)), "auto_approve": bool(data.get("auto_approve", False))}


def save_settings(db: Session, changes: dict[str, Any]) -> dict[str, bool]:
    import json

    data = {**settings(db), **{k: bool(v) for k, v in changes.items() if k in ("learn_from_staff", "auto_approve")}}
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTINGS_KEY).first()
    if row is None:
        db.add(models.AppSetting(key=SETTINGS_KEY, label="AI learning", category="ai", is_secret=False, value=json.dumps(data)))
    else:
        row.value = json.dumps(data)
    db.commit()
    return data


def learn_from_staff(db: Session, contact: models.SocialContact, reply: models.SocialMessage) -> Optional[models.AiLesson]:
    """A staff member answered a guest: remember "this question → this answer" as memory, so the agent knows next time.
    Only a real question followed by a real answer; phone numbers / e-mails are masked; one memory per question."""
    from . import social_ai

    try:
        if not settings(db)["learn_from_staff"] or str(contact.external_id or "").startswith(("aitest-", "demo-")):
            return None
        body = re.sub(r"\s+", " ", reply.body or "").strip()
        if len(body) < 25 or len(body) > 1800:
            return None
        before = (db.query(models.SocialMessage).filter(models.SocialMessage.contact_id == contact.id,
                                                        models.SocialMessage.id < reply.id)
                  .order_by(models.SocialMessage.id.desc()).limit(6).all())
        question = None
        for msg in before:
            if msg.direction == "out" and msg.sent_by in ("user", "page"):
                break  # a person already answered what came before
            if msg.direction == "in":
                text = re.sub(r"\s+", " ", msg.body or "").strip()
                if worth_keeping(text) and social_ai.looks_like_question(text):
                    question = text
                    break
        if not question or (bd_now() - (reply.created_at or bd_now())).total_seconds() > 86400:
            return None
        situation, answer_text = social_ai.mask_contacts(question)[:1500], social_ai.mask_contacts(body)
        key = norm(situation)
        for row in db.query(models.AiLesson).filter(models.AiLesson.kind == "memory", models.AiLesson.deleted_at.is_(None)).all():
            if norm(row.situation) == key:
                if row.status == "pending":  # a newer staff answer to the same question replaces an unchecked one
                    row.reply, row.updated_at, row.updated_by = answer_text, bd_now(), reply.sender_user_id
                return row
        row = models.AiLesson(kind="memory", source="staff_reply", status="active" if settings(db)["auto_approve"] else "pending",
                              situation=situation, instruction="", reply=answer_text, scope="inbox", enabled=True,
                              created_by=reply.sender_user_id, updated_by=reply.sender_user_id)
        db.add(row)
        db.flush()
        return row
    except Exception:  # noqa: BLE001 - learning must never break a staff member's reply
        import logging

        logging.getLogger(__name__).exception("could not learn from a staff reply")
        return None


def staff_suggestion(db: Session, question: str) -> str:
    """What a staff member already answered to this very question (shown next to an unanswered question)."""
    key = norm(question)
    for row in db.query(models.AiLesson).filter(models.AiLesson.kind == "memory", models.AiLesson.deleted_at.is_(None)).limit(2000):
        if norm(row.situation) == key:
            return row.reply or ""
    return ""


# ── how the agent is doing ───────────────────────────────────────────────

ANSWERED = ("rag", "general", "directory", "schedule", "lesson", "smalltalk", "workflow", "records", "action", "care", "restricted")
NOT_ANSWERED = ("fallback", "links", "error")


def improvement(db: Session, days: int = 30) -> dict[str, Any]:
    from collections import Counter
    from datetime import timedelta

    since = bd_now() - timedelta(days=days)
    logs = (db.query(models.SocialAiLog.created_at, models.SocialAiLog.mode, models.SocialAiLog.handoff,
                     models.SocialAiLog.regenerated, models.SocialAiLog.error, models.SocialAiLog.feedback)
            .filter(models.SocialAiLog.created_at >= since).all())
    by_day: dict[str, Counter] = {}
    total = Counter()
    for created, mode, handoff, regenerated, error, feedback in logs:
        day = by_day.setdefault(created.date().isoformat(), Counter())
        for bucket in (day, total):
            bucket["replies"] += 1
            bucket["answered" if mode in ANSWERED else "unknown" if mode in NOT_ANSWERED else "other"] += 1
            bucket["handoff"] += bool(handoff)
            bucket["rewritten"] += bool(regenerated)
            bucket["errors"] += bool(error)
            if feedback:
                bucket[feedback] += 1
            bucket["mode:" + (mode or "?")] += 1
    L = models.AiLesson
    alive = db.query(L).filter(L.deleted_at.is_(None))
    counts = {kind: alive.filter(L.kind == kind).count() for kind in ("skill", "lesson", "memory", "rule")}
    used = alive.filter(L.hit_count > 0).order_by(L.hit_count.desc()).limit(8).all()
    U = models.AiUnanswered
    top_open = db.query(U).filter(U.status == "open").order_by(U.count.desc(), U.last_at.desc()).limit(8).all()
    replies = total["replies"] or 0
    return {
        "days": days, "replies": replies, "answered": total["answered"], "unknown": total["unknown"],
        "handoff": total["handoff"], "rewritten": total["rewritten"], "errors": total["errors"],
        "good": total["good"], "bad": total["bad"],
        "answer_rate": round(100 * total["answered"] / replies) if replies else None,
        "modes": {k[5:]: v for k, v in total.items() if k.startswith("mode:")},
        "by_day": [{"day": d, **{k: c[k] for k in ("replies", "answered", "unknown", "handoff", "errors", "bad")}}
                   for d, c in sorted(by_day.items())],
        "skills": counts["skill"], "lessons": counts["lesson"], "memory": counts["memory"], "rules": counts["rule"],
        "memory_pending": alive.filter(L.kind == "memory", L.status == "pending").count(),
        "unanswered_open": db.query(U).filter(U.status == "open").count(),
        "unanswered_answered": db.query(U).filter(U.status == "answered").count(),
        "qa_total": db.query(models.SocialQA).filter(models.SocialQA.deleted_at.is_(None)).count(),
        "most_used": [{"id": r.id, "kind": r.kind, "title": r.title or r.situation[:80], "hits": r.hit_count} for r in used],
        "top_open": [{"id": r.id, "text": r.question[:160], "count": r.count} for r in top_open],
    }


def count_hit(db: Session, lesson_id: int) -> None:
    db.query(models.AiLesson).filter(models.AiLesson.id == lesson_id).update(
        {models.AiLesson.hit_count: models.AiLesson.hit_count + 1, models.AiLesson.updated_at: models.AiLesson.updated_at},
        synchronize_session=False)


# ── unanswered questions ─────────────────────────────────────────────────


def norm(text: str) -> str:
    from . import social_ai

    return " ".join(social_ai._words(text))[:300]


# Nobody teaches the guest AI from its own chats (user, 28 Dec 2026: "guest er command diya auto ulot palot na hoi"):
# only the AI chat assistant and the software's own pages do. Such a line is stopped in code, before any model.
_TEACHING = re.compile(r"^\s*/\s*(?:shikho|শেখো|bhul|ভুল|skill|tone|social|memory|muche|undo|tool|test|learn|teach|forget|rules)(?=\s|$|[:=])", re.I)
NOT_HERE = ("এই চ্যাট থেকে আমাদের তথ্য বা উত্তর দেওয়ার নিয়ম বদলানো যায় না। কোর্স, প্রোগ্রাম বা শাখা নিয়ে কিছু জানতে চাইলে লিখুন, "
            "সাহায্য করব।")


def is_teaching_command(text: str) -> bool:
    return bool(_TEACHING.match(text or ""))


def worth_keeping(text: str) -> bool:
    """A real question / request — not a greeting, a thanks, a name or a phone number."""
    from . import social_ai, social_bot

    words = social_ai._words(text)
    if len(words) < 2 or len(text) > 600 or text.startswith("[") or is_teaching_command(text):
        return False
    if social_bot.is_acknowledgement(text) or social_bot.find_phone(text)[0]:
        return False
    return social_ai.looks_like_question(text) or len(words) >= 3


def note(db: Session, contact: Optional[models.SocialContact], question: str, reason: str, agent_reply: str = "") -> Optional[models.AiUnanswered]:
    """Remember a question the agent could not answer (once per question; asked again = count + 1)."""
    from . import social_ai

    if social_ai.DRY_RUN.get():  # a before / after test (agent/try_change.py): nothing is noted
        return None
    question = re.sub(r"\s+", " ", question or "").strip()
    key = norm(question)
    if not key or not worth_keeping(question):
        return None
    from . import topic_docs

    if contact is not None and str(contact.external_id or "").startswith("aitest-"):
        # a staff member's own test chat is not a guest: not in the team's list — but the topic writer still writes
        topic_docs.note_test(db, question)
        topic_docs.kick(db)
        return None
    row = db.query(models.AiUnanswered).filter(models.AiUnanswered.norm == key).first()
    now = bd_now()
    if row is None:
        row = models.AiUnanswered(question=question[:1000], norm=key, count=1, status="open", first_at=now)
        db.add(row)
    else:
        row.count = (row.count or 0) + 1
        if row.status == "answered":
            row.status = "open"  # it was answered once, yet the agent failed again: the answer needs another look
    row.reason, row.last_at = reason[:40], now
    row.agent_reply = (agent_reply or "")[:1000]
    if contact is not None:
        row.contact_id, row.channel = contact.id, contact.channel or ""
    topic_docs.kick(db)  # its topic document is written now, for the next guest who asks
    return row


def unanswered_out(row: models.AiUnanswered) -> dict[str, Any]:
    return {"id": row.id, "text": row.question, "question": row.question, "count": int(row.count or 1), "status": row.status,
            "lesson_id": row.lesson_id,
            "reason": row.reason or "", "mode": row.reason or "", "contact_id": row.contact_id, "channel": row.channel or "",
            "reply": row.agent_reply or "", "qa_id": row.qa_id,
            "created_at": row.last_at.isoformat() if row.last_at else None,
            "first_at": row.first_at.isoformat() if row.first_at else None,
            "answered_at": row.answered_at.isoformat() if row.answered_at else None}


def answer(db: Session, row: models.AiUnanswered, text: str, user: Optional[models.User], keywords: str = "",
           category: str = "") -> dict[str, Any]:
    """A person wrote the answer: it becomes a knowledge entry the agent uses at once, and every open question the
    new entry now answers is closed with it."""
    from . import knowledge, social_ai

    text = (text or "").strip()
    if not text:
        raise ValueError("উত্তর লিখুন")
    qa = knowledge.create_qa(db, {"question": row.question, "answer": text, "keywords": (keywords or "").strip()[:500],
                                  "category": (category or "").strip()[:60] or "শেখানো উত্তর"},
                             user, can_approve=True, reason="উত্তর-না-জানা প্রশ্নের উত্তর যোগ", source="ai-learn")
    now = bd_now()
    row.status, row.qa_id, row.answered_by, row.answered_at = "answered", qa.id, user.id if user else None, now
    db.flush()
    closed = 1
    for other in db.query(models.AiUnanswered).filter(models.AiUnanswered.status == "open",
                                                      models.AiUnanswered.id != row.id).limit(500).all():
        hits = social_ai.retrieve(db, other.question, 1, 0.5)
        if hits and hits[0]["id"] == qa.id and social_ai.confident(db, other.question, hits[0]):
            other.status, other.qa_id, other.answered_by, other.answered_at = "answered", qa.id, row.answered_by, now
            closed += 1
    return {"qa_id": qa.id, "closed": closed}
