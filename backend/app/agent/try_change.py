"""Before / after test of a teaching card on real guest questions (Step 4, user 21 Dec 2026: "AI chat dekhate pare na
change ta ki korbe").

A teaching card (widget_agent "teach_save": rule / workflow / topic document) can be tried before "হ্যাঁ, করুন":
  1. `make_card` — the questions (given, or up to 5 real guest messages from the person's OWN inbox scope that fit the
     change's WHEN; phones / e-mails masked) and the cost ("N প্রশ্ন × ২ বার ≈ … কল") on a card of its own (HermesRun
     "w_act", action "try_change"). Nothing runs before the person presses "পরীক্ষা চালান".
  2. `run_next` — ONE reply per request (the web proxy cuts a request at 75 s): question i WITHOUT the change, then
     WITH it, each through the trainer's own test path (ai_trainer._test_guest — the real guest agent on a private
     `aitest-` conversation), each on its own database connection whose transaction is ALWAYS rolled back:
       * the session joins that transaction "rollback_only" (its commit() commits nothing) and the connection refuses
         any COMMIT outright — the change, the test conversation, its messages, hit counts: all gone afterwards;
       * social_ai.DRY_RUN is on: no staff notification, no `ai_unanswered` / topic-writer note, no
         topic_docs.build_now (they would leave the transaction or cost extra model calls);
       * nothing is sent: the test conversation has no channel and the test path only stores messages.
  3. per question: old reply · new reply · what changed (the new rule / workflow reached the model? fallback → answer?)
     and a verdict better / same / changed / worse; the teaching card then shows the result (a "worse" warns before
     "হ্যাঁ, করুন").
Topic documents ("kb_save") are tried the same way; AI-section cards (change_ai_section) are NOT: their change runs
through the app's own endpoint in another session (ai_section_api.call), which a rollback cannot hold back.
"""
from __future__ import annotations

import json
from datetime import timedelta
from typing import Any, Optional

from sqlalchemy import event
from sqlalchemy.orm import Session

from .. import models
from ..models import bd_now

MAX_QUESTIONS = 5
CALLS_PER_REPLY = 3  # understand-first + answer + final check (more when the model looks things up)
TRY_TAG = "try-"
FAIL_MODES = ("fallback", "handoff", "error")
VERDICT_BN = {"better": "ভালো হয়েছে", "same": "একই", "changed": "বদলেছে", "worse": "খারাপ হয়েছে"}


class Refused(Exception):
    pass


def _bn(n: Any) -> str:
    from ..ai_lesson_usage import bn

    return bn(n)


def _teach_card(db: Session, user: models.User, card_id: Any) -> tuple[models.HermesRun, dict[str, Any]]:
    from . import widget_agent

    try:
        run = widget_agent._own(db, user, int(card_id))
    except (LookupError, TypeError, ValueError) as exc:
        raise Refused("এই কার্ডটি পাওয়া যায়নি (নিজের বানানো শেখানোর কার্ড দিন)") from exc
    meta = json.loads(run.question or "{}")
    if run.status != "pending":
        raise Refused("কার্ডটি আগেই সম্পন্ন / বাতিল হয়েছে — নতুন কার্ড দিন")
    if meta.get("action") != "teach_save":
        raise Refused("শুধু নিয়ম / workflow / টপিক ডকুমেন্টের কার্ড আগে পরীক্ষা করা যায় (AI সেকশনের অন্য কার্ড নয়)")
    return run, meta


def _check_may(db: Session, user: models.User, plan: dict[str, Any]) -> None:
    """The same permission the card's "হ্যাঁ, করুন" needs (a test shows what the person could do)."""
    from .. import ai_learning
    from . import widget_agent

    if not widget_agent.ai_may(db, user, "ai_chat.teach") or not widget_agent._may(db, user, "knowledge.edit"):
        raise Refused(widget_agent.NO_ACCESS)
    if (plan.get("data") or {}).get("kind") == "rule" and not ai_learning.may_teach_rules(db, user):
        raise Refused(f"{widget_agent.NO_ACCESS} (knowledge.approve)")


def _when_text(plan: dict[str, Any]) -> str:
    data = plan.get("data") or {}
    if plan.get("tool") == "kb_save":
        doc = plan.get("doc") or {}
        return f"{doc.get('title', '')} / {doc.get('keywords', '')}"
    return data.get("situation") or data.get("instruction") or data.get("title") or ""


