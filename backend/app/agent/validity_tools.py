"""The AI chat as teacher of TIME-BOUND data (Step 5, user 21 Dec 2026): validity windows and versions, on cards.

  set_validity  add / change / clear the window of one or more items (Q&A, sheet row, topic document, rule, workflow,
                lesson, variable) — also old items saved without a date. Same item, no new version, no text change;
                history row in knowledge_changes (action "window": old window → new window). A date already past
                warns: the AI stops using it at once.
  new_version   "ei price 30 January porjonto, tarpor 600": the old version ends the second before `from_date`, a
                NEW row starts on it (sheet row, Q&A, rule / workflow). Nothing is overwritten or deleted.
  expiring      what ends in the next N days, what has expired with no newer version ("এই তথ্যের মেয়াদ শেষ, নতুন
                মান দিন"), and undated items that look time-bound (a price, fee, offer, date) — to propose a window.
Every change waits for "হ্যাঁ, করুন" (widget_agent._execute "set_validity" / "new_version"), run as the person with
their permission checked again then.
"""
from __future__ import annotations

import re
from datetime import timedelta
from types import SimpleNamespace
from typing import Any, Optional

from sqlalchemy.orm import Session

from .. import models, validity

TYPES = {"qa": models.SocialQA, "row": models.KnowledgeSheetRow, "topic": models.KnowledgeSheetRow,
         "rule": models.AiLesson, "workflow": models.AiLesson, "lesson": models.AiLesson, "variable": models.KnowledgeVariable}
ENTITY = {models.SocialQA: "qa", models.KnowledgeSheetRow: "sheet_row", models.AiLesson: "lesson",
          models.KnowledgeVariable: "variable"}
TYPE_BN = {"qa": "প্রশ্নোত্তর", "row": "শিটের সারি", "topic": "টপিক ডকুমেন্ট", "rule": "নিয়ম", "workflow": "workflow",
           "lesson": "লেসন", "variable": "ভেরিয়েবল"}
MAX_ITEMS = 30
TIME_WORDS = re.compile(r"টাকা|৳|ফি\b|fee|price|দাম|মূল্য|ছাড়|discount|অফার|offer|এ মাসে|এই মাসে|এ বছর|এই বছর|"
                        r"জানুয়ারি|ফেব্রুয়ারি|মার্চ|এপ্রিল|জুন|জুলাই|আগস্ট|সেপ্টেম্বর|অক্টোবর|নভেম্বর|ডিসেম্বর|"
                        r"\b20\d\d\b|২০[০-৯][০-৯]", re.I)


class Refused(Exception):
    pass


def _get(db: Session, ref: dict[str, Any]) -> tuple[str, Any]:
    kind = str(ref.get("type") or "").strip().lower()
    model = TYPES.get(kind)
    if model is None or not str(ref.get("id") or "").isdigit():
        raise Refused('প্রতিটি item = {"type": qa|row|topic|rule|workflow|lesson|variable, "id"}')
    row = db.get(model, int(ref["id"]))
    if row is None or getattr(row, "deleted_at", None) is not None:
        raise Refused(f"{TYPE_BN[kind]} #{ref['id']} নেই")
    return kind, row


def title(kind: str, row: Any) -> str:
    if isinstance(row, models.SocialQA):
        return row.question[:120]
    if isinstance(row, models.KnowledgeSheetRow):
        data = row.data or {}
        return " · ".join(str(v) for v in list(data.values())[:3] if v)[:160]
    if isinstance(row, models.AiLesson):
        return (row.title or row.instruction or row.situation or "")[:160]
    if isinstance(row, models.KnowledgeVariable):
        from .. import knowledge

        return f"{row.label or row.key} = {knowledge.effective(row)[0]}"[:160]
    return ""


def _window(row: Any) -> str:
    return validity.window_bn(row).replace("কার্যকর: ", "") or "সবসময় (তারিখ নেই)"


