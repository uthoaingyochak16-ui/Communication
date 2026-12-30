"""Claude connection per account (MCP over /api/mcp).

Each account with the `claude.connect` permission can create a personal
connection token in Settings → Claude AI. Claude (Desktop, through
`mcp-remote`) then works *as that account*: every tool below calls the same
code the web app uses, with that user, so Claude sees and changes exactly
what the account may see and change — nothing more. A connection can be
read-only. Every change Claude makes is written to the audit log with the
account, the tool and its input.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime
from typing import Any, Callable, Optional

from fastapi import HTTPException, Response
from sqlalchemy.orm import Session

from . import models, permissions, schemas, stages
from .models import bd_now

TOKEN_PREFIX = "qf_claude_"
PERMISSION = "claude.connect"


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


class UserContext:
    """An MCP call made by Claude on behalf of one account."""

    def __init__(self, connection: models.ClaudeConnection, user: models.User):
        self.connection = connection
        self.user = user
        self.can_write = bool(connection.can_write)


def authenticate(db: Session, raw: str) -> UserContext:
    conn = db.query(models.ClaudeConnection).filter(models.ClaudeConnection.token_hash == hash_token(raw)).first()
    if conn is None or conn.revoked_at is not None:
        raise HTTPException(status_code=401, detail="Claude connection বাতিল অথবা ভুল token", headers={"WWW-Authenticate": "Bearer"})
    user = db.get(models.User, conn.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="এই account আর সক্রিয় নেই", headers={"WWW-Authenticate": "Bearer"})
    if not permissions.has_perm(db, user, PERMISSION):
        raise HTTPException(status_code=403, detail="এই account-এর Claude connect করার অনুমতি নেই")
    conn.last_used_at = bd_now()
    conn.request_count = (conn.request_count or 0) + 1
    db.commit()
    return UserContext(conn, user)


# ── helpers ────────────────────────────────────────────────────────────────


def _need(db: Session, user: models.User, perm: str, message: str) -> None:
    if not (permissions.is_legacy_admin(user) or permissions.has_perm(db, user, perm)):
        raise HTTPException(status_code=403, detail=message)


def _dump(model) -> dict:
    return json.loads(model.model_dump_json()) if hasattr(model, "model_dump_json") else model


def _task_brief(t) -> dict:
    t = _dump(t)
    return {
        "id": t["id"],
        "guest": t.get("customer_name") or t.get("title"),
        "customer_id": t.get("customer_id"),
        "kind": t.get("task_kind"),
        "follow_up_of": t.get("followup_of") or None,
        "program": t.get("project_name"),
        "status": t.get("status"),
        "stage": t.get("stage") or None,
        "assigned_to": t.get("assignee_name"),
        "due_date": t.get("due_date"),
        "created_at": t.get("created_at"),
        "completed_at": t.get("completed_at"),
    }


def _date(value: str, field: str) -> datetime:
    text = str(value or "").strip()
    try:
        day = datetime.fromisoformat(text[:10])
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{field}: তারিখ YYYY-MM-DD আকারে দিন") from None
    return day.replace(hour=10, minute=0, second=0, microsecond=0)


def _communicator_id(db: Session, user: models.User, who: str) -> str:
    from .routers.tasks import _executive_workload

    who = str(who or "").strip()
    people = _executive_workload(db, user)
    exact = [p for p in people if p["user_id"] == who or p["name"].strip().lower() == who.lower()]
    partial = [p for p in people if who.lower() in p["name"].lower()]
    match = exact or partial
    if len(match) != 1:
        names = ", ".join(p["name"].strip() for p in (match or people)) or "কেউ নেই"
        raise HTTPException(status_code=400, detail=f"Communicator '{who}' ঠিকভাবে পাওয়া যায়নি। যাদের দেওয়া যায়: {names}")
    return match[0]["user_id"]


# ── read tools ─────────────────────────────────────────────────────────────


def t_whoami(db: Session, ctx: UserContext, **_: Any) -> dict:
    perms = sorted(permissions.get_effective_permissions(db, ctx.user))
    return {
        "name": ctx.user.name, "email": ctx.user.email, "can_make_changes": ctx.can_write,
        "permissions": perms, "connection": ctx.connection.name,
    }


def t_list_tasks(db: Session, ctx: UserContext, tab: str = "pending", q: str = "", limit: int = 30, **_: Any) -> dict:
    from .routers.tasks import _task_counts, list_tasks

    rows = list_tasks(
        response=Response(), project_id=None, status=None, tab=tab, q=q, date_from=None, date_to=None,
        created_by=None, sort="date:desc", limit=max(1, min(int(limit or 30), 100)), cursor=None, offset=0,
        db=db, current_user=ctx.user,
    )
    counts = _task_counts(db, ctx.user, None)
    return {"tab": tab, "counts": counts, "tasks": [_task_brief(t) for t in rows]}


def t_search_guests(db: Session, ctx: UserContext, q: str = "", limit: int = 20, **_: Any) -> dict:
    from .routers.guests import list_customers

    _need(db, ctx.user, "guests.view", "Guest Profile দেখার অনুমতি নেই")
    rows = list_customers(response=Response(), q=q, stage="", location="", date_from=None, date_to=None,
                          sort="updated:desc", limit=max(1, min(int(limit or 20), 100)), cursor=None, offset=0,
                          db=db, current_user=ctx.user)
    return {"guests": [
        {k: _dump(g).get(k) for k in ("id", "full_name", "mobile", "email", "stage", "location", "profession")}
        for g in rows
    ]}


def t_get_guest(db: Session, ctx: UserContext, customer_id: str = "", **_: Any) -> dict:
    from .routers.guests import get_customer_profile

    _need(db, ctx.user, "guests.view", "Guest Profile দেখার অনুমতি নেই")
    p = _dump(get_customer_profile(customer_id, db, ctx.user))
    g = p["guest"]
    return {
        "guest": {k: g.get(k) for k in ("id", "full_name", "mobile", "email", "age", "location", "profession",
                                         "father_name", "mother_name", "stage", "followup_active", "extra_data")},
        "next_followup": p["plan"],
        "open_tasks": [{k: t.get(k) for k in ("id", "type", "program", "due_date", "assignee_name", "pending_plan",
                                               "submitted_note", "can_complete")} for t in p["open_tasks"]],
        "history": [{k: e.get(k) for k in ("date", "type", "program", "stage", "notes", "call_seconds", "by",
                                            "next_followup_date", "next_followup_remarks", "drop_reason")}
                    for e in p["timeline"][:15]],
        "programs": [{k: x.get(k) for k in ("project_name", "applied_at", "attended", "source")} for x in p["programs"]],
    }


def t_list_communicators(db: Session, ctx: UserContext, **_: Any) -> dict:
    from .routers.tasks import _executive_workload

    _need(db, ctx.user, "tasks.assign", "Task assign করার অনুমতি নেই")
    return {"communicators": [
        {"id": w["user_id"], "name": w["name"].strip(), "pending": w["pending"],
         "daily_task_limit": w["daily_task_limit"]} for w in _executive_workload(db, ctx.user)
    ]}


def t_list_stages(db: Session, ctx: UserContext, **_: Any) -> dict:
    return {"stages": stages.get_stages(db), "drop_stage": stages.DROP_STAGE}


# ── change tools (write connections only) ──────────────────────────────────


def t_assign_task(db: Session, ctx: UserContext, task_id: int = 0, communicator: str = "", **_: Any) -> dict:
    from .routers.tasks import update_task

    target = _communicator_id(db, ctx.user, communicator)
    out = update_task(int(task_id), schemas.TaskUpdate(assigned_to=target), db, ctx.user)
    return {"ok": True, "task": _task_brief(out)}


def t_complete_task(db: Session, ctx: UserContext, task_id: int = 0, stage: str = "", remarks: str = "",
                    call_received: Optional[bool] = None, call_minutes: Optional[float] = None,
                    next_followup_date: str = "", next_followup_remarks: str = "", drop_reason: str = "",
                    **_: Any) -> dict:
    from .routers.tasks import update_task

    dropped = stage == stages.DROP_STAGE
    payload = schemas.TaskUpdate(
        status="completed",
        stage=stage,
        customer_problem=remarks or None,
        next_following_date=None if dropped or not next_followup_date else _date(next_followup_date, "next_followup_date"),
        followup_reason="" if dropped else next_followup_remarks,
        drop_reason=drop_reason if dropped else "",
        call_received=call_received,
        call_seconds=int(round(float(call_minutes) * 60)) if call_received and call_minutes else None,
    )
    out = update_task(int(task_id), payload, db, ctx.user)
    return {"ok": True, "task": _task_brief(out),
            "note": "Drop — follow-up বন্ধ" if dropped else f"পরের follow-up {next_followup_date} তারিখে task list-এ আসবে"}


def t_change_followup_date(db: Session, ctx: UserContext, task_id: int = 0, date: str = "", **_: Any) -> dict:
    from .routers.guests import change_followup_date

    task = db.get(models.Task, int(task_id))
    if task is None or not task.customer_id:
        raise HTTPException(status_code=404, detail="Follow-up task পাওয়া যায়নি")
    change_followup_date(task.customer_id, schemas.FollowupDateUpdate(task_id=task.id, date=_date(date, "date")), db, ctx.user)
    return {"ok": True, "task_id": task.id, "new_date": date[:10]}


def t_change_stage(db: Session, ctx: UserContext, customer_id: str = "", stage: str = "", **_: Any) -> dict:
    from .routers.guests import update_customer

    _need(db, ctx.user, "guests.manage", "Guest profile পরিবর্তনের অনুমতি নেই")
    if not stages.is_valid(db, stage):
        raise HTTPException(status_code=400, detail=f"Stage '{stage}' তালিকায় নেই: {', '.join(stages.get_stages(db))}")
    out = update_customer(customer_id, schemas.CustomerUpdate(stage=stage), db, ctx.user)
    return {"ok": True, "guest": out.full_name, "stage": out.stage}


_TAB = {"type": "string", "enum": ["pending", "unassigned", "followups", "completed", "data_entries", "all"],
        "description": "pending = আমার বাকি task, unassigned = New Leads, followups = আজ ও overdue follow-up"}

# name -> (changes data?, description, input schema, handler)
TOOLS: dict[str, tuple[bool, str, dict, Callable[..., dict]]] = {
    "whoami": (False, "কোন account দিয়ে Claude কাজ করছে, আর সেই account-এর অনুমতিগুলো।",
               {"type": "object", "properties": {}, "additionalProperties": False}, t_whoami),
    "list_tasks": (False, "Task list (web app-এর Tasks tab অনুযায়ী) ও প্রতিটি tab-এর সংখ্যা।",
                   {"type": "object", "properties": {"tab": _TAB, "q": {"type": "string", "description": "নাম / ফোন দিয়ে খোঁজা"},
                                                      "limit": {"type": "integer", "minimum": 1, "maximum": 100}},
                    "additionalProperties": False}, t_list_tasks),
    "search_guests": (False, "নাম, ফোন বা email দিয়ে guest খোঁজা।",
                      {"type": "object", "properties": {"q": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}},
                       "required": ["q"], "additionalProperties": False}, t_search_guests),
    "get_guest": (False, "একজন guest-এর profile: তথ্য, খোলা task, follow-up history, program।",
                  {"type": "object", "properties": {"customer_id": {"type": "string"}}, "required": ["customer_id"],
                   "additionalProperties": False}, t_get_guest),
    "list_communicators": (False, "যাদের task assign করা যায় (নাম, বাকি task, daily limit)।",
                           {"type": "object", "properties": {}, "additionalProperties": False}, t_list_communicators),
    "list_stages": (False, "Guest stage-এর তালিকা।",
                    {"type": "object", "properties": {}, "additionalProperties": False}, t_list_stages),
    "assign_task": (True, "একটি task একজন communicator-কে assign করা (নাম বা id)।",
                    {"type": "object", "properties": {"task_id": {"type": "integer"}, "communicator": {"type": "string"}},
                     "required": ["task_id", "communicator"], "additionalProperties": False}, t_assign_task),
    "complete_task": (True, "Task complete করা। Stage দিতেই হবে; Dropped না হলে next_followup_date (YYYY-MM-DD) ও "
                            "next_followup_remarks দিতে হবে; Dropped হলে drop_reason।",
                      {"type": "object", "properties": {
                          "task_id": {"type": "integer"}, "stage": {"type": "string"},
                          "remarks": {"type": "string", "description": "এই call-এ গেস্ট সম্পর্কে কী জানা গেল"},
                          "call_received": {"type": "boolean"}, "call_minutes": {"type": "number"},
                          "next_followup_date": {"type": "string", "description": "YYYY-MM-DD"},
                          "next_followup_remarks": {"type": "string"}, "drop_reason": {"type": "string"}},
                       "required": ["task_id", "stage"], "additionalProperties": False}, t_complete_task),
    "change_followup_date": (True, "একটি pending follow-up-এর তারিখ বদলানো।",
                             {"type": "object", "properties": {"task_id": {"type": "integer"}, "date": {"type": "string", "description": "YYYY-MM-DD"}},
                              "required": ["task_id", "date"], "additionalProperties": False}, t_change_followup_date),
    "change_stage": (True, "একজন guest-এর stage বদলানো।",
                     {"type": "object", "properties": {"customer_id": {"type": "string"}, "stage": {"type": "string"}},
                      "required": ["customer_id", "stage"], "additionalProperties": False}, t_change_stage),
}


# ── teaching the app's AIs from Claude (user, 28 Dec 2026) ───────────────────────────────────────────────────────
# The assistant's own tools, as this account: the same permissions, checks and history. A change is first a card
# (nothing happens); confirm_card runs it, so Claude shows the person what will change and asks before that.
AI_TOOLS = ("taught_list", "teach_assistant", "save_rule", "save_workflow", "kb_save", "add_tool", "taught_off", "undo_teaching",
            "inbox_gaps", "inbox_list", "inbox_thread", "kb_search", "ai_section_routes", "ai_section_read", "change_ai_section")
AI_CARDS = ("teach_save", "teach_chat", "teach_ai", "teach_off", "teach_undo", "tool_save", "tool_off", "ai_section")
_ASK = {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"], "additionalProperties": False}
_CARD = {"type": "object", "properties": {"card_id": {"type": "integer"}, "choice": {"type": "string", "enum": ["", "replace", "keep_both"]}},
         "required": ["card_id"], "additionalProperties": False}


def _teacher(db: Session, ctx: UserContext) -> None:
    from .agent import widget_agent

    if not widget_agent.ai_may(db, ctx.user, "ai_chat.teach"):
        raise HTTPException(status_code=403, detail=f"{widget_agent.NO_ACCESS} (ai_chat.teach)")


def t_ask_ai(assistant: bool) -> Callable[..., dict]:
    """A question to one of the app's AIs, to see how it answers now. Nothing is saved or sent; it costs model tokens."""
    def ask(db: Session, ctx: UserContext, question: str = "", **_: Any) -> dict:
        import asyncio

        from .agent import teach_chat, try_change

        _teacher(db, ctx)
        question = str(question).strip()[:1000]
        if not question:
            raise ValueError("question")
        work = teach_chat._ask_assistant(db, ctx.user, question) if assistant else try_change._one(ctx.user.id, {}, question, False)
        try:
            out = asyncio.run(asyncio.wait_for(work, timeout=60))
        except asyncio.TimeoutError:
            raise HTTPException(status_code=504, detail="AI সময়মতো উত্তর দেয়নি — আবার চেষ্টা করুন") from None
        return {"answer": out if assistant else out["reply"]}
    return ask


