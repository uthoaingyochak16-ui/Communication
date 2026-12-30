import json
import logging
import os
import uuid
from datetime import datetime, timedelta
from typing import Any, Literal, Optional
from urllib.parse import parse_qsl, quote

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session
from .. import call_center, call_providers, contact_keys, models, pbx_manager, permissions, schemas
from ..auth import get_current_user, require_admin
from ..config import settings
from ..database import get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/call-logs", tags=["call_logs"])

RECORDING_ENABLED_KEY = "call_recording_enabled"
RECORDING_USERS_KEY = "call_recording_users"

def _recording_allowed(db: Session, user: models.User) -> bool:
    enabled = db.query(models.AppSetting.value).filter(models.AppSetting.key == RECORDING_ENABLED_KEY).scalar()
    if str(enabled or "false").lower() != "true":
        return False
    raw = db.query(models.AppSetting.value).filter(models.AppSetting.key == RECORDING_USERS_KEY).scalar() or "[]"
    try:
        users = json.loads(raw)
    except ValueError:
        users = []
    return not users or user.id in users

def _recording_admin(user: models.User) -> None:
    if not (user.is_super_admin or user.role == "admin"):
        raise HTTPException(status_code=403, detail="কল রেকর্ড শুধু Admin ও Super Admin দেখতে পারবেন")

def _to_out(c: models.CallLog) -> schemas.CallLogOut:
    return schemas.CallLogOut(
        id=c.id, task_id=c.task_id, customer_id=c.customer_id,
        executive_id=c.executive_id,
        executive_name=c.executive.name if c.executive else None,
        phone_number=c.phone_number or "", received=c.received,
        duration_seconds=c.duration_seconds or 0, notes=c.notes or "",
        provider=c.provider or "", started_at=c.started_at, ended_at=c.ended_at,
        created_at=c.created_at,
    )