def _need(db: Session, user: models.User, kinds: set[str]) -> None:
    from .. import ai_learning
    from . import widget_agent

    if not widget_agent._may(db, user, "knowledge.edit"):
        raise Refused(f"{widget_agent.NO_ACCESS} (knowledge.edit)")
    if "approved_qa" in kinds and not widget_agent._may(db, user, "knowledge.approve"):
        raise Refused(f"{widget_agent.NO_ACCESS} (knowledge.approve)")
    if "rule" in kinds and not ai_learning.may_teach_rules(db, user):
        raise Refused(f"{widget_agent.NO_ACCESS} (knowledge.approve)")


def _kind_of(kind: str, row: Any) -> str:
    """A lesson row named "lesson" may really be a rule: the rule permission follows the row, not the word. An approved
    static Q&A needs an approver, like every other change to it (knowledge.update_qa)."""
    if isinstance(row, models.SocialQA) and (row.data_class or "static") == "static" and (row.status or "active") == "active":
        return "approved_qa"
    return "rule" if isinstance(row, models.AiLesson) and row.kind == "rule" else kind


def _new_window(row: Any, start: Any, end: Any, clear: bool) -> tuple[Any, Any]:
    """The row's window after the change: a date that was not given keeps the row's own."""
    if clear:
        return None, None
    start, end = start or row.valid_from, end or row.valid_to
    try:
        validity.check_window(start, end)
    except ValueError as exc:
        raise Refused(f"#{row.id}: {exc}") from exc
    return start, end


def plan_window(db: Session, user: models.User, a: dict[str, Any]) -> dict[str, Any]:
    items = a.get("items") if isinstance(a.get("items"), list) else ([a] if a.get("id") else [])
    if not items:
        raise Refused('items = [{"type", "id"}] দিন')
    clear = bool(a.get("clear"))
    try:
        start = None if clear else validity.parse(a.get("valid_from"))
        end = None if clear else validity.parse(a.get("valid_to"), end_of_day=True)
    except ValueError as exc:
        raise Refused(str(exc)) from exc
    if not clear and not (start or end):
        raise Refused("valid_from / valid_to দিন (বা clear: true)")
    found = [_get(db, ref) for ref in items[:MAX_ITEMS]]
    _need(db, user, {_kind_of(k, r) for k, r in found})
    lines = []
    for k, r in found:
        new = SimpleNamespace(**dict(zip(("valid_from", "valid_to"), _new_window(r, start, end, clear))))
        lines.append(f"#{r.id} {TYPE_BN[k]}: {title(k, r)}\n   এখন: {_window(r)} → নতুন: {_window(new)}")
    preview = "\n".join(lines)
    if end and end < validity.now():
        preview += "\n\nসতর্কতা: এই তারিখ আগেই পার হয়ে গেছে — এটা এখনই মেয়াদোত্তীর্ণ হবে, AI আর ব্যবহার করবে না।"
    if start and start > validity.now():
        preview += f"\n\n{validity.day_bn(start)}-এর আগে AI এটি ব্যবহার করবে না (সেদিন নিজে থেকে চালু হবে)।"
    preview += "\n\nলেখা বদলায় না, নতুন সংস্করণও হয় না — শুধু সময়সীমা; ইতিহাসে থাকে।"
    head = "সময়সীমা মুছুন" if clear else "কার্যকর থাকার সময়সীমা"
    return {"title": f"{head}: {len(found)}টি", "preview": preview,
            "plan": {"items": [{"type": k, "id": r.id} for k, r in found],
                     "valid_from": start.isoformat() if start else None, "valid_to": end.isoformat() if end else None,
                     "clear": clear}}


def _history(db: Session, row: Any, action: str, before: dict, after: dict, user: models.User, reason: str) -> None:
    db.add(models.KnowledgeChange(entity=ENTITY[type(row)], entity_id=row.id, version=int(getattr(row, "version", 1) or 1),
                                  action=action, before=before, after=after, reason=reason[:500], source="ai-chat",
                                  user_id=user.id))