def t_decide(yes: bool) -> Callable[..., dict]:
    def decide(db: Session, ctx: UserContext, card_id: int = 0, choice: str = "", **_: Any) -> dict:
        from .agent import widget_agent

        _teacher(db, ctx)
        try:
            action = widget_agent.action_out(widget_agent._own(db, ctx.user, int(card_id)))["action"]
            if action not in AI_CARDS:  # a message, a lead … : the person confirms those in the app
                raise HTTPException(status_code=403, detail="এই কার্ড শুধু অ্যাপের AI চ্যাট থেকে নিশ্চিত করা যায়")
            run = widget_agent.confirm_action(db, ctx.user, int(card_id), choice) if yes else widget_agent.cancel_action(db, ctx.user, int(card_id))
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if yes and run.get("status") != "done":
            raise HTTPException(status_code=409, detail=str(run.get("result") or "করা যায়নি"))
        return {"card_id": card_id, "status": run.get("status"), "result": run.get("result") or ""}
    return decide


TOOLS.update({
    "ask_assistant": (False, "অ্যাপের সহকারীকে (স্টাফদের AI) একটি প্রশ্ন করে এখনকার উত্তর দেখা। কিছু সেভ হয় না; মডেলের খরচ হয়।", _ASK, t_ask_ai(True)),
    "ask_inbox_agent": (False, "Social Agent (অতিথির AI) একটি প্রশ্নে এখন কী উত্তর দেবে দেখা। কাউকে পাঠায় না; মডেলের খরচ হয়।", _ASK, t_ask_ai(False)),
    "confirm_card": (True, "একটি কার্ডের কাজ করা। আগে কার্ডের preview ব্যবহারকারীকে দেখাও; তিনি স্পষ্ট হ্যাঁ বললে তবেই। choices থাকলে তিনি যেটি বাছেন।",
                     _CARD, t_decide(True)),
    "cancel_card": (True, "একটি কার্ড বাতিল করা।", _CARD, t_decide(False)),
})


