"""/api/hermes — the Hermes agent page (Super Admin) and the service endpoints Hermes / its MCP server call.

Super Admin (JWT):  status, settings, mode (+ emergency), history, runs + feedback, tool calls, summary, report, analysis
Service (Bearer service token, from root .env.config QF_SERVICE_TOKEN):
    POST /api/hermes/llm/v1/chat/completions   the model, through this app's AI key list
    GET  /api/hermes/llm/v1/models
    POST /api/hermes/tools/{name}               read-only tools (hermes_agent.TOOLS)
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import hermes_agent as ha
from .. import models, schemas, social_access
from ..database import get_db
from ..permissions import get_current_user, require_perm, require_super_admin

router = APIRouter(prefix="/api/hermes", tags=["hermes-agent"])


def _service(db: Session, authorization: str) -> None:
    if not ha.service_token_ok(db, authorization or ""):
        raise HTTPException(status_code=401, detail="invalid service token")


# ── service endpoints (Hermes / mcp-server) ──

@router.post("/llm/v1/chat/completions")
async def llm_chat(request: Request, authorization: str = Header(default=""), db: Session = Depends(get_db)):
    _service(db, authorization)
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="JSON body required")
    if not isinstance(body, dict) or not isinstance(body.get("messages"), list):
        raise HTTPException(status_code=400, detail="messages required")
    status, data = await ha.proxy_chat(db, body)
    db.commit()
    if status == 200 and body.get("stream"):
        chunks = ha.as_stream(data)
        return StreamingResponse(iter(chunks), media_type="text/event-stream")
    return JSONResponse(data, status_code=status)


@router.get("/llm/v1/models")
def llm_models(authorization: str = Header(default=""), db: Session = Depends(get_db)):
    _service(db, authorization)
    ups = ha._upstreams(db)
    name = ha.load_config(db)["model"] or (ups[0]["model"] if ups else "")
    return {"object": "list", "data": [{"id": name or "main-app-model", "object": "model", "owned_by": "quantum-crm"}]}


@router.post("/tools/{name}")
async def tool(name: str, request: Request, authorization: str = Header(default=""), db: Session = Depends(get_db)):
    _service(db, authorization)
    try:
        args = await request.json()
    except ValueError:
        args = {}
    code, out = ha.run_tool(db, name, args if isinstance(args, dict) else {})
    return JSONResponse(out, status_code=code)


# ── Super Admin page ──

def _status(db: Session) -> dict[str, Any]:
    cfg = ha.load_config(db)
    usage = db.query(models.HermesUsageDaily).filter(models.HermesUsageDaily.day == ha._today()).first()
    ups = ha._upstreams(db)
    channels = db.query(models.SocialChannel).filter(models.SocialChannel.channel == "whatsapp",
                                                     models.SocialChannel.active.is_(True)).all()
    from .. import ai_keys
    from .agent import _resolved_config

    main_id = _resolved_config(db).get("key_id") or ""
    ms_ids = cfg["report"]["messenger"]["contact_ids"]
    ms_rows = db.query(models.SocialContact).filter(models.SocialContact.id.in_(ms_ids or [0])).all()
    pages = db.query(models.SocialChannel).filter(models.SocialChannel.channel == "messenger",
                                                  models.SocialChannel.active.is_(True)).all()
    return {
        "whatsapp_channels": [{"id": c.id, "name": c.display_name or c.external_id} for c in channels],
        # every key of AI মডেল ও API কী (never the key itself): Hermes uses the chosen one, the rest are backups
        "keys": [{k: v for k, v in ai_keys.public(x, main_id).items() if k in ("id", "name", "provider", "model", "enabled", "is_main")}
                 for x in ai_keys.load(db)],
        "key_id": cfg["key_id"],
        "messenger_contacts": [{"id": c.id, "name": c.profile_name or c.name or c.external_id} for c in ms_rows],
        "messenger_pages": [{"id": c.id, "name": c.display_name or c.external_id} for c in pages],
        "destinations": _destinations_out(db, cfg["report"]["destinations"]),
        "has_telegram_token": bool(ha.telegram_token(db)),
        "limits": cfg["limits"], "tokens_today": ha.tokens_today(db),
        "mode": cfg["mode"], "mode_label": ha.MODE_LABELS[cfg["mode"]], "modes": ha.MODE_LABELS,
        "hermes_url": cfg["hermes_url"], "timeout_seconds": cfg["timeout_seconds"], "model": cfg["model"],
        "main_model": ups[0]["model"] if ups else "", "main_provider": ups[0]["provider"] if ups else "",
        "main_key_ready": bool(ups), "backup_keys": max(0, len(ups) - 1),
        "has_api_key": bool(ha.api_key(db)), "has_service_token": ha.has_service_token(db),
        "report": cfg["report"], "default_template": ha.DEFAULT_TEMPLATE,
        "usage_today": {"calls": usage.calls, "failed": usage.failed, "input_tokens": usage.input_tokens,
                        "output_tokens": usage.output_tokens, "models": usage.models or {}} if usage else None,
        "tools": sorted(ha.TOOLS),
    }


def _destinations_out(db: Session, dests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The report's list for the page: names of Messenger recipients, whether a Telegram item has a bot (never the token)."""
    ids = {i for d in dests if d["platform"] == "messenger" for i in d["contact_ids"]}
    names = {c.id: c.profile_name or c.name or c.external_id
             for c in db.query(models.SocialContact).filter(models.SocialContact.id.in_(ids or [0]))}
    out = []
    for d in dests:
        item = dict(d)
        if d["platform"] == "messenger":
            item["contacts"] = [{"id": i, "name": names.get(i, f"#{i}")} for i in d["contact_ids"]]
        if d["platform"] == "telegram":
            item["has_bot"] = bool(ha.dest_token(db, d))
        out.append(item)
    return out