@router.post("", response_model=schemas.CallLogOut)
def create_call_log(
    payload: schemas.CallLogCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if payload.task_id is not None:
        _may_see_task_calls(db, current_user, payload.task_id)
    if payload.customer_id:
        _may_see_customer_calls(db, current_user, payload.customer_id)
    log = models.CallLog(
        task_id=payload.task_id, customer_id=payload.customer_id,
        executive_id=current_user.id, phone_number=payload.phone_number,
        received=payload.received, duration_seconds=payload.duration_seconds,
        notes=payload.notes, provider=payload.provider,
        started_at=payload.started_at, ended_at=payload.ended_at,
    )
    db.add(log); db.commit(); db.refresh(log)
    return _to_out(log)

def _may_see_task_calls(db: Session, user: models.User, task_id: int) -> None:
    from .tasks import _get_visible_task  # 404 for other groups' events
    task = _get_visible_task(db, user, task_id)
    if permissions.sees_all_tasks(db, user) or user.id in (task.assigned_to, task.created_by):
        return
    raise HTTPException(status_code=403, detail="এই করণীয়ের কল লগ দেখার অনুমতি নেই")


def _may_see_customer_calls(db: Session, user: models.User, customer_id: str) -> None:
    if not permissions.customer_visible(db, user, customer_id):
        raise HTTPException(status_code=403, detail="এই অতিথির কল লগ দেখার অনুমতি নেই")


def _own_logs(db: Session, user: models.User, which) -> list[schemas.CallLogOut]:
    query = db.query(models.CallLog).filter(which)
    team = call_center.team_user_ids(db, user)  # a communicator: only their own calls
    if team is not None:
        query = query.filter(models.CallLog.executive_id.in_(team))
    return [_to_out(c) for c in query.order_by(models.CallLog.created_at.desc()).all()]


@router.get("/by-task/{task_id}", response_model=list[schemas.CallLogOut])
def list_call_logs_by_task(
    task_id: int, db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    _may_see_task_calls(db, current_user, task_id)
    return _own_logs(db, current_user, models.CallLog.task_id == task_id)


@router.get("/config")
def get_call_config(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Providers every communicator can pick from (no secrets), the default
    one, and the caller's own phone (needed by click-to-call providers)."""
    providers, default_id = call_providers.load(db)
    visible = [call_providers.public_view(p) for p in providers if p.get("enabled", True)]
    default = next((p for p in visible if p["id"] == default_id), visible[0] if visible else None)
    return {
        "providers": visible,
        "default_provider_id": default["id"] if default else "",
        "agent_phone": current_user.phone or "",
        "can_call": permissions.has_perm(db, current_user, "calls.make"),
        # browser-phone providers where THIS person has a switched-on SIP number: the app asks for a SIP session
        # only there (a person without a number got a 403 on every page — red in the console, 15 Dec 2026)
        "my_sip_providers": [p["id"] for p in providers if p.get("enabled", True) and p.get("mode") == "webrtc"
                             and call_providers.sip_session_for(p, current_user.id) is not None],
        # legacy single-provider fields (older clients)
        "provider": default["name"] if default else "Mobile SIM",
        "uri_template": (default or {}).get("uri_template") or "tel:{phone}",
        "country_code": (default or {}).get("country_code") or "+880",
    }


@router.get("/sip-session")
def sip_session(provider_id: str = "", db: Session = Depends(get_db), current_user: models.User = Depends(permissions.require_perm("calls.make"))):
    """Credentials for the in-browser softphone: only the caller's own SIP
    account (never other users'). Sent over HTTPS, kept in memory only."""
    providers, default_id = call_providers.load(db)
    enabled = [p for p in providers if p.get("enabled", True) and p.get("mode") == "webrtc"]
    provider = next((p for p in enabled if p["id"] == (provider_id or default_id)), None) or (enabled[0] if enabled else None)
    if provider is None:
        raise HTTPException(status_code=404, detail="কোনো SIP প্রোভাইডার সেট করা নেই — সেটিংস → Direct Call Providers-এ যোগ করুন")
    session = call_providers.sip_session_for(provider, current_user.id, current_user.name or "")
    if session is None:
        raise HTTPException(status_code=403, detail="আপনার SIP নম্বর সেট করা নেই বা বন্ধ — এডমিন / সুপার এডমিনকে বলুন")
    return session


# ── each user's own SIP number on the trunk ─────────────────────────────


class MySipIn(BaseModel):
    username: str = Field(default="", max_length=120)
    password: str = Field(default="", max_length=200)
    display_name: str = Field(default="", max_length=120)


def _my_sip_out(provider: Optional[dict[str, Any]], user_id: str) -> dict[str, Any]:
    if provider is None:
        return {"trunk": None, "account": None}
    acc = (provider.get("accounts") or {}).get(user_id) or {}
    return {
        "trunk": {"id": provider["id"], "name": provider["name"], "domain": provider.get("domain", "")},
        "account": {"username": acc.get("username", ""), "display_name": acc.get("display_name", ""),
                    "has_password": bool(acc.get("password")), "enabled": acc.get("enabled", True) is not False}
        if acc.get("username") else None,
    }


@router.get("/my-sip")
def get_my_sip(db: Session = Depends(get_db), current_user: models.User = Depends(permissions.require_perm("calls.make"))):
    """The caller's own SIP number (never the password) and, on our own PBX, where their calls are forwarded to."""
    out = _my_sip_out(call_providers.trunk(db), current_user.id)
    if out["account"] and pbx_manager.trunk_is_pbx(db):
        out["forward"] = pbx_manager.load_forwards(db).get(current_user.id) or {"when": "off", "to": ""}
    return out


class ForwardIn(BaseModel):
    when: Literal["off", "noanswer", "always"]
    to: str = Field(default="", max_length=30)


@router.put("/my-sip/forward")
def set_my_forward(payload: ForwardIn, db: Session = Depends(get_db), current_user: models.User = Depends(permissions.require_perm("calls.make"))):
    try:
        pbx_manager.save_forward(db, current_user.id, payload.when, payload.to)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_my_sip(db, current_user)


@router.put("/my-sip")
def set_my_sip(payload: MySipIn, db: Session = Depends(get_db), current_user: models.User = Depends(permissions.require_perm("calls.make"))):
    """Users no longer set their own number: an admin / Super Admin sets it (SIP নম্বর তালিকা)."""
    raise HTTPException(status_code=403, detail="নিজের SIP নম্বর নিজে সেট করা যায় না — এডমিন / সুপার এডমিন সেট করে দেবেন")


def _can_manage_user_sip(db: Session, me: models.User, user_id: str) -> bool:
    """Super Admin (or whoever sets the trunk): everyone. A group admin: the members of the groups they manage."""
    if me.is_super_admin or permissions.has_perm(db, me, "calls.manage_providers"):
        return True
    if not permissions.has_perm(db, me, "calls.view_numbers"):
        return False
    managed = permissions.managed_group_ids(db, me, "group.manage_members") or set()
    if not managed:
        return False
    return db.query(models.GroupMember.user_id).filter(
        models.GroupMember.user_id == user_id, models.GroupMember.group_id.in_(managed)).first() is not None


class UserSipIn(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(default="", max_length=200)
    display_name: str = Field(default="", max_length=120)
    enabled: bool = True


class SipEnabledIn(BaseModel):
    enabled: bool


def _target_user(db: Session, me: models.User, user_id: str) -> models.User:
    user = db.query(models.User).filter(models.User.id == user_id, models.User.deleted_at.is_(None)).first()
    if user is None:
        raise HTTPException(status_code=404, detail="ইউজার পাওয়া যায়নি")
    if not _can_manage_user_sip(db, me, user_id):
        raise HTTPException(status_code=403, detail="এই ইউজারের SIP নম্বর সেট করার অনুমতি নেই")
    return user


@router.put("/sip-numbers/{user_id}")
def set_user_sip(user_id: str, payload: UserSipIn, db: Session = Depends(get_db),
                 current_user: models.User = Depends(permissions.require_any_perm("calls.view_numbers", "calls.manage_providers"))):
    """An admin / Super Admin sets (or changes) a user's extension on the trunk."""
    _target_user(db, current_user, user_id)
    try:
        call_providers.set_user_account(db, user_id, payload.username, payload.password, payload.display_name, payload.enabled)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return list_sip_numbers(db, current_user)


@router.patch("/sip-numbers/{user_id}/enabled")
def switch_user_sip(user_id: str, payload: SipEnabledIn, db: Session = Depends(get_db),
                    current_user: models.User = Depends(permissions.require_any_perm("calls.view_numbers", "calls.manage_providers"))):
    """Turn a user's SIP number on / off (off: they cannot call; the number stays theirs)."""
    _target_user(db, current_user, user_id)
    provider = call_providers.trunk(db)
    acc = ((provider or {}).get("accounts") or {}).get(user_id) or {}
    if not acc.get("username"):
        raise HTTPException(status_code=404, detail="এই ইউজারের SIP নম্বর নেই")
    call_providers.set_user_account(db, user_id, acc["username"], "", acc.get("display_name", ""), payload.enabled)
    return list_sip_numbers(db, current_user)


@router.delete("/sip-numbers/{user_id}")
def remove_user_sip(user_id: str, db: Session = Depends(get_db),
                    current_user: models.User = Depends(permissions.require_any_perm("calls.view_numbers", "calls.manage_providers"))):
    _target_user(db, current_user, user_id)
    try:
        call_providers.set_user_account(db, user_id, "", "", "")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return list_sip_numbers(db, current_user)


@router.get("/sip-numbers")
def list_sip_numbers(db: Session = Depends(get_db), current_user: models.User = Depends(permissions.require_any_perm("calls.view_numbers", "calls.manage_providers"))):
    """Who has which SIP number. Super Admin: everyone; a group admin: the people
    of their own groups. Passwords are never sent."""
    from .directory import same_group_user_ids

    provider = call_providers.trunk(db)
    accounts = (provider or {}).get("accounts") or {}
    query = db.query(models.User).filter(models.User.is_active.is_(True), models.User.deleted_at.is_(None))
    if not current_user.is_super_admin:
        query = query.filter(or_(models.User.id == current_user.id, models.User.id.in_(same_group_user_ids(db, current_user))))
    rows = []
    for user in query.order_by(models.User.name).all():
        acc = accounts.get(user.id) or {}
        rows.append({
            "user_id": user.id, "name": user.name, "username": user.username,
            "designation": user.designation or "", "profile_image_url": user.profile_image_url or "",
            "sip_number": acc.get("username", ""), "display_name": acc.get("display_name", ""),
            "enabled": acc.get("enabled", True) is not False,
            "can_call": permissions.has_perm(db, user, "calls.make"),
            "can_manage": _can_manage_user_sip(db, current_user, user.id),
        })
    return {"trunk": {"id": provider["id"], "name": provider["name"], "domain": provider.get("domain", "")} if provider else None,
            "users": rows, "can_manage_trunk": permissions.has_perm(db, current_user, "calls.manage_providers")}


class ProvidersIn(BaseModel):
    providers: list[dict[str, Any]]
    default_provider_id: str = ""


@router.get("/providers")
def list_providers(db: Session = Depends(get_db), _admin: models.User = Depends(permissions.require_perm("calls.manage_providers"))):
    providers, default_id = call_providers.load(db)
    return {"providers": [call_providers.admin_view(p) for p in providers], "default_provider_id": default_id}


@router.put("/providers")
def save_providers(payload: ProvidersIn, db: Session = Depends(get_db), _admin: models.User = Depends(permissions.require_perm("calls.manage_providers"))):
    try:
        providers, default_id = call_providers.save(db, payload.providers, payload.default_provider_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"providers": [call_providers.admin_view(p) for p in providers], "default_provider_id": default_id}


class DialIn(BaseModel):
    phone: str = Field(min_length=3, max_length=40)
    provider_id: str = ""
    task_id: Optional[int] = None
    customer_id: Optional[str] = None
    agent_phone: str = Field(default="", max_length=40)


@router.post("/dial")
def dial(payload: DialIn, db: Session = Depends(get_db), current_user: models.User = Depends(permissions.require_perm("calls.make"))):
    """Start a call through the chosen (or default) provider.

    * dialer / sip → returns the URI; the browser opens the phone app.
    * http        → the server calls the provider's click-to-call API; the
                    provider rings the agent's phone, then the guest."""
    providers, default_id = call_providers.load(db)
    enabled = [p for p in providers if p.get("enabled", True)]
    provider = next((p for p in enabled if p.get("id") == (payload.provider_id or default_id)), None)
    if provider is None:
        raise HTTPException(status_code=404, detail="কল প্রোভাইডার পাওয়া যায়নি — সেটিংস → Direct Call দেখুন")

    cc = provider.get("country_code") or "+880"
    customer = call_providers.phone_formats(payload.phone, cc)
    if not customer["local"]:
        raise HTTPException(status_code=400, detail="ফোন নম্বর সঠিক নয়")

    if provider.get("mode") == "webrtc":
        values = {"phone": customer["intl"], "phone_local": customer["local"], "phone_e164": customer["e164"], "domain": provider["domain"]}
        target = call_providers.render(provider.get("uri_template") or "sip:{phone_local}@{domain}", values)
        return {"mode": "sip", "target": target, "provider": provider["name"], "provider_id": provider["id"], "phone": customer["intl"]}

    if provider["type"] in ("dialer", "sip"):
        template = provider.get("uri_template") or "tel:{phone}"
        uri = call_providers.render(template, {"phone": customer["intl"], "phone_local": customer["local"], "phone_e164": customer["e164"]})
        if "{" not in template:
            uri = f"{template}{customer['intl']}"
        return {"mode": "uri", "uri": uri, "provider": provider["name"], "phone": customer["intl"]}

    agent_raw = payload.agent_phone or current_user.phone or ""
    agent = call_providers.phone_formats(agent_raw, cc)
    if not agent["local"]:
        raise HTTPException(
            status_code=400,
            detail="আপনার প্রোফাইলে নিজের মোবাইল নম্বর সেট করা নেই — click-to-call-এ প্রোভাইডার আগে আপনার ফোনে কল দেয়।",
        )
    values = {
        "customer_phone": customer["local"],
        "customer_phone_local": customer["local"],
        "customer_phone_intl": customer["intl"],
        "customer_phone_e164": customer["e164"],
        "agent_phone": agent["local"],
        "agent_phone_intl": agent["intl"],
        "agent_phone_e164": agent["e164"],
        "agent_name": current_user.name or "",
        "agent_id": current_user.id,
        "task_id": str(payload.task_id or ""),
        "customer_id": payload.customer_id or "",
    }
    url = call_providers.render(provider["url"], values, url=True)
    headers = {k: call_providers.render(v, values) for k, v in (provider.get("headers") or {}).items()}
    body_type = provider.get("body_type") or "json"
    request_kwargs: dict[str, Any] = {"headers": headers, "timeout": 15}
    if provider["method"] != "GET" and body_type != "none" and provider.get("body"):
        if body_type == "json":
            rendered = call_providers.render(provider["body"], values, json_body=True)
            try:
                request_kwargs["json"] = json.loads(rendered)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="প্রোভাইডারের body template সঠিক JSON নয়") from exc
        else:
            rendered = call_providers.render(provider["body"], values)
            request_kwargs["data"] = dict(parse_qsl(rendered, keep_blank_values=True))
    try:
        response = httpx.request(provider["method"], url, **request_kwargs)
    except httpx.HTTPError as exc:
        logger.warning("click-to-call %s failed: %s", provider["name"], exc)
        raise HTTPException(status_code=502, detail=f"{provider['name']} প্রোভাইডারের সাথে সংযোগ হয়নি") from exc
    text = response.text[:600]
    ok = response.is_success and (not provider.get("success_contains") or provider["success_contains"] in response.text)
    if not ok:
        raise HTTPException(status_code=502, detail=f"{provider['name']}: কল শুরু হয়নি (HTTP {response.status_code}) {text[:200]}")
    return {"mode": "api", "ok": True, "provider": provider["name"], "status_code": response.status_code, "response": text, "phone": customer["intl"]}


@router.get("/by-customer/{customer_id}", response_model=list[schemas.CallLogOut])
def list_call_logs_by_customer(
    customer_id: str, db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    _may_see_customer_calls(db, current_user, customer_id)
    return _own_logs(db, current_user, models.CallLog.customer_id == customer_id)


# ── private softphone recording history ──────────────────────────────────

class RecordingSettingsIn(BaseModel):
    enabled: bool = False
    live_text: Optional[bool] = None  # live words on the call card; None = unchanged
    ai_summary: Optional[bool] = None  # None = unchanged (older pages send only the two fields above)
    user_ids: list[str] = Field(default_factory=list, max_length=500)


class CallRecordStartIn(BaseModel):
    phone: str = Field(default="", max_length=40)
    provider: str = Field(default="", max_length=120)
    task_id: Optional[int] = None
    customer_id: Optional[str] = None
    sip_number: str = Field(default="", max_length=120)
    direction: Literal["out", "in"] = "out"  # "in" = a guest called this person's SIP number (incoming)


class CallRecordFinishIn(BaseModel):
    answered: bool = False
    seconds: int = Field(default=0, ge=0, le=24 * 60 * 60)
    cause: str = Field(default="", max_length=255)
    late_seconds: int = Field(default=0, ge=0, le=30 * 24 * 60 * 60)  # sent this long after the call ended (no network then)


def _record_out(row: models.CallRecord) -> dict:
    return {
        "id": row.id, "user_id": row.user_id, "user_name": row.user.name if row.user else "",
        "customer_id": row.customer_id, "customer_name": row.customer.full_name if row.customer else "",
        "phone": row.phone, "provider": row.provider, "sip_number": row.sip_number,
        "direction": row.direction or "out", "status": row.status, "end_cause": row.end_cause, "started_at": row.started_at,
        "answered_at": row.answered_at, "ended_at": row.ended_at, "duration_seconds": row.duration_seconds,
        "recording_available": bool(row.recording_file), "record_requested": row.record_requested,
    }


@router.get("/recording-settings")
def get_recording_settings(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """Super Admin: everything. A group admin (calls.recordings): the switches + only their own group's people, read only."""
    if not call_center.sees_team(db, current_user):
        raise HTTPException(status_code=403, detail="কল রেকর্ডিংয়ের সেটিংস দেখার অনুমতি নেই")
    enabled = db.query(models.AppSetting.value).filter(models.AppSetting.key == RECORDING_ENABLED_KEY).scalar()
    raw = db.query(models.AppSetting.value).filter(models.AppSetting.key == RECORDING_USERS_KEY).scalar() or "[]"
    try: user_ids = json.loads(raw)
    except ValueError: user_ids = []
    users = db.query(models.User).filter(models.User.is_active.is_(True), models.User.deleted_at.is_(None))
    selected_only = bool(user_ids)  # False = everyone is recorded
    team = call_center.team_user_ids(db, current_user)
    if team is not None:
        users = users.filter(models.User.id.in_(team))
        user_ids = [uid for uid in user_ids if uid in team]
    users = users.order_by(models.User.name).all()
    from .. import ai_audio, call_live_text, call_summary

    return {"enabled": str(enabled or "false").lower() == "true", "user_ids": user_ids,
            "selected_only": selected_only, "can_edit": bool(current_user.is_super_admin),
            "users": [{"id": u.id, "name": u.name} for u in users],
            "ai_summary": call_summary.enabled(db), "ai_can_hear": ai_audio.can_hear(db),
            "live_text": call_live_text.enabled(db), "live_text_key": call_live_text.config_for(db) is not None}


@router.put("/recording-settings")
def save_recording_settings(payload: RecordingSettingsIn, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    # one setting for the whole office: a group admin changing it would change every other group
    if not current_user.is_super_admin:
        raise HTTPException(status_code=403, detail="কল রেকর্ডিংয়ের সেটিংস শুধু সুপার এডমিন বদলাতে পারেন")
    for key, value, label in ((RECORDING_ENABLED_KEY, "true" if payload.enabled else "false", "Call recording enabled"),
                              (RECORDING_USERS_KEY, json.dumps(list(dict.fromkeys(payload.user_ids))), "Call recording users")):
        row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
        if row is None: db.add(models.AppSetting(key=key, value=value, label=label, category="calls", is_secret=False))
        else: row.value = value
    if payload.ai_summary is not None:
        from .. import call_summary

        call_summary.set_enabled(db, payload.ai_summary)
    if payload.live_text is not None:
        from .. import call_live_text

        call_live_text.set_enabled(db, payload.live_text)
    db.commit()
    return {"ok": True}


def incoming_match(db: Session, user: models.User, phone: str) -> dict[str, Any]:
    """Who is calling: the guest with this number — only one this person may see (same rule as the guest list) —
    and this person's open follow-up / task for that guest (the call time is filled there after the call)."""
    key = contact_keys.phone_key(phone)
    out: dict[str, Any] = {"customer_id": None, "name": "", "task_id": None}
    if len(key) < 6:
        return out
    query = db.query(models.Customer).filter(models.Customer.mobile_key == key)
    if hasattr(models.Customer, "deleted_at"):
        query = query.filter(models.Customer.deleted_at.is_(None))
    clause = permissions.customer_scope_clause(db, user)
    if clause is not None:
        query = query.filter(clause)
    guest = query.order_by(models.Customer.id).first()
    if guest is None:
        return out
    task = (db.query(models.Task).filter(models.Task.customer_id == guest.id, models.Task.assigned_to == user.id,
                                         models.Task.status != "completed")
            .order_by(models.Task.due_date.is_(None), models.Task.due_date).first())
    out.update(customer_id=guest.id, name=guest.full_name or "", task_id=task.id if task else None)
    return out


@router.get("/incoming-lookup")
def incoming_lookup(phone: str = "", db: Session = Depends(get_db), current_user: models.User = Depends(permissions.require_perm("calls.make"))):
    """Incoming call card: the caller's name (a guest this person may see) + their open follow-up."""
    return incoming_match(db, current_user, phone[:40])


@router.post("/records/start")
def start_call_record(payload: CallRecordStartIn, db: Session = Depends(get_db), current_user: models.User = Depends(permissions.require_perm("calls.make"))):
    incoming = payload.direction == "in"
    # receiving a call is never blocked by the monthly limit (the limit is for calls this person places)
    blocked = None if incoming else call_center.over_limit(db, current_user.id)
    if blocked:
        raise HTTPException(status_code=403, detail=blocked)
    customer_id, task_id = payload.customer_id, payload.task_id
    if incoming:  # the server decides who called (never a guest outside this person's scope)
        match = incoming_match(db, current_user, payload.phone)
        customer_id, task_id = match["customer_id"], match["task_id"]
    else:  # a guest / task outside this person's scope is not linked (its name would show in the call); the call itself goes on
        if customer_id and permissions.customer_access(db, current_user, customer_id) is None:
            customer_id = None
        if task_id is not None:
            try:
                _may_see_task_calls(db, current_user, task_id)
            except HTTPException:
                task_id = None
    requested = _recording_allowed(db, current_user)
    row = models.CallRecord(user_id=current_user.id, customer_id=customer_id, task_id=task_id,
                            phone=payload.phone, provider=payload.provider, sip_number=payload.sip_number,
                            direction="in" if incoming else "out",
                            record_requested=requested, started_at=models.bd_now())
    db.add(row); db.commit(); db.refresh(row)
    from .. import call_live_text

    return {"id": row.id, "record": requested, "live_text": call_live_text.ready(db)}


@router.post("/records/{record_id}/finish")
def finish_call_record(record_id: int, payload: CallRecordFinishIn, db: Session = Depends(get_db), current_user: models.User = Depends(permissions.require_perm("calls.make"))):
    row = db.get(models.CallRecord, record_id)
    if row is None or row.user_id != current_user.id: raise HTTPException(404, "কল রেকর্ড পাওয়া যায়নি")
    if row.ended_at is not None:  # a finished call stays as it ended (a second "finish" must not wipe minutes / cost)
        return {"ok": True, "record": row.record_requested}
    row.status = "answered" if payload.answered else "missed"
    row.duration_seconds, row.end_cause, row.ended_at = payload.seconds, payload.cause, models.bd_now() - timedelta(seconds=payload.late_seconds)
    if row.started_at and row.ended_at < row.started_at: row.ended_at = row.started_at
    if payload.answered and row.answered_at is None: row.answered_at = row.ended_at
    call_center.apply_price(db, row)  # কল ম্যানেজমেন্ট: the price is fixed when the call ends
    # missed incoming call → bell, so the person calls back ("Declined" = they pressed কেটে দিন themself: no bell)
    if row.direction == "in" and not payload.answered and payload.cause != "Declined":
        who = (row.customer.full_name if row.customer else "") or row.phone
        url = f"/admin/customers/{row.customer_id}" if row.customer_id else f"/admin/calls?tab=recents&q={quote(row.phone or '')}"
        db.add(models.Notification(user_id=current_user.id, type="missed_call", target_url=url,
                                   message=f"মিসড কল: {who} ({row.phone}) আপনাকে কল করেছিলেন — কল ব্যাক করুন"))
    db.commit(); return {"ok": True, "record": row.record_requested}


@router.post("/records/{record_id}/connected")
def connected_call_record(record_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(permissions.require_perm("calls.make"))):
    """The guest picked up: the live board shows "কথা বলছেন" instead of "রিং হচ্ছে"."""
    row = db.get(models.CallRecord, record_id)
    if row is None or row.user_id != current_user.id: raise HTTPException(404, "কল রেকর্ড পাওয়া যায়নি")
    if row.ended_at is None:
        row.status, row.answered_at = "talking", models.bd_now()
        db.commit()
    return {"ok": True}


class CallHoldIn(BaseModel):
    on: bool


@router.post("/records/{record_id}/hold")
def hold_call_record(record_id: int, payload: CallHoldIn, db: Session = Depends(get_db), current_user: models.User = Depends(permissions.require_perm("calls.make"))):
    """The other person is kept waiting / talked to again: the live board shows who waits and how long."""
    row = db.get(models.CallRecord, record_id)
    if row is None or row.user_id != current_user.id: raise HTTPException(404, "কল রেকর্ড পাওয়া যায়নি")
    if row.ended_at is None:
        row.held_at = (row.held_at or models.bd_now()) if payload.on else None
        db.commit()
    return {"ok": True}


@router.post("/records/{record_id}/audio")
async def upload_call_audio(record_id: int, background: BackgroundTasks, file: UploadFile = File(...), db: Session = Depends(get_db), current_user: models.User = Depends(permissions.require_perm("calls.make"))):
    row = db.get(models.CallRecord, record_id)
    if row is None or row.user_id != current_user.id or not row.record_requested: raise HTTPException(404, "রেকর্ডিং অনুমোদিত নয়")
    if file.content_type not in {"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav"}: raise HTTPException(400, "অডিও ফরম্যাট সঠিক নয়")
    os.makedirs(settings.call_recordings_dir, exist_ok=True)
    ext = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/mpeg": ".mp3", "audio/wav": ".wav"}[file.content_type]
    name = f"{record_id}-{uuid.uuid4().hex}{ext}"; path = os.path.join(settings.call_recordings_dir, name)
    data = await file.read(100 * 1024 * 1024 + 1)
    if len(data) > 100 * 1024 * 1024: raise HTTPException(413, "রেকর্ডিং সর্বোচ্চ 100 MB")
    with open(path, "wb") as output: output.write(data)
    row.recording_file, row.recording_size, row.recording_mime = name, len(data), file.content_type; db.commit()
    from .. import call_summary  # AI সারাংশ when the call setting is on (a suggestion only — nothing else changes)

    if call_summary.enabled(db):
        background.add_task(call_summary.run_in_background, row.id)
    return {"ok": True}


@router.get("/records")
def list_call_records(limit: int = 100, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    _recording_admin(current_user)
    # same group rule as কল ম্যানেজমেন্ট: a group admin never sees another group's calls
    rows = (call_center.scope_query(db.query(models.CallRecord), db, current_user)
            .order_by(models.CallRecord.started_at.desc()).limit(max(1, min(limit, 500))).all())
    return [_record_out(row) for row in rows]


@router.get("/records/{record_id}/audio")
def get_call_audio(record_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    _recording_admin(current_user)
    row = call_center.scope_query(db.query(models.CallRecord), db, current_user).filter(models.CallRecord.id == record_id).first()
    path = os.path.join(settings.call_recordings_dir, row.recording_file or "") if row else ""
    if not row or not row.recording_file or not os.path.isfile(path): raise HTTPException(404, "রেকর্ডিং পাওয়া যায়নি")
    return FileResponse(path, media_type=row.recording_mime or "audio/webm", filename=f"call-{record_id}{os.path.splitext(path)[1]}")