def _ai_tool(db: Session, ctx: UserContext, name: str, args: dict) -> tuple[dict, bool]:
    from .agent import widget_agent

    c = widget_agent.Ctx(db, ctx.user, {}, "")
    c.evidence = c.given = json.dumps(args, ensure_ascii=False)  # the person sees every word on the preview before the yes
    data = widget_agent.run_tool(c, name, args)
    cards = [b["run"] for b in c.blocks if b.get("type") == "agent_action"]
    if cards and not data.get("error"):
        data = {"status": "waiting", "note": "এখনো কিছু বদলায়নি। preview ব্যবহারকারীকে দেখাও; হ্যাঁ বললে confirm_card।",
                "cards": [{"card_id": r["id"], **{k: r[k] for k in ("title", "preview", "choices") if r.get(k)}} for r in cards]}
    return data, bool(data.get("error"))


def ai_tools(db: Session, ctx: UserContext) -> list[tuple[str, bool, str]]:
    """(name, makes a card?, how to call) — only what this account may use."""
    from .agent import widget_agent

    if not widget_agent.ai_may(db, ctx.user, "ai_chat.teach"):
        return []
    return [(n, widget_agent.TOOLS[n][1], widget_agent.TOOLS[n][3]) for n in AI_TOOLS
            if not widget_agent.tool_blocked(db, ctx.user, n) and (ctx.can_write or not widget_agent.TOOLS[n][1])]