def _w(row: Any) -> dict[str, Optional[str]]:
    return {"valid_from": row.valid_from.isoformat() if row.valid_from else None,
            "valid_to": row.valid_to.isoformat() if row.valid_to else None}


def apply_window(db: Session, user: models.User, plan: dict[str, Any]) -> str:
    found = [_get(db, ref) for ref in plan.get("items") or []]
    _need(db, user, {_kind_of(k, r) for k, r in found})
    start = validity.parse(plan.get("valid_from")) if plan.get("valid_from") else None
    end = validity.parse(plan.get("valid_to")) if plan.get("valid_to") else None
    for _kind, row in found:
        before = _w(row)
        row.valid_from, row.valid_to = _new_window(row, start, end, bool(plan.get("clear")))
        if hasattr(row, "updated_at"):
            row.updated_at = models.bd_now()
        _history(db, row, "window", before, _w(row), user, "AI চ্যাট: সময়সীমা " + ("মুছে ফেলা" if plan.get("clear") else "বদল"))
    db.commit()
    return f"{len(found)}টির সময়সীমা {'মুছে ফেলা হলো' if plan.get('clear') else 'বসানো হলো'} (ইতিহাসে আছে)।"


def _old_end(row: Any, start: Any) -> Any:
    """When the old version ends: the second before the new one — never later than it already did (no revival)."""
    end = validity.previous_day_end(start)
    return min(end, row.valid_to) if row.valid_to else end


def plan_version(db: Session, user: models.User, a: dict[str, Any]) -> dict[str, Any]:
    kind, row = _get(db, a)
    if kind == "variable":
        raise Refused("ভেরিয়েবলের নতুন মান: change_ai_section দিয়ে next_value / next_value_from (এক কী-তে একটি সারি)")
    _need(db, user, {_kind_of(kind, row)})
    try:
        start = validity.parse(a.get("from_date"))
    except ValueError as exc:
        raise Refused(str(exc)) from exc
    if start is None:
        raise Refused("from_date দিন — নতুন মান কবে থেকে (যেমন 2027-02-01)")
    changes = a.get("changes") if isinstance(a.get("changes"), dict) else {}
    if not changes:
        raise Refused("changes দিন — নতুন সংস্করণে কী বদলাবে (যেমন {\"fee\": \"৬০০ টাকা\"})")
    allowed = _fields(db, kind, row)
    bad = [k for k in changes if k not in allowed]
    if bad:
        raise Refused(f"এই ঘরগুলো নেই: {', '.join(bad)} — আছে: {', '.join(allowed)}")
    old_end = _old_end(row, start)
    if row.valid_from and validity.previous_day_end(start) <= row.valid_from:
        raise Refused("নতুন সংস্করণ পুরোনোটির শুরুর পরে হতে হবে")
    old_text = title(kind, row)
    new_vals = "; ".join(f"{k}: {v}" for k, v in changes.items())
    preview = (f"পুরোনো সংস্করণ (#{row.id} {TYPE_BN[kind]}): {old_text}\n"
               f"   কার্যকর: {_window(row)} → {validity.day_bn(old_end)} পর্যন্ত\n\n"
               f"নতুন সংস্করণ: {new_vals}\n   কার্যকর: {validity.day_bn(start)} থেকে"
               + (f" {validity.day_bn(row.valid_to)} পর্যন্ত" if row.valid_to and row.valid_to > start else "")
               + "\n\nপুরোনোটি মোছা হয় না — ডেটাবেসে তার সময়সীমাসহ থাকে; কেউ আগের মান জানতে চাইলে তারিখসহ দেখানো যায়।")
    if start <= validity.now():
        preview += "\nনতুনটি আজই চালু হবে।"
    return {"title": f"নতুন সংস্করণ: {old_text}"[:200], "preview": preview,
            "plan": {"type": kind, "id": row.id, "changes": {k: str(v)[:2000] for k, v in changes.items()},
                     "from": start.isoformat()}}