def pick_questions(db: Session, user: models.User, plan: dict[str, Any]) -> list[str]:
    """Up to 5 real guest messages from the person's own inbox scope (last 30 days) that fit the change's WHEN; else
    recent questions the guest AI fell short on. Masked."""
    from .. import ai_learning, social_ai
    from . import inbox_brain, widget_agent

    if not widget_agent._may(db, user, "social.view"):
        raise Refused("ইনবক্স দেখার অনুমতি (social.view) নেই — পরীক্ষার প্রশ্নগুলো লিখে দিন (questions)")
    parts = [p for p in ai_learning._SPLIT.split(_when_text(plan)) if len(p.strip()) >= 2]
    variants = [f for f in (social_ai._features(p) for p in parts) if f]
    visible = inbox_brain._scoped(db, user).with_entities(models.SocialContact.id)
    rows = (db.query(models.SocialMessage.body)
            .filter(models.SocialMessage.direction == "in", models.SocialMessage.contact_id.in_(visible),
                    models.SocialMessage.created_at >= bd_now() - timedelta(days=30))
            .order_by(models.SocialMessage.id.desc()).limit(3000).all())
    scored, seen = [], set()
    for (body,) in rows:
        text = " ".join((body or "").split())[:300]
        key = text.lower()
        if len(text) < 4 or key in seen:
            continue
        seen.add(key)
        feats = social_ai._features(text)
        score = max((ai_learning._cos(feats, v) for v in variants), default=0.0) if feats else 0.0
        if score >= 0.25:
            scored.append((score, text))
    scored.sort(key=lambda x: -x[0])
    picked = [t for _, t in scored[:MAX_QUESTIONS]]
    if not picked:
        gaps = inbox_brain.inbox_gaps(db, user, {"days": 14}).get("fell_short") or []
        picked = [g["guest_asked"] for g in gaps if g.get("guest_asked")][:MAX_QUESTIONS]
    return [inbox_brain._mask(t)[:300] for t in picked]


def make_card(c: Any, card_id: Any, questions: Optional[list] = None) -> dict[str, Any]:
    """The test card (nothing runs yet): which card, the questions, the cost."""
    from . import inbox_brain, widget_agent

    run, meta = _teach_card(c.db, c.user, card_id)
    plan = meta.get("plan") or {}
    _check_may(c.db, c.user, plan)
    given = [inbox_brain._mask(" ".join(str(q).split()))[:300] for q in (questions or []) if str(q).strip()]
    qs = given[:MAX_QUESTIONS] or pick_questions(c.db, c.user, plan)
    if not qs:
        raise Refused("ইনবক্সে এই পরিবর্তনের সাথে মেলা কোনো প্রশ্ন পাওয়া যায়নি — পরীক্ষার ২-৩টি প্রশ্ন লিখে দিন")
    n = len(qs)
    preview = "\n".join([
        f"যে কার্ড পরীক্ষা হবে: {meta.get('title', '')}",
        "প্রশ্ন:", *[f"{i}. {q}" for i, q in enumerate(qs, 1)], "",
        f"{_bn(n)}টি প্রশ্ন × ২ বার (পরিবর্তন ছাড়া / সহ) ≈ {_bn(n * 2 * CALLS_PER_REPLY)}টি AI কল — আসল AI মডেল, খরচ হবে।",
        "কিছুই সেভ হবে না, কোনো অতিথিকে মেসেজ যাবে না।"
        + (" (একই বিষয়ের আগের নির্দেশ থাকলে পরীক্ষায় দুটোই চালু ধরা হয়।)" if meta.get("choices") else ""),
    ])
    return widget_agent._pending(c, "try_change", f"আগে পরীক্ষা: {meta.get('title', '')}"[:200], preview,
                                 {"card_id": run.id, "questions": qs, "results": []})


async def _one(user_id: str, plan: dict[str, Any], question: str, with_change: bool) -> dict[str, Any]:
    """One reply of the real guest agent on a connection whose transaction is ALWAYS rolled back."""
    from .. import ai_trainer, cpu_meter, social_ai
    from ..database import engine
    from . import inbox_brain

    conn = engine.connect()
    outer = conn.begin()

    def _refuse_commit(_conn: Any) -> None:  # belt and braces: nothing of a test may ever be committed
        raise RuntimeError("try_change never commits")

    event.listen(conn, "commit", _refuse_commit)
    sess = Session(bind=conn, join_transaction_mode="rollback_only", autoflush=False)
    token = social_ai.DRY_RUN.set(True)
    new_id = None
    try:
        with cpu_meter.track("ai", "try_change"):
            user = sess.get(models.User, user_id)
            if with_change:
                applied = inbox_brain.apply_teach(sess, user, {**plan, "choice": plan.get("choice") or "keep_both"}
                                                  if plan.get("choice_id") else plan)
                new_id = applied.get("id") or applied.get("row_id")
            res = await ai_trainer._test_guest(sess, user, question, True, tag=TRY_TAG)
    finally:
        social_ai.DRY_RUN.reset(token)
        try:
            sess.close()
        finally:
            if outer.is_active:
                outer.rollback()
            conn.close()
    taught = res.get("taught") or {}
    used = None
    if new_id is not None and plan.get("tool") != "kb_save":
        used = new_id in set(taught.get("rules_fit") or []) | set(taught.get("skills") or []) \
            or taught.get("skill_used") == new_id or new_id in set(taught.get("rules") or [])
    return {"reply": res.get("reply", ""), "mode": res.get("mode", ""), "how": res.get("how", ""),
            "to_staff": bool(res.get("handed_to_staff")), "no_data": bool(res.get("no_data")), "used_change": used,
            "error": res.get("error", "")}


