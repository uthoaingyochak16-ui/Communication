"""AI Agent tasks API.

/api/workflows/templates             GET   list enabled templates            (workflows.run)
/api/workflows/templates/{key}       PATCH enable / disable / approval rule  (workflows.manage)
/api/workflows/runs                  POST  start {template_key, params}      (workflows.run)
/api/workflows/runs                  GET   my runs (reviewers: all)
/api/workflows/runs/{id}             GET   state for the chat card / admin page
/api/workflows/runs/{id}/input       POST  answer the current form
/api/workflows/runs/{id}/draft       POST  optional AI draft of subject/body (1 LLM call)
/api/workflows/runs/{id}/cancel      POST
/api/workflows/runs/{id}/recipients  GET   paged send report
/api/agent-actions                   GET   approval queue                    (agent_actions.review)
/api/agent-actions/{id}/approve|reject POST
/api/public/unsubscribe/{token}      GET   guest opts out of bulk email
"""

import json
import re
import threading

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, permissions
from ..auth import get_current_user
from ..database import get_db
from ..workflows import engine

router = APIRouter(prefix="/api/workflows", tags=["workflows"])
actions_router = APIRouter(prefix="/api/agent-actions", tags=["workflows"])
public_router = APIRouter(prefix="/api/public", tags=["public"])


class StartIn(BaseModel):
    template_key: str = Field(max_length=120)
    params: dict = Field(default_factory=dict)


class InputIn(BaseModel):
    values: dict = Field(default_factory=dict)


class ReviewIn(BaseModel):
    note: str = Field(default="", max_length=500)


class TemplatePatch(BaseModel):
    enabled: bool | None = None
    requires_approval: bool | None = None


def _err(exc: Exception):
    raise HTTPException(status_code=400, detail=str(exc)) from exc


def _run_event_visible(db: Session, user: models.User, run: models.WorkflowRun | None) -> bool:
    """A reviewer in one group does not see tasks aimed at another group's event."""
    if run is None or user.is_super_admin or run.requested_by == user.id:
        return True
    event_id = (run.params or {}).get("event_id")
    if not event_id:
        return True
    return permissions.project_visible(db, user, db.get(models.Project, str(event_id)))


def _run_or_404(db: Session, run_id: int, user: models.User) -> models.WorkflowRun:
    run = db.get(models.WorkflowRun, run_id)
    if run is None or not _run_event_visible(db, user, run) or not (
        user.is_super_admin or run.requested_by == user.id or engine.can(db, user, "agent_actions.review")
    ):
        raise HTTPException(status_code=404, detail="কাজটি পাওয়া যায়নি")
    return run


def kick_worker() -> None:
    """Start sending right away instead of waiting for the next scheduler tick."""
    import os

    if os.environ.get("WORKFLOW_KICK", "1") == "0":
        return
    threading.Thread(target=engine.process_queued_runs, daemon=True, name="workflow-kick").start()