def _fields(db: Session, kind: str, row: Any) -> list[str]:
    if isinstance(row, models.KnowledgeSheetRow):
        sheet = db.get(models.KnowledgeSheet, row.sheet_id)
        cols = (sheet.columns if sheet else None) or []
        return [c.get("key") for c in cols if isinstance(c, dict) and c.get("key")] or list((row.data or {}).keys())
    if isinstance(row, models.SocialQA):
        return ["question", "answer", "keywords"]
    return ["instruction", "reply", "steps", "situation", "title"]


def apply_version(db: Session, user: models.User, plan: dict[str, Any]) -> str:
    from .. import ai_learning, knowledge, knowledge_sheets

    kind, row = _get(db, plan)
    _need(db, user, {_kind_of(kind, row)})
    start = validity.parse(plan["from"])
    changes = dict(plan.get("changes") or {})
    old_before = _w(row)
    old_end, until = _old_end(row, start), row.valid_to
    if isinstance(row, models.KnowledgeSheetRow):
        sheet = db.get(models.KnowledgeSheet, row.sheet_id)
        new = knowledge_sheets.add_row(db, sheet, {**(row.data or {}), **changes}, user, "AI চ্যাট: নতুন সংস্করণ", "ui")
    elif isinstance(row, models.SocialQA):
        data = {"question": row.question, "answer": row.answer, "keywords": row.keywords or "", "category": row.category or "",
                "tags": row.tags, "data_class": row.data_class, "owner_id": row.owner_id, "status": row.status,
                "enabled": row.enabled, **changes}
        from . import widget_agent

        new = knowledge.create_qa(db, data, user, can_approve=widget_agent._may(db, user, "knowledge.approve"),
                                  reason="AI চ্যাট: নতুন সংস্করণ")
        new.visibility = row.visibility  # an internal answer stays internal
    else:
        data = {"kind": row.kind, "title": row.title, "situation": row.situation, "instruction": row.instruction,
                "steps": row.steps, "scope": row.scope, "reply": row.reply, "wrong_reply": row.wrong_reply,
                "status": row.status, "enabled": row.enabled, **changes}
        new = ai_learning.create_lesson(db, data, user, "AI চ্যাট: নতুন সংস্করণ")
    db.flush()
    row.valid_to = old_end
    new.valid_from, new.valid_to = start, (until if until and until > start else None)
    _history(db, row, "window", old_before, _w(row), user, f"AI চ্যাট: নতুন সংস্করণ #{new.id} {validity.day_bn(start)} থেকে")
    db.commit()
    return (f"নতুন সংস্করণ #{new.id} {validity.day_bn(start)} থেকে চালু; পুরোনো #{row.id} "
            f"{validity.day_bn(old_end)} পর্যন্ত (মোছা হয়নি)।"
            + ("" if getattr(new, "enabled", True) is not False and getattr(new, "status", "active") == "active"
               else " নতুনটি আগেরটির মতোই বন্ধ / অনুমোদন বাকি — চালু না করলে AI ব্যবহার করবে না।"))


def _same_key(row: Any) -> tuple:
    """What makes two rows versions of one thing: a sheet row's first column, a Q&A's question, a lesson's title."""
    if isinstance(row, models.KnowledgeSheetRow):
        data = row.data or {}
        first = next(iter(data.values()), "") if data else ""
        return ("row", row.sheet_id, " ".join(str(first).split()).lower())
    if isinstance(row, models.SocialQA):
        return ("qa", " ".join(row.question.split()).lower())
    return ("lesson", row.kind, " ".join((row.title or row.situation or "").split()).lower())