async def _test_destination(db: Session, d: dict[str, Any]) -> dict[str, Any]:
    """Today's numbers to the FIRST recipient of one list item only (no analysis line)."""
    from .. import email_outbox

    data = ha.report_data(db)
    if d["platform"] == "email":
        if not d["to"]:
            raise HTTPException(status_code=400, detail="আগে ইমেইল দিন")
        cfg = ha.load_config(db)["report"]
        oid = email_outbox.enqueue(db, None, d["to"][0], f"দৈনিক রিপোর্ট (পরীক্ষা) — {data['date']}",
                                   ha.render_report(cfg["template"], data, "পরীক্ষা"), None)
        db.commit()
        try:
            email_outbox.kick(oid)
        except Exception:  # noqa: BLE001 - the outbox job retries every minute
            pass
        return {"ok": True, "to": d["to"][0]}
    ready = {"whatsapp": d.get("channel_id") and d.get("numbers") and d.get("template"),
             "messenger": d.get("contact_ids"), "telegram": d.get("chat_ids") and ha.dest_token(db, d)}[d["platform"]]
    if not ready:
        need = {"whatsapp": "WhatsApp channel, নম্বর ও template", "messenger": "Messenger প্রাপক",
                "telegram": "Telegram bot token ও chat ID"}[d["platform"]]
        raise HTTPException(status_code=400, detail=f"আগে {need} দিন")
    problem, to = await ha.send_to_destination(db, d, data, "পরীক্ষা", ha.report_text(data, "পরীক্ষা"), only_first=True)
    if problem:
        raise HTTPException(status_code=502, detail=problem)
    first = {"whatsapp": (d.get("numbers") or [""])[0], "messenger": (d.get("contacts") or [{}])[0].get("name", ""),
             "telegram": (d.get("chat_ids") or [""])[0]}[d["platform"]]
    return {"ok": True, "to": first or (to[0] if to else "")}


def _first_dest(db: Session, platform: str) -> Optional[dict[str, Any]]:
    return next((d for d in ha.load_config(db)["report"]["destinations"] if d["platform"] == platform), None)