def list_tools(ctx: UserContext, db: Session) -> list[dict]:
    extra = [{"name": n, "description": f"AI-কে শেখানো · {how}" + (" (কার্ড বানায়; confirm_card না করা পর্যন্ত কিছু বদলায় না)" if card else ""),
              "inputSchema": {"type": "object", "properties": {}, "additionalProperties": True}} for n, card, how in ai_tools(db, ctx)]
    return extra + [
        {"name": name, "description": desc + (" (পরিবর্তন করে)" if writes else ""), "inputSchema": schema}
        for name, (writes, desc, schema, _fn) in TOOLS.items()
        if ctx.can_write or not writes
    ]


def call_tool(db: Session, ctx: UserContext, name: str, args: dict) -> tuple[dict, bool]:
    """Run one tool as the account. Returns (data or error, is_error)."""
    if name in {n for n, _card, _how in ai_tools(db, ctx)}:
        return _ai_tool(db, ctx, name, args)
    tool = TOOLS.get(name)
    if tool is None or (tool[0] and not ctx.can_write):
        return {"error": f"Unknown tool: {name}"}, True
    writes, _desc, schema, fn = tool
    unknown = set(args) - set(schema.get("properties", {}))
    if unknown:
        return {"error": f"Unknown argument(s): {', '.join(sorted(unknown))}"}, True
    try:
        data, failed = fn(db, ctx, **args), False
    except HTTPException as exc:
        db.rollback()
        data, failed = {"error": exc.detail if isinstance(exc.detail, str) else json.dumps(exc.detail, ensure_ascii=False)}, True
    except (TypeError, ValueError) as exc:
        db.rollback()
        data, failed = {"error": f"ভুল input: {exc}"}, True
    if writes:  # who changed what, through Claude
        summary = data.get("error") if failed else json.dumps(data, ensure_ascii=False, default=str)
        db.add(models.AgentAuditLog(
            user_id=ctx.user.id, tool_name=f"claude:{name}",
            input_params={**args, "_connection": ctx.connection.name, "_ok": not failed},
            result_summary=str(summary)[:1000],
        ))
        db.commit()
    return data, failed