def expiring(db: Session, user: models.User, days: int = 7) -> dict[str, Any]:
    from . import widget_agent

    if not widget_agent._may(db, user, "knowledge.view"):
        raise Refused(f"{widget_agent.NO_ACCESS} (knowledge.view)")
    at, until = validity.now(), validity.now() + timedelta(days=max(1, min(int(days or 7), 60)))
    soon, expired, current_keys = [], [], set()
    for kind, model in (("row", models.KnowledgeSheetRow), ("qa", models.SocialQA), ("lesson", models.AiLesson)):
        live = db.query(model).filter(model.deleted_at.is_(None))
        for row in live.filter(validity.clause(model, at)).filter(model.valid_from.isnot(None) | model.valid_to.isnot(None)).limit(5000):
            current_keys.add(_same_key(row))
        for row in live.filter(model.valid_from.isnot(None), model.valid_from > at).limit(2000):
            current_keys.add(_same_key(row))  # a newer version entered in advance also counts
        for row in live.filter(model.valid_to.isnot(None), model.valid_to >= at, model.valid_to <= until).limit(50):
            soon.append({"type": kind, "id": row.id, "title": title(kind, row), "ends": validity.day_bn(row.valid_to)})
        for row in (live.filter(model.valid_to.isnot(None), model.valid_to < at)
                    .order_by(model.valid_to.desc()).limit(200)):
            expired.append((kind, row))
    # an undated live row with the same key also counts as a newer version
    expired_no_new = []
    for kind, row in expired:
        key = _same_key(row)
        if key in current_keys:
            continue
        same_undated = _undated_same(db, row, key)
        if same_undated:
            continue
        expired_no_new.append({"type": kind, "id": row.id, "title": title(kind, row), "ended": validity.day_bn(row.valid_to),
                               "note": "এই তথ্যের মেয়াদ শেষ, নতুন মান দিন"})
        if len(expired_no_new) >= 30:
            break
    return {"days": int(days or 7), "ending_soon": soon[:30], "expired_no_new": expired_no_new,
            "undated_suggestions": undated_time_bound(db),
            "how": "মেয়াদ বসাতে set_validity (কার্ড); নতুন মান new_version (কার্ড) — কখনো নিজে কিছু বদলাবে না"}


def _undated_same(db: Session, row: Any, key: tuple) -> bool:
    model = type(row)
    for other in (db.query(model).filter(model.deleted_at.is_(None), model.id != row.id, model.valid_from.is_(None),
                                         model.valid_to.is_(None))
                  .filter(*([model.sheet_id == row.sheet_id] if isinstance(row, models.KnowledgeSheetRow) else []))
                  .limit(3000)):
        if _same_key(other) == key:
            return True
    return False


def undated_time_bound(db: Session, limit: int = 10) -> list[dict[str, Any]]:
    """Undated items that hold a price / fee / offer / date: candidates for a window (the AI proposes, never sets)."""
    out = []
    rows = (db.query(models.KnowledgeSheetRow, models.KnowledgeSheet)
            .join(models.KnowledgeSheet, models.KnowledgeSheet.id == models.KnowledgeSheetRow.sheet_id)
            .filter(models.KnowledgeSheetRow.deleted_at.is_(None), models.KnowledgeSheetRow.valid_from.is_(None),
                    models.KnowledgeSheetRow.valid_to.is_(None), models.KnowledgeSheet.deleted_at.is_(None),
                    ~models.KnowledgeSheet.slug.like("qf_%"), models.KnowledgeSheet.slug != "programs")
            .order_by(models.KnowledgeSheetRow.id.desc()).limit(500).all())
    for row, sheet in rows:
        text = " ".join(str(v) for v in (row.data or {}).values())
        if TIME_WORDS.search(text):
            out.append({"type": "row", "id": row.id, "title": f"{sheet.name}: {title('row', row)}"})
        if len(out) >= limit:
            return out
    for qa in (db.query(models.SocialQA).filter(models.SocialQA.deleted_at.is_(None), models.SocialQA.valid_from.is_(None),
                                                models.SocialQA.valid_to.is_(None))
               .order_by(models.SocialQA.id.desc()).limit(500)):
        if TIME_WORDS.search(qa.answer or ""):
            out.append({"type": "qa", "id": qa.id, "title": qa.question[:120]})
        if len(out) >= limit:
            break
    return out