@router.get("/templates")
def list_templates(db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    if not engine.can(db, me, "workflows.run"):
        raise HTTPException(status_code=403, detail="এই কাজের অনুমতি নেই")
    manage = engine.can(db, me, "workflows.manage")
    q = db.query(models.WorkflowTemplate)
    if not manage:
        q = q.filter(models.WorkflowTemplate.enabled.is_(True))
    return [{"key": t.key, "name": t.name, "description": t.description, "tier": t.tier, "enabled": t.enabled,
             "requires_approval": t.requires_approval, "source": t.source, "version": t.version,
             "keywords": t.trigger_keywords or []} for t in q.order_by(models.WorkflowTemplate.id).all()]


@router.patch("/templates/{key}")
def patch_template(key: str, payload: TemplatePatch, db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    if not engine.can(db, me, "workflows.manage"):
        raise HTTPException(status_code=403, detail="টেমপ্লেট পরিবর্তনের অনুমতি নেই")
    t = db.query(models.WorkflowTemplate).filter(models.WorkflowTemplate.key == key).first()
    if t is None:
        raise HTTPException(status_code=404, detail="টেমপ্লেট পাওয়া যায়নি")
    if payload.enabled is not None:
        t.enabled = payload.enabled
    if payload.requires_approval is not None:
        if not payload.requires_approval and t.tier >= 3:
            raise HTTPException(status_code=400, detail="Tier 3 কাজ অনুমোদন ছাড়া চলবে না")
        t.requires_approval = payload.requires_approval
    db.commit()
    return {"ok": True}


@router.post("/runs")
def start(payload: StartIn, db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    try:
        run = engine.start_run(db, me, payload.template_key, payload.params)
    except engine.WorkflowError as exc:
        _err(exc)
    if run.status == "queued":
        kick_worker()
    return engine.run_state(db, run, me)


@router.get("/runs")
def list_runs(limit: int = Query(30, ge=1, le=100), before: int | None = None, status_filter: str = "",
              db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    q = db.query(models.WorkflowRun)
    if not (me.is_super_admin or engine.can(db, me, "agent_actions.review")):
        q = q.filter(models.WorkflowRun.requested_by == me.id)
    if status_filter:
        q = q.filter(models.WorkflowRun.status == status_filter)
    if before:
        q = q.filter(models.WorkflowRun.id < before)
    runs = [r for r in q.order_by(models.WorkflowRun.id.desc()).limit(limit).all() if _run_event_visible(db, me, r)]
    users = {u.id: u.name for u in db.query(models.User).filter(models.User.id.in_({r.requested_by for r in runs if r.requested_by})).all()}
    out = []
    for r in runs:
        state = engine.run_state(db, r, me)
        state["requested_by_name"] = users.get(r.requested_by, "")
        out.append(state)
    return out


@router.get("/runs/{run_id}")
def get_run(run_id: int, db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    return engine.run_state(db, _run_or_404(db, run_id, me), me)


@router.post("/runs/{run_id}/input")
def run_input(run_id: int, payload: InputIn, db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    run = _run_or_404(db, run_id, me)
    try:
        engine.submit_input(db, me, run, payload.values)
    except engine.WorkflowError as exc:
        _err(exc)
    if run.status == "queued":
        kick_worker()
    return engine.run_state(db, run, me)


@router.post("/runs/{run_id}/cancel")
def run_cancel(run_id: int, db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    run = _run_or_404(db, run_id, me)
    try:
        engine.cancel_run(db, me, run)
    except engine.WorkflowError as exc:
        _err(exc)
    return engine.run_state(db, run, me)


@router.post("/runs/{run_id}/draft")
async def run_draft(run_id: int, payload: InputIn, db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    """One LLM call: improve / write the subject + body. Placeholders only — the
    model never sees any guest's data or any credential."""
    from ..vault import scan_text
    from .agent import _call_llm, _resolved_config

    run = _run_or_404(db, run_id, me)
    config = _resolved_config(db)
    if not config["api_key"] and config["provider"] != "openai_compatible":
        raise HTTPException(status_code=400, detail="AI API key সেট করা নেই — নিজে লিখুন অথবা সেটিংসে AI key দিন।")
    state = engine.run_state(db, run, me)
    idea = str(payload.values.get("idea", ""))[:1000]
    current = {k: str(v)[:4000] for k, v in payload.values.items() if k in ("subject", "body")}
    prompt = (
        "You write short, warm, professional emails in Bengali for Quantum Foundation (Bangladesh).\n"
        "Use ONLY these placeholders where useful: {{name}} {{event_name}} {{event_date}} {{event_place}} {{reg_id}} {{amount}}.\n"
        "Never invent dates, amounts, links or phone numbers. Reply with JSON only: {\"subject\": \"...\", \"body\": \"...\"}.\n"
        f"Task: {state['template']['name']}. Event: {state.get('recipients', {}).get('event_name', '')}.\n"
    )
    user_msg = json.dumps({"current": current, "instruction": idea or "Improve this email."}, ensure_ascii=False)
    prompt_clean, _ = scan_text(prompt)
    user_clean, _ = scan_text(user_msg)
    try:
        text = await _call_llm(config, user_clean, prompt_clean, None)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail="AI খসড়া তৈরি করা যায়নি — আবার চেষ্টা করুন বা নিজে লিখুন।") from exc
    m = re.search(r"\{[\s\S]*\}", text or "")
    try:
        data = json.loads(m.group(0)) if m else {}
    except ValueError:
        data = {}
    subject, _ = scan_text(str(data.get("subject", "")).strip()[:300])
    body, _ = scan_text(str(data.get("body", "")).strip()[:8000])
    if not subject or not body:
        raise HTTPException(status_code=502, detail="AI সঠিক খসড়া দেয়নি — আবার চেষ্টা করুন।")
    return {"subject": subject, "body": body}


@router.get("/runs/{run_id}/recipients")
def run_recipients(run_id: int, status_filter: str = "", after: int = 0, limit: int = Query(100, ge=1, le=500),
                   db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    _run_or_404(db, run_id, me)
    q = db.query(models.WorkflowRunRecipient).filter(models.WorkflowRunRecipient.run_id == run_id,
                                                      models.WorkflowRunRecipient.id > after)
    if status_filter:
        q = q.filter(models.WorkflowRunRecipient.status == status_filter)
    rows = q.order_by(models.WorkflowRunRecipient.id).limit(limit).all()
    return {"items": [{"id": r.id, "address": r.address, "name": r.name, "status": r.status, "detail": r.detail,
                       "sent_at": r.sent_at.isoformat() if r.sent_at else None} for r in rows],
            "next": rows[-1].id if len(rows) == limit else None}


@actions_router.get("")
def list_actions(status_filter: str = "pending", limit: int = Query(50, ge=1, le=200),
                 db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    reviewer = engine.can(db, me, "agent_actions.review")
    q = db.query(models.AgentAction)
    if not reviewer:
        q = q.filter(models.AgentAction.requested_by == me.id)
    if status_filter and status_filter != "all":
        q = q.filter(models.AgentAction.status == status_filter)
    actions = q.order_by(models.AgentAction.id.desc()).limit(limit).all()
    runs = {r.id: r for r in db.query(models.WorkflowRun).filter(
        models.WorkflowRun.id.in_({a.run_id for a in actions if a.run_id})).all()}
    return [engine.action_out(db, a, me) for a in actions if _run_event_visible(db, me, runs.get(a.run_id))]


@actions_router.get("/count")
def pending_count(db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    if not engine.can(db, me, "agent_actions.review"):
        raise HTTPException(status_code=403, detail="অনুমোদন / প্রত্যাখ্যান করার অনুমতি নেই")
    return {"pending": db.query(models.AgentAction).filter(models.AgentAction.status == "pending").count()}


def _review(action_id: int, approve: bool, payload: ReviewIn, db: Session, me: models.User):
    action = db.get(models.AgentAction, action_id)
    if action is None or not _run_event_visible(db, me, db.get(models.WorkflowRun, action.run_id) if action.run_id else None):
        raise HTTPException(status_code=404, detail="কাজটি পাওয়া যায়নি")
    try:
        engine.review(db, me, action, approve, payload.note)
    except engine.WorkflowError as exc:
        _err(exc)
    run = db.get(models.WorkflowRun, action.run_id) if action.run_id else None
    if run is not None and run.status == "queued":
        kick_worker()
    return {"action": engine.action_out(db, action, me), "run": engine.run_state(db, run, me) if run else None}


@actions_router.post("/{action_id}/approve")
def approve(action_id: int, payload: ReviewIn | None = None, db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    return _review(action_id, True, payload or ReviewIn(), db, me)


@actions_router.post("/{action_id}/reject")
def reject(action_id: int, payload: ReviewIn | None = None, db: Session = Depends(get_db), me: models.User = Depends(get_current_user)):
    return _review(action_id, False, payload or ReviewIn(), db, me)


@public_router.get("/unsubscribe/{token}", response_class=HTMLResponse)
def unsubscribe(token: str, db: Session = Depends(get_db)):
    cid = engine.check_unsubscribe_token(token)
    customer = db.get(models.Customer, cid) if cid else None
    if customer is None:
        return HTMLResponse("<p style='font-family:sans-serif'>লিংক সঠিক নয়।</p>", status_code=400)
    customer.email_opt_out = True
    db.commit()
    return HTMLResponse(
        "<!doctype html><meta name=viewport content='width=device-width'><body style='font-family:sans-serif;"
        "max-width:480px;margin:60px auto;text-align:center'><h2>Unsubscribe সম্পন্ন</h2>"
        "<p>আপনাকে আর এ ধরনের bulk email পাঠানো হবে না। Registration-এর confirmation email আগের মতোই আসবে।</p></body>"
    )