def _failed(side: dict[str, Any]) -> bool:
    return (side.get("mode") in FAIL_MODES or bool(side.get("to_staff")) or bool(side.get("no_data"))
            or not side.get("reply"))


def verdict(old: dict[str, Any], new: dict[str, Any]) -> str:
    if _failed(old) and not _failed(new):
        return "better"
    if not _failed(old) and _failed(new):
        return "worse"
    if " ".join(old.get("reply", "").split()) == " ".join(new.get("reply", "").split()):
        return "same"
    return "changed"


def _what_changed(old: dict[str, Any], new: dict[str, Any]) -> str:
    bits = []
    if new.get("used_change") is True:
        bits.append("নতুন নিয়ম / workflow মডেলের কাছে পৌঁছেছে")
    elif new.get("used_change") is False:
        bits.append("নতুন নিয়ম / workflow এই প্রশ্নে মেলেনি")
    if _failed(old) and not _failed(new):
        bits.append("আগে স্টাফে / 'তথ্য নেই', এখন উত্তর")
    elif not _failed(old) and _failed(new):
        bits.append("আগে উত্তর ছিল, এখন স্টাফে / 'তথ্য নেই'")
    return "; ".join(bits) or "উত্তরের ধরন একই"


async def run_next(db: Session, user: models.User, try_id: int) -> dict[str, Any]:
    """Run the next reply of a test card (question i without, then with the change); the last one closes the card
    and writes the result onto the teaching card."""
    from . import widget_agent

    run = widget_agent._own(db, user, try_id)
    meta = json.loads(run.question or "{}")
    if meta.get("action") == "teach_test":  # /test: the score of what was taught
        from . import teach_chat

        return await teach_chat.run_next(db, user, try_id)
    if meta.get("action") != "try_change":
        raise ValueError("এটি পরীক্ষার কার্ড নয়")
    if run.status != "pending":
        return widget_agent.action_out(run)
    plan = meta.get("plan") or {}
    teach_run, teach_meta = _teach_card(db, user, plan.get("card_id"))
    teach_plan = teach_meta.get("plan") or {}
    try:
        _check_may(db, user, teach_plan)
    except Refused as exc:
        raise ValueError(str(exc)) from exc
    questions, results = plan.get("questions") or [], plan.get("results") or []
    done = sum(1 for r in results if "new" in r) * 2 + sum(1 for r in results if "new" not in r)
    if done < 2 * len(questions):
        i, with_change = done // 2, done % 2 == 1
        side = await _one(user.id, teach_plan, questions[i], with_change)
        if not with_change:
            results.append({"question": questions[i], "old": side})
        else:
            row = results[i]
            row["new"] = side
            row["verdict"] = verdict(row["old"], side)
            row["verdict_bn"] = VERDICT_BN[row["verdict"]]
            row["what_changed"] = _what_changed(row["old"], side)
        done += 1
    plan["results"] = results
    meta["plan"] = plan
    run = db.get(models.HermesRun, try_id)
    if done >= 2 * len(questions):
        verdicts = [r.get("verdict") for r in results]
        worse = verdicts.count("worse")
        summary = "; ".join(f"{VERDICT_BN[v]} {_bn(verdicts.count(v))}টি" for v in VERDICT_BN if verdicts.count(v))
        meta["result"] = f"পরীক্ষা শেষ — {summary}।" + (" সতর্কতা: কিছু প্রশ্নে খারাপ হয়েছে, নিশ্চিত করার আগে দেখুন।" if worse else "")
        run.status = "done"
        t_meta = json.loads(teach_run.question or "{}")
        t_meta["tested"] = {"summary": meta["result"], "worse": bool(worse), "verdicts": verdicts, "try_id": try_id}
        teach_run.question = json.dumps(t_meta, ensure_ascii=False, default=str)
    run.question = json.dumps(meta, ensure_ascii=False, default=str)
    db.commit()
    return widget_agent.action_out(run)
