"""Deterministic workflow engine — runs the Step DSL of a WorkflowTemplate.

No LLM is called here (the optional "AI draft" lives in routers/workflows.py).
Rules it enforces:
  * the requester's own permissions (workflows.run, event visibility, guest access)
  * recipients are frozen before approval; approval is bound to payload_hash
  * Tier 3 (> TIER3_RECIPIENTS) needs a reviewer other than the requester
  * only execute_run() sends, and a run is claimed atomically (one worker only)
  * every recipient row is sent at most once (UNIQUE(run_id, address) + status)
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import socket
import time
from datetime import datetime, timedelta
from html import escape
from typing import Any

from sqlalchemy.orm import Session

from .. import models, permissions
from ..config import settings
from ..database import SessionLocal
from ..models import BD_TZ
from . import sources

logger = logging.getLogger(__name__)

MAX_RECIPIENTS_PER_RUN = int(os.environ.get("WORKFLOW_MAX_RECIPIENTS", "5000"))
TIER3_RECIPIENTS = int(os.environ.get("WORKFLOW_TIER3_RECIPIENTS", "1000"))
AUTO_APPROVE_MAX = int(os.environ.get("WORKFLOW_AUTO_APPROVE_MAX", "20"))
APPROVAL_HOURS = 48
WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"
PLACEHOLDER = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")


class WorkflowError(Exception):
    """User-facing (Bengali) error."""


def _now() -> datetime:
    return datetime.now(BD_TZ).replace(tzinfo=None)


def _perms(db: Session, user: models.User) -> set[str]:
    return set(permissions.get_effective_permissions(db, user))


def can(db: Session, user: models.User, perm: str) -> bool:
    return bool(user.is_super_admin or perm in _perms(db, user))


def _audit(db: Session, run: models.WorkflowRun, tool: str, params: dict, summary: str) -> None:
    from ..vault import scan_text

    clean, _ = scan_text(summary[:900])
    db.add(models.AgentAuditLog(user_id=run.requested_by, tool_name=f"workflow.{tool}",
                                input_params=params, result_summary=clean, run_id=run.id))


def _steps(run: models.WorkflowRun, template: models.WorkflowTemplate) -> list[dict]:
    return list(template.steps or [])


def render(text: str, merge: dict[str, Any], *, html: bool) -> str:
    """{{placeholder}} substitution. In HTML mode the template text and every
    value are escaped (guest-typed names can never inject markup)."""
    def value(m):
        v = str(merge.get(m.group(1), m.group(0)))
        return escape(v) if html else v
    if not html:
        return PLACEHOLDER.sub(value, text or "")
    out = PLACEHOLDER.sub(lambda m: "\x00" + m.group(1) + "\x01", text or "")
    out = escape(out)
    out = re.sub("\x00([a-z_]+)\x01", lambda m: escape(str(merge.get(m.group(1), "{{" + m.group(1) + "}}"))), out)
    return out.replace("\n", "<br>")


def unsubscribe_token(customer_id: str) -> str:
    sig = hmac.new(settings.jwt_secret.encode(), f"unsub:{customer_id}".encode(), hashlib.sha256).hexdigest()[:24]
    return f"{customer_id}.{sig}"


def check_unsubscribe_token(token: str) -> str | None:
    cid, _, sig = (token or "").rpartition(".")
    if cid and hmac.compare_digest(unsubscribe_token(cid), token):
        return cid
    return None


def email_html(body_html: str, unsubscribe_url: str | None) -> str:
    footer = (f'<p style="margin-top:28px;font-size:11px;color:#98a2b3">এই ধরনের ইমেইল আর না পেতে '
              f'<a href="{escape(unsubscribe_url)}" style="color:#98a2b3">আনসাবস্ক্রাইব করুন</a>।</p>') if unsubscribe_url else ""
    return (
        '<!doctype html><html><body style="margin:0;background:#f5f7fb;font-family:Arial,sans-serif">'
        '<div style="max-width:600px;margin:0 auto;padding:24px"><div style="background:#fff;border-radius:14px;'
        'padding:24px;color:#1f2937;font-size:15px;line-height:1.6">'
        f"{body_html}{footer}</div></div></body></html>"
    )


# ───────────────────────────── state for the UI ─────────────────────────────
def run_state(db: Session, run: models.WorkflowRun, viewer: models.User | None = None) -> dict:
    template = db.get(models.WorkflowTemplate, run.template_id)
    steps = _steps(run, template)
    step = steps[run.step_index] if run.step_index < len(steps) else None
    out: dict[str, Any] = {
        "id": run.id, "status": run.status, "error": run.error or "",
        "template": {"key": template.key, "name": template.name, "tier": template.tier},
        "params": run.params or {}, "step": {"id": step["id"], "type": step["type"]} if step else None,
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }
    ctx = run.context or {}
    if "recipients" in ctx:
        out["recipients"] = ctx["recipients"]
    if run.status == "awaiting_input" and step:
        out["form"] = _form_for(db, run, template, step, viewer)
    action = (db.query(models.AgentAction).filter(models.AgentAction.run_id == run.id)
              .order_by(models.AgentAction.id.desc()).first())
    if action is not None:
        out["action"] = action_out(db, action, viewer)
    counts = dict(
        (s, n) for s, n in db.query(models.WorkflowRunRecipient.status, _count())
        .filter(models.WorkflowRunRecipient.run_id == run.id).group_by(models.WorkflowRunRecipient.status).all()
    )
    if counts:
        out["progress"] = {k: counts.get(k, 0) for k in ("queued", "sent", "failed", "skipped")}
    if "report" in ctx:
        out["report"] = ctx["report"]
    return out


def _count():
    from sqlalchemy import func
    return func.count(models.WorkflowRunRecipient.id)


def action_out(db: Session, action: models.AgentAction, viewer: models.User | None) -> dict:
    payload = action.payload or {}
    can_review = bool(viewer and action.status == "pending" and can(db, viewer, "agent_actions.review")
                      and not (action.tier >= 3 and viewer.id == action.requested_by))
    requester = db.get(models.User, action.requested_by) if action.requested_by else None
    return {
        "id": action.id, "run_id": action.run_id, "status": action.status, "tier": action.tier,
        "action_type": action.action_type, "summary": action.summary, "recipient_count": action.recipient_count,
        "subject": payload.get("subject", ""), "samples": payload.get("samples", []),
        "event_name": payload.get("event_name", ""), "auto_approved": action.auto_approved,
        "requested_by": {"id": requester.id, "name": requester.name} if requester else None,
        "review_note": action.review_note or "", "can_review": can_review,
        "needs_other_reviewer": action.tier >= 3,
        "created_at": action.created_at.isoformat() if action.created_at else None,
        "expires_at": action.expires_at.isoformat() if action.expires_at else None,
    }


def _form_for(db, run, template, step, viewer) -> dict:
    if step["type"] == "params":
        fields = []
        for key, spec in (template.params_schema or {}).items():
            if (run.params or {}).get(key):
                continue
            field = {"key": key, "label": spec.get("label", key), "type": spec.get("type", "text")}
            if field["type"] == "event" and viewer is not None:
                q = permissions.scope_projects(db.query(models.Project), db, viewer)
                field["options"] = [{"value": p.id, "label": p.name} for p in
                                    q.order_by(models.Project.created_at.desc()).limit(100).all()]
            fields.append(field)
        return {"step_id": step["id"], "fields": fields, "can_ai_draft": False}
    inputs = (run.context or {}).get("inputs", {}).get(step["id"], {})
    fields = [{**f, "value": inputs.get(f["key"], f.get("default", ""))} for f in step.get("fields", [])]
    return {"step_id": step["id"], "fields": fields,
            "placeholders": ["name", "event_name", "event_date", "event_place", "reg_id", "amount"],
            "can_ai_draft": any(f["type"] in ("text", "textarea") for f in fields) and step["id"] == "compose"
            and template.key != "self_reminder"}


# ───────────────────────────── lifecycle ─────────────────────────────
def start_run(db: Session, user: models.User, template_key: str, params: dict | None = None) -> models.WorkflowRun:
    if not can(db, user, "workflows.run"):
        raise WorkflowError("AI Agent দিয়ে কাজ চালানোর অনুমতি (workflows.run) আপনার নেই।")
    template = db.query(models.WorkflowTemplate).filter(models.WorkflowTemplate.key == template_key).first()
    if template is None or not template.enabled:
        raise WorkflowError("এই কাজের টেমপ্লেট পাওয়া যায়নি বা বন্ধ আছে।")
    clean = {k: str(v) for k, v in (params or {}).items() if k in (template.params_schema or {}) and v}
    run = models.WorkflowRun(template_id=template.id, template_version=template.version, requested_by=user.id,
                             status="planning", params=clean, context={}, step_index=0)
    db.add(run)
    db.flush()
    _audit(db, run, "start", {"template": template.key, "params": clean}, f"{template.name} শুরু")
    advance(db, run, user)
    db.commit()
    return run


def submit_input(db: Session, user: models.User, run: models.WorkflowRun, values: dict) -> models.WorkflowRun:
    _own(user, run)
    if run.status != "awaiting_input":
        raise WorkflowError("এই কাজটি এখন কোনো তথ্য চাইছে না।")
    template = db.get(models.WorkflowTemplate, run.template_id)
    step = _steps(run, template)[run.step_index]
    if step["type"] == "params":
        params = dict(run.params or {})
        for key in (template.params_schema or {}):
            if values.get(key):
                params[key] = str(values[key])
        run.params = params
    else:
        allowed = {f["key"]: f for f in step.get("fields", [])}
        got = {k: str(values.get(k, "")).strip()[:20000] for k in allowed}
        missing = [allowed[k]["label"] for k, v in got.items() if not v]
        if missing:
            raise WorkflowError("পূরণ করুন: " + ", ".join(missing))
        ctx = dict(run.context or {})
        ctx["inputs"] = {**ctx.get("inputs", {}), step["id"]: got}
        run.context = ctx
        run.step_index += 1
    run.status = "planning"
    advance(db, run, user)
    db.commit()
    return run


def cancel_run(db: Session, user: models.User, run: models.WorkflowRun) -> None:
    _own(user, run, allow_reviewer=True, db=db)
    if run.status in ("completed", "failed", "cancelled", "rejected"):
        return
    if run.status == "running":
        raise WorkflowError("পাঠানো শুরু হয়ে গেছে — এখন বাতিল করা যাবে না।")
    run.status = "cancelled"
    run.finished_at = _now()
    db.query(models.AgentAction).filter(models.AgentAction.run_id == run.id, models.AgentAction.status == "pending") \
        .update({models.AgentAction.status: "rejected", models.AgentAction.review_note: "requester cancelled"},
                synchronize_session=False)
    db.query(models.WorkflowRunRecipient).filter(models.WorkflowRunRecipient.run_id == run.id,
                                                 models.WorkflowRunRecipient.status == "queued") \
        .update({models.WorkflowRunRecipient.status: "skipped", models.WorkflowRunRecipient.detail: "cancelled"},
                synchronize_session=False)
    _audit(db, run, "cancel", {}, "বাতিল")
    db.commit()


def _own(user, run, allow_reviewer=False, db=None):
    if user.is_super_admin or run.requested_by == user.id:
        return
    if allow_reviewer and db is not None and can(db, user, "agent_actions.review"):
        return
    raise WorkflowError("এটি আপনার চালানো কাজ নয়।")


def advance(db: Session, run: models.WorkflowRun, user: models.User) -> None:
    """Run steps until one needs a human (input / approval) or the background worker."""
    template = db.get(models.WorkflowTemplate, run.template_id)
    steps = _steps(run, template)
    guard = 0
    while run.step_index < len(steps) and guard < 20:
        guard += 1
        step = steps[run.step_index]
        kind = step["type"]
        try:
            if kind == "params":
                missing = [k for k in (template.params_schema or {}) if not (run.params or {}).get(k)]
                if missing:
                    run.status = "awaiting_input"
                    return
            elif kind == "fetch_data":
                if not _fetch(db, run, user, step):
                    return
            elif kind == "ask_user":
                if step["id"] not in (run.context or {}).get("inputs", {}):
                    run.status = "awaiting_input"
                    return
            elif kind == "human_approval":
                _propose(db, run, user, template)
                if run.status == "awaiting_approval":
                    return
            elif kind == "mail_merge_send":
                run.status = "queued"
                return  # the worker (execute_run) takes over
            elif kind == "create_reminder":
                _reminder(db, run, user)
            elif kind == "report":
                _report(db, run)
                return
            else:
                raise WorkflowError(f"অজানা step: {kind}")
        except (WorkflowError, sources.SourceError) as exc:
            run.status, run.error, run.finished_at = "failed", str(exc), _now()
            _audit(db, run, kind, {}, f"ব্যর্থ: {exc}")
            return
        run.step_index += 1
    if run.step_index >= len(steps) and run.status not in ("failed", "cancelled"):
        run.status, run.finished_at = "completed", _now()


def _fetch(db, run, user, step) -> bool:
    name = step.get("source", "")
    if name not in sources.SOURCES:
        raise WorkflowError(f"অজানা data source: {name}")
    gen = sources.SOURCES[name][1](db, user, run.params or {})
    seen: set[str] = set()
    kept = no_email = opted_out = dup = 0
    capped = False
    batch: list[models.WorkflowRunRecipient] = []
    for item in gen:
        addr = item["address"]
        if not sources.valid_email(addr):
            no_email += 1
            continue
        if item.get("opt_out"):
            opted_out += 1
            continue
        if addr in seen:
            dup += 1
            continue
        if kept >= MAX_RECIPIENTS_PER_RUN:
            capped = True
            break
        seen.add(addr)
        kept += 1
        batch.append(models.WorkflowRunRecipient(run_id=run.id, customer_id=item["customer_id"], address=addr,
                                                 name=item["name"][:200], merge=item["merge"], status="queued"))
        if len(batch) >= 1000:
            db.add_all(batch)
            db.flush()
            batch = []
    if batch:
        db.add_all(batch)
        db.flush()
    ctx = dict(run.context or {})
    project = db.query(models.Project).filter(models.Project.id == (run.params or {}).get("event_id")).first()
    ctx["recipients"] = {"count": kept, "no_email": no_email, "opted_out": opted_out, "duplicates": dup,
                         "capped": capped, "limit": MAX_RECIPIENTS_PER_RUN, "source": name,
                         "source_label": sources.SOURCES[name][0], "event_name": project.name if project else ""}
    run.context = ctx
    _audit(db, run, "fetch_data", {"source": name, "params": run.params}, f"{kept} জন প্রাপক")
    if kept == 0:
        run.status, run.finished_at = "completed", _now()
        ctx["report"] = {"sent": 0, "failed": 0, "skipped": 0, "message": "কোনো প্রাপক পাওয়া যায়নি (ইমেইল নেই / আনসাবস্ক্রাইব করেছেন)।"}
        run.context = dict(ctx)
        return False
    return True


def _payload_hash(db, run, payload) -> str:
    h = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode())
    last = 0
    while True:
        rows = (db.query(models.WorkflowRunRecipient.id, models.WorkflowRunRecipient.address)
                .filter(models.WorkflowRunRecipient.run_id == run.id, models.WorkflowRunRecipient.id > last)
                .order_by(models.WorkflowRunRecipient.id).limit(5000).all())
        if not rows:
            break
        for rid, addr in rows:
            h.update(addr.encode())
        last = rows[-1][0]
    return h.hexdigest()


def _frozen_payload(db, run, template) -> dict:
    compose = (run.context or {}).get("inputs", {}).get("compose", {})
    rec = (run.context or {}).get("recipients", {})
    return {"template": template.key, "version": run.template_version, "params": run.params or {},
            "subject": compose.get("subject", ""), "body": compose.get("body", ""),
            "recipient_count": rec.get("count", 0), "event_name": rec.get("event_name", "")}


def _propose(db, run, user, template) -> None:
    payload = _frozen_payload(db, run, template)
    count = payload["recipient_count"]
    tier = 3 if count > TIER3_RECIPIENTS else max(2, template.tier)
    samples = []
    for r in (db.query(models.WorkflowRunRecipient).filter(models.WorkflowRunRecipient.run_id == run.id)
              .order_by(models.WorkflowRunRecipient.id).limit(3).all()):
        samples.append({"to": r.address, "subject": render(payload["subject"], r.merge or {}, html=False),
                        "body": render(payload["body"], r.merge or {}, html=False)[:1500]})
    summary = f"{count} জন অতিথিকে ইমেইল: “{payload['subject'][:80]}”"
    if payload["event_name"]:
        summary += f" ({payload['event_name']})"
    auto = (not template.requires_approval and tier <= 2 and count <= AUTO_APPROVE_MAX
            and can(db, user, "agent_actions.review"))
    action = models.AgentAction(
        run_id=run.id, action_type="email_send", tier=tier, summary=summary,
        payload={**payload, "samples": samples}, recipient_count=count,
        payload_hash=_payload_hash(db, run, payload), requested_by=user.id,
        status="approved" if auto else "pending", auto_approved=auto,
        reviewed_by=user.id if auto else None, reviewed_at=_now() if auto else None,
        expires_at=_now() + timedelta(hours=APPROVAL_HOURS),
    )
    db.add(action)
    db.flush()
    _audit(db, run, "human_approval", {"action_id": action.id, "tier": tier}, summary)
    if auto:
        return  # continue to the send step
    run.status = "awaiting_approval"
    _notify_reviewers(db, action, user)


def _notify_reviewers(db, action, requester) -> None:
    from ..routers.notifications import notify

    reviewers = []
    for u in db.query(models.User).filter(models.User.is_active.is_(True)).limit(2000).all():
        if u.id == requester.id and action.tier >= 3:
            continue
        if u.is_super_admin or "agent_actions.review" in permissions.get_effective_permissions(db, u):
            reviewers.append(u.id)
    for uid in reviewers[:200]:
        notify(db, uid, f"AI Agent-এর কাজে অনুমোদন দরকার: {action.summary[:150]}", "agent_action", "/admin/agent-actions")


def review(db: Session, reviewer: models.User, action: models.AgentAction, approve: bool, note: str = "") -> models.AgentAction:
    if not can(db, reviewer, "agent_actions.review"):
        raise WorkflowError("অনুমোদন / প্রত্যাখ্যান করার অনুমতি (agent_actions.review) আপনার নেই।")
    if action.status != "pending":
        raise WorkflowError("এই কাজটি আর অনুমোদনের অপেক্ষায় নেই।")
    if action.expires_at and action.expires_at < _now():
        action.status = "expired"
        db.commit()
        raise WorkflowError("অনুমোদনের সময় (৪৮ ঘণ্টা) পেরিয়ে গেছে — কাজটি আবার শুরু করুন।")
    if approve and action.tier >= 3 and reviewer.id == action.requested_by:
        raise WorkflowError("১,০০০+ জনের কাজ অন্য একজন পর্যালোচককে অনুমোদন করতে হবে।")
    run = db.get(models.WorkflowRun, action.run_id) if action.run_id else None
    if run is not None:
        project_id = (run.params or {}).get("event_id")
        if project_id:
            project = db.query(models.Project).filter(models.Project.id == project_id).first()
            if project is not None and not permissions.project_visible(db, reviewer, project):
                raise WorkflowError("এই প্রোগ্রাম দেখার অনুমতি আপনার নেই।")
    # atomic pending -> approved/rejected (two reviewers clicking at once)
    new_status = "approved" if approve else "rejected"
    won = db.query(models.AgentAction).filter(models.AgentAction.id == action.id, models.AgentAction.status == "pending") \
        .update({models.AgentAction.status: new_status, models.AgentAction.reviewed_by: reviewer.id,
                 models.AgentAction.reviewed_at: _now(), models.AgentAction.review_note: (note or "")[:500]},
                synchronize_session=False)
    db.commit()
    db.refresh(action)
    if not won:
        raise WorkflowError("অন্য কেউ ইতিমধ্যে সিদ্ধান্ত দিয়েছেন।")
    from ..routers.notifications import notify

    if run is not None:
        requester = db.get(models.User, run.requested_by) if run.requested_by else None
        if approve:
            run.step_index += 1
            run.status = "planning"
            advance(db, run, requester or reviewer)
        else:
            run.status, run.finished_at = "rejected", _now()
            db.query(models.WorkflowRunRecipient).filter(models.WorkflowRunRecipient.run_id == run.id,
                                                         models.WorkflowRunRecipient.status == "queued") \
                .update({models.WorkflowRunRecipient.status: "skipped", models.WorkflowRunRecipient.detail: "rejected"},
                        synchronize_session=False)
        _audit(db, run, "review", {"action_id": action.id, "approve": approve}, f"{new_status} by {reviewer.name}")
        if run.requested_by and run.requested_by != reviewer.id:
            notify(db, run.requested_by, f"আপনার AI Agent-এর কাজ {'অনুমোদিত' if approve else 'প্রত্যাখ্যাত'} হয়েছে: {action.summary[:120]}",
                   "agent_action", "/admin/agent-actions")
    db.commit()
    return action


def _reminder(db, run, user) -> None:
    inputs = (run.context or {}).get("inputs", {}).get("compose", {})
    try:
        when = datetime.fromisoformat(inputs.get("remind_at", ""))
    except ValueError as exc:
        raise WorkflowError("সময় সঠিক নয়।") from exc
    if when.tzinfo is not None:
        when = when.astimezone(BD_TZ).replace(tzinfo=None)
    # reminders are checked against bd_now() (Dhaka local, like every stored time)
    db.add(models.AgentReminder(user_id=user.id, message=inputs.get("message", "")[:500], remind_at=when, is_sent=False))
    ctx = dict(run.context or {})
    ctx["report"] = {"message": f"রিমাইন্ডার সেট হয়েছে: {when.strftime('%d %b %Y, %I:%M %p')}"}
    run.context = ctx


def _report(db, run) -> None:
    from sqlalchemy import func

    counts = dict(db.query(models.WorkflowRunRecipient.status, func.count(models.WorkflowRunRecipient.id))
                  .filter(models.WorkflowRunRecipient.run_id == run.id).group_by(models.WorkflowRunRecipient.status).all())
    reasons = [
        {"reason": d, "count": n} for d, n in
        db.query(models.WorkflowRunRecipient.detail, func.count(models.WorkflowRunRecipient.id))
        .filter(models.WorkflowRunRecipient.run_id == run.id, models.WorkflowRunRecipient.status == "failed")
        .group_by(models.WorkflowRunRecipient.detail).order_by(func.count(models.WorkflowRunRecipient.id).desc()).limit(10).all()
    ]
    ctx = dict(run.context or {})
    base = ctx.get("report", {})
    ctx["report"] = {**base, "sent": counts.get("sent", 0), "failed": counts.get("failed", 0),
                     "skipped": counts.get("skipped", 0), "reasons": reasons}
    if counts:
        ctx["report"]["message"] = f"পাঠানো হয়েছে {counts.get('sent', 0)} জন, ব্যর্থ {counts.get('failed', 0)} জন"
    run.context = ctx
    run.status, run.finished_at = "completed", _now()
    run.step_index += 1
    _audit(db, run, "report", {}, ctx["report"].get("message", "done"))
    if run.requested_by:
        from ..routers.notifications import notify
        notify(db, run.requested_by, "AI Agent কাজ শেষ: " + ctx["report"].get("message", ""), "agent_action",
               f"/admin/agent-actions?run={run.id}")


# ───────────────────────────── background sending ─────────────────────────────
def claim_next(db: Session) -> models.WorkflowRun | None:
    stale = _now() - timedelta(minutes=3)
    for run in (db.query(models.WorkflowRun)
                .filter((models.WorkflowRun.status == "queued")
                        | ((models.WorkflowRun.status == "running") & (models.WorkflowRun.heartbeat_at < stale)))
                .order_by(models.WorkflowRun.id).limit(5).all()):
        won = db.query(models.WorkflowRun).filter(
            models.WorkflowRun.id == run.id, models.WorkflowRun.status == run.status,
            models.WorkflowRun.claimed_by == (run.claimed_by or ""),
        ).update({models.WorkflowRun.status: "running", models.WorkflowRun.claimed_by: WORKER_ID,
                  models.WorkflowRun.heartbeat_at: _now()}, synchronize_session=False)
        db.commit()
        if won:
            db.refresh(run)
            return run
    return None


def execute_run(db: Session, run: models.WorkflowRun, rate_per_min: int | None = None) -> None:
    """Sends the approved email for a claimed run. Only this function sends."""
    from ..mailer import SMTPSession, classify_smtp_error, load_config

    template = db.get(models.WorkflowTemplate, run.template_id)
    action = (db.query(models.AgentAction).filter(models.AgentAction.run_id == run.id)
              .order_by(models.AgentAction.id.desc()).first())
    payload = _frozen_payload(db, run, template)
    if action is None or action.status not in ("approved", "executed") or _payload_hash(db, run, payload) != action.payload_hash:
        run.status, run.error, run.finished_at = "failed", "অনুমোদনের সাথে মেলেনি (payload বদলেছে) — পাঠানো হয়নি।", _now()
        _audit(db, run, "mail_merge_send", {}, run.error)
        db.commit()
        return
    rate = rate_per_min if rate_per_min is not None else int(os.environ.get("EMAIL_RATE_PER_MIN", "60"))
    delay = 60.0 / rate if rate > 0 else 0
    site = db.query(models.AppSetting).filter(models.AppSetting.key == "payment_callback_base_url").first()
    from .. import site_url

    base = ((site.value if site else "") or site_url.public_base() or "").rstrip("/")
    try:
        cfg = load_config(db)
    except Exception as exc:  # noqa: BLE001
        reason, _ = classify_smtp_error(exc)
        run.status, run.error, run.finished_at = "failed", reason, _now()
        db.commit()
        return
    with SMTPSession(cfg) as smtp:
        while True:
            rows = (db.query(models.WorkflowRunRecipient)
                    .filter(models.WorkflowRunRecipient.run_id == run.id, models.WorkflowRunRecipient.status == "queued")
                    .order_by(models.WorkflowRunRecipient.id).limit(100).all())
            if not rows:
                break
            for r in rows:
                fresh = db.query(models.WorkflowRunRecipient.status).filter(models.WorkflowRunRecipient.id == r.id).scalar()
                if fresh != "queued":
                    continue
                if r.customer_id:
                    opted = db.query(models.Customer.email_opt_out).filter(models.Customer.id == r.customer_id).scalar()
                    if opted:
                        r.status, r.detail = "skipped", "unsubscribed"
                        db.commit()
                        continue
                merge = r.merge or {}
                unsub = f"{base}/api/public/unsubscribe/{unsubscribe_token(r.customer_id)}" if (r.customer_id and base) else None
                subject = render(payload["subject"], merge, html=False)
                body = email_html(render(payload["body"], merge, html=True), unsub)
                headers = {"List-Unsubscribe": f"<{unsub}>"} if unsub else None
                r.attempts = (r.attempts or 0) + 1
                try:
                    smtp.send(r.address, subject, body, headers=headers)
                    r.status, r.detail, r.sent_at = "sent", "", _now()
                except Exception as exc:  # noqa: BLE001
                    reason, retry = classify_smtp_error(exc)
                    r.detail = reason[:300]
                    r.status = "queued" if (retry and r.attempts < 3) else "failed"
                    if retry and r.attempts < 3:
                        time.sleep(min(5, delay * 3 or 1))
                run.heartbeat_at = _now()
                db.commit()
                if delay:
                    time.sleep(delay)
            # cancelled from elsewhere?
            db.refresh(run)
            if run.status != "running":
                return
    action.status = "executed"
    run.step_index += 1
    run.status = "planning"
    advance(db, run, db.get(models.User, run.requested_by) if run.requested_by else None)
    db.commit()


def process_queued_runs(max_runs: int = 3) -> int:
    """Scheduler job (every worker runs it; the DB claim picks one)."""
    done = 0
    db = SessionLocal()
    try:
        for _ in range(max_runs):
            run = claim_next(db)
            if run is None:
                break
            try:
                execute_run(db, run)
            except Exception:  # noqa: BLE001
                logger.exception("Workflow run %s crashed", run.id)
                db.rollback()
                db.query(models.WorkflowRun).filter(models.WorkflowRun.id == run.id).update(
                    {models.WorkflowRun.status: "queued", models.WorkflowRun.claimed_by: ""}, synchronize_session=False)
                db.commit()
            done += 1
    finally:
        db.close()
    return done


def expire_old_actions(db: Session) -> None:
    for a in db.query(models.AgentAction).filter(models.AgentAction.status == "pending",
                                                 models.AgentAction.expires_at < _now()).limit(500).all():
        a.status = "expired"
        run = db.get(models.WorkflowRun, a.run_id) if a.run_id else None
        if run is not None and run.status == "awaiting_approval":
            run.status, run.error, run.finished_at = "cancelled", "অনুমোদনের সময় পেরিয়ে গেছে", _now()
    db.commit()