# ── variables (Step 5b): which stale ones guests needed; a fact repeated in many Q&A answers → one variable ──────
_FACT = re.compile(r"[০-৯0-9][০-৯0-9,.]*\s*(?:টাকা|৳|%|শতাংশ)|[০-৯0-9]{1,2}\s+(?:জানুয়ারি|ফেব্রুয়ারি|মার্চ|এপ্রিল|মে|জুন|"
                   r"জুলাই|আগস্ট|সেপ্টেম্বর|অক্টোবর|নভেম্বর|ডিসেম্বর)")


def variable_check(db: Session, user: models.User, days: int = 14) -> dict[str, Any]:
    from .. import knowledge, social_access
    from ..ai_lesson_usage import bn
    from . import widget_agent

    if not widget_agent._may(db, user, "knowledge.view"):
        raise Refused(f"{widget_agent.NO_ACCESS} (knowledge.view)")
    days = max(1, min(int(days or 14), 90))
    since = models.bd_now() - timedelta(days=days)
    # how many guests (in the person's own scope) met a variable that was not fresh
    contacts = db.query(models.SocialContact.id).filter(~models.SocialContact.external_id.like("aitest-%"))
    visible = social_access.visible_clause(db, user)
    if visible is not None:
        contacts = contacts.filter(visible)
    asked: dict[str, set[int]] = {}
    for contact_id, sources in (db.query(models.SocialAiLog.contact_id, models.SocialAiLog.sources)
                                .filter(models.SocialAiLog.created_at >= since, models.SocialAiLog.sources.isnot(None),
                                        models.SocialAiLog.contact_id.in_(contacts)).limit(20000)):
        for src in sources or []:
            if isinstance(src, dict) and src.get("type") == "variable" and src.get("state") not in (None, "fresh"):
                asked.setdefault(str(src.get("key")), set()).add(contact_id)
    stale = []
    for var in (db.query(models.KnowledgeVariable).filter(models.KnowledgeVariable.deleted_at.is_(None))
                .order_by(models.KnowledgeVariable.id).limit(2000)):
        state = knowledge.var_state(var)
        if state == "fresh":
            continue
        n = len(asked.get(var.key, ()))
        stale.append({"id": var.id, "key": var.key, "label": var.label or var.key, "state": state, "asked": n,
                      "note": f"এই ভেরিয়েবল পুরোনো ({state})" + (f", {bn(n)} জন অতিথি জিজ্ঞেস করেছে" if n else "")})
    stale.sort(key=lambda x: -x["asked"])
    # the same number / date written into many Q&A answers (and not a {{key}} yet)
    count: dict[str, list[int]] = {}
    for qa in (db.query(models.SocialQA).filter(models.SocialQA.deleted_at.is_(None), models.SocialQA.enabled.is_(True))
               .order_by(models.SocialQA.id.desc()).limit(5000)):
        for fact in set(" ".join(m.split()) for m in _FACT.findall(qa.answer or "")):
            count.setdefault(fact, []).append(qa.id)
    repeated = [{"fact": f, "answers": len(ids), "qa_ids": ids[:20],
                 "note": f"'{f}' {bn(len(ids))}টি উত্তরে হাতে লেখা — একটি ভেরিয়েবল বানিয়ে উত্তরে {{{{key}}}} দিলে এক জায়গায় বদলালেই সব বদলাবে"}
                for f, ids in sorted(count.items(), key=lambda x: -len(x[1])) if len(ids) >= 3][:10]
    return {"days": days, "stale": stale[:30], "repeated_facts": repeated,
            "how": "নতুন মান / তারিখ: change_ai_section (PATCH /api/knowledge/variables/{id} — value, বা next_value + "
                   "next_value_from, valid_to) — কার্ডে; নতুন ভেরিয়েবল + উত্তরে {{key}}: change_ai_section কার্ড"}