@router.post("/report/destinations/{dest_id}/test")
async def destination_test(dest_id: str, db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    d = next((x for x in ha.load_config(db)["report"]["destinations"] if x["id"] == dest_id), None)
    if d is None:
        raise HTTPException(status_code=404, detail="তালিকায় নেই — আগে সংরক্ষণ করুন")
    return await _test_destination(db, d)


class ChatChangeIn(BaseModel):
    add: str = ""
    remove: str = ""


@router.post("/report/destinations/{dest_id}/chats")
def destination_chats(dest_id: str, payload: ChatChangeIn, db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    """Add a chat id from the inbox / take one out (the bot's own id is dropped on the way)."""
    try:
        ha.change_chats(db, dest_id, payload.add, payload.remove)
    except LookupError:
        raise HTTPException(status_code=404, detail="তালিকায় নেই")
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    db.commit()
    return _status(db)


@router.get("/report/destinations/{dest_id}/inbox")
async def destination_inbox(dest_id: str, db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    """Messages that came IN from one report place (did my message reach the bot / Page?)."""
    d = next((x for x in ha.load_config(db)["report"]["destinations"] if x["id"] == dest_id), None)
    if d is None:
        raise HTTPException(status_code=404, detail="তালিকায় নেই — আগে সংরক্ষণ করুন")
    return await ha.destination_inbox(db, d)


# ── the "Hermes" profile in the internal chat (সব চ্যাট → Hermes) ──

def _chat_user(db: Session, user: models.User) -> models.User:
    from .. import hermes_commands as hc

    if not hc.chat_allowed(db, user):
        raise HTTPException(status_code=403, detail="Hermes-এর সাথে চ্যাটের অনুমতি নেই (AI ডেটা বিশ্লেষণ)")
    return user


class BriefSettingsIn(BaseModel):
    enabled: Optional[bool] = None
    time: Optional[str] = None
    waiting_hours: Optional[int] = None


@router.get("/brief/settings")
def brief_settings(db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    """Hermes সকালের সারাংশ: on / off, time (BD), how long a guest waits before counting as "waiting"."""
    from .. import hermes_assist

    return hermes_assist.load_settings(db)


@router.put("/brief/settings")
def save_brief_settings(payload: BriefSettingsIn, db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    from .. import hermes_assist

    try:
        return hermes_assist.save_settings(db, payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/brief/me")
def my_brief(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Today's brief of the person asking (a preview; nothing is sent)."""
    from .. import hermes_assist

    data = hermes_assist.brief_data(db, user)
    return {"text": hermes_assist.brief_text(user, data), "has_news": hermes_assist.has_news(data)}


@router.get("/chat/access")
def chat_access(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Whether this person sees the Hermes profile in the internal chat (no error either way)."""
    from .. import hermes_commands as hc

    allowed = hc.chat_allowed(db, user)
    return {"allowed": allowed, "commands": hc.chat_commands(user, db) if allowed else []}


@router.get("/chat")
def chat_history(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    from .. import hermes_commands as hc

    _chat_user(db, user)
    return {"messages": hc.chat_history(db, user), "commands": hc.chat_commands(user, db)}


class ChatIn(BaseModel):
    text: str


@router.post("/chat")
async def chat_send(payload: ChatIn, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    from .. import hermes_commands as hc

    _chat_user(db, user)
    if not (payload.text or "").strip():
        raise HTTPException(status_code=400, detail="কিছু লিখুন")
    return await hc.chat_send(db, user, payload.text)


@router.post("/chat/skill/{run_id}/confirm")
def chat_skill_confirm(run_id: int, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """A /followup /done /remind preview: "হ্যাঁ" — saved once, through the app's own rules (staff_skills.py)."""
    from .. import hermes_commands as hc, staff_skills

    _chat_user(db, user)
    try:
        return hc.chat_row(staff_skills.confirm(db, user, run_id))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/chat/skill/{run_id}/cancel")
def chat_skill_cancel(run_id: int, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    from .. import hermes_commands as hc, staff_skills

    _chat_user(db, user)
    try:
        return hc.chat_row(staff_skills.cancel(db, user, run_id))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/chat/model")
def chat_model(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Hermes's model (key + model) for the chat's model chip; only Super Admin may change it (PUT /settings)."""
    _chat_user(db, user)
    cfg = ha.load_config(db)
    ups = ha._upstreams(db)
    return {"key_id": cfg["key_id"], "model": cfg["model"] or (ups[0]["model"] if ups else ""),
            "can_change": bool(user.is_super_admin)}


def _send_guard(db: Session, user: models.User, platform: str) -> None:
    """External send is group-scoped except Telegram, which stays Super Admin-only."""
    from .. import hermes_commands as hc
    from ..permissions import has_perm

    if platform not in hc.SEND_PLATFORMS:
        raise HTTPException(status_code=400, detail="প্ল্যাটফর্ম ঠিক নেই")
    _chat_user(db, user)
    if platform == "team":
        if not (user.is_super_admin or has_perm(db, user, "chat.use")):
            raise HTTPException(status_code=403, detail="অভ্যন্তরীণ চ্যাটের অনুমতি নেই (chat.use)")
    elif not hc.may_send_external(db, user, platform):
        detail = ("Telegram পাঠানোর অনুমতি শুধু Super Admin-এর আছে" if platform == "telegram"
                  else "বাইরের মেসেজ পাঠানোর অনুমতি নেই (hermes.send_external)")
        raise HTTPException(status_code=403, detail=detail)


def _run_platform(db: Session, run_id: int) -> str:
    import json as _json

    run = db.get(models.HermesRun, run_id)
    if run is None or run.kind != "send":
        raise HTTPException(status_code=404, detail="এই প্রিভিউ পাওয়া যায়নি")
    try:
        return str(_json.loads(run.question or "{}").get("platform") or "")
    except ValueError:
        return ""


@router.get("/chat/recipients")
def chat_recipients(platform: str, q: str = "", db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Who can be picked to send to: Telegram chats of the report bots, Messenger / WhatsApp conversations, guests'
    e-mails (Super Admin) — or, for "team", staff and groups of the internal chat."""
    from .. import hermes_commands as hc

    _send_guard(db, user, platform)
    return hc.recipients(db, user, platform, q)


class SendPreviewIn(BaseModel):
    platform: str
    account: str = ""
    to: list[str] = Field(default_factory=list)
    text: str = ""
    subject: str = ""
    attachments: list[schemas.ChatAttachment] = Field(default_factory=list, max_length=30)


@router.post("/chat/send/preview")
def chat_send_preview(payload: SendPreviewIn, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Step 1 — nothing is sent: who / where / what, kept as a pending row in the chat."""
    from .. import hermes_commands as hc

    _send_guard(db, user, payload.platform)
    try:
        return hc.send_preview(db, user, payload.platform, payload.account, payload.to, payload.text,
                               payload.subject, payload.attachments)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


class SendConfirmIn(BaseModel):
    text: Optional[str] = None


@router.post("/chat/send/{run_id}/confirm")
async def chat_send_confirm(run_id: int, payload: SendConfirmIn, db: Session = Depends(get_db),
                            user: models.User = Depends(get_current_user)):
    """Step 2 — "পাঠান": sends the stored preview once (each recipient checked again)."""
    from .. import hermes_commands as hc

    _send_guard(db, user, _run_platform(db, run_id))
    try:
        return await hc.send_confirm(db, user, run_id, payload.text)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/chat/send/{run_id}/cancel")
def chat_send_cancel(run_id: int, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    from .. import hermes_commands as hc

    _send_guard(db, user, _run_platform(db, run_id))
    try:
        return hc.send_cancel(db, user, run_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/status")
def status(db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    return _status(db)


class SettingsIn(BaseModel):
    hermes_url: Optional[str] = None
    timeout_seconds: Optional[int] = None
    model: Optional[str] = None
    api_key: Optional[str] = None  # "" leaves the stored key; a value replaces it
    key_id: Optional[str] = None  # which AI key list entry Hermes uses ("" = the main key)
    telegram_token: Optional[str] = None  # the report bot's token: "" leaves it, a value replaces it
    report: Optional[dict[str, Any]] = None
    limits: Optional[dict[str, Any]] = None


@router.put("/settings")
def save(payload: SettingsIn, db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    changes = payload.model_dump(exclude_none=True)
    key = changes.pop("api_key", None)
    tg_token = changes.pop("telegram_token", None)
    try:
        if tg_token:
            ha.set_telegram_token(db, tg_token)
            db.flush()
        ha.save_settings(db, changes)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    if key:
        ha.set_api_key(db, key)
    db.commit()
    return _status(db)


class ModeIn(BaseModel):
    mode: str
    reason: str = ""


@router.post("/mode")
def change_mode(payload: ModeIn, db: Session = Depends(get_db), user: models.User = Depends(require_super_admin)):
    try:
        ha.set_mode(db, payload.mode, user, payload.reason)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    db.commit()
    return _status(db)


class EmergencyIn(BaseModel):
    reason: str = ""


@router.post("/emergency")
def emergency(payload: EmergencyIn, db: Session = Depends(get_db), user: models.User = Depends(require_super_admin)):
    """জরুরি: পুরনো agent-এ ফিরুন — one click, effective for the very next guest message."""
    ha.set_mode(db, "legacy", user, payload.reason or "জরুরি বোতাম", emergency=True)
    db.commit()
    return _status(db)


@router.get("/mode-history")
def mode_history(db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    rows = db.query(models.HermesModeChange).order_by(models.HermesModeChange.id.desc()).limit(100).all()
    names = dict(db.query(models.User.id, models.User.name).filter(models.User.id.in_({r.changed_by for r in rows if r.changed_by})).all())
    return [{"id": r.id, "old": r.old_mode, "new": r.new_mode, "reason": r.reason, "emergency": r.emergency,
             "by": names.get(r.changed_by, ""), "at": r.created_at.isoformat() if r.created_at else None} for r in rows]


@router.post("/service-token")
def service_token(db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    """A new token for root .env.config (QF_SERVICE_TOKEN). Shown once; the old one stops working."""
    token = ha.new_service_token(db)
    db.commit()
    return {"token": token}


@router.get("/runs")
def runs(kind: str = "", status: str = "", limit: int = 50, db: Session = Depends(get_db),
         _: models.User = Depends(require_super_admin)):
    q = db.query(models.HermesRun)
    if kind:
        q = q.filter(models.HermesRun.kind == kind)
    if status:
        q = q.filter(models.HermesRun.status == status)
    rows = q.order_by(models.HermesRun.id.desc()).limit(max(1, min(200, limit))).all()
    return [{"id": r.id, "kind": r.kind, "status": r.status, "contact_id": r.contact_id, "question": r.question,
             "reply": r.reply, "error": r.error, "latency_ms": r.latency_ms, "feedback": r.feedback,
             "feedback_note": r.feedback_note, "at": r.created_at.isoformat() if r.created_at else None} for r in rows]


class FeedbackIn(BaseModel):
    good: bool
    note: str = ""


@router.post("/runs/{run_id}/feedback")
def run_feedback(run_id: int, payload: FeedbackIn, db: Session = Depends(get_db), user: models.User = Depends(require_super_admin)):
    run = db.get(models.HermesRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="not found")
    ha.feedback(db, run, payload.good, payload.note, user)
    db.commit()
    return {"ok": True, "feedback": run.feedback}


@router.get("/tool-calls")
def tool_calls(limit: int = 100, db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    rows = db.query(models.HermesToolCall).order_by(models.HermesToolCall.id.desc()).limit(max(1, min(500, limit))).all()
    return [{"id": r.id, "tool": r.tool, "actor": r.actor, "args": r.args, "status": r.status, "detail": r.detail,
             "rows": r.rows, "ms": r.ms, "at": r.created_at.isoformat() if r.created_at else None} for r in rows]


@router.get("/summary")
def week_summary(days: int = 7, db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    return ha.summary(db, max(1, min(90, days)))


@router.get("/report/preview")
def report_preview(db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    cfg = ha.load_config(db)["report"]
    data = ha.report_data(db)
    return {"data": data, "html": ha.render_report(cfg["template"], data, "(পাঠানোর সময় Hermes এখানে ২–৩ লাইন লিখবে)")}


@router.post("/report/send-today")
async def report_send_today(db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    """Send today's report now (once per day — a second press is refused by the date key)."""
    result = await ha.run_daily_report(force_day=ha._today())
    return {"result": result}


@router.get("/reports")
def reports(db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    rows = db.query(models.HermesReport).order_by(models.HermesReport.id.desc()).limit(60).all()
    return [{"day": r.day, "status": r.status, "recipients": r.recipients or [], "error": r.error,
             "at": r.created_at.isoformat() if r.created_at else None} for r in rows]


class AskIn(BaseModel):
    question: str


@router.post("/analysis")
async def ask_analysis(payload: AskIn, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    """Super Admin or the permission ai_analysis.use; the lists stay inside this person's own scope (tools)."""
    import time

    if not ha.may_analyse(db, user):
        raise HTTPException(status_code=403, detail="এই কাজের অনুমতি নেই (AI ডেটা বিশ্লেষণ)")
    question = (payload.question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="প্রশ্ন লিখুন")
    started = time.monotonic()
    run = models.HermesRun(kind="analysis", question=question[:2000], asked_by=user.id)
    try:
        run.reply, run.status = await ha.analysis(db, user, question), "ok"
    except Exception as exc:  # noqa: BLE001
        run.status, run.error = "error", f"{type(exc).__name__}: {exc}"[:500]
    run.latency_ms = int((time.monotonic() - started) * 1000)
    db.add(run)
    db.commit()
    if run.status != "ok":
        raise HTTPException(status_code=502, detail="Hermes উত্তর দেয়নি: " + run.error)
    return {"answer": run.reply, "latency_ms": run.latency_ms}


class TestIn(BaseModel):
    text: str


@router.post("/test-guest")
async def test_guest(payload: TestIn, db: Session = Depends(get_db), user: models.User = Depends(require_super_admin)):
    """Ask Hermes as a guest would, on a private test contact (aitest-hermes-<user>) — nothing is sent anywhere."""
    import time

    ext = f"aitest-hermes-{user.id}"
    contact = db.query(models.SocialContact).filter(models.SocialContact.external_id == ext).first()
    if contact is None:
        contact = models.SocialContact(channel="messenger", external_id=ext, profile_name="Hermes test", bot_paused=True)
        db.add(contact)
    db.commit()  # nothing may stay locked while Hermes works (its tools write to this database)
    started = time.monotonic()
    run = models.HermesRun(kind="eval", contact_id=contact.id, question=payload.text[:2000], asked_by=user.id)
    try:
        raw = await ha.guest_answer(db, contact, payload.text, None, timeout=60)
        run.reply, run.status = raw, ("ok" if ha.clean_reply(contact, raw) else "fallback")
    except Exception as exc:  # noqa: BLE001
        run.status, run.error = "error", f"{type(exc).__name__}: {exc}"[:500]
    run.latency_ms = int((time.monotonic() - started) * 1000)
    db.add(run)
    db.commit()
    return {"status": run.status, "reply": run.reply, "error": run.error, "latency_ms": run.latency_ms,
            "would_send": ha.clean_reply(contact, run.reply) if run.reply else ""}


@router.post("/report/weekly-now")
async def weekly_now(db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    """This week's summary now (once per week — the week number is the key)."""
    return {"result": await ha.run_weekly_summary(force=True)}


@router.post("/report/whatsapp-test")
async def whatsapp_test(db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    """Today's numbers to the FIRST WhatsApp number only, through the approved template (no analysis line)."""
    d = _first_dest(db, "whatsapp")
    if not d or not (d["channel_id"] and d["numbers"] and d["template"]):
        raise HTTPException(status_code=400, detail="আগে WhatsApp channel, নম্বর ও template দিন")
    return await _test_destination(db, d)


@router.get("/report/messenger-contacts")
def messenger_contacts(q: str = "", channel_id: str = "", db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    """Messenger conversations to choose report recipients from (newest first); `channel_id`: only that Page's."""
    C = models.SocialContact
    query = db.query(C).filter(C.channel == "messenger")
    if channel_id:
        query = query.filter(C.channel_id == channel_id)
    if q.strip():
        like = f"%{q.strip()[:60]}%"
        query = query.filter(C.profile_name.ilike(like) | C.name.ilike(like) | C.phone.ilike(like))
    rows = query.order_by(C.last_message_at.desc().nullslast(), C.id.desc()).limit(20).all()
    return [{"id": c.id, "name": c.profile_name or c.name or c.external_id,
             "last": c.last_message_at.isoformat() if c.last_message_at else None} for c in rows]


@router.post("/report/messenger-test")
async def messenger_test(db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    """Today's numbers to the FIRST Messenger recipient only (no analysis line)."""
    d = _first_dest(db, "messenger")
    if not d or not d["contact_ids"]:
        raise HTTPException(status_code=400, detail="আগে Messenger প্রাপক বাছুন")
    return await _test_destination(db, d)


@router.post("/report/telegram-test")
async def telegram_test(db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    """Today's numbers to the FIRST Telegram chat only (no analysis line)."""
    d = _first_dest(db, "telegram")
    if not d or not (d["chat_ids"] and ha.dest_token(db, d)):
        raise HTTPException(status_code=400, detail="আগে Telegram bot token ও chat ID দিন")
    return await _test_destination(db, d)


@router.post("/proposals")
async def make_proposals(db: Session = Depends(get_db), user: models.User = Depends(require_super_admin)):
    run = await ha.proposals(db, user)
    db.commit()
    if run.status != "ok":
        raise HTTPException(status_code=502, detail="Hermes উত্তর দেয়নি: " + run.error)
    return {"id": run.id, "text": run.reply}


# ── Social Inbox: the Hermes draft of a conversation (draft mode), for the staff who may see it ──

def _contact(db: Session, me: models.User, contact_id: int) -> models.SocialContact:
    contact = db.get(models.SocialContact, contact_id)
    if contact is None:
        raise HTTPException(status_code=404, detail="কথোপকথন পাওয়া যায়নি")
    return social_access.check_contact(db, me, contact)


@router.get("/contacts/{contact_id}/draft")
def contact_draft(contact_id: int, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.view"))):
    run = ha.latest_draft(db, _contact(db, me, contact_id))
    return {"draft": None if run is None else {"id": run.id, "text": run.reply, "feedback": run.feedback,
                                               "at": run.created_at.isoformat() if run.created_at else None}}


@router.post("/contacts/{contact_id}/draft/{run_id}/feedback")
def contact_draft_feedback(contact_id: int, run_id: int, payload: FeedbackIn, db: Session = Depends(get_db),
                           me: models.User = Depends(require_perm("social.reply"))):
    _contact(db, me, contact_id)
    run = db.get(models.HermesRun, run_id)
    if run is None or run.contact_id != contact_id:
        raise HTTPException(status_code=404, detail="not found")
    ha.feedback(db, run, payload.good, payload.note, me)
    db.commit()
    return {"ok": True, "feedback": run.feedback}


# ── tool switchboard (Super Admin) + what hermes-sync reads (service) ──

@router.get("/tools-config")
def tools_config(db: Session = Depends(get_db), _: models.User = Depends(require_super_admin)):
    states = ha.tool_states(db)
    cfg = ha.agent_config(db)
    done = ha.applied(db)
    changes = db.query(models.HermesToolChange).order_by(models.HermesToolChange.id.desc()).limit(50).all()
    names = dict(db.query(models.User.id, models.User.name).filter(models.User.id.in_({c.changed_by for c in changes if c.changed_by})).all())
    return {
        "tools": [{**t, "enabled": states[t["key"]], "default": ha._default_on(t)} for t in ha.TOOL_CATALOG],
        "version": cfg["version"], "applied": done, "in_effect": done.get("version") == cfg["version"],
        "history": [{"tool": c.tool, "enabled": c.enabled, "harmful": c.harmful, "by": names.get(c.changed_by, ""),
                     "at": c.created_at.isoformat() if c.created_at else None} for c in changes],
    }


class ToolToggleIn(BaseModel):
    enabled: bool
    confirm_risk: bool = False


@router.put("/tools-config/{key}")
def toggle_tool(key: str, payload: ToolToggleIn, db: Session = Depends(get_db), user: models.User = Depends(require_super_admin)):
    try:
        ha.set_tool(db, key, payload.enabled, user, payload.confirm_risk)
    except ha.RiskNotConfirmed as exc:
        raise HTTPException(status_code=409, detail="ক্ষতিকর tool — ঝুঁকি মেনে নিশ্চিত করুন: " + str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    db.commit()
    return tools_config(db, user)


@router.get("/agent-config")
def agent_config(authorization: str = Header(default=""), db: Session = Depends(get_db)):
    """hermes-sync (ai-agent) reads this every 15 s and writes it into Hermes' config.yaml."""
    _service(db, authorization)
    return ha.agent_config(db)


class AppliedIn(BaseModel):
    version: str


@router.post("/agent-config/applied")
def agent_config_applied(payload: AppliedIn, authorization: str = Header(default=""), db: Session = Depends(get_db)):
    _service(db, authorization)
    ha.mark_applied(db, payload.version)
    db.commit()
    return {"ok": True}
