import logging
import os
import json
from datetime import datetime
import re
import ipaddress
import socket
from typing import Literal, Optional
from urllib.parse import quote, urlparse

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app import analytics, docs_store, llm_usage, models
from app.agent import actions as agent_actions, app_map, retrieval
from app.auth import get_current_user
from app.database import get_db
from app.permissions import get_effective_permissions, managed_group_ids, scope_projects, visible_group_ids
from app import permissions
from app.schemas import AgentChatResponse

router = APIRouter(prefix="/api/agent", tags=["agent"])
logger = logging.getLogger(__name__)

Provider = Literal["anthropic", "openai_compatible", "gemini"]

PROVIDER_DEFAULTS = {
    "anthropic": {
        "endpoint": "https://api.anthropic.com",
        "model": "claude-haiku-4-5-20251001",
    },
    "openai_compatible": {
        "endpoint": "https://api.openai.com/v1",
        "model": "gpt-5-nano",
    },
    "gemini": {
        "endpoint": "https://generativelanguage.googleapis.com/v1beta",
        "model": "gemini-3.1-flash-lite",
    },
}

SETTING_KEYS = {
    "provider": "agent_provider",
    "model": "agent_model",
    "endpoint": "agent_api_endpoint",
    "api_key": "agent_api_key",
    "widget_enabled": "ai_widget_enabled",
    "access_guests": "ai_access_guests",
    "access_customers": "ai_access_customers",
    "access_events": "ai_access_events",
    "access_communicators": "ai_access_communicators",
    "access_tasks": "ai_access_tasks",
    "access_reports": "ai_access_reports",
    "access_registrations": "ai_access_registrations",
    "access_social": "ai_access_social",
}

AI_ACCESS_KEYS = (
    ("guests", SETTING_KEYS["access_guests"]),
    ("customers", SETTING_KEYS["access_customers"]),
    ("events", SETTING_KEYS["access_events"]),
    ("communicators", SETTING_KEYS["access_communicators"]),
    ("tasks", SETTING_KEYS["access_tasks"]),
    ("reports", SETTING_KEYS["access_reports"]),
    ("registrations", SETTING_KEYS["access_registrations"]),
    ("social", SETTING_KEYS["access_social"]),
)


# how much of the conversation the AI chat sends back (user + assistant messages); an assistant message also carries
# what it looked up (widget_agent.memo). Was 8 messages of bare text: follow-ups lost the thread (bug 18 Dec 2026).
HISTORY_TURNS = 20
TURNS_BUDGET = 60_000  # characters of earlier conversation + this question's tool rounds given to the model


MESSAGE_CHARS = 12_000  # one message to the AI chat; 4000 cut a pasted Q&A list without a word (22 Dec 2026)


class AgentChatTurn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    text: str = Field(default="", max_length=MESSAGE_CHARS)


class AgentChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=MESSAGE_CHARS)
    # last few turns so follow-ups ("এদের মধ্যে ঢাকার কারা?", "আরও বিস্তারিত বলো") work
    history: list[AgentChatTurn] = Field(default_factory=list, max_length=HISTORY_TURNS)
    current_page: str = Field(default="", max_length=300)  # where the user is in the app
    tool: Optional[Literal["search_filter"]] = None
    # which entry of the AI key list answers (the chat's model chip); None = the usual one. Only when this person's
    # AI chat follows the main key list; an unknown / switched-off key is refused.
    key_id: Optional[str] = Field(default=None, max_length=64)
    # which model of that key (the chat's model menu); None = the key's own default. Only a model this person may use.
    model: Optional[str] = Field(default=None, max_length=200)


class AgentRunTurn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    text: str = Field(default="", max_length=16000)


class AgentRunState(BaseModel):
    """What the widget sends back for the next round of the agent loop (routers/agent.agent_run)."""
    question: str = Field(default="", max_length=MESSAGE_CHARS)
    turns: list[AgentRunTurn] = Field(default_factory=list, max_length=40)
    current: str = Field(default="", max_length=20000)
    round: int = Field(default=2, ge=2, le=12)
    graph: Literal["", "drawn", "nudged"] = ""  # a graph was shown / the model was reminded once that one was asked for
    checked: bool = False  # the answer check (agent/answer_check.py) ran: once per question
    asked_at: int = Field(default=0, ge=0, le=40)  # turns before this question


class AgentAttachment(BaseModel):
    """A file from the person's computer, already read to text by POST /api/agent/attach."""
    name: str = Field(default="", max_length=200)
    kind: str = Field(default="document", max_length=20)
    text: str = Field(default="", max_length=20000)


class AgentRunIn(BaseModel):
    message: str = Field(default="", max_length=MESSAGE_CHARS)
    history: list[AgentChatTurn] = Field(default_factory=list, max_length=HISTORY_TURNS)
    current_page: str = Field(default="", max_length=300)
    key_id: Optional[str] = Field(default=None, max_length=64)
    model: Optional[str] = Field(default=None, max_length=200)
    state: Optional[AgentRunState] = None
    # "page" = the full-page AI chat: a page is offered as a button there instead of opening over the chat
    surface: Literal["widget", "page"] = "widget"
    attachments: list[AgentAttachment] = Field(default_factory=list, max_length=5)
    # the saved chat this question belongs to: its summary of older messages goes to the model (chat_summary.py)
    chat_id: str = Field(default="", max_length=40)
    # the AI side panel (19 Dec 2026): what the person sees on the page right now (title, headings, a short text), and
    # ইনকগনিটো = this chat is not saved and nothing is remembered from it (memory neither read nor written)
    page_context: str = Field(default="", max_length=2000)
    # the boxes ([b1] label = value) and buttons of that page (20 Dec 2026): the AI explains / fills them (fill_form),
    # never presses send / submit
    page_controls: str = Field(default="", max_length=10000)  # a long form (daily report) has 40+ boxes
    incognito: bool = False


class WidgetSendPreviewIn(BaseModel):
    platform: Literal["telegram", "messenger", "whatsapp", "email", "team", "notify"]
    account: str = Field(default="", max_length=200)
    to: list[str] = Field(default_factory=list, max_length=20)
    text: str = Field(default="", max_length=4000)
    subject: str = Field(default="", max_length=200)


def _resolves_to_unsafe_address(hostname: str) -> bool:
    """True if `hostname` is (or resolves to) a private/internal/loopback/link-local
    address — including 127.0.0.1, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16,
    169.254.0.0/16 (cloud metadata range) and "localhost".

    Resolves the hostname first (rather than only pattern-matching it) so a
    public-looking hostname that's been pointed at an internal IP — accidentally
    or via DNS rebinding — is still caught.
    """
    host = (hostname or "").strip().lower().rstrip(".")
    if not host:
        return True
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return True  # can't resolve -> reject; never let an unresolvable host through
    for info in infos:
        raw_ip = info[4][0].split("%", 1)[0]  # strip an IPv6 zone id, if present
        try:
            ip = ipaddress.ip_address(raw_ip)
        except ValueError:
            return True
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            return True
    return False


class AgentConfigUpdate(BaseModel):
    provider: Provider
    model: str = Field(min_length=1, max_length=200)
    endpoint: str = Field(min_length=1, max_length=1000)
    api_key: str = Field(default="", max_length=4000)

    @field_validator("model", "endpoint")
    @classmethod
    def strip_value(cls, value: str) -> str:
        return value.strip()

    @field_validator("endpoint")
    @classmethod
    def validate_endpoint(cls, value: str) -> str:
        return _check_endpoint(value)


def _check_endpoint(value: str) -> str:
    """An AI address must be public https (no localhost / private network: a key must never reach those)."""
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("AI API endpoint অবশ্যই https:// দিয়ে শুরু হতে হবে")
    if _resolves_to_unsafe_address(parsed.hostname or ""):
        raise ValueError("AI API endpoint কোনো প্রাইভেট/ইন্টারনাল ঠিকানা (localhost/127.0.0.1/10.x/172.16-31.x/192.168.x/169.254.x) হতে পারবে না")
    return value.rstrip("/")


class AgentServiceConfigUpdate(AgentConfigUpdate):
    scope: Literal["personal", "group", "global"]
    group_id: str | None = None
    enabled: bool = False
    allowed_user_ids: list[str] = Field(default_factory=list, max_length=5000)
    # True = no key of its own: this service uses the app's main AI key / model (সেটিংস → AI মডেল ও API কী).
    # Who may use it is still only the people chosen here.
    use_main: bool = False


def _settings_map(db: Session) -> dict[str, str]:
    keys = set(SETTING_KEYS.values())
    rows = db.query(models.AppSetting).filter(models.AppSetting.key.in_(keys)).all()
    return {row.key: row.value or "" for row in rows}


def _key_config(item: dict) -> dict:
    """One entry of the AI key list as a call config."""
    provider = item.get("provider") or "anthropic"
    if provider not in PROVIDER_DEFAULTS:
        provider = "anthropic"
    defaults = PROVIDER_DEFAULTS[provider]
    return {
        "provider": provider,
        "model": item.get("model") or defaults["model"],
        "endpoint": (item.get("endpoint") or defaults["endpoint"]).rstrip("/"),
        "api_key": item.get("api_key") or "",
    }


def _resolved_config(db: Session) -> dict:
    """The main AI: the first switched-on entry of the key list (AI মডেল ও API কী); the other switched-on
    entries ride along as `fallbacks` (tried by _call_llm when the main one fails). No list yet → .env keys."""
    from .. import ai_keys

    if ai_keys.has_list(db):
        active = ai_keys.enabled(db)
        if not active:  # every key switched off: no model
            return {**_key_config({}), "key_id": "", "key_name": "", "fallbacks": []}
        main = active[0]
        return {**_key_config(main), "key_id": main["id"], "key_name": main.get("name") or "",
                "fallbacks": [_key_config(item) for item in active[1:]]}
    return {**_env_config(db), "key_id": "", "key_name": "", "fallbacks": []}


def _env_config(db: Session) -> dict[str, str]:
    stored = _settings_map(db)
    provider = stored.get(SETTING_KEYS["provider"]) or os.getenv("AI_PROVIDER", "anthropic")
    if provider not in PROVIDER_DEFAULTS:
        provider = "anthropic"
    defaults = PROVIDER_DEFAULTS[provider]
    return {
        "provider": provider,
        "model": stored.get(SETTING_KEYS["model"]) or os.getenv("AI_MODEL", defaults["model"]),
        "endpoint": (
            stored.get(SETTING_KEYS["endpoint"])
            or os.getenv("AI_API_ENDPOINT", defaults["endpoint"])
        ).rstrip("/"),
        "api_key": (
            stored.get(SETTING_KEYS["api_key"])
            or os.getenv("AI_API_KEY")
            or (os.getenv("ANTHROPIC_API_KEY") if provider == "anthropic" else "")
            or (os.getenv("OPENAI_API_KEY") if provider == "openai_compatible" else "")
            or (os.getenv("GEMINI_API_KEY") if provider == "gemini" else "")
            or ""
        ),
    }


SERVICE_FIELDS = ("provider", "model", "endpoint", "api_key", "enabled", "allowed_users", "use_main")


def _service_prefix(scope: str, scope_id: str = "") -> str:
    return f"agent_service_{scope}_{scope_id}_" if scope_id else f"agent_service_{scope}_"


def _service_values(db: Session, scope: str, scope_id: str = "") -> dict[str, str]:
    prefix = _service_prefix(scope, scope_id)
    keys = [prefix + field for field in SERVICE_FIELDS]
    rows = db.query(models.AppSetting).filter(models.AppSetting.key.in_(keys)).all()
    return {row.key.removeprefix(prefix): row.value or "" for row in rows}


def _service_config(values: dict[str, str]) -> dict[str, str]:
    provider = values.get("provider") or "anthropic"
    if provider not in PROVIDER_DEFAULTS:
        provider = "anthropic"
    defaults = PROVIDER_DEFAULTS[provider]
    return {
        "provider": provider,
        "model": values.get("model") or defaults["model"],
        "endpoint": (values.get("endpoint") or defaults["endpoint"]).rstrip("/"),
        "api_key": values.get("api_key") or "",
    }


def _uses_main(values: dict[str, str]) -> bool:
    return (values.get("use_main") or "").strip().lower() in {"1", "true", "yes", "on"}


def _service_effective(db: Session, values: dict[str, str]) -> dict[str, str]:
    """The provider / model / key a service really calls: its own, or the main one when it follows it."""
    return _resolved_config(db) if _uses_main(values) else _service_config(values)


def _service_has_key(db: Session, values: dict[str, str]) -> bool:
    return bool(_service_effective(db, values)["api_key"])


def _allowed_users(values: dict[str, str]) -> set[str]:
    try:
        parsed = json.loads(values.get("allowed_users") or "[]")
        return {str(value) for value in parsed if value}
    except (TypeError, ValueError):
        return set()


def _resolved_config_for_user(db: Session, user: models.User) -> tuple[dict[str, str], str]:
    """Resolve the API credential without ever broadening its configured scope.

    A user's own credential wins, followed by an explicitly granted group
    credential, then an explicitly granted global credential. Empty grant lists
    grant nobody; this makes AI API service access opt-in by default.
    """
    personal = _service_values(db, "personal", user.id)
    if _setting_enabled(personal, "enabled") and _service_has_key(db, personal):
        return _service_effective(db, personal), "personal"
    return _shared_config_for_user(db, user)


def _shared_config_for_user(db: Session, user: models.User) -> tuple[dict[str, str], str]:
    """The key a Super Admin set up that this person was given: their group's, else the one for everyone."""
    memberships = (
        db.query(models.GroupMember)
        .filter(models.GroupMember.user_id == user.id)
        .order_by(models.GroupMember.id.asc())
        .all()
    )
    for membership in memberships:
        group_values = _service_values(db, "group", membership.group_id)
        if (
            _setting_enabled(group_values, "enabled")
            and user.id in _allowed_users(group_values)
            and _service_has_key(db, group_values)
        ):
            return _service_effective(db, group_values), f"group:{membership.group_id}"

    global_values = _service_values(db, "global")
    if (
        _setting_enabled(global_values, "enabled")
        and (user.is_super_admin or user.id in _allowed_users(global_values))
        and _service_has_key(db, global_values)
    ):
        return _service_effective(db, global_values), "global"
    return _service_config({}), "none"


def _setting_enabled(stored: dict[str, str], key: str, default: bool = False) -> bool:
    value = (stored.get(key) or "").strip().lower()
    if not value:
        return default
    return value in {"1", "true", "yes", "on"}


def _resolved_ai_access(stored: dict[str, str]) -> dict[str, bool]:
    guests_enabled = _setting_enabled(stored, SETTING_KEYS["access_guests"], default=True) or _setting_enabled(stored, SETTING_KEYS["access_customers"], default=True)
    return {
        "guests": guests_enabled,
        "customers": guests_enabled,
        "events": _setting_enabled(stored, SETTING_KEYS["access_events"], default=True),
        "communicators": _setting_enabled(stored, SETTING_KEYS["access_communicators"], default=True),
        "tasks": _setting_enabled(stored, SETTING_KEYS["access_tasks"], default=True),
        "reports": _setting_enabled(stored, SETTING_KEYS["access_reports"], default=True),
        "registrations": _setting_enabled(stored, SETTING_KEYS["access_registrations"], default=True),
        "social": _setting_enabled(stored, SETTING_KEYS["access_social"], default=True),
    }


# The agent may only ever read what the *user* may read. Each AI resource is tied
# to the permission that guards the same data in the normal UI.
RESOURCE_PERMISSION = {
    "guests": "guests.view",
    "customers": "guests.view",
    "events": "events.view",
    "communicators": "users.view_contacts",
    "tasks": "tasks.view",
    "reports": "reports.view",
    "registrations": "events.registrations",
    "social": "social.view",
}
USER_TOGGLE_RESOURCES = ("guests", "events", "communicators", "tasks", "reports", "registrations", "social")


def _can_use_widget(db: Session, current_user: models.User, stored: dict[str, str]) -> bool:
    return bool(
        current_user
        and current_user.is_active
        and "ai_widget.use" in get_effective_permissions(db, current_user)
    )


def _user_disabled_resources(db: Session, user_id: str) -> set[str]:
    rows = (
        db.query(models.AgentPermission)
        .filter(models.AgentPermission.user_id == user_id, models.AgentPermission.access_level == "none")
        .all()
    )
    return {r.resource_name for r in rows}


def _user_ai_access(db: Session, user: models.User, stored: dict[str, str]) -> dict[str, bool]:
    """org-wide switch  AND  the user's own permission  AND  the user's own toggle."""
    org = _resolved_ai_access(stored)
    perms = get_effective_permissions(db, user)
    disabled = _user_disabled_resources(db, user.id)
    out: dict[str, bool] = {}
    for resource, enabled in org.items():
        needed = RESOURCE_PERMISSION.get(resource)
        allowed = needed is None or needed in perms
        key = "guests" if resource == "customers" else resource
        out[resource] = bool(enabled and allowed and key not in disabled)
    return out


def _upsert_setting(
    db: Session,
    *,
    key: str,
    label: str,
    value: str,
    is_secret: bool = False,
) -> None:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    if row is None:
        db.add(
            models.AppSetting(
                key=key,
                label=label,
                category="ai",
                is_secret=is_secret,
                value=value,
            )
        )
        return
    row.label = label
    row.category = "ai"
    row.is_secret = is_secret
    row.value = value


@router.get("/config")
def get_agent_config(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    config, service_source = _resolved_config_for_user(db, current_user)
    stored = _settings_map(db)
    main = _resolved_config(db)
    return {
        "main": {"provider": main["provider"], "model": main["model"], "endpoint": main["endpoint"],
                 "has_api_key": bool(main["api_key"]), "key_name": main.get("key_name") or ""},
        "provider": config["provider"],
        "model": config["model"],
        "endpoint": config["endpoint"],
        "has_api_key": bool(config["api_key"]),
        "can_manage": permissions.has_perm(db, current_user, "ai.setup"),
        "service_access": service_source != "none",
        "service_source": service_source,
        "widget_enabled": True,
        "can_use_widget": _can_use_widget(db, current_user, stored),
        "resource_access": _user_ai_access(db, current_user, stored),
    }


@router.put("/config")
def update_agent_config(
    payload: AgentConfigUpdate,
    db: Session = Depends(get_db),
    _current_user: models.User = Depends(permissions.require_perm("ai.setup")),
):
    from .. import ai_keys

    items = ai_keys.load(db)
    target = next((item for item in items if item.get("enabled")), items[0] if items else None)
    if target is None:
        if not payload.api_key and payload.provider != "openai_compatible":
            raise HTTPException(status_code=400, detail="API key দিন।")
        target = _new_key_item("মূল কী", payload.provider, payload.endpoint, payload.model, payload.api_key, True)
        items.append(target)
    else:
        _apply_key_update(target, payload.provider, payload.endpoint, payload.model, payload.api_key)
        target["enabled"] = True
    ai_keys.save(db, items)
    db.commit()
    config = _resolved_config(db)
    stored = _settings_map(db)
    return {
        "provider": config["provider"],
        "model": config["model"],
        "endpoint": config["endpoint"],
        "has_api_key": bool(config["api_key"]),
        "can_manage": True,
        "widget_enabled": True,
        "can_use_widget": True,
        "resource_access": _resolved_ai_access(stored),
    }


@router.post("/config/test")
async def test_agent_config(
    db: Session = Depends(get_db),
    _current_user: models.User = Depends(permissions.require_perm("ai.setup")),
):
    """Send one tiny message to the saved AI provider: is the key / model / endpoint working? (key never returned)"""
    import time

    config = {**_resolved_config(db), "fallbacks": []}
    return await _test_config(config)


async def _test_config(config: dict) -> dict:
    import time

    if not config["api_key"] and config["provider"] != "openai_compatible":
        return {"ok": False, "error": "API key দেওয়া নেই।", "provider": config["provider"], "model": config["model"]}
    started = time.monotonic()
    try:
        reply = await _call_llm(config, "Reply with the single word: OK", "You are a connection test. Answer in one word.")
    except Exception as exc:  # noqa: BLE001 - shown to the admin as is (no secret inside)
        detail = getattr(getattr(exc, "response", None), "text", "") or str(exc)
        if config["api_key"]:
            detail = detail.replace(config["api_key"], "***")  # e.g. Gemini puts the key in the URL
        return {"ok": False, "error": f"{type(exc).__name__}: {detail}"[:400], "provider": config["provider"], "model": config["model"]}
    return {"ok": True, "reply": (reply or "").strip()[:80], "ms": int((time.monotonic() - started) * 1000),
            "provider": config["provider"], "model": config["model"]}


class AiKeyIn(AgentConfigUpdate):
    name: str = Field(min_length=1, max_length=100)  # project / API name or number
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("নাম / প্রজেক্ট নম্বর দিন")
        return value


class AiKeyEnabledIn(BaseModel):
    enabled: bool


class AiKeyMoveIn(BaseModel):
    direction: Literal["up", "down"]


def _new_key_item(name: str, provider: str, endpoint: str, model: str, api_key: str, enabled: bool) -> dict:
    import uuid
    from datetime import datetime

    now = datetime.utcnow().isoformat()
    return {"id": uuid.uuid4().hex[:12], "name": name, "provider": provider, "endpoint": endpoint.rstrip("/"),
            "model": model, "api_key": api_key.strip(), "enabled": enabled, "created_at": now, "updated_at": now}


def _apply_key_update(item: dict, provider: str, endpoint: str, model: str, api_key: str) -> None:
    from datetime import datetime

    new_key = (api_key or "").strip()
    old_host = urlparse(item.get("endpoint") or PROVIDER_DEFAULTS.get(item.get("provider") or "", {}).get("endpoint", "")).hostname
    if not new_key and item.get("api_key") and old_host != urlparse(endpoint).hostname:
        # a saved key must never be sent to a server it was not typed in for
        raise HTTPException(status_code=400, detail="AI ঠিকানা বদলানো হয়েছে — নিরাপত্তার জন্য API কী আবার দিন।")
    item.update({"provider": provider, "endpoint": endpoint.rstrip("/"), "model": model,
                 "updated_at": datetime.utcnow().isoformat()})
    if new_key:
        item["api_key"] = new_key


def _key_list_out(db: Session) -> dict:
    from .. import ai_keys

    items = ai_keys.load(db)
    main_id = _resolved_config(db).get("key_id") or ""
    return {"keys": [ai_keys.public(item, main_id) for item in items], "main_id": main_id}


def _key_or_404(items: list[dict], key_id: str) -> dict:
    from .. import ai_keys

    item = ai_keys.find(items, key_id)
    if item is None:
        raise HTTPException(status_code=404, detail="API কী পাওয়া যায়নি।")
    return item


class TaskModelsIn(BaseModel):
    # {task: {"key_id", "model"}}; a task left out = the main AI
    choices: dict[str, dict[str, str]] = Field(default_factory=dict)


@router.get("/task-models")
def get_task_models(db: Session = Depends(get_db), _user: models.User = Depends(permissions.require_perm("ai.setup"))):
    """Which model does which work (ai_task_models.py): every task, its choice, the keys / models to pick from."""
    from .. import ai_task_models

    out = ai_task_models.overview(db)
    db.commit()
    return out


@router.put("/task-models")
def put_task_models(payload: TaskModelsIn, db: Session = Depends(get_db),
                    _user: models.User = Depends(permissions.require_perm("ai.setup"))):
    from .. import ai_keys, ai_models, ai_task_models

    active = {k["id"]: k for k in ai_keys.enabled(db)}
    clean = {}
    for task, choice in (payload.choices or {}).items():
        if task not in ai_task_models.TASK_KEYS or not (choice or {}).get("key_id"):
            continue
        item = active.get(choice["key_id"])
        if item is None:
            raise HTTPException(status_code=400, detail="এই কী চালু নেই — চালু কী থেকে বাছুন।")
        model = (choice.get("model") or "").strip() or _key_config(item)["model"]
        if model not in {m["id"] for m in ai_models.offered(item) if m.get("enabled", True)}:
            raise HTTPException(status_code=400, detail=f"“{model}” এই কী-র চালু মডেলের তালিকায় নেই।")
        clean[task] = {"key_id": item["id"], "model": model}
    ai_task_models.save(db, clean)
    return ai_task_models.overview(db)


@router.get("/keys")
def list_ai_keys(db: Session = Depends(get_db), _user: models.User = Depends(permissions.require_perm("ai.setup"))):
    """The main AI key list (keys themselves are never returned — only the last 4 characters)."""
    out = _key_list_out(db)
    db.commit()  # the old single key may just have moved into the list
    return out


@router.post("/keys")
def add_ai_key(payload: AiKeyIn, db: Session = Depends(get_db),
               _user: models.User = Depends(permissions.require_perm("ai.setup"))):
    from .. import ai_keys

    if not payload.api_key.strip() and payload.provider != "openai_compatible":
        raise HTTPException(status_code=400, detail="API কী দিন।")
    items = ai_keys.load(db)
    if len(items) >= 50:
        raise HTTPException(status_code=400, detail="সর্বোচ্চ ৫০টি API কী রাখা যায়।")
    items.append(_new_key_item(payload.name, payload.provider, payload.endpoint, payload.model, payload.api_key,
                               payload.enabled))
    ai_keys.save(db, items)
    db.commit()
    return _key_list_out(db)


@router.put("/keys/{key_id}")
def edit_ai_key(key_id: str, payload: AiKeyIn, db: Session = Depends(get_db),
                _user: models.User = Depends(permissions.require_perm("ai.setup"))):
    """Edit every field; an empty key keeps the saved one (only while the address stays the same)."""
    from .. import ai_keys

    items = ai_keys.load(db)
    item = _key_or_404(items, key_id)
    _apply_key_update(item, payload.provider, payload.endpoint, payload.model, payload.api_key)
    item["name"] = payload.name
    item["enabled"] = payload.enabled
    ai_keys.save(db, items)
    db.commit()
    return _key_list_out(db)


@router.patch("/keys/{key_id}/enabled")
def switch_ai_key(key_id: str, payload: AiKeyEnabledIn, db: Session = Depends(get_db),
                  _user: models.User = Depends(permissions.require_perm("ai.setup"))):
    from .. import ai_keys

    items = ai_keys.load(db)
    item = _key_or_404(items, key_id)
    if payload.enabled and not item.get("api_key") and item.get("provider") != "openai_compatible":
        raise HTTPException(status_code=400, detail="এই কী-তে API কী নেই — আগে সম্পাদনা করে কী দিন।")
    item["enabled"] = payload.enabled
    ai_keys.save(db, items)
    db.commit()
    return _key_list_out(db)


@router.post("/keys/{key_id}/move")
def move_ai_key(key_id: str, payload: AiKeyMoveIn, db: Session = Depends(get_db),
                _user: models.User = Depends(permissions.require_perm("ai.setup"))):
    """Order decides: the first switched-on key is the main one, the next ones are backups."""
    from .. import ai_keys

    items = ai_keys.load(db)
    index = items.index(_key_or_404(items, key_id))
    other = index - 1 if payload.direction == "up" else index + 1
    if 0 <= other < len(items):
        items[index], items[other] = items[other], items[index]
        ai_keys.save(db, items)
        db.commit()
    return _key_list_out(db)


@router.delete("/keys/{key_id}")
def delete_ai_key(key_id: str, db: Session = Depends(get_db),
                  _user: models.User = Depends(permissions.require_perm("ai.setup"))):
    from .. import ai_keys

    items = ai_keys.load(db)
    item = _key_or_404(items, key_id)
    items.remove(item)
    ai_keys.save(db, items)
    db.commit()
    return _key_list_out(db)


@router.post("/keys/{key_id}/test")
async def test_ai_key(key_id: str, db: Session = Depends(get_db),
                      _user: models.User = Depends(permissions.require_perm("ai.setup"))):
    """Is this one key / model working? (no backups; the key is never returned)"""
    from .. import ai_keys

    item = _key_or_404(ai_keys.load(db), key_id)
    out = await _test_config({**_key_config(item), "fallbacks": []})
    if out.get("ok") and not item.get("models"):  # a working key: its model list comes along (best effort)
        try:
            await _load_key_models(db, key_id)
        except HTTPException:
            pass
    return out


# ── every model of a key + who may use it (ai_models.py) ─────────────────────

class KeyModelIn(BaseModel):
    model_id: str = Field(min_length=1, max_length=200)
    enabled: Optional[bool] = None
    roles: Optional[list[str]] = Field(default=None, max_length=50)
    users: Optional[list[str]] = Field(default=None, max_length=500)


class KeyModelsBulkIn(BaseModel):
    enabled: bool
    ids: Optional[list[str]] = Field(default=None, max_length=1000)  # None = every model of the key


async def _load_key_models(db: Session, key_id: str) -> dict:
    from .. import ai_keys, ai_models

    items = ai_keys.load(db)
    item = _key_or_404(items, key_id)
    entry = _key_config(item)
    if not entry["api_key"] and item.get("provider") != "openai_compatible":
        raise HTTPException(status_code=400, detail="এই কী-তে API কী নেই — আগে সম্পাদনা করে কী দিন।")
    fetched = await _provider_models_or_400(entry["provider"], entry["endpoint"], entry["api_key"])
    item["models"] = ai_models.merge(item.get("models"), fetched, entry["model"])
    ai_keys.save(db, items)
    db.commit()
    return _key_list_out(db)


@router.post("/keys/{key_id}/models/load")
async def load_key_models(key_id: str, db: Session = Depends(get_db),
                          _user: models.User = Depends(permissions.require_perm("ai.setup"))):
    """"মডেল লোড করুন": the provider's current list; switches and people set before are kept."""
    return await _load_key_models(db, key_id)


@router.patch("/keys/{key_id}/models")
def update_key_model(key_id: str, payload: KeyModelIn, db: Session = Depends(get_db),
                     _user: models.User = Depends(permissions.require_perm("ai.setup"))):
    """One model: on / off, and who may use it (roles of the Roles page and / or named people; both empty = everyone)."""
    from .. import ai_keys, ai_models

    items = ai_keys.load(db)
    item = _key_or_404(items, key_id)
    listed = ai_models.offered(item)
    entry = next((m for m in listed if m["id"] == payload.model_id), None)
    if entry is None:
        raise HTTPException(status_code=404, detail="এই কী-তে এই মডেল নেই — আগে মডেল লোড করুন।")
    if payload.enabled is not None:
        entry["enabled"] = payload.enabled
    if payload.roles is not None:
        known = {k for (k,) in db.query(models.Role.key)}
        bad = [r for r in payload.roles if r not in known]
        if bad:
            raise HTTPException(status_code=400, detail="অজানা রোল: " + ", ".join(bad))
        entry["roles"] = list(dict.fromkeys(payload.roles))
    if payload.users is not None:
        ids = list(dict.fromkeys(payload.users))
        found = {u for (u,) in db.query(models.User.id).filter(models.User.id.in_(ids or ["-"]))}
        if set(ids) - found:
            raise HTTPException(status_code=400, detail="তালিকার কিছু ব্যবহারকারী পাওয়া যায়নি।")
        entry["users"] = ids
    item["models"] = ai_models.clean(listed)
    ai_keys.save(db, items)
    db.commit()
    return _key_list_out(db)


@router.post("/keys/{key_id}/models/bulk")
def bulk_key_models(key_id: str, payload: KeyModelsBulkIn, db: Session = Depends(get_db),
                    _user: models.User = Depends(permissions.require_perm("ai.setup"))):
    """"সব চালু / সব বন্ধ" (or only the given ids)."""
    from .. import ai_keys, ai_models

    items = ai_keys.load(db)
    item = _key_or_404(items, key_id)
    listed = ai_models.offered(item)
    wanted = set(payload.ids) if payload.ids is not None else None
    for m in listed:
        if wanted is None or m["id"] in wanted:
            m["enabled"] = payload.enabled
    item["models"] = ai_models.clean(listed)
    ai_keys.save(db, items)
    db.commit()
    return _key_list_out(db)


@router.get("/model-access-options")
def model_access_options(db: Session = Depends(get_db),
                         _user: models.User = Depends(permissions.require_perm("ai.setup"))):
    """What a model's "কে ব্যবহার করবে" can name: the Roles page's roles and active people."""
    roles = [{"key": r.key, "name": r.name} for r in db.query(models.Role).order_by(models.Role.is_system.desc(), models.Role.name)]
    users = [{"id": u.id, "name": u.name or u.username or u.email, "sub": u.email or u.username or ""}
             for u in db.query(models.User).filter(models.User.is_active.is_(True), models.User.deleted_at.is_(None))
             .order_by(models.User.name).limit(2000)]
    return {"roles": roles, "users": users}


class ModelListIn(BaseModel):
    provider: Provider
    endpoint: str = Field(min_length=1, max_length=1000)
    api_key: str = Field(default="", max_length=4000)
    # whose saved key to use when none is typed: the main one, or a service's
    source: Literal["main", "personal", "group", "global"] = "main"
    group_id: str | None = None
    key_id: str | None = Field(default=None, max_length=40)  # an entry of the main key list (its saved key)

    @field_validator("endpoint")
    @classmethod
    def validate_endpoint(cls, value: str) -> str:
        return _check_endpoint(value.strip())


def _saved_key_for(db: Session, user: models.User, payload: ModelListIn) -> tuple[str, str]:
    """(key, endpoint it was saved for) — only a key this person is allowed to manage."""
    if payload.source == "main":
        if not permissions.has_perm(db, user, "ai.setup"):
            raise HTTPException(status_code=403, detail="AI মডেল/API setup পরিচালনার অনুমতি নেই।")
        if payload.key_id:
            from .. import ai_keys

            item = ai_keys.find(ai_keys.load(db), payload.key_id)
            if item is None:
                raise HTTPException(status_code=404, detail="API কী পাওয়া যায়নি।")
            entry = _key_config(item)
            return entry["api_key"], entry["endpoint"]
        main = _resolved_config(db)
        return main["api_key"], main["endpoint"]
    if payload.source == "personal":
        values = _service_values(db, "personal", user.id)
    elif payload.source == "group":
        managed = None if permissions.has_perm(db, user, "ai.setup") else managed_group_ids(db, user)
        if not payload.group_id or (managed is not None and payload.group_id not in managed):
            raise HTTPException(status_code=403, detail="এই গ্রুপের AI API পরিচালনার অনুমতি নেই।")
        values = _service_values(db, "group", payload.group_id)
    else:
        if not permissions.has_perm(db, user, "ai.setup"):
            raise HTTPException(status_code=403, detail="AI মডেল/API setup পরিচালনার অনুমতি নেই।")
        values = _service_values(db, "global")
    config = _service_config(values)
    return config["api_key"], config["endpoint"]


@router.post("/models")
async def list_provider_models(
    payload: ModelListIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Every model the key can use, asked from the provider itself (no fixed list). The key typed in the form is
    used, or the saved one — a saved key is only ever sent to the address it was saved for."""
    if payload.source != "personal" and not permissions.has_perm(db, current_user, "ai.setup"):
        raise HTTPException(status_code=403, detail="AI মডেল/API setup পরিচালনার অনুমতি নেই।")
    key = payload.api_key.strip()
    if not key:
        key, saved_endpoint = _saved_key_for(db, current_user, payload)
        if key and urlparse(saved_endpoint).hostname != urlparse(payload.endpoint).hostname:
            raise HTTPException(status_code=400, detail="সংরক্ষিত কী অন্য ঠিকানার জন্য — এই ঠিকানার জন্য কী লিখুন।")
    if not key and payload.provider != "openai_compatible":
        raise HTTPException(status_code=400, detail="মডেলের তালিকা আনতে API কী দিন।")
    return {"provider": payload.provider, "models": await _provider_models_or_400(payload.provider, payload.endpoint, key)}


async def _provider_models_or_400(provider: str, endpoint: str, key: str) -> list[dict]:
    try:
        return await _fetch_provider_models(provider, endpoint, key)
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        reason = {401: "API কী ঠিক নয়", 403: "এই কী-তে মডেলের তালিকা দেখার অনুমতি নেই", 404: "এই ঠিকানায় মডেলের তালিকা নেই",
                  429: "প্রোভাইডার এখন ব্যস্ত (rate limit) — একটু পরে চেষ্টা করুন"}.get(code, f"প্রোভাইডার {code} দিয়েছে")
        raise HTTPException(status_code=400, detail=f"মডেলের তালিকা আনা যায়নি: {reason}।") from None
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=f"মডেলের তালিকা আনা যায়নি ({type(exc).__name__})।") from None


async def _fetch_provider_models(provider: str, endpoint: str, key: str) -> list[dict]:
    """Every model the key can use, asked from the provider itself → [{id, label}], newest first where known.
    Raises httpx errors (the callers turn them into a Bangla reason). Replaced in tests: nothing leaves the machine."""
    endpoint = endpoint.rstrip("/")
    async with httpx.AsyncClient(timeout=20) as client:
        if provider == "anthropic":
            items, after = [], None
            for _ in range(10):  # paged: up to 1000 models
                params = {"limit": 100, **({"after_id": after} if after else {})}
                r = await client.get(f"{endpoint}/v1/models", params=params,
                                     headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
                r.raise_for_status()
                body = r.json()
                items += [{"id": m["id"], "label": m.get("display_name") or m["id"], "created": m.get("created_at") or ""}
                          for m in body.get("data", []) if m.get("id")]
                if not body.get("has_more"):
                    break
                after = body.get("last_id")
        elif provider == "gemini":
            items, token = [], None
            for _ in range(10):
                params = {"pageSize": 1000, **({"pageToken": token} if token else {})}
                r = await client.get(f"{endpoint}/models", params=params, headers={"x-goog-api-key": key})
                r.raise_for_status()
                body = r.json()
                items += [{"id": m["name"].removeprefix("models/"), "label": m.get("displayName") or m["name"], "created": ""}
                          for m in body.get("models", [])
                          if m.get("name") and "generateContent" in (m.get("supportedGenerationMethods") or [])]
                token = body.get("nextPageToken")
                if not token:
                    break
        else:
            headers = {"authorization": f"Bearer {key}"} if key else {}
            r = await client.get(f"{endpoint}/models", headers=headers)
            r.raise_for_status()
            body = r.json()
            rows = body.get("data", body if isinstance(body, list) else [])
            items = [{"id": m["id"], "label": m.get("name") or m["id"], "created": str(m.get("created") or "")}
                     for m in rows if isinstance(m, dict) and m.get("id")]
    seen, unique = set(), []
    for item in sorted(items, key=lambda m: (m["created"] or ""), reverse=True):  # newest first where known
        if item["id"] not in seen:
            seen.add(item["id"])
            unique.append({"id": item["id"], "label": item["label"]})
    return unique


def _public_service_config(values: dict[str, str], db: Session | None = None) -> dict:
    config = _service_config(values)
    use_main = _uses_main(values)
    return {
        "provider": config["provider"],
        "model": config["model"],
        "endpoint": config["endpoint"],
        "has_api_key": bool(config["api_key"]),
        "use_main": use_main,
        "main_has_api_key": bool(db is not None and _resolved_config(db)["api_key"]) if use_main else None,
        "enabled": _setting_enabled(values, "enabled"),
        "allowed_user_ids": sorted(_allowed_users(values)),
    }


def _service_members(db: Session, group_id: str) -> list[dict]:
    rows = (
        db.query(models.GroupMember)
        .filter(models.GroupMember.group_id == group_id)
        .order_by(models.GroupMember.id.asc())
        .all()
    )
    return [
        {"id": row.user.id, "name": row.user.name, "email": row.user.email}
        for row in rows
        if row.user and row.user.is_active
    ]


@router.get("/service-settings")
def get_agent_service_settings(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(permissions.require_perm("ai.setup")),
):
    can_manage = permissions.has_perm(db, current_user, "ai.setup")
    managed = None if can_manage else managed_group_ids(db, current_user)
    group_query = db.query(models.Group).filter(models.Group.is_active.is_(True))
    if managed is not None:
        group_query = group_query.filter(models.Group.id.in_(managed or {"__none__"}))
    groups = []
    for group in group_query.order_by(models.Group.name.asc()).all():
        groups.append({
            "id": group.id,
            "name": group.name,
            "config": _public_service_config(_service_values(db, "group", group.id), db),
            "members": _service_members(db, group.id),
        })
    effective, source = _resolved_config_for_user(db, current_user)
    users = []
    if can_manage:
        users = [
            {"id": user.id, "name": user.name, "email": user.email}
            for user in db.query(models.User).filter(models.User.is_active.is_(True)).order_by(models.User.name.asc()).all()
        ]
    return {
        "effective": {
            "source": source,
            "has_access": source != "none",
            "provider": effective["provider"],
            "model": effective["model"],
        },
        "personal": _public_service_config(_service_values(db, "personal", current_user.id), db),
        "groups": groups,
        "global": _public_service_config(_service_values(db, "global"), db) if can_manage else None,
        "can_manage_groups": bool(groups),
        "can_manage_global": can_manage,
        "users": users,
    }


def _save_service_values(
    db: Session,
    *,
    scope: str,
    scope_id: str,
    payload: AgentServiceConfigUpdate,
) -> None:
    prefix = _service_prefix(scope, scope_id)
    current = _service_values(db, scope, scope_id)
    previous = _service_config(current)
    if payload.use_main:
        if payload.enabled and not _resolved_config(db)["api_key"]:
            raise HTTPException(status_code=400, detail="প্রধান AI কী এখনো দেওয়া হয়নি — আগে সেটিংস → AI মডেল ও API কী-তে কী দিন।")
        main = _resolved_config(db)
        values = {
            "provider": main["provider"], "model": main["model"], "endpoint": main["endpoint"],
            "api_key": current.get("api_key", ""),  # its own old key stays stored but unused while following the main key
            "enabled": "true" if payload.enabled else "false",
            "allowed_users": json.dumps(sorted(set(payload.allowed_user_ids))),
            "use_main": "true",
        }
        for field, value in values.items():
            _upsert_setting(db, key=prefix + field, label=f"AI {scope.title()} {field.replace('_', ' ').title()}",
                            value=value, is_secret=field == "api_key")
        return
    if not payload.api_key and current.get("api_key") and (
        urlparse(previous.get("endpoint") or "").hostname != urlparse(payload.endpoint).hostname
    ):
        raise HTTPException(status_code=400, detail="AI endpoint বদলানো হয়েছে—API key আবার দিন।")
    values = {
        "provider": payload.provider,
        "model": payload.model,
        "endpoint": payload.endpoint,
        "api_key": payload.api_key or current.get("api_key", ""),
        "enabled": "true" if payload.enabled else "false",
        "allowed_users": json.dumps(sorted(set(payload.allowed_user_ids))),
        "use_main": "false",
    }
    if payload.enabled and not values["api_key"]:
        raise HTTPException(status_code=400, detail="সার্ভিস চালু করতে API key দিন।")
    for field, value in values.items():
        _upsert_setting(
            db,
            key=prefix + field,
            label=f"AI {scope.title()} {field.replace('_', ' ').title()}",
            value=value,
            is_secret=field == "api_key",
        )


@router.put("/service-settings")
def update_agent_service_settings(
    payload: AgentServiceConfigUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(permissions.require_perm("ai.setup")),
):
    scope_id = ""
    allowed_ids = set(payload.allowed_user_ids)
    if payload.scope == "personal":
        scope_id = current_user.id
        if allowed_ids:
            raise HTTPException(status_code=400, detail="ব্যক্তিগত API-তে ইউজারকে অনুমতি দেওয়া প্রযোজ্য নয়।")
    elif payload.scope == "group":
        if not payload.group_id:
            raise HTTPException(status_code=400, detail="গ্রুপ নির্বাচন করুন।")
        managed = None if permissions.has_perm(db, current_user, "ai.setup") else managed_group_ids(db, current_user)
        if managed is not None and payload.group_id not in managed:
            raise HTTPException(status_code=403, detail="এই গ্রুপের AI API পরিচালনার অনুমতি নেই।")
        group = db.query(models.Group).filter(models.Group.id == payload.group_id).first()
        if group is None:
            raise HTTPException(status_code=404, detail="গ্রুপ পাওয়া যায়নি।")
        member_ids = {item["id"] for item in _service_members(db, payload.group_id)}
        if not allowed_ids <= member_ids:
            raise HTTPException(status_code=400, detail="শুধু এই গ্রুপের সদস্যকে অ্যাকসেস দেওয়া যাবে।")
        scope_id = payload.group_id
    else:
        if not permissions.has_perm(db, current_user, "ai.setup"):
            raise HTTPException(status_code=403, detail="সবার জন্য (global) AI API পরিচালনার অনুমতি নেই।")
        active_ids = {
            row.id for row in db.query(models.User).filter(models.User.is_active.is_(True)).all()
        }
        if not allowed_ids <= active_ids:
            raise HTTPException(status_code=400, detail="এক বা একাধিক ইউজার পাওয়া যায়নি।")

    _save_service_values(db, scope=payload.scope, scope_id=scope_id, payload=payload)
    db.commit()
    return get_agent_service_settings(db=db, current_user=current_user)


class MyAiKeyIn(BaseModel):
    """Whose key runs this person's own AI chat. Fields left empty with choice "own" = switch back to the saved own key."""
    choice: Literal["own", "shared"]
    provider: Provider | None = None
    model: str = Field(default="", max_length=200)
    endpoint: str = Field(default="", max_length=1000)
    api_key: str = Field(default="", max_length=4000)


@router.get("/my-key")
def get_my_ai_key(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """Settings → আমার AI কী (every account): own key or the Super Admin's. The key itself is never returned."""
    values = _service_values(db, "personal", current_user.id)
    own = _service_config(values)
    shared, source = _shared_config_for_user(db, current_user)
    follows_main = _setting_enabled(values, "enabled") and _uses_main(values)  # set on the AI model page by who has ai.setup
    if follows_main:
        shared, source = _resolved_config(db), "personal"
    return {
        "choice": "own" if _setting_enabled(values, "enabled") and not _uses_main(values) and own["api_key"] else "shared",
        "own": {"provider": own["provider"], "model": own["model"] if own["api_key"] else "", "endpoint": own["endpoint"],
                "has_api_key": bool(own["api_key"])},
        "shared": {"available": source != "none" and bool(shared["api_key"]),
                   "provider": shared["provider"], "model": shared["model"]},
        "can_use_chat": _can_use_widget(db, current_user, {}),
    }


@router.put("/my-key")
def set_my_ai_key(payload: MyAiKeyIn, db: Session = Depends(get_db),
                  current_user: models.User = Depends(get_current_user)):
    values = _service_values(db, "personal", current_user.id)
    saved = _service_config(values)
    if payload.choice == "own":
        try:
            data = AgentServiceConfigUpdate(
                scope="personal", enabled=True, provider=payload.provider or saved["provider"],
                model=payload.model.strip() or (saved["model"] if values.get("model") else ""),
                endpoint=payload.endpoint.strip() or saved["endpoint"], api_key=payload.api_key.strip())
        except ValidationError as exc:
            field = (exc.errors()[0].get("loc") or ("",))[0]
            raise HTTPException(status_code=400, detail="মডেল বাছুন।" if field == "model" else
                                str(exc.errors()[0]["msg"]).removeprefix("Value error, ")) from None
        _save_service_values(db, scope="personal", scope_id=current_user.id, payload=data)
    elif values and not _uses_main(values):  # the own key stays saved, only not used
        # who has ai.setup may use the main key without being on a list
        main = (_shared_config_for_user(db, current_user)[1] == "none" and bool(_resolved_config(db)["api_key"])
                and permissions.has_perm(db, current_user, "ai.setup"))
        for field in ("enabled", "use_main"):
            _upsert_setting(db, key=_service_prefix("personal", current_user.id) + field,
                            label=f"AI Personal {field.replace('_', ' ').title()}", value="true" if main else "false")
    db.commit()
    return get_my_ai_key(db=db, current_user=current_user)


@router.delete("/my-key")
def delete_my_ai_key(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """Forget the own key; the Super Admin's key (if given) is used again."""
    set_my_ai_key(MyAiKeyIn(choice="shared"), db=db, current_user=current_user)
    db.query(models.AppSetting).filter(
        models.AppSetting.key == _service_prefix("personal", current_user.id) + "api_key").delete()
    db.commit()
    return get_my_ai_key(db=db, current_user=current_user)


@router.post("/my-key/test")
async def test_my_ai_key(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """Does the saved own key work? One tiny message, no backup key."""
    return await _test_config(_service_config(_service_values(db, "personal", current_user.id)))


class AgentMyAccess(BaseModel):
    resources: dict[str, bool]


@router.get("/my-access")
def get_my_agent_access(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """What the user has allowed their own AI agent to see. Can never exceed the user's permissions."""
    stored = _settings_map(db)
    org = _resolved_ai_access(stored)
    perms = get_effective_permissions(db, current_user)
    disabled = _user_disabled_resources(db, current_user.id)
    return [
        {
            "resource": resource,
            "allowed_by_permission": RESOURCE_PERMISSION[resource] in perms,
            "org_enabled": bool(org.get(resource)),
            "enabled": bool(
                org.get(resource) and RESOURCE_PERMISSION[resource] in perms and resource not in disabled
            ),
        }
        for resource in USER_TOGGLE_RESOURCES
    ]


@router.put("/my-access")
def set_my_agent_access(
    payload: AgentMyAccess,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    perms = get_effective_permissions(db, current_user)
    for resource, wanted in payload.resources.items():
        if resource not in USER_TOGGLE_RESOURCES:
            raise HTTPException(status_code=400, detail=f"অজানা রিসোর্স: {resource}")
        if wanted and RESOURCE_PERMISSION[resource] not in perms:
            raise HTTPException(status_code=403, detail="এই ডেটায় আপনার নিজেরই অনুমতি নেই, তাই AI-কেও দেওয়া যাবে না")
        row = (
            db.query(models.AgentPermission)
            .filter_by(user_id=current_user.id, resource_name=resource)
            .first()
        )
        level = "read" if wanted else "none"
        if row is None:
            db.add(models.AgentPermission(user_id=current_user.id, resource_name=resource, access_level=level))
        else:
            row.access_level = level
    db.commit()
    return get_my_agent_access(db=db, current_user=current_user)


STOP_WORDS = {
    # English general & domain words
    "guest", "guests", "customer", "customers", "client", "clients",
    "communicator", "communicators", "executive", "executives", "user", "users", "staff",
    "event", "events", "project", "projects", "program", "programs",
    "task", "tasks", "todo", "todos", "work",
    "report", "reports", "daily",
    "registration", "registrations", "reg",
    "all", "list", "show", "get", "find", "who", "what", "which", "how", "many",
    "total", "count", "active", "status", "published", "unpublished", "running", "paused",
    "give", "tell", "please", "me", "are", "is", "the", "a", "an", "in", "on", "at",
    "yes", "no", "not", "with", "from", "to", "for", "of", "and", "or",
    # Bengali question & domain terms
    "কে", "কাকে", "কারা", "কার", "কি", "কী", "কবে", "কোথায়", "কোথায়", "কত", "কতজন",
    "সব", "সবাই", "সকল", "লিস্ট", "তালিকা", "তথ্য", "দেখাও", "বলো", "দাও", "আছে", "নাই",
    "নেই", "নাকি", "হলো", "হবে", "চালু", "বন্ধ", "স্থগিত", "পাবলিশ", "আনপাবলিশ", "পজ",
    "রানিং", "গেস্ট", "গেস্টরা", "গেস্টদের", "কমিউনিকেটর", "কমিউনিকেটররা", "কমিউনিকেটরদের",
    "ইভেন্ট", "ইভেন্টটি", "ইভেন্টের", "প্রজেক্ট", "প্রজেক্টের", "প্রোগ্রাম", "প্রোগ্রামের",
    "টাস্ক", "কাজ", "রিপোর্ট", "রেজিস্ট্রেশন", "স্ট্যাটাস", "অবস্থা", "কেমন", "কোন", "কোনটি",
    "কোনগুলো", "কোনগুলা", "একটু", "বলেন", "দিন", "চলছে", "চলমান", "জানাও", "বলোতো",
}


def _search_terms(message: str) -> list[str]:
    clean = message.lower()
    for char in "?!,.:;()[]{}\"'`~":
        clean = clean.replace(char, " ")
    return [term.strip() for term in clean.split() if len(term.strip()) > 1][:12]


def _approx(db, query, table: str | None = None) -> str:
    """Count for the AI context without scanning a billion rows:
    planner estimate for whole tables, else capped at 10 000 ("10000+")."""
    from app.paging import capped_count, estimated_rows

    if table:
        est = estimated_rows(db, table)
        if est and est > 10_000:
            return f"≈{est}"
    n, capped = capped_count(query)
    return f"{n}+" if capped else str(n)


_SOCIAL_WORDS = re.compile(
    r"social|inbox|ইনবক্স|সোশ্যাল|messenger|মেসেঞ্জার|whatsapp|হোয়াটসঅ্যাপ|instagram|facebook|ফেসবুক|page|পেজ|"
    r"lead|লিড|assign|এসাইন|অ্যাসাইন|guest|অতিথি|গেস্ট|knowledge|নলেজ|প্রশ্নোত্তর|q&a|auto.?reply|অটো|"
    r"message|মেসেজ|unread|না-পড়া|conversation|কথোপকথন"
)


def _social_inbox_context(db: Session, user: models.User) -> str:
    """SOCIAL INBOX for the AI chat: conversations, guests and who looks after them, leads (sent to tasks or not),
    the auto-reply and its knowledge base. Only the conversations this person may open in the inbox."""
    from sqlalchemy import func

    from .. import omni_bridge, social_access, social_ai, social_bot

    contacts_q = db.query(models.SocialContact).filter(~models.SocialContact.external_id.like("aitest-%"))
    visible = social_access.visible_clause(db, user)
    if visible is not None:
        contacts_q = contacts_q.filter(visible)
    contacts = contacts_q.all()
    ids = [c.id for c in contacts] or [-1]
    by_channel: dict[str, int] = {}
    for c in contacts:
        by_channel[c.channel] = by_channel.get(c.channel, 0) + 1
    msgs = dict(db.query(models.SocialMessage.direction, func.count(models.SocialMessage.id))
                .filter(models.SocialMessage.contact_id.in_(ids)).group_by(models.SocialMessage.direction).all())
    unread = (db.query(func.count(models.SocialMessage.id))
              .filter(models.SocialMessage.contact_id.in_(ids), models.SocialMessage.direction == "in",
                      models.SocialMessage.read_at.is_(None)).scalar() or 0)
    needs = sum(1 for c in contacts if (c.bot_state or {}).get("needs_agent"))
    leads = (db.query(models.SocialLead).filter(models.SocialLead.contact_id.in_(ids))
             .order_by(models.SocialLead.lead_date.desc(), models.SocialLead.id.desc()).all())
    sent = [l for l in leads if l.task_id]
    pending = [l for l in leads if not l.task_id]
    channels = ", ".join(f"{k} {v}" for k, v in sorted(by_channel.items())) or "—"
    first = (f"- Social Inbox (সোশ্যাল ইনবক্স): {len(contacts)} কথোপকথন ({channels}), মেসেজ {msgs.get('in', 0)} অতিথির / "
             f"{msgs.get('out', 0)} আমাদের, না-পড়া {unread}, স্টাফ দরকার {needs}; লিড {len(leads)} "
             f"(করণীয়তে পাঠানো {len(sent)}, পাঠানো বাকি {len(pending)})")
    lines = [first, "", "SOCIAL INBOX — GUESTS (অতিথি, প্ল্যাটফর্ম, কে দেখছেন, শেষ মেসেজ):"]
    guest_ids = {c.guest_id for c in contacts if c.guest_id}
    guests = {g.id: g for g in db.query(models.SocialGuest).filter(models.SocialGuest.id.in_(guest_ids or {-1})).all()}
    staff = {u.id: u.name for u in db.query(models.User).filter(
        models.User.id.in_({g.assigned_to for g in guests.values() if g.assigned_to} or {""})).all()}
    for c in sorted(contacts, key=lambda c: c.last_message_at or c.created_at or models.bd_now(), reverse=True)[:60]:
        g = guests.get(c.guest_id)
        name = (g.name if g and g.name else "") or c.name or c.profile_name or "(নাম নেই)"
        who = staff.get(g.assigned_to, "") if g and g.assigned_to else ""
        last = c.last_message_at.strftime("%Y-%m-%d %H:%M") if c.last_message_at else "-"
        lines.append(f"- {name} | {c.channel} | ফোন: {c.phone or (g.phone if g else '') or '-'} | "
                     f"এসাইন: {who or 'কেউ না (খোলা)'} | শেষ মেসেজ: {last}"
                     + (" | স্টাফ দরকার" if (c.bot_state or {}).get("needs_agent") else ""))
    if len(contacts) > 60:
        lines.append(f"(আরও {len(contacts) - 60}টি কথোপকথন — বিস্তারিত সোশ্যাল ইনবক্সে)")
    lines.append("")
    lines.append(f"SOCIAL INBOX — LEADS (লিড, মোট {len(leads)}):")
    for l in pending[:30]:
        lines.append(f"- [করণীয়তে পাঠানো বাকি] {l.name} | {l.phone} | {l.channel} | তারিখ {l.lead_date}")
    for l in sent[:30]:
        lines.append(f"- [করণীয়তে পাঠানো হয়েছে, Task #{l.task_id}] {l.name} | {l.phone} | {l.channel} | তারিখ {l.lead_date}")
    cfg = social_ai.load_config(db)
    from .. import knowledge

    live_qa = db.query(models.SocialQA).filter(models.SocialQA.deleted_at.is_(None))
    qa_total = live_qa.with_entities(func.count(models.SocialQA.id)).scalar() or 0
    qa_on = knowledge.usable_filter(db.query(models.SocialQA)).with_entities(func.count(models.SocialQA.id)).scalar() or 0
    cats = (live_qa.with_entities(models.SocialQA.category, func.count(models.SocialQA.id)).group_by(models.SocialQA.category)
            .order_by(func.count(models.SocialQA.id).desc()).limit(8).all())
    files = db.query(func.count(models.SocialKnowledgeFile.id)).scalar() or 0
    lines.append("")
    lines.append(
        "SOCIAL AI (সোশ্যাল অটো-রিপ্লাই): "
        f"AI উত্তর {'চালু' if cfg.get('enabled') else 'বন্ধ'}, অটো-মেসেজ সুইচ {'চালু' if social_bot.load_automation(db)['auto_reply'] else 'বন্ধ'}, "
        f"Omni Agent {'সংযুক্ত' if omni_bridge.load_config(db).get('enabled') else 'সংযুক্ত নয়'}; "
        f"নলেজ বেস: {qa_total}টি প্রশ্নোত্তর ({qa_on}টি চালু), {files}টি ফাইল; বিভাগ: "
        + (", ".join(f"{k or '(বিভাগ নেই)'} {n}" for k, n in cats) or "—"))
    return "\n".join(lines)


def _build_data_context(
    db: Session,
    current_user: models.User,
    resource_access: dict[str, bool],
    message: str,
    header_only: bool = False,
) -> str:
    """Build a comprehensive, permission-filtered context from the project DB."""
    terms = _search_terms(message)
    specific_terms = [t for t in terms if t not in STOP_WORDS]
    sections: list[str] = []

    # ── Overview Stats (only counts the user is allowed to know about) ──
    header = ["=== SYSTEM OVERVIEW STATS ==="]
    if resource_access.get("events", False):
        event_q = scope_projects(db.query(models.Project), db, current_user)
        total_events = event_q.count()
        running_events = event_q.filter(models.Project.published.is_(True)).count()
        header.append(
            f"- Events (ইভেন্ট): {total_events} মোট ({running_events} Running/Published চালু, "
            f"{total_events - running_events} Paused/Unpublished বন্ধ/স্থগিত)"
        )
    if resource_access.get("guests", False) or resource_access.get("customers", False):
        header.append(f"- Guests (গেস্ট): {_approx(db, db.query(models.Customer), 'customers')} মোট")
    if resource_access.get("communicators", False):
        header.append(
            f"- Communicators (কমিউনিকেটর): "
            f"{db.query(models.User).filter(models.User.role.in_(['executive', 'admin'])).count()} মোট"
        )
    if resource_access.get("tasks", False):
        pending_tasks = _approx(db, db.query(models.Task).filter(models.Task.status == "pending"))
        completed_tasks = _approx(db, db.query(models.Task).filter(models.Task.status == "completed"))
        header.append(
            f"- Tasks (টাস্ক): {_approx(db, db.query(models.Task), 'tasks')} মোট ({pending_tasks} Pending, {completed_tasks} Completed)"
        )
    if resource_access.get("registrations", False):
        header.append(f"- Registrations (রেজিস্ট্রেশন): {_approx(db, db.query(models.Registration), 'registrations')} মোট")
    social_text = _social_inbox_context(db, current_user) if resource_access.get("social", False) else ""
    if social_text:
        header.append(social_text.split("\n", 1)[0])
    sections.append("\n".join(header) + "\n")
    if header_only:
        # the Social Inbox details go along when the question is about it (one look-up, not a table scan)
        if social_text and _SOCIAL_WORDS.search(message.lower()):
            return sections[0] + "\n" + social_text.split("\n", 1)[1].lstrip("\n")  # (its first line is in the header)
        return sections[0]

    # ── 1. EVENTS / PROJECTS (Status: RUNNING/PUBLISHED vs PAUSED/UNPUBLISHED) ──
    if resource_access.get("events", False):
        projects = scope_projects(db.query(models.Project), db, current_user).order_by(models.Project.created_at.desc()).all()
        project_lines = []
        for p in projects:
            reg_count = db.query(models.Registration).filter(models.Registration.project_id == p.id).count()
            if p.published:
                status_text = "RUNNING / PUBLISHED (পাবলিশ / চালু / সক্রিয় / চলমান)"
            else:
                status_text = "PAUSED / UNPUBLISHED (আনপাবলিশ / স্থগিত / বন্ধ / নিষ্ক্রিয়)"

            d_date = p.display_date or (p.event_date.strftime("%Y-%m-%d") if p.event_date else "Not set")
            d_time = p.display_time or "Not set"
            venue = p.place or "Not set"
            max_limit = str(p.max_registrations) if p.max_registrations else "Unlimited"
            payment_info = f"{p.payment_amount} BDT" if p.enable_payment else "Free / Not required"

            project_lines.append(
                f"- Event: {p.name} | Status: {status_text} | Published: {p.published} | "
                f"Date: {d_date} | Time: {d_time} | Place: {venue} | "
                f"Registrations: {reg_count}/{max_limit} | Payment: {payment_info}"
            )
        sections.append("EVENTS / PROGRAMS (ইভেন্ট ও তাদের স্ট্যাটাস):\n" + ("\n".join(project_lines) or "No events found."))

    # ── 2. COMMUNICATORS (কমিউনিকেটর / স্টাফ) ──
    if resource_access.get("communicators", False):
        users = db.query(models.User).order_by(models.User.name).limit(60).all()
        # per-user numbers from the shared 30-second workload cache (no per-user scans)
        from app.routers.tasks import executive_workload as _workload

        load = {w["user_id"]: w for w in _workload(db)}
        user_lines = []
        for u in users:
            role_display = "Super Admin" if u.is_super_admin else ("Admin" if u.role == "admin" else "Communicator")
            p_tasks = load.get(u.id, {}).get("pending", 0)
            c_tasks = load.get(u.id, {}).get("completed_last_30_days", 0)
            user_lines.append(
                f"- Communicator: {u.name} | Role: {role_display} | Username: {u.username} | Phone: {u.phone or 'N/A'} | Email: {u.email} | Pending Tasks: {p_tasks} | Completed (last 30 days): {c_tasks}"
            )
        sections.append("COMMUNICATORS (কমিউনিকেটরদের তালিকা ও কাজের তথ্য):\n" + ("\n".join(user_lines) or "No communicators found."))

    # ── 3. GUESTS (গেস্ট প্রোফাইল) ──
    if resource_access.get("guests", False) or resource_access.get("customers", False):
        guest_query = db.query(models.Customer)
        _scope = permissions.customer_scope_clause(db, current_user)
        if _scope is not None:
            guest_query = guest_query.filter(_scope)
        if current_user.role != "admin":
            # subquery, never a Python list of ids (a big list breaks the
            # 65 535-parameter limit and loads everything into memory)
            guest_query = guest_query.filter(models.Customer.id.in_(
                db.query(models.Task.customer_id)
                .filter(models.Task.assigned_to == current_user.id, models.Task.customer_id.isnot(None))
            ))

        total_guests_count = _approx(db, guest_query, "customers" if current_user.role == "admin" else None)

        if specific_terms:
            from app.routers.guests import customer_search_filter

            filtered_query = guest_query.filter(or_(*[customer_search_filter(db, term, current_user.role == "admin") for term in specific_terms[:3]]))
            matched_guests = filtered_query.order_by(models.Customer.updated_at.desc()).limit(25).all()
            guests = matched_guests if matched_guests else guest_query.order_by(models.Customer.updated_at.desc()).limit(25).all()
        else:
            guests = guest_query.order_by(models.Customer.updated_at.desc()).limit(25).all()

        guest_lines = []
        for g in guests:
            last_comm_name = None
            last_task = db.query(models.Task).filter(models.Task.customer_id == g.id).order_by(models.Task.created_at.desc()).first()
            if last_task and last_task.assignee:
                last_comm_name = last_task.assignee.name
            guest_lines.append(
                f"- Guest: {g.full_name} | Mobile: {g.mobile or 'N/A'} | Email: {g.email or 'N/A'} | Stage: {g.stage or 'Not set'} | "
                f"Profession: {g.profession or 'N/A'} | Location: {g.location or 'N/A'} | "
                f"Assigned Communicator: {last_comm_name or 'None'} | Problem: {g.customer_problem or 'None'} | Remarks: {g.executive_remarks or 'None'}"
            )
        sections.append(f"GUESTS (মোট গেস্ট সংখ্যা: {total_guests_count}):\n" + ("\n".join(guest_lines) or "No guests found."))

    # ── 4. TASKS (টাস্ক তালিকা) ──
    if resource_access.get("tasks", False):
        task_query = db.query(models.Task)
        if current_user.role != "admin":
            task_query = task_query.filter(
                or_(models.Task.assigned_to == current_user.id, models.Task.created_by == current_user.id)
            )
        total_tasks_count = _approx(db, task_query, "tasks" if current_user.role == "admin" else None)
        p_count = _approx(db, task_query.filter(models.Task.status == "pending"))
        c_count = _approx(db, task_query.filter(models.Task.status == "completed"))

        if specific_terms:
            # title only (trigram index), matched index-first and capped
            filtered_task_query = task_query.filter(models.Task.id.in_(
                db.query(models.Task.id)
                .filter(or_(*[models.Task.title.ilike(f"%{term}%") for term in specific_terms[:3]]))
                .limit(20_001)
                .scalar_subquery()
            ))
            matched_tasks = filtered_task_query.order_by(models.Task.created_at.desc()).limit(25).all()
            tasks = matched_tasks if matched_tasks else task_query.order_by(models.Task.created_at.desc()).limit(25).all()
        else:
            tasks = task_query.order_by(models.Task.created_at.desc()).limit(25).all()

        task_lines = []
        for t in tasks:
            comm_name = t.assignee.name if t.assignee else "Unassigned"
            g_name = t.customer.full_name if t.customer else "N/A"
            task_lines.append(
                f"- Task #{t.id}: {t.title} | Status: {t.status} | Stage: {t.stage or 'N/A'} | "
                f"Communicator: {comm_name} | Guest: {g_name} | Due: {t.due_date or 'N/A'} | Remarks: {t.executive_remarks or 'None'}"
            )
        sections.append(f"TASKS (মোট টাস্ক: {total_tasks_count}, Pending: {p_count}, Completed: {c_count}):\n" + ("\n".join(task_lines) or "No tasks found."))

    # ── 5. REGISTRATIONS (রেজিস্ট্রেশন তালিকা) ──
    if resource_access.get("registrations", False):
        registration_query = scope_projects(db.query(models.Registration).join(models.Project), db, current_user)
        if current_user.role != "admin":
            registration_query = registration_query.join(
                models.Task, models.Task.registration_id == models.Registration.id
            ).filter(models.Task.assigned_to == current_user.id)
        total_reg_count = _approx(db, registration_query)
        registrations = registration_query.order_by(models.Registration.created_at.desc()).limit(20).all()
        reg_lines = []
        for r in registrations:
            p_name = r.project.name if r.project else "Event"
            g_name = r.customer.full_name if r.customer else (r.data or {}).get("full_name", "Unknown")
            reg_lines.append(
                f"- Reg ID: {r.reg_id} | Event: {p_name} | Guest: {g_name} | Date: {r.created_at.strftime('%Y-%m-%d %H:%M') if r.created_at else 'N/A'}"
            )
        sections.append(f"REGISTRATIONS (মোট রেজিস্ট্রেশন: {total_reg_count}):\n" + ("\n".join(reg_lines) or "No registrations found."))

    # ── 6. DAILY REPORTS (রিপোর্ট) ──
    if resource_access.get("reports", False):
        report_query = db.query(models.DailyReport)
        if current_user.role != "admin":
            report_query = report_query.filter(models.DailyReport.executive_id == current_user.id)
        reports = report_query.order_by(models.DailyReport.created_at.desc()).limit(10).all()
        report_lines = []
        for rep in reports:
            comm = db.query(models.User).filter(models.User.id == rep.executive_id).first()
            c_name = comm.name if comm else "Communicator"
            report_lines.append(
                f"- Date: {rep.report_date} | Communicator: {c_name} | Purpose: {rep.purpose or 'N/A'} | "
                f"Positives: {rep.positives or 'N/A'} | Challenges: {rep.challenges or 'N/A'} | Suggestions: {rep.suggestions or 'N/A'}"
            )
        sections.append("DAILY REPORTS (দৈনিক রিপোর্ট):\n" + ("\n".join(report_lines) or "No reports found."))

    if social_text:
        sections.append(social_text)
    return "\n\n".join(sections)[:16000]


STYLE_RULES: list[tuple[tuple[str, ...], str]] = [
    (("বিস্তারিত", "বিস্তারিতভাবে", "details", "detail", "detailed", "elaborate", "explain", "ব্যাখ্যা", "খুলে বলো", "বুঝিয়ে"),
     "ব্যবহারকারী বিস্তারিত চেয়েছেন — প্রয়োজন মতো লম্বা, গোছানো ও বুঝিয়ে উত্তর দাও (তবুও কোনো তথ্য বানাবে না)।"),
    (("সংক্ষেপে", "এক কথায়", "short", "brief", "one line", "এক লাইনে", "শুধু সংখ্যা", "only number"),
     "ব্যবহারকারী সংক্ষেপে চেয়েছেন — এক লাইনে বা শুধু মানটি দাও।"),
    (("টেবিল", "table", "ছক"), "উত্তর markdown table আকারে দাও (মানগুলো শুধু ডেটা থেকে)।"),
    (("তালিকা", "list", "লিস্ট", "bullet", "পয়েন্ট"), "উত্তর bullet list আকারে দাও।"),
    (("ধাপে", "step by step", "steps", "স্টেপ", "কিভাবে", "কীভাবে", "how to"), "উত্তর নম্বর দেওয়া ধাপে (1. 2. 3.) দাও।"),
    (("english", "ইংরেজিতে", "in english", "ingreji"), "Answer in English."),
    (("বাংলায়", "bangla", "bengali", "বাংলাতে"), "উত্তর বাংলায় দাও।"),
    (("tabular", "csv"), "উত্তর markdown table আকারে দাও।"),
]


def _style_rules(message: str) -> str:
    text = message.lower()
    picked = [rule for words, rule in STYLE_RULES if any(w in text for w in words)]
    return "\n".join(f"- {r}" for r in picked)


def _wants_detail(message: str) -> bool:
    text = message.lower()
    return any(w in text for w in STYLE_RULES[0][0]) or any(w in text for w in STYLE_RULES[4][0])


def _grounded_prompt(current_user: models.User, retrieved: str, background: str, summary: str, message: str = "", page: str = "") -> str:
    """Strict RAG prompt: answer only from the retrieved rows, in the form the user asked for."""
    role = "Super Admin" if getattr(current_user, "is_super_admin", False) else ("Admin" if current_user.role == "admin" else "Communicator")
    return (
        "তুমি Quantum Foundation CRM-এর data assistant। ব্যবহারকারী: "
        f"{current_user.name} ({role})।\n\n"
        "কঠোর নিয়ম:\n"
        "1. শুধু নিচের RETRIEVED DATA ও BACKGROUND থেকে উত্তর দাও। নিজে থেকে কোনো নাম, সংখ্যা, তারিখ বা তথ্য বানাবে না, অনুমান করবে না।\n"
        "2. ডেটায় যতটুকু আছে সেটুকু দিয়ে উত্তর দাও; কোনো অংশ ডেটায় না থাকলে শুধু সেই অংশের জন্য বলো 'এই তথ্য ডেটাবেজে নেই'।\n"
        + ("3. ব্যবহারকারী যেভাবে চেয়েছেন সেভাবে উত্তর দাও (নিচের STYLE দেখো); ভূমিকা/শুভেচ্ছা/'আশা করি' লিখবে না।\n"
           if _wants_detail(message) else
           "3. উত্তর হবে সুনির্দিষ্ট ও ছোট — সাধারণত ২-৩ বাক্য, যদি না ব্যবহারকারী অন্যভাবে চান (STYLE দেখো)। ভূমিকা, শুভেচ্ছা, 'আশা করি' বা অপ্রয়োজনীয় ব্যাখ্যা দেবে না।\n") +
        "4. RETRIEVED DATA-র table ব্যবহারকারী আলাদাভাবে দেখতে পাচ্ছেন — পুরো table আবার লিখবে না। "
        "শুধু সরাসরি উত্তর (যেমন মোট সংখ্যা, নির্দিষ্ট মান) দাও। table-এ নেই এমন তুলনা বা হিসাব দরকার হলে ছোট markdown table দিতে পারো, "
        "তবে প্রতিটি মান অবশ্যই ডেটা থেকে হতে হবে।\n"
        "5. 'total=' হলো মোট সংখ্যা; table-এ কম সারি থাকলেও মোট সংখ্যা হিসেবে total ব্যবহার করবে।\n"
        "6. উত্তর বাংলা হরফে বাংলায়; প্রশ্ন পুরো ইংরেজিতে হলে ইংরেজিতে। Banglish (ইংরেজি হরফে বাংলা) কখনো নয়।\n"
        "7. শুধু সর্বশেষ প্রশ্নটির উত্তর দাও। আগের কথোপকথন (history) কেবল 'এই event', 'ওটা' ধরনের কথা বোঝার জন্য — আগের প্রশ্নের উত্তর আবার দেবে না। সংখ্যা/তথ্য অবশ্যই এখনকার RETRIEVED DATA থেকে।\n"
        "8. সংখ্যা ঠিক যেমন ডেটায় আছে তেমন লেখো (যোগফল/শতাংশ ছাড়া নিজে কোনো সংখ্যা বানাবে না)।\n"
        "9. এই উত্তরের data lookup read-only। কোনো তথ্য সেভ / বদল / import / export, workflow, বা মেসেজ পাঠিও না; কাজটি করে ফেলেছ বলেও দাবি কোরো না। "
        "সমর্থিত action আলাদা confirmation card-এ দেখায়; শুধু user-এর স্পষ্ট confirmation-এর পরই action চালু হয়।\n\n"
        f"আজকের তারিখ (ঢাকা): {datetime.now(models.BD_TZ).strftime('%Y-%m-%d, %A')}\n"
        f"STYLE (ব্যবহারকারীর চাওয়া):\n{_style_rules(message) or '- স্বাভাবিক, স্পষ্ট ও ছোট'}\n"
        f"ব্যবহারকারী এখন এই পেজে আছেন: {page or '—'}\n\n"
        f"EXACT SUMMARY (ডেটাবেজ থেকে হিসাব করা): {summary or '—'}\n\n"
        f"RETRIEVED DATA:\n{retrieved or '(কোনো সারি পাওয়া যায়নি)'}\n\n"
        f"BACKGROUND:\n{background or '—'}"
    )


def _app_prompt(current_user: models.User, message: str, places: list[dict], catalog: list[dict], page: str) -> str:
    """Prompt for "where is / how do I / take me to" questions: answer only from the software map."""
    role = "Super Admin" if getattr(current_user, "is_super_admin", False) else ("Admin" if current_user.role == "admin" else "Communicator")
    place_lines = []
    for p in places:
        steps = " → ".join(p.get("steps") or [])
        place_lines.append(f"- {p['label']} ({p['to']}): {p['desc']}" + (f" | ধাপ: {steps}" if steps else ""))
    cat = "\n".join(f"- {c['title']} ({c['route']}): {c['desc']}" for c in catalog)
    return (
        "তুমি Quantum Foundation software-এর AI guide। ব্যবহারকারী: "
        f"{current_user.name} ({role})। তিনি এখন আছেন: {page or '—'}।\n\n"
        "নিয়ম:\n"
        "1. শুধু নিচের SOFTWARE MAP থেকে বলো কোন পেজ/setting-এ কী আছে এবং কীভাবে করতে হয়। নিজে কোনো পেজ, button বা setting বানাবে না।\n"
        "2. পেজের link/button ব্যবহারকারী আলাদাভাবে দেখতে পাচ্ছেন — URL লিখে দিতে হবে না, পেজের নাম বলো।\n"
        "3. ব্যবহারকারী যেভাবে চেয়েছেন (STYLE) সেভাবে উত্তর দাও; ধাপ থাকলে নম্বর দিয়ে লেখো।\n"
        "4. ব্যবহারকারীর অনুমতি নেই এমন কিছু map-এ নেই — সেটা আছে বলে দাবি করবে না; দরকার হলে বলো admin-এর সাথে যোগাযোগ করতে।\n"
        "5. এই guide উত্তর নিজে কোনো তথ্য বদলায় না; সমর্থিত action আলাদা preview/confirmation card দিয়ে চলে। "
        "মেসেজ পাঠানোর আগে প্রাপক ও লেখা দেখিয়ে আলাদা confirmation লাগে।\n"
        "6. উত্তর বাংলা হরফে বাংলায়; প্রশ্ন পুরো ইংরেজিতে হলে ইংরেজিতে। Banglish (ইংরেজি হরফে বাংলা) কখনো নয়।\n\n"
        f"STYLE:\n{_style_rules(message) or '- স্পষ্ট ও সংক্ষিপ্ত'}\n\n"
        f"MATCHED PLACES:\n{chr(10).join(place_lines) or '—'}\n\n"
        f"SOFTWARE MAP (এই ব্যবহারকারী যা খুলতে পারেন):\n{cat}"
    )


CATALOG_WORDS = ("কী কী করা যায়", "কি কি করা যায়", "what can you do", "what can i do", "সব পেজ", "all pages", "কোন কোন পেজ",
                 "কী কী আছে", "কি কি আছে", "software-এ কী", "help", "হেল্প", "সাহায্য", "features", "ফিচার")


def _system_prompt(current_user: models.User, resource_access: dict[str, bool], data_context: str) -> str:
    user_role_name = "Super Admin" if getattr(current_user, "is_super_admin", False) else ("Admin" if current_user.role == "admin" else "Communicator")
    return (
        "তুমি Quantum Foundation (CRM & Communication Platform)-এর একজন দক্ষ ও নির্ভরযোগ্য AI Assistant।\n"
        f"বর্তমান ব্যবহারকারী: {current_user.name} (Role: {user_role_name})।\n\n"
        "টার্মিনোলজি ও ব্যবসায়িক নিয়মাবলি:\n"
        "1. 'Guest' (গেস্ট): ডেটাবেসের গ্রাহক/গেস্ট প্রোফাইল (Customer)। কখনোই একে অন্য কিছু ভাববে না।\n"
        "2. 'Communicator' (কমিউনিকেটর): প্রতিষ্ঠানের কর্মী/এক্সিকিউটিভ (User), যারা গেস্টদের সাথে যোগাযোগ ও টাস্ক সম্পন্ন করেন।\n"
        "3. 'Event' (ইভেন্ট / প্রোগ্রাম): ডেটাবেসের প্রজেক্ট (Project)।\n"
        "   - ইভেন্টের স্ট্যাটাস নির্দেশিকা:\n"
        "     * যদি `Published: True` হয়, তবে ইভেন্টটি 'RUNNING' / 'PUBLISHED' (পাবলিশ / চালু / সক্রিয় / চলমান)।\n"
        "     * যদি `Published: False` হয়, তবে ইভেন্টটি 'PAUSED' / 'UNPUBLISHED' (আনপাবলিশ / স্থগিত / বন্ধ / নিষ্ক্রিয়)।\n"
        "4. ইভেন্ট সম্পর্কিত প্রশ্ন:\n"
        "   - ব্যবহারকারী যদি জানতে চায় কোনো ইভেন্ট চালু আছে কিনা বা বন্ধ আছে কিনা, কিংবা পাবলিশ নাকি আনপাবলিশ, "
        "কনটেক্সটের EVENTS সেকশন দেখে সুনির্দিষ্ট ও স্পষ্টভাবে জানাবে (যেমন: 'Orientation ইভেন্টটি বর্তমানে চালু/পাবলিশ রয়েছে, ভেন্যু IDEB...')।\n"
        "5. গেস্ট, কমিউনিকেটর, টাস্ক, রেজিস্ট্রেশন বা রিপোর্ট সম্পর্কিত যেকোনো প্রশ্নের উত্তর নিচের DATABASE CONTEXT থেকে যথাযথভাবে প্রদান করবে।\n"
        "6. ভাষা ও টোন: ব্যবহারকারী যে ভাষায় (বাংলা অথবা ইংরেজি) প্রশ্ন করবেন, সেই ভাষায় সুন্দর, স্পষ্ট ও সাবলীলভাবে উত্তর দাও।\n\n"
        f"DATABASE CONTEXT:\n{data_context or 'কোনো অনুমোদিত database context পাওয়া যায়নি।'}"
    )


# ── Analytics intents (exact numbers come from app/analytics.py, never the LLM) ──

ANALYTICS_INTENTS: list[tuple[str, tuple[str, ...]]] = [
    ("access_grants", (
        "টেম্পোরারি অ্যাক্সেস", "টেম্পোরারি এক্সেস", "টেম্পোরারি এক্সেস", "অস্থায়ী অ্যাক্সেস", "অস্থায়ী এক্সেস",
        "অ্যাক্সেস গ্র্যান্ট", "এক্সেস গ্রান্ট", "অ্যাক্সেস গ্রান্ট", "temporary access", "access grant",
    )),
    ("inactive_users", (
        "নিষ্ক্রিয় ইউজার", "নিষ্ক্রিয় ব্যবহারকারী", "ইনঅ্যাক্টিভ", "ইনএক্টিভ", "inactive",
        "অ্যাক্টিভ না", "এক্টিভ না", "সক্রিয় নয়",
    )),
    ("engagement_forecast", (
        "পূর্বাভাস", "প্রজেকশন", "ট্রেন্ড", "এনগেজমেন্ট", "এঙ্গেজমেন্ট", "forecast", "projection", "trend", "engagement",
    )),
    ("role_distribution", (
        "রোল অনুপাত", "রোলের অনুপাত", "রোল ডিস্ট্রিবিউশন", "রোল বণ্টন", "রোল বন্টন",
        "role distribution", "role ratio", "role breakdown",
    )),
    ("group_membership", (
        "গ্রুপ মেম্বারশিপ", "গ্রুপ মেম্বার", "গ্রুপের মেম্বার", "গ্রুপের সদস্য", "গ্রুপ সদস্য",
        "group membership", "group members", "members per group",
    )),
    ("user_growth", (
        "ইউজার বৃদ্ধি", "ইউজার গ্রোথ", "ইউজার বাড়", "নতুন ইউজার", "ব্যবহারকারী বৃদ্ধি", "নতুন ব্যবহারকারী",
        "user growth", "new users", "user signups",
    )),
]

CHART_TYPE_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("donut", ("ডোনাট", "donut", "doughnut")),
    ("pie", ("পাই চার্ট", "পাই গ্রাফ", "pie")),
    ("area", ("এরিয়া চার্ট", "এরিয়া গ্রাফ", "area")),
    ("line", ("লাইন চার্ট", "লাইন গ্রাফ", "line chart", "line graph")),
    ("bar", ("বার চার্ট", "বার গ্রাফ", "bar")),
]

_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


_STAFF_WORDS = ("ইউজার", "user", "users", "staff", "স্টাফ", "communicator", "কমিউনিকেটর", "member", "মেম্বার", "সদস্য",
                "কর্মী", "team", "টিম", "executive", "account", "অ্যাকাউন্ট")
_GUEST_WORDS = ("guest", "গেস্ট", "অতিথি", "registration", "রেজিস্ট্রেশন", "নিবন্ধন", "lead", "লিড", "event", "ইভেন্ট",
                "payment", "পেমেন্ট", "প্রোগ্রাম", "program", "participant", "অংশগ্রহণ")
_TREND_WORDS = ("trend", "ট্রেন্ড", "growth", "গ্রোথ", "বৃদ্ধি", "বাড়", "কম", "daily", "দৈনিক", "প্রতিদিন", "per day", "দিনভিত্তিক",
                "weekly", "সাপ্তাহিক", "chart", "চার্ট", "graph", "গ্রাফ", "forecast", "পূর্বাভাস", "projection", "প্রজেকশন",
                "গত", "last", "got", "koto din")


def _detect_analytics_intent(message: str) -> str | None:
    """Which exact analysis the question asks for. Guest / registration questions
    never land in the staff analyses (they used to: "registration trend" showed
    staff engagement, "inactive guest" showed inactive staff)."""
    text = message.lower()
    about_guests = any(w in text for w in _GUEST_WORDS)
    about_staff = any(w in text for w in _STAFF_WORDS)
    if about_guests and not about_staff:
        if any(w in text for w in _TREND_WORDS) and any(w in text for w in ("registration", "রেজিস্ট্রেশন", "নিবন্ধন", "guest", "গেস্ট", "payment", "পেমেন্ট")):
            return "registration_trend"
        return None
    for intent, phrases in ANALYTICS_INTENTS:
        if any(phrase in text for phrase in phrases):
            if intent == "inactive_users" and not about_staff:
                continue
            if intent == "engagement_forecast" and not (about_staff or "engagement" in text or "এনগেজমেন্ট" in text or "এঙ্গেজমেন্ট" in text):
                continue
            return intent
    return None


def _number_before(message: str, units: tuple[str, ...], default: int) -> int:
    text = message.translate(_BN_DIGITS).lower()
    match = re.search(r"(\d+)\s*(?:" + "|".join(units) + ")", text)
    return int(match.group(1)) if match else default


def _apply_chart_override(blocks: list[dict], message: str) -> None:
    text = message.lower()
    wanted = next(
        (
            kind
            for kind, words in CHART_TYPE_KEYWORDS
            if any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", text) for w in words)
        ),
        None,
    )
    if not wanted:
        return
    for block in blocks:
        if block.get("type") != "chart":
            continue
        if wanted in {"pie", "donut"} and len(block["series"]) != 1:
            continue
        block["chart_type"] = wanted


def _run_analytics(db: Session, current_user: models.User, intent: str, message: str, history=None) -> dict | None:
    """Returns the analytics result, or {"denied": text} when the user may not see it."""
    scope = visible_group_ids(db, current_user)  # None = every group
    if intent == "access_grants":
        if not current_user.is_super_admin:
            return {"denied": "সাময়িক অ্যাকসেসের অডিট শুধু সুপার এডমিন দেখতে পারবেন।"}
        result = analytics.access_grant_audit(db, days=_number_before(message, ("দিন", "day"), 30))
    elif intent == "inactive_users":
        result = analytics.inactive_users(db, days=_number_before(message, ("দিন", "day"), 30), group_ids=scope)
    elif intent == "engagement_forecast":
        result = analytics.engagement_trend_forecast(db, weeks=_number_before(message, ("সপ্তাহ", "week"), 6), group_ids=scope)
    elif intent == "role_distribution":
        result = analytics.role_distribution(db, group_ids=scope)
    elif intent == "group_membership":
        result = analytics.group_membership_breakdown(db, group_ids=scope)
    elif intent == "user_growth":
        result = analytics.user_growth_last_n_months(db, months=_number_before(message, ("মাস", "month"), 3), group_ids=scope)
    elif intent == "registration_trend":
        ev = retrieval.plan(message, db, current_user, history).event
        visible = [p.id for p in scope_projects(db.query(models.Project.id), db, current_user).all()] if not current_user.is_super_admin else None
        ids = [ev.id] if ev is not None else visible
        days = _number_before(message, ("দিন", "day", "din"), 30)
        if _number_before(message, ("সপ্তাহ", "week"), 0):
            days = 7 * _number_before(message, ("সপ্তাহ", "week"), 1)
        if _number_before(message, ("মাস", "month", "mash"), 0):
            days = 30 * _number_before(message, ("মাস", "month", "mash"), 1)
        result = analytics.registration_trend(db, days=days, project_ids=ids, event_name=ev.name if ev is not None else "")
    else:
        return None
    _apply_chart_override(result["blocks"], message)
    return result


def _analytics_system_prompt(current_user: models.User, result: dict) -> str:
    return (
        "তুমি Quantum Foundation (CRM & Communication Platform)-এর AI Assistant।\n"
        f"বর্তমান ব্যবহারকারী: {current_user.name}।\n\n"
        "নিচের ANALYTICS DATA ডাটাবেজ থেকে সরাসরি হিসাব করা সঠিক তথ্য। একই তথ্যের table ও chart ব্যবহারকারীকে "
        "আলাদাভাবে দেখানো হচ্ছে।\n"
        "নিয়ম:\n"
        "1. শুধু নিচের ডেটা ব্যবহার করে সংক্ষিপ্ত ব্যাখ্যা (narration) লেখো: মূল ফলাফল, উল্লেখযোগ্য পরিবর্তন বা প্যাটার্ন।\n"
        "2. কোনো সংখ্যা নিজে বানাবে না, অনুমান করবে না, বদলাবে না। ডেটায় যা নেই তা বলবে না।\n"
        "3. পুরো table আবার লিখবে না; শুধু গুরুত্বপূর্ণ সংখ্যা উল্লেখ করো।\n"
        "4. ডেটায় `method` থাকলে স্পষ্ট করে বলো যে এটি সাধারণ trend-extrapolation, machine learning নয়, তাই ফলাফল আনুমানিক।\n"
        "5. ব্যবহারকারী যে ভাষায় প্রশ্ন করেছেন (বাংলা/ইংরেজি), সেই ভাষায় উত্তর দাও।\n\n"
        f"ANALYTICS TITLE: {result['title']}\n"
        f"ANALYTICS DATA (JSON):\n{json.dumps(result['facts'], ensure_ascii=False, default=str)}"
    )


def _turns(history, message: str, budget: int = 0) -> list[dict]:
    """The conversation for the model. Without `budget`: the last 8 turns (the rule-based chat, as before). With
    `budget` (the AI chat agent): every turn that fits in that many characters, newest kept first — a question's
    tool rounds never push the earlier conversation out after 2 rounds any more (bug 18 Dec 2026)."""
    out = []
    items = list(history or [])
    if budget:
        kept, used = [], 0
        for t in reversed(items):
            size = len(str((t.text if hasattr(t, "text") else t.get("text", "")) or ""))
            if kept and used + size > budget:
                break
            kept.append(t)
            used += size
        items = list(reversed(kept))
    else:
        items = items[-8:]
    for t in items:
        role = t.role if hasattr(t, "role") else t.get("role")
        text = (t.text if hasattr(t, "text") else t.get("text", "")) or ""
        if role in ("user", "assistant") and text.strip():
            clip = 16000 if budget else 2000
            if out and out[-1]["role"] == role:
                out[-1]["content"] += "\n" + text[:clip]
            else:
                out.append({"role": role, "content": text[:clip]})
    while out and out[0]["role"] != "user":
        out.pop(0)
    if out and out[-1]["role"] == "user":
        out.pop()  # the current message is added below
    out.append({"role": "user", "content": message})
    return out


def _rejects_temperature(response: httpx.Response) -> bool:
    """Newer Claude models (Fable 5.x, Opus / Sonnet / Haiku 5.5) answer 400 "`temperature` is deprecated for this
    model." to any request carrying `temperature`."""
    if getattr(response, "status_code", 200) != 400:
        return False
    try:
        text = str((response.json().get("error") or {}).get("message") or "")
    except (ValueError, AttributeError):
        text = getattr(response, "text", "") or ""
    return "temperature" in text.lower()


CLAUDE_THINKING = 2048


def claude_max_tokens(answer_tokens: int) -> int:
    """Claude's max_tokens for an answer of this size. Current Claude models (Haiku 5.5, Sonnet 5.5, Opus 5.5) think
    before they answer and the thinking counts against max_tokens: a picture description with max_tokens 500 came back
    as one thinking block and no text (stop_reason max_tokens) — every guest picture / video got "cannot see it"
    while Gemini was at its daily limit (12 Dec 2026). So the thinking gets room of its own, as for Gemini 2.5."""
    return int(answer_tokens) + CLAUDE_THINKING


async def _anthropic_post(client: httpx.AsyncClient, url: str, headers: dict, payload: dict) -> httpx.Response:
    """POST /v1/messages; when the model refuses `temperature`, send the same request once more without it."""
    response = await client.post(url, headers=headers, json=payload)
    if "temperature" in payload and _rejects_temperature(response):
        payload = {k: v for k, v in payload.items() if k != "temperature"}
        response = await client.post(url, headers=headers, json=payload)
    response.raise_for_status()
    return response


def _history_turns(history, message: str, config: dict) -> list[dict]:
    return _turns(history, message, int(config.get("turns_budget") or 0))


# Prompt cache (user, 19 Dec 2026): a system prompt may hold CACHE_SPLIT between the part every guest shares (rules,
# tools, knowledge map …) and the part of this guest / this minute. Claude gets two text blocks, each marked
# cache_control (5 min): the shared block is read from the cache by the next guest, the whole system by the next round
# of the same message. Other providers get plain text (they cache an identical start on their own). Replies are never
# cached — every message still gets a fresh answer.
CACHE_SPLIT = "\n\n<<<cache-split>>>\n\n"


def plain_system(system_prompt: str) -> str:
    return (system_prompt or "").replace(CACHE_SPLIT, "\n\n")


def anthropic_system(system_prompt: str):
    """The `system` field for Claude: the plain string when there is no split, else cached text blocks."""
    if CACHE_SPLIT not in (system_prompt or ""):
        return system_prompt
    head, _, tail = system_prompt.partition(CACHE_SPLIT)
    blocks = [{"type": "text", "text": head, "cache_control": {"type": "ephemeral"}}]
    tail = plain_system(tail).strip()
    if tail:
        blocks.append({"type": "text", "text": tail, "cache_control": {"type": "ephemeral"}})
    return blocks


async def _anthropic_chat(config: dict[str, str], message: str, system_prompt: str, history=None) -> str:
    url = f"{config['endpoint']}/v1/messages"
    headers = {
        "x-api-key": config["api_key"],
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    payload = {
        "model": config["model"],
        "max_tokens": claude_max_tokens(int(config.get("max_tokens") or 2048)),
        "temperature": 0,
        "system": anthropic_system(system_prompt),
        "messages": _history_turns(history, message, config),
    }
    async with httpx.AsyncClient(timeout=60) as client:
        response = await _anthropic_post(client, url, headers, payload)
    body = response.json()
    llm_usage.note("anthropic", body, config)
    return "\n".join(
        block.get("text", "") for block in body.get("content", []) if block.get("type") == "text"
    ).strip()


async def _openai_compatible_chat(config: dict[str, str], message: str, system_prompt: str, history=None) -> str:
    endpoint = config["endpoint"]
    url = endpoint if endpoint.endswith("/chat/completions") else f"{endpoint}/chat/completions"
    headers = {"content-type": "application/json"}
    if config["api_key"]:
        headers["authorization"] = f"Bearer {config['api_key']}"
    payload = {
        "model": config["model"],
        "messages": [{"role": "system", "content": system_prompt}, *_history_turns(history, message, config)],
        "max_tokens": int(config.get("max_tokens") or 2048),
        "temperature": 0,
    }
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(url, headers=headers, json=payload)
        response.raise_for_status()
    body = response.json()
    llm_usage.note("openai", body, config)
    content = (body.get("choices") or [{}])[0].get("message", {}).get("content", "")
    if isinstance(content, list):
        return "\n".join(item.get("text", "") for item in content if isinstance(item, dict)).strip()
    return str(content).strip()


GEMINI_THINKING = 1024  # tokens a "thinking" Gemini (2.5) may think, ON TOP of the answer's own tokens


def gemini_generation(config: dict, max_tokens: int) -> dict:
    """Gemini's generation settings. A 2.5 model thinks before it answers and the thinking counts against
    maxOutputTokens: the final check's verdict was cut off after a few words (18 of 104) and the guest agent's JSON
    lost its end (real-model run 11 Dec 2026). So the thinking gets a budget of its own on top of the answer.
    A caller that wants JSON (config "json") gets Gemini's JSON mode: 35 of 137 agent answers came as plain text, and
    "found" / the action flags were lost."""
    out: dict = {"maxOutputTokens": max_tokens, "temperature": 0}
    if "2.5" in str(config.get("model") or ""):
        out["thinkingConfig"] = {"thinkingBudget": GEMINI_THINKING}
        out["maxOutputTokens"] = max_tokens + GEMINI_THINKING
    if config.get("json"):
        out["responseMimeType"] = "application/json"
    return out


def gemini_text(parts: list) -> str:
    """Gemini's answer text. One answer can come in several parts, cut anywhere — even inside a word or a JSON string.
    They are joined as they are: joined with a line break, words broke ("কো\\nয়ান্টাম") and the JSON reply could not be
    read ("Invalid control character"; real-model run 11 Dec 2026). Thought parts are not the answer."""
    return "".join(str(p.get("text") or "") for p in parts or [] if isinstance(p, dict) and not p.get("thought")).strip()


def gemini_headers(api_key: str) -> dict[str, str]:
    """The key goes in a header, never in the address: addresses are written to logs and error texts (22 Dec 2026)."""
    return {"x-goog-api-key": api_key}


async def _gemini_chat(config: dict[str, str], message: str, system_prompt: str, history=None) -> str:
    model = quote(config["model"], safe="")
    url = f"{config['endpoint']}/models/{model}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [
            {"role": "model" if t["role"] == "assistant" else "user", "parts": [{"text": t["content"]}]}
            for t in _history_turns(history, message, config)
        ],
        "generationConfig": gemini_generation(config, int(config.get("max_tokens") or 2048)),
    }
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(url, json=payload, headers=gemini_headers(config["api_key"]))
        response.raise_for_status()
    body = response.json()
    llm_usage.note("gemini", body, config)
    candidates = body.get("candidates", [])
    parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
    return gemini_text(parts)


async def _call_llm_vision(config: dict, prompt: str, images: list[tuple[str, bytes]], system_prompt: str = "") -> str:
    """A picture-reading call. Like _call_llm: when the main key fails (Gemini's daily limit — 429), the backup keys of
    the AI key list are tried in order. Without this, every picture (a guest's photo, a file in the AI chat) failed
    for the rest of the day while the Claude backup was never asked (12 Dec 2026)."""
    from .. import ai_task_models

    config = ai_task_models.apply(config)  # this work's own model, when one is set (সেটিংস → কোন কাজে কোন মডেল)
    try:
        return await _call_llm_vision_once(config, prompt, images, system_prompt)
    except Exception as first_error:  # noqa: BLE001 - any provider error / timeout → try a backup key
        for backup in config.get("fallbacks") or []:
            try:
                return await _call_llm_vision_once({**config, **backup, "fallbacks": []}, prompt, images, system_prompt)
            except Exception:  # noqa: BLE001
                logger.warning("AI backup key could not read the picture either (%s / %s)", backup.get("provider"), backup.get("model"))
        raise first_error


async def _call_llm_vision_once(config: dict[str, str], prompt: str, images: list[tuple[str, bytes]], system_prompt: str = "") -> str:
    """One question about pictures ([(mime type, bytes)]) — Anthropic, OpenAI-compatible or Gemini. Raises when the
    provider / model cannot read pictures (the caller then answers without them)."""
    import base64

    from ..vault import scan_text

    prompt, _ = scan_text(prompt)
    if config["provider"] != "anthropic":
        system_prompt = plain_system(system_prompt)
    blobs = [(mime, base64.b64encode(data).decode("ascii")) for mime, data in images]
    max_tokens = int(config.get("max_tokens") or 800)
    async with httpx.AsyncClient(timeout=90) as client:
        if config["provider"] == "anthropic":
            content = [{"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}} for mime, b64 in blobs]
            payload = {"model": config["model"], "max_tokens": claude_max_tokens(max_tokens), "temperature": 0,
                       "messages": [{"role": "user", "content": [*content, {"type": "text", "text": prompt}]}]}
            if system_prompt:
                payload["system"] = anthropic_system(system_prompt)
            response = await _anthropic_post(client, f"{config['endpoint']}/v1/messages", {
                "x-api-key": config["api_key"], "anthropic-version": "2023-06-01", "content-type": "application/json"}, payload)
            body = response.json()
            llm_usage.note("anthropic", body, config)
            return "\n".join(b.get("text", "") for b in body.get("content", []) if b.get("type") == "text").strip()
        if config["provider"] == "gemini":
            parts = [{"inline_data": {"mime_type": mime, "data": b64}} for mime, b64 in blobs] + [{"text": prompt}]
            payload = {"contents": [{"role": "user", "parts": parts}],
                       "generationConfig": gemini_generation(config, max_tokens)}
            if system_prompt:
                payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
            url = f"{config['endpoint']}/models/{quote(config['model'], safe='')}:generateContent"
            response = await client.post(url, json=payload, headers=gemini_headers(config["api_key"]))
            response.raise_for_status()
            body = response.json()
            llm_usage.note("gemini", body, config)
            cands = body.get("candidates", [])
            return gemini_text(cands[0].get("content", {}).get("parts", []) if cands else [])
        endpoint = config["endpoint"]
        url = endpoint if endpoint.endswith("/chat/completions") else f"{endpoint}/chat/completions"
        content = [{"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}} for mime, b64 in blobs]
        messages = ([{"role": "system", "content": system_prompt}] if system_prompt else []) + [
            {"role": "user", "content": [*content, {"type": "text", "text": prompt}]}]
        headers = {"content-type": "application/json", **({"authorization": f"Bearer {config['api_key']}"} if config["api_key"] else {})}
        response = await client.post(url, headers=headers, json={"model": config["model"], "messages": messages,
                                                                  "max_tokens": max_tokens, "temperature": 0})
        response.raise_for_status()
        body = response.json()
        llm_usage.note("openai", body, config)
        out = (body.get("choices") or [{}])[0].get("message", {}).get("content", "")
        if isinstance(out, list):
            return "\n".join(i.get("text", "") for i in out if isinstance(i, dict)).strip()
        return str(out).strip()


async def _call_llm(config: dict, message: str, system_prompt: str, history=None) -> str:
    """One model call. When it fails and the config carries backup keys (other switched-on entries of the
    AI key list), they are tried in order; the first error is raised when all fail."""
    from .. import ai_task_models

    config = ai_task_models.apply(config)  # this work's own model, when one is set (সেটিংস → কোন কাজে কোন মডেল)
    try:
        return await _call_llm_once(config, message, system_prompt, history)
    except Exception as first_error:  # noqa: BLE001 - any provider error / timeout → try a backup key
        for backup in config.get("fallbacks") or []:
            backup_config = {**config, **backup, "fallbacks": []}
            try:
                try:
                    return await _call_llm_once(backup_config, message, system_prompt, history)
                except httpx.ConnectError:  # the line dropped before anything was sent (28 Dec 2026): once more
                    return await _call_llm_once(backup_config, message, system_prompt, history)
            except Exception as exc:  # noqa: BLE001
                logger.warning("AI backup key failed too (%s / %s): %s %s", backup.get("provider"), backup.get("model"),
                               type(exc).__name__, getattr(getattr(exc, "response", None), "status_code", ""))
        raise first_error


async def _call_llm_once(config: dict, message: str, system_prompt: str, history=None) -> str:
    from ..vault import scan_text  # nothing secret-looking may leave for an outside LLM

    from .. import ai_usage

    message, _ = scan_text(message)
    system_prompt, _ = scan_text(system_prompt)
    try:
        if config["provider"] == "anthropic":
            return await _anthropic_chat(config, message, system_prompt, history)
        system_prompt = plain_system(system_prompt)
        if config["provider"] == "gemini":
            return await _gemini_chat(config, message, system_prompt, history)
        return await _openai_compatible_chat(config, message, system_prompt, history)
    except Exception:
        ai_usage.record(config, failed=True)  # a failed call counts too (ব্যর্থ)
        raise


# ── streaming (the AI chat agent only — user's choice 18 Dec 2026; the guest / Social Inbox agent stays as it is) ──

async def _sse_lines(response: httpx.Response):
    """The JSON of each `data:` line of a server-sent-events answer."""
    async for line in response.aiter_lines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data or data == "[DONE]":
            continue
        try:
            yield json.loads(data)
        except ValueError:
            continue


async def _anthropic_stream(config: dict, message: str, system_prompt: str, history, on_text) -> str:
    url = f"{config['endpoint']}/v1/messages"
    headers = {"x-api-key": config["api_key"], "anthropic-version": "2023-06-01", "content-type": "application/json"}
    payload = {"model": config["model"], "max_tokens": claude_max_tokens(int(config.get("max_tokens") or 2048)),
               "system": anthropic_system(system_prompt), "messages": _history_turns(history, message, config), "stream": True}
    parts: list[str] = []
    usage: dict = {}
    async with httpx.AsyncClient(timeout=60) as client:
        async with client.stream("POST", url, headers=headers, json=payload) as response:
            response.raise_for_status()
            async for event in _sse_lines(response):
                kind = event.get("type")
                if kind == "message_start":
                    usage.update((event.get("message") or {}).get("usage") or {})
                elif kind == "message_delta":
                    usage.update(event.get("usage") or {})
                elif kind == "content_block_delta" and (event.get("delta") or {}).get("type") == "text_delta":
                    parts.append(str(event["delta"].get("text") or ""))
                    await on_text("".join(parts))
                elif kind == "error":
                    raise RuntimeError(str((event.get("error") or {}).get("message") or "stream error")[:200])
    llm_usage.note("anthropic", {"usage": usage}, config)
    return "".join(parts).strip()


async def _openai_compatible_stream(config: dict, message: str, system_prompt: str, history, on_text) -> str:
    endpoint = config["endpoint"]
    url = endpoint if endpoint.endswith("/chat/completions") else f"{endpoint}/chat/completions"
    headers = {"content-type": "application/json"}
    if config["api_key"]:
        headers["authorization"] = f"Bearer {config['api_key']}"
    payload = {"model": config["model"], "max_tokens": int(config.get("max_tokens") or 2048), "temperature": 0,
               "messages": [{"role": "system", "content": system_prompt}, *_history_turns(history, message, config)],
               "stream": True, "stream_options": {"include_usage": True}}  # the last piece carries the token counts
    parts: list[str] = []
    usage: dict = {}
    async with httpx.AsyncClient(timeout=60) as client:
        async with client.stream("POST", url, headers=headers, json=payload) as response:
            response.raise_for_status()
            async for event in _sse_lines(response):
                if event.get("usage"):
                    usage = event["usage"]
                delta = ((event.get("choices") or [{}])[0] or {}).get("delta") or {}
                piece = delta.get("content")
                if isinstance(piece, list):
                    piece = "".join(str(x.get("text") or "") for x in piece if isinstance(x, dict))
                if piece:
                    parts.append(str(piece))
                    await on_text("".join(parts))
    llm_usage.note("openai", {"usage": usage}, config)
    return "".join(parts).strip()


async def _gemini_stream(config: dict, message: str, system_prompt: str, history, on_text) -> str:
    model = quote(config["model"], safe="")
    url = f"{config['endpoint']}/models/{model}:streamGenerateContent?alt=sse"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "model" if t["role"] == "assistant" else "user", "parts": [{"text": t["content"]}]}
                     for t in _history_turns(history, message, config)],
        "generationConfig": gemini_generation(config, int(config.get("max_tokens") or 2048)),
    }
    parts: list[str] = []
    last: dict = {}
    async with httpx.AsyncClient(timeout=60) as client:
        async with client.stream("POST", url, json=payload, headers=gemini_headers(config["api_key"])) as response:
            response.raise_for_status()
            async for event in _sse_lines(response):
                last = event
                candidates = event.get("candidates") or []
                # joined as they are (not gemini_text: it strips, and a piece may end in a space)
                piece = "".join(str(p.get("text") or "") for p in (candidates[0].get("content", {}).get("parts", [])
                                if candidates else []) if isinstance(p, dict) and not p.get("thought"))
                if piece:
                    parts.append(piece)
                    await on_text("".join(parts))
    llm_usage.note("gemini", last, config)
    return "".join(parts).strip()


async def _call_llm_stream(config: dict, message: str, system_prompt: str, history, on_text) -> str:
    """Like _call_llm, but the answer's text is handed to `on_text(text so far)` while it arrives. When streaming fails
    (a provider / proxy that cannot stream, an error) the ordinary call answers — with the backup keys — so a
    question never fails because of streaming; on_text then gets the whole answer at once."""
    from .. import ai_task_models
    from ..vault import scan_text

    config = ai_task_models.apply(config)
    message, _ = scan_text(message)
    system_prompt, _ = scan_text(system_prompt)
    if config["provider"] != "anthropic":
        system_prompt = plain_system(system_prompt)
    stream = {"anthropic": _anthropic_stream, "gemini": _gemini_stream}.get(config["provider"], _openai_compatible_stream)
    try:
        return await stream(config, message, system_prompt, history, on_text)
    except Exception as exc:  # noqa: BLE001 - fall back to the ordinary call
        logger.info("AI chat streaming failed (%s) — ordinary call", type(exc).__name__)
    raw = await _call_llm(config, message, system_prompt, history)
    await on_text(raw)
    return raw


def _workflow_request_help(db: Session, user: models.User, message: str) -> dict | None:
    from ..workflows import engine, router as wf_router

    found = wf_router.match(db, user, message)
    if found is None:
        return None
    if engine.can(db, user, "workflows.run"):
        fields = []
        for key, spec in (found.template.params_schema or {}).items():
            field = {"key": key, "label": spec.get("label", key), "type": spec.get("type", "text"),
                     "value": found.params.get(key, "")}
            if field["type"] == "event":
                events = scope_projects(db.query(models.Project), db, user)
                field["options"] = [{"value": event.id, "label": event.name}
                                    for event in events.order_by(models.Project.created_at.desc()).limit(100).all()]
            fields.append(field)
        return {
            "response": "এই কাজের জন্য অনুমতিসাপেক্ষ workflow মিলেছে। নিচে workflow ও প্রয়োজনীয় তথ্য মিলিয়ে দেখুন; “workflow শুরু করুন” চাপার আগে কিছু চলবে না। "
                        "শুরু করার পর workflow-এর recipient preview, form ও approval ধাপ প্রযোজ্য থাকবে।",
            "blocks": [{"type": "workflow_start", "template_key": found.template.key, "name": found.template.name,
                        "description": found.template.description, "tier": found.template.tier,
                        "requires_approval": found.template.requires_approval, "params": found.params, "fields": fields}],
            "actions": [app_map._link("কাজের ইতিহাস খুলুন", "/admin/agent-actions?tab=runs", "চালানো workflow-এর অবস্থা")],
            "auto_navigate": None,
            "provider": "workflow",
            "model": "rules",
        }
    return {
        "response": f"“{found.template.name}” workflow চালানোর অনুমতি আপনার নেই (workflows.run)।",
        "blocks": [],
        "actions": [app_map._link("AI Agent কাজ খুলুন", "/admin/agent-actions", "অনুমতি চাইতে বা কাজের অবস্থা দেখতে")],
        "auto_navigate": None,
        "provider": "read-only",
        "model": "rules",
    }


@router.post("/chat", response_model=AgentChatResponse)
async def agent_chat(
    payload: AgentChatRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Every reply passes the secret scanner before it leaves the server."""
    from fastapi.concurrency import run_in_threadpool

    from ..vault import scan_text

    # The database work (retrieval, context) is synchronous: run it in a worker
    # thread so one slow question never freezes every other request of this
    # worker. The LLM call itself is awaited on the event loop (_llm below).
    out = await run_in_threadpool(_agent_chat, payload, db, current_user)
    if isinstance(out, dict) and isinstance(out.get("response"), str):
        out["response"], _ = scan_text(out["response"])
    return out


def _require_widget_access(db: Session, user: models.User) -> None:
    if not _can_use_widget(db, user, _settings_map(db)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="এই অ্যাকাউন্টের জন্য AI চ্যাট উইজেট চালু নেই।")


def _widget_send_allowed(db: Session, user: models.User, platform: str) -> bool:
    from .. import hermes_commands as hc

    if platform == "team":
        return user.is_super_admin or permissions.has_perm(db, user, "chat.use")
    return hc.may_send_external(db, user, platform)


def _require_widget_send(db: Session, user: models.User, platform: str) -> None:
    _require_widget_access(db, user)
    if not _widget_send_allowed(db, user, platform):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="এই প্ল্যাটফর্মে মেসেজ পাঠানোর অনুমতি নেই।")


@router.post("/widget/skill/{run_id}/{decision}")
def widget_skill_decision(
    run_id: int,
    decision: Literal["confirm", "cancel"],
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    from .. import staff_skills

    _require_widget_access(db, current_user)
    run = db.get(models.HermesRun, run_id)
    if run is None or run.kind != staff_skills.RUN_KIND["widget"] or run.asked_by != current_user.id:
        raise HTTPException(status_code=404, detail="এই প্রিভিউ পাওয়া যায়নি।")
    try:
        run = (staff_skills.confirm(db, current_user, run_id) if decision == "confirm"
               else staff_skills.cancel(db, current_user, run_id))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return staff_skills.run_out(run)


@router.get("/widget/send/recipients")
def widget_send_recipients(
    platform: str,
    q: str = "",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    from .. import hermes_commands as hc

    if platform not in hc.SEND_PLATFORMS:
        raise HTTPException(status_code=400, detail="প্ল্যাটফর্ম ঠিক নেই।")
    _require_widget_send(db, current_user, platform)
    return hc.recipients(db, current_user, platform, q)


@router.post("/widget/send/preview")
def widget_send_preview(
    payload: WidgetSendPreviewIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    from .. import hermes_commands as hc

    _require_widget_send(db, current_user, payload.platform)
    try:
        return hc.send_preview(db, current_user, payload.platform, payload.account, payload.to, payload.text, payload.subject)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _widget_send_run(db: Session, user: models.User, run_id: int) -> models.HermesRun:
    run = db.get(models.HermesRun, run_id)
    if run is None or run.kind != "send" or run.asked_by != user.id:
        raise HTTPException(status_code=404, detail="এই প্রিভিউ পাওয়া যায়নি।")
    try:
        platform = json.loads(run.question or "{}").get("platform") or ""
    except ValueError:
        platform = ""
    _require_widget_send(db, user, platform)
    return run


@router.post("/widget/send/{run_id}/{decision}")
async def widget_send_decision(
    run_id: int,
    decision: Literal["confirm", "cancel"],
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    from .. import hermes_commands as hc

    _widget_send_run(db, current_user, run_id)
    try:
        return (await hc.send_confirm(db, current_user, run_id) if decision == "confirm"
                else hc.send_cancel(db, current_user, run_id))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/widget/action/{run_id}/try")
def widget_action_try(run_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """A teaching card's "আগে পরীক্ষা করুন": the test card (questions from the person's own inbox + the cost)."""
    from app.agent import try_change, widget_agent

    _require_widget_access(db, current_user)
    ctx = widget_agent.Ctx(db, current_user, {}, "")
    try:
        try_change.make_card(ctx, run_id)
    except try_change.Refused as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    card = next((b["run"] for b in ctx.blocks if b.get("type") == "agent_action"), None)
    if card is None:
        raise HTTPException(status_code=409, detail="পরীক্ষার কার্ড বানানো যায়নি")
    return card


@router.post("/widget/try/{run_id}/next")
async def widget_try_next(run_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """One reply of a before / after test (without, then with the change); the page calls it until the card is done."""
    from app.agent import try_change

    _require_widget_access(db, current_user)
    try:
        return await try_change.run_next(db, current_user, run_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, try_change.Refused) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/widget/action/{run_id}/{decision}")
def widget_action_decision(
    run_id: int,
    decision: Literal["confirm", "cancel"],
    choice: str = "",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """A confirmation card of the widget agent (edit / add guest, teach the AI, memory): run it once, or cancel.
    A card with choices (same-topic rule: replace / keep_both) needs ?choice=."""
    from app.agent import widget_agent

    _require_widget_access(db, current_user)
    try:
        return (widget_agent.confirm_action(db, current_user, run_id, choice[:20]) if decision == "confirm"
                else widget_agent.cancel_action(db, current_user, run_id))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/run")
async def agent_run(
    payload: AgentRunIn,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """The widget as a tool-using agent: ONE round per request (the web proxy cuts a request after 75 s).
    Returns {done, say, steps, blocks, actions, next}; while `next` is set the widget calls again with state=next.
    Actions never run here — they come back as confirmation cards (app/agent/widget_agent.py)."""
    from ..vault import scan_text

    out = await _agent_run(payload, db, current_user)
    for key in ("say", "response"):
        if isinstance(out.get(key), str):
            out[key], _ = scan_text(out[key])
    return out


@router.post("/run/stream")
async def agent_run_stream(
    payload: AgentRunIn,
    current_user: models.User = Depends(get_current_user),
):
    """/run, streamed (server-sent events): `{"type": "say", "say": text so far}` or `{"type": "say", "add": the next
    words}` while the model writes, then
    `{"type": "result", "data": <the /run answer>}` or `{"type": "error", "status", "detail"}`. A comment line every
    10 s keeps proxies from closing a quiet connection. Its own database session: the request's one is closed when the
    streamed answer starts."""
    import asyncio

    from fastapi.responses import StreamingResponse

    from ..database import SessionLocal
    from ..vault import scan_text

    user_id = current_user.id
    queue: asyncio.Queue = asyncio.Queue()

    def event(data: dict) -> str:
        return "data: " + json.dumps(data, ensure_ascii=False, default=str) + "\n\n"

    sent = {"say": ""}

    async def on_say(text: str) -> None:
        masked = scan_text(text)[0]
        before, sent["say"] = sent["say"], masked
        if before and masked.startswith(before):  # only the new words (the whole text each time grew as n²)
            await queue.put({"type": "say", "add": masked[len(before):]})
        else:
            await queue.put({"type": "say", "say": masked})

    async def work() -> None:
        try:
            with SessionLocal() as db:
                user = db.get(models.User, user_id)
                out = await _agent_run(payload, db, user, on_say)
            for key in ("say", "response"):
                if isinstance(out.get(key), str):
                    out[key], _ = scan_text(out[key])
            await queue.put({"type": "result", "data": out})
        except HTTPException as exc:
            await queue.put({"type": "error", "status": exc.status_code, "detail": exc.detail})
        except Exception:  # noqa: BLE001
            logger.exception("AI chat stream failed")
            await queue.put({"type": "error", "status": 500, "detail": "AI উত্তর তৈরি করা যায়নি — আবার চেষ্টা করুন।"})

    async def events():
        task = asyncio.create_task(work())
        try:
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=10)
                except asyncio.TimeoutError:
                    yield ": wait\n\n"
                    continue
                yield event(item)
                if item["type"] != "say":
                    break
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/attach")
async def agent_attach(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """A file / picture / audio from the person's own computer → text the AI chat can read (nothing is stored).
    app/agent/attachments.py"""
    from app.agent import attachments

    if not _can_use_widget(db, current_user, _settings_map(db)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="এই অ্যাকাউন্টের জন্য AI চ্যাট উইজেট চালু নেই।")
    from app.agent.widget_agent import NO_ACCESS, ai_may

    if not ai_may(db, current_user, "ai_chat.files"):  # Roles → AI অ্যাক্সেস
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=NO_ACCESS)
    data = await file.read(attachments.MAX_UPLOAD + 1)
    try:
        return await attachments.read_upload(db, current_user, file.filename or "", file.content_type or "", data)
    except attachments.AttachError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


_LINK_CARDS: dict[str, dict] = {}


@router.get("/link-preview")
async def agent_link_preview(
    url: str = Query(..., min_length=8, max_length=2000),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """A preview card (title, site, a line, OUR copy of the picture) for a link in the AI chat — the person's own
    message or composer (user's request, 12 Dec 2026). The same guards as the agent's page reading: http(s) only,
    no phone / e-mail in the link, inside addresses refused (social_links), the picture is fetched by the server."""
    from app import social_links
    from app.agent.widget_agent import _PERSONAL_IN_URL

    if not _can_use_widget(db, current_user, _settings_map(db)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="এই অ্যাকাউন্টের জন্য AI চ্যাট উইজেট চালু নেই।")
    url = url.strip()
    if not re.match(r"https?://[^\s/]+", url, re.I):
        raise HTTPException(status_code=422, detail="পূর্ণ লিংক দিন (https://…)")
    if _PERSONAL_IN_URL.search(url.split("://", 1)[1]):
        raise HTTPException(status_code=422, detail="লিংকে ফোন / ইমেইলের মতো তথ্য আছে — প্রিভিউ আনা হয় না")
    if url in _LINK_CARDS:
        return _LINK_CARDS[url]
    page = await social_links.read(url)
    final = str(page.get("url") or url)
    card = {"url": url, "title": str(page.get("title") or "")[:300], "site": (urlparse(final).hostname or "").removeprefix("www."),
            "description": str(page.get("description") or "")[:300], "image": "", "why": "" if page.get("title") else str(page.get("why") or "")}
    if page.get("image"):
        card["image"] = await social_links.save_image(str(page["image"]), f"agent-link-{current_user.id}")
    if len(_LINK_CARDS) > 300:
        _LINK_CARDS.clear()
    _LINK_CARDS[url] = card
    return card


def _run_done(text: str, provider: str = "agent", model: str = "", blocks=None, actions=None, steps=None) -> dict:
    return {"done": True, "say": text, "response": text, "blocks": blocks or [], "actions": actions or [],
            "steps": steps or [], "next": None, "auto_navigate": None, "provider": provider, "model": model}


async def _legacy_answer(payload: AgentRunIn, db: Session, user: models.User) -> dict:
    """No model (or it failed on the first round): the rule-based pipeline answers, as before."""
    from fastapi.concurrency import run_in_threadpool

    req = AgentChatRequest(message=payload.message, history=payload.history, current_page=payload.current_page,
                           key_id=payload.key_id, model=payload.model)
    try:
        out = await run_in_threadpool(_agent_chat, req, db, user)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_403_FORBIDDEN:
            raise
        return _run_done(str(exc.detail), provider="rules")
    text = out.get("response") or ""
    return {**_run_done(text, out.get("provider") or "rules", out.get("model") or "", out.get("blocks"), out.get("actions")),
            "auto_navigate": out.get("auto_navigate")}


async def _agent_run(payload: AgentRunIn, db: Session, user: models.User, on_say=None) -> dict:
    import asyncio

    from fastapi.concurrency import run_in_threadpool

    from app.agent import widget_agent as wa

    stored = _settings_map(db)
    if not _can_use_widget(db, user, stored):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="এই অ্যাকাউন্টের জন্য AI চ্যাট উইজেট চালু নেই।")
    # the user's rule (2026-11-27): the widget agent sees everything this ACCOUNT may see — its permissions decide,
    # the "AI কোন ডেটা ব্যবহার করবে" switches do not narrow it (they still apply to the old rule-based answers)
    perms = get_effective_permissions(db, user)
    access = {res: bool(user.is_super_admin or need in perms) for res, need in RESOURCE_PERMISSION.items()}
    state = payload.state
    message = (payload.message or "").strip()
    if state is None and not message and payload.attachments:
        message = "সংযুক্ত ফাইলে কী আছে, ছোট করে বলো।"
    if state is None:
        if not message:
            raise HTTPException(status_code=400, detail="মেসেজ লিখুন")
        command = await wa.slash_command(db, user, message, access, [t.model_dump() for t in payload.history])
        if command is not None:
            return command
        remember = REMEMBER_RE.match(message)
        if remember and not payload.incognito:  # "মনে রাখো …" — the user's own memory, as before (no model call)
            return await _legacy_answer(payload, db, user)
    config, source = _resolved_config_for_user(db, user)
    if source != "none":
        config = _chosen_key(db, config, payload.key_id, payload.model, user)
    has_ai = source != "none" and (bool(config.get("api_key")) or config.get("provider") == "openai_compatible")
    if not has_ai:
        if state is None and payload.attachments:
            return _run_done("সংযুক্ত ফাইল পড়ে উত্তর দিতে AI মডেল লাগে — এই অ্যাকাউন্টে এখন AI মডেল চালু নেই।", provider="rules")
        if state is None:
            return await _legacy_answer(payload, db, user)
        return _run_done("AI মডেল এখন পাওয়া যাচ্ছে না।", provider="rules")

    round_no = state.round if state else 1
    question = state.question if state else message
    if state:
        turns = [{"role": t.role, "text": t.text} for t in state.turns]
        current = state.current
    else:
        turns = [{"role": t.role, "text": t.text} for t in payload.history]
        current = message
    page = payload.current_page
    from .. import social_ai as _sa

    seen_text = _sa.mask_contacts(" ".join((payload.page_context or "").split())[:1500])  # no phone / e-mail to the model
    page_line = f"{page} — পেজে যা দেখা যাচ্ছে: {seen_text}" if seen_text else page
    controls = _sa.mask_contacts((payload.page_controls or "")[:10000]).strip()
    if controls:
        page_line += f"\nপাতার ঘর ও বোতাম (এখন যা দেখা যাচ্ছে; fill_form-এ box = [b..]):\n{controls}"
    system = await run_in_threadpool(wa.system_prompt, db, user, access, page_line,
                                     "" if payload.incognito else _memory(db, user))
    if payload.incognito:
        system += ("\n\nইনকগনিটো চ্যাট: এই কথোপকথন সেভ হয় না; remember টুল চলবে না, আগের মেমরিও এখানে নেই।")
    if payload.chat_id and not payload.incognito:  # a long chat: what fell out of the history the browser sends (chat_summary.py)
        from app.agent import chat_summary

        system += chat_summary.prompt_block(db, user, payload.chat_id)
    if state is None and payload.attachments:
        from app.agent import attachments as agent_attachments

        current += agent_attachments.prompt_block([a.model_dump() for a in payload.attachments])
    if state is None:
        from app.agent import teach_chat

        current += await run_in_threadpool(wa.taught_block, db, question)
        current += await run_in_threadpool(teach_chat.fitting_text, db, question)
        current += await run_in_threadpool(wa.guide_block, db, user, question)
    if state:  # the model only sees the last turns: keep the person's question in front of it
        current = f"ব্যবহারকারীর প্রশ্ন ছিল: {question}\n\n{current}"
    asked = current + wa.language_note(question)  # not kept in the turns: said again with each round
    call_config = {**config, "max_tokens": 4000, "turns_budget": TURNS_BUDGET}  # 1500 cut a long form's fill_form in the middle
    try:
        if on_say is None:
            raw = await asyncio.wait_for(_call_llm(call_config, asked, system, turns), timeout=55)
        else:  # streaming: the "say" of the JSON answer goes out while it is being written
            shown = {"say": ""}

            async def on_text(text: str) -> None:
                say = wa.partial_say(text)
                if say is not None and say != shown["say"]:
                    shown["say"] = say
                    await on_say(say)

            raw = await asyncio.wait_for(_call_llm_stream(call_config, asked, system, turns, on_text), timeout=55)
    except Exception as exc:  # noqa: BLE001 - provider error / timeout
        logger.warning("widget agent model call failed: %s", type(exc).__name__)
        if state is None:
            return await _legacy_answer(payload, db, user)
        return _run_done(f"(AI মডেল থেকে উত্তর আসেনি: {type(exc).__name__}। আবার চেষ্টা করুন।)",
                         provider=config["provider"], model=config["model"])
    parsed = wa.parse(raw)
    if parsed.get("planning"):  # its own planning text, never shown: search the question for it instead
        if round_no >= wa.MAX_ROUNDS:
            return _run_done("দুঃখিত, এবার উত্তর তৈরি করা যায়নি — আবার জিজ্ঞেস করুন (অন্য কথায় বা বাংলায়)।",
                             provider=config["provider"], model=config["model"])
        parsed = {"say": "", "tools": [{"name": "search_everything", "args": {"query": question[:200]}}]}
        raw = json.dumps(parsed, ensure_ascii=False)
    draft = ""
    talk = False
    if round_no == 1 and parsed.get("talk"):
        first = wa.Ctx(db, user, access, page)
        first.evidence = "\n".join([current, *(t["text"] for t in turns)])
        talk = await run_in_threadpool(wa.is_talk, first, parsed, question)
    if not parsed["tools"] and round_no == 1 and not talk and wa.needs_grounding(question, parsed["say"]):
        # search first: a first answer without any look-up is checked against our data before it is sent
        draft = parsed["say"]
        parsed = {"say": "", "tools": [{"name": "search_everything", "args": {"query": question[:200]}}]}
        raw = json.dumps(parsed, ensure_ascii=False)
    if not parsed["tools"] or round_no >= wa.MAX_ROUNDS:
        text = parsed["say"].strip() or (
            "দুঃখিত, এবার উত্তর তৈরি করা যায়নি — আবার জিজ্ঞেস করুন (অন্য কথায় বা ছোট করে)।" if parsed["tools"] else "কাজ শেষ।")
        done = _run_done(text, provider=config["provider"], model=config["model"])
        if wa.LANGUAGE_FIX not in current and round_no < wa.MAX_ROUNDS and wa.is_banglish(text):
            return {**done, "done": False, "say": "", "response": "",
                    "steps": [{"tool": "language", "label": "বাংলায় লিখছি", "ok": True, "note": ""}],
                    "next": {"question": question, "checked": bool(state and state.checked), "graph": state.graph if state else "",
                             "asked_at": state.asked_at if state else len(turns), "round": round_no + 1,
                             "turns": [*turns, {"role": "user", "text": current[:16000]}, {"role": "assistant", "text": raw[:16000]}][-40:],
                             "current": wa.language_feedback(text)}}
        from app.agent import teach_chat

        this_question = "\n".join([current, *(t["text"] for t in turns[state.asked_at if state else len(turns):])])
        if (round_no < wa.MAX_ROUNDS - 1 and teach_chat.told(question) and teach_chat.NUDGE not in this_question
                and wa.CARD_SHOWN not in this_question and "save_rule" in await run_in_threadpool(wa.tools_for, db, user)):
            return {**done, "done": False, "say": "", "response": "",
                    "steps": [{"tool": "teach", "label": "শেখানোর কার্ড বানাচ্ছি", "ok": True, "note": ""}],
                    "next": {"question": question, "checked": bool(state and state.checked), "graph": state.graph if state else "",
                             "asked_at": state.asked_at if state else len(turns), "round": round_no + 1,
                             "turns": [*turns, {"role": "user", "text": current[:16000]}, {"role": "assistant", "text": raw[:16000]}][-40:],
                             "current": teach_chat.NUDGE}}
        if talk:
            return done
        from app.agent import graph

        if state and not state.graph and round_no < wa.MAX_ROUNDS - 1 and graph.asked(question) and (
                {"analyze", "data_analyze"} & set(await run_in_threadpool(wa.tools_for, db, user))):
            return {**done, "done": False, "say": "", "response": "",
                    "steps": [{"tool": "graph", "label": "গ্রাফ বানাচ্ছি", "ok": True, "note": ""}],
                    "next": {"question": question, "checked": state.checked, "asked_at": state.asked_at, "round": round_no + 1, "graph": "nudged",
                             "turns": [*turns, {"role": "user", "text": current[:16000]}, {"role": "assistant", "text": raw[:16000]}][-40:],
                             "current": graph.NUDGE}}
        if round_no >= wa.MAX_ROUNDS - 1 or (state and state.checked) or not wa.needs_grounding(question, text):
            return done
        from app.agent import answer_check

        asked_at = state.asked_at if state else len(turns)
        ctx = wa.Ctx(db, user, access, page, surface=payload.surface)
        ctx.incognito = bool(payload.incognito)
        ctx.evidence = "\n".join([system, current, *(t["text"] for t in turns)])
        found = "\n\n".join([t["text"] for t in turns[asked_at:]] + [current])
        names = await run_in_threadpool(wa.tools_for, db, user)
        verdict = await answer_check.check(_call_llm, config, question, text, found, wa.talk_of(turns[:asked_at]), names,
                                           wa._unknown_numbers(ctx, text))
        if verdict["lesson"] and not payload.incognito:
            ctx.own_words = question
            done["steps"], _ = await run_in_threadpool(wa.run_tools, ctx, [{"name": "remember", "args": {
                "note": verdict["lesson"], "quote": verdict["quote"]}}])
        if verdict["ok"]:
            return done
        return {"done": False, "say": "", "response": "", "blocks": [], "actions": [], "auto_navigate": None, "memo": "",
                "steps": [*done["steps"], {"tool": "answer_check", "label": "উত্তর মিলিয়ে ঠিক করছি", "ok": True, "note": ""}],
                "provider": config["provider"], "model": config["model"],
                "next": {"question": question, "checked": True, "graph": state.graph if state else "", "asked_at": asked_at, "round": round_no + 1,
                         "turns": [*turns, {"role": "user", "text": current[:16000]}, {"role": "assistant", "text": raw[:16000]}][-40:],
                         "current": answer_check.feedback(text, verdict["problem"])}}
    ctx = wa.Ctx(db, user, access, page, surface=payload.surface)
    ctx.incognito = bool(payload.incognito)
    ctx.page_controls = (payload.page_controls or "").strip()
    ctx.shown_pages = wa.pages_shown_before(turns)  # one page = one button per question, over all rounds
    ctx.evidence = "\n".join([question, current, *(str(t.get("text") or "") for t in turns)])
    looked = "[এই উত্তরের জন্য যা দেখা হয়েছিল"  # chatHistory.js: after this mark an old answer carries its tool results
    ctx.given = "\n".join([question, current, *(str(t.get("text") or "") if t["role"] == "user"
                                                else str(t.get("text") or "").partition(looked)[2] for t in turns)])
    ctx.own_words = "\n".join([question, *(str(t.get("text") or "").partition("\n\nব্যবহারকারীর সংযুক্ত ফাইল")[0]
                                           for t in turns[:state.asked_at if state else None] if t["role"] == "user")])
    ctx.said = [t for t in [question, *(str(t.get("text") or "") for t in
                [{"role": "user", "text": current}, *reversed(turns)] if t["role"] == "user")]
                if "TOOL RESULTS (" not in t]  # the attached files' text is in `current` of round 1
    steps, results = await run_in_threadpool(wa.run_tools, ctx, parsed["tools"])
    follow = wa.follow_up_text(results, round_no, ctx.proposed > 0)
    if draft:
        follow += wa.grounding_note(draft)
    # filter / search / "take me to": the page opens right away (no confirmation — the user's rule)
    # memo: what this round looked up — the chat keeps it on the answer and sends it back with the history
    return {"done": False, "say": parsed["say"].strip(), "response": "", "steps": steps, "blocks": ctx.blocks, "memo": wa.memo(results),
            "actions": ctx.actions, "auto_navigate": ctx.navigate, "provider": config["provider"], "model": config["model"],
            "next": {"question": question,
                     "turns": [*turns, {"role": "user", "text": current[:16000]}, {"role": "assistant", "text": raw[:16000]}][-40:],
                     "current": follow, "round": round_no + 1, "checked": bool(state and state.checked),
                     "graph": "drawn" if any(b.get("type") == "chart" for b in ctx.blocks) else state.graph if state else "",
                     "asked_at": state.asked_at if state else len(turns)}}


def _memory(db: Session, user: models.User) -> str:
    from .ai_chat_store import memory_block

    try:
        return memory_block(db, user)
    except Exception:  # noqa: BLE001 - a broken note never blocks the answer
        return ""


@router.get("/model-catalog")
def model_catalog(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """The AI chat's model menu: provider → models this person may use (never a key itself)."""
    from .. import ai_models

    if not _can_use_widget(db, current_user, _settings_map(db)):
        raise HTTPException(status_code=403, detail="এই অ্যাকাউন্টের জন্য AI চ্যাট উইজেট চালু নেই।")
    config, source = _resolved_config_for_user(db, current_user)
    if source == "none":
        return {"groups": [], "default": None, "choosable": False}
    if not config.get("key_id"):  # own / group key: that one model only, not choosable here
        provider = config["provider"]
        return {"groups": [{"key_id": "", "provider": provider, "label": ai_models.PROVIDER_LABELS.get(provider, provider),
                            "models": [{"id": config["model"], "name": config["model"]}]}],
                "default": {"key_id": "", "model": config["model"]}, "choosable": False}
    out = ai_models.catalog(db, current_user, {"key_id": config["key_id"], "model": config["model"]})
    return {**out, "choosable": True}


@router.get("/chat-models")
def chat_models(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    """The AI chat's model chip: the switched-on keys this person may pick (never a key itself)."""
    from .. import ai_keys

    if not _can_use_widget(db, current_user, _settings_map(db)):
        raise HTTPException(status_code=403, detail="এই অ্যাকাউন্টের জন্য AI চ্যাট উইজেট চালু নেই।")
    config, source = _resolved_config_for_user(db, current_user)
    if source == "none":
        return {"choosable": False, "configured": False, "keys": [], "current": None}
    if not config.get("key_id"):  # own / group key: that one only
        return {"choosable": False, "configured": True, "keys": [], "current": {"provider": config["provider"], "model": config["model"]}}
    keys = [{"id": k["id"], "name": k.get("name") or "", "provider": k.get("provider") or "",
             "model": _key_config(k)["model"], "main": k["id"] == config["key_id"]} for k in ai_keys.enabled(db)]
    return {"choosable": len(keys) > 1, "configured": True, "keys": keys, "current": {"key_id": config["key_id"],
            "provider": config["provider"], "model": config["model"]}}


def _llm(config, message, system_prompt, history=None) -> str:
    """Call the LLM from the worker thread on the server's event loop."""
    import anyio

    return anyio.from_thread.run(_call_llm, config, message, system_prompt, history)


GREETING_REPLY = (
    "আসসালামু আলাইকুম! আমি আপনার CRM সহকারী। যেমন জিজ্ঞেস করতে পারেন:\n"
    "• “Orientation 2026-এ কতজন registration / payment করেছে?”\n"
    "• “আমার pending task কয়টা?” · “01711… কার নাম্বার?”\n"
    "• “গত ৩০ দিনের registration trend দেখাও”\n"
    "• “Payment setting-এ নিয়ে যাও” · “paid guest-দের congrats email পাঠাও”\n"
    "• “Interested স্টেজের ঢাকার অতিথিদের তালিকা দাও” · “এই মাসের নতুন লিড দিয়ে Google Sheet বানাও”\n"
    "• Google Sheet-এর লিংক দিয়ে: “এই sheet পড়ো” বা “এই sheet import করো” (এন্ট্রির আগে নিশ্চিত করতে বলা হবে)"
)


def _chosen_key(db: Session, config: dict, key_id: Optional[str], model: Optional[str] = None,
                user: Optional[models.User] = None) -> dict:
    """The model menu: a switched-on key of the main list (the others stay its backups) and one of its models that this
    person may use (ai_models.py)."""
    if not key_id and not model:
        return config
    from .. import ai_keys, ai_models

    if not config.get("key_id"):
        raise HTTPException(status_code=400, detail="আপনার AI চ্যাট নিজের / গ্রুপের কী দিয়ে চলে — এখানে মডেল বদলানো যায় না।")
    key_id = key_id or config["key_id"]
    active = ai_keys.enabled(db)
    chosen = next((item for item in active if item["id"] == key_id), None)
    if chosen is None:
        raise HTTPException(status_code=400, detail="এই মডেল / কী চালু নেই — আরেকটি বাছুন।")
    entry = _key_config(chosen)
    model = (model or "").strip() or entry["model"]
    if user is not None and not ai_models.may_use(db, user, chosen, model):
        raise HTTPException(status_code=403, detail="এই মডেল ব্যবহারের অনুমতি আপনার নেই — আরেকটি বাছুন।")
    return {**entry, "model": model, "key_id": chosen["id"], "key_name": chosen.get("name") or "", "picked": True,
            "fallbacks": [_key_config(item) for item in active if item["id"] != key_id]}


SKILL_LINKS = {"/today": ("করণীয় খুলুন", "/admin/tasks"), "/unread": ("চ্যাট খুলুন", "/admin/chat"),
               "/myperf": ("আমার পারফরম্যান্স", "/admin/my-performance"),
               "/changes": ("দৈনিক পরিবর্তন খুলুন", "/admin/activity")}


def _staff_skill(db: Session, user: models.User, message: str) -> dict | None:
    """Read commands return data; write commands create a confirmation-only preview."""
    from .. import staff_skills

    found = staff_skills.take(db, user, message)
    if found is None:
        return None
    cmd, rest = found
    base = {"provider": "skills", "model": "", "blocks": [], "actions": [], "auto_navigate": None}
    if cmd in staff_skills.READ_COMMANDS:
        text = staff_skills.read_command(db, user, cmd, rest)
        link = SKILL_LINKS.get(cmd)
        actions = [app_map._link(link[0], link[1], "")] if link else []
        if cmd == "/history":
            m = re.search(r"/admin/customers/[\w-]+", text)
            actions = [app_map._link("অতিথির প্রোফাইল", m.group(0), "")] if m else []
        return {**base, "response": text, "actions": actions}
    if cmd in staff_skills.WRITE_COMMANDS:
        try:
            run = staff_skills.propose(db, user, cmd, rest, "widget")
        except staff_skills.SkillError as exc:
            return {**base, "response": str(exc)}
        return {
            **base,
            "response": "এটি এখনো সেভ হয়নি। নিচের preview ঠিক থাকলে “হ্যাঁ, সেভ করুন” চাপুন; না হলে বাতিল করুন।",
            "blocks": [{"type": "skill_action", "run": staff_skills.run_out(run)}],
        }
    return None


HERMES_SEND_COMMANDS = {
    "/telegram": "telegram",
    "/messenger": "messenger",
    "/whatsapp": "whatsapp",
    "/email": "email",
    "/team": "team",
    "/notify": "notify",
}
HERMES_SEND_WORDS = ("পাঠাও", "পাঠান", "পাঠিয়ে দাও", "পাঠিয়ে দিন", "মেসেজ দাও", "মেসেজ পাঠাও",
                     "pathao", "pathan", "pathiye dao", "message dao", "send ", "send\n", "email ", "ইমেইল ")
HERMES_PLATFORM_WORDS = {
    "telegram": ("telegram", "টেলিগ্রাম"),
    "messenger": ("messenger", "মেসেঞ্জার"),
    "whatsapp": ("whatsapp", "হোয়াটসঅ্যাপ", "হোয়াটস অ্যাপ"),
    "email": ("email", "ইমেইল", "ই-মেইল"),
    "team": ("team chat", "টিম চ্যাট", "টিমে", "কর্মীদের"),
    "notify": ("notify list", "জানানোর তালিকা"),
}
HERMES_HELP_WORDS = (
    "কি কি করতে পারে", "কী কী করতে পারে", "কি করতে পারো", "কী করতে পারো", "what can you do",
    "what can hermes do", "কি কি access", "কী কী access", "আমার access", "আমার অনুমতি",
    "কোন কোন কাজ", "কি কি কাজ", "কী কী কাজ", "কীভাবে কাজ", "কিভাবে কাজ", "capabilities", "permissions",
    "permission", "access ache", "access ase", "amar access", "amar permission", "ki ki korte pare",
    "ki ki kaj", "hermes ki korte pare",
)
def _hermes_capability_question(message: str) -> bool:
    lowered = (message or "").strip().lower()
    asks_about_ai = any(word in lowered for word in ("hermes", "হেরমিস", "হার্মিস", "ai", "এআই", "সহকারী"))
    asks_about_access = any(word in lowered for word in HERMES_HELP_WORDS)
    return asks_about_ai and asks_about_access


def _hermes_capability_answer() -> str:
    return (
        "এই AI চ্যাটে সফটওয়্যারের ডকুমেন্টেশন, ধাপে ধাপে নির্দেশনা, অনুমতিসাপেক্ষ পেজ খোলা, "
        "এবং আপনার access-এর মধ্যে search / filter / তালিকা করা যায়। সমর্থিত follow-up, task complete, reminder ও workflow "
        "কাজ preview দেখিয়ে চলে; আপনার confirmation ছাড়া সেভ হয় না। অনুমতি থাকলে মেসেজের প্রাপক ও লেখা preview করে "
        "আলাদা “পাঠান” confirmation দেওয়া যায়। Settings-এর কোন option কীভাবে বদলাবেন তা widget বলে ও সঠিক পেজ খোলে।"
    )


def _hermes_send_request(message: str) -> str | None:
    text = (message or "").strip()
    if not text:
        return None
    first = text.split(maxsplit=1)[0].lower()
    if first in HERMES_SEND_COMMANDS:
        return HERMES_SEND_COMMANDS[first]
    lowered = text.lower()
    if any(word in lowered for word in ("কিভাবে", "কীভাবে", "how do i", "how to")):
        return None
    if not any(word in lowered for word in HERMES_SEND_WORDS):
        return None
    return next((platform for platform, words in HERMES_PLATFORM_WORDS.items()
                 if any(word in lowered for word in words)), None)


REMEMBER_RE = re.compile(r"^\s*(?:মনে\s*রাখো|মনে\s*রাখুন|mone\s*rakho|mone\s*rakhun|remember(?:\s+that)?)[\s:,-]+(.+)$", re.I | re.S)


def _agent_chat(payload: AgentChatRequest, db: Session, current_user: models.User):
    config, service_source = _resolved_config_for_user(db, current_user)
    config = _chosen_key(db, config, payload.key_id, payload.model, current_user) if service_source != "none" else config
    # a short answer needs few tokens → it comes back sooner; "বিস্তারিত" gets room
    config = {**config, "max_tokens": 2048 if _wants_detail(payload.message) else 900}
    stored = _settings_map(db)
    if not _can_use_widget(db, current_user, stored):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="এই অ্যাকাউন্টের জন্য AI চ্যাট উইজেট চালু নেই।",
        )
    # Roles → AI অ্যাক্সেস: without "data reading" this old path (no model / model down / "চাহিদা বুঝে খুঁজুন") still
    # answers where / how from the guide, never with data (review 20 Dec 2026)
    from ..agent.widget_agent import NO_ACCESS, ai_may

    may_read = ai_may(db, current_user, "ai_chat.read_data")
    no_data = {"response": NO_ACCESS, "provider": "rules", "model": "access", "blocks": [], "actions": [], "auto_navigate": None}
    if payload.tool == "search_filter" and not may_read:
        return no_data
    if payload.tool == "search_filter":
        has_ai = bool(config["api_key"]) or config["provider"] == "openai_compatible"

        def filter_spec_llm(message: str, system_prompt: str) -> str:
            return _llm({**config, "max_tokens": 500}, message, system_prompt)

        result = agent_actions.handle(
            db, current_user, payload.message, _user_ai_access(db, current_user, stored),
            llm=filter_spec_llm if has_ai else None, read_only=True, force_list=True,
        )
        result["provider"] = config["provider"] if has_ai else "filters"
        result["model"] = config["model"] if has_ai else "rules"
        return result
    # Staff read skills work without an AI service; write skills return confirmation-only previews.
    from ..hermes_commands import is_software_help_question

    skill_reply = None if is_software_help_question(payload.message) else _staff_skill(db, current_user, payload.message)
    if skill_reply is not None:
        return skill_reply if may_read else no_data
    send_platform = _hermes_send_request(payload.message)
    if send_platform:
        workflow_action = _workflow_request_help(db, current_user, payload.message)
        if workflow_action is not None:
            return workflow_action
        if not _widget_send_allowed(db, current_user, send_platform):
            return {"response": "এই platform-এ মেসেজ পাঠানোর অনুমতি আপনার নেই। প্রয়োজন হলে administrator-এর সাথে কথা বলুন.",
                    "provider": "read-only", "model": "rules", "blocks": [], "actions": [], "auto_navigate": None}
        return {
            "response": "প্রাপক ও মেসেজ বেছে preview তৈরি করুন। Preview না দেখে এবং “পাঠান” চাপা ছাড়া কোনো মেসেজ যাবে না।",
            "provider": "actions", "model": "rules",
            "blocks": [{"type": "send_action", "platform": send_platform}],
            "actions": [], "auto_navigate": None,
        }
    if _hermes_capability_question(payload.message):
        return {"response": _hermes_capability_answer(),
                "provider": "hermes", "model": "rules", "blocks": [], "actions": [], "auto_navigate": None}
    if service_source == "none":
        # no AI service granted: "where / how" questions are still answered from the software map and the
        # documentation — no model call, no cost
        nav = app_map.resolve(db, current_user, payload.message)
        hits = docs_store.search(db, current_user, payload.message, limit=1) if (nav.wants_help or nav.wants_nav) else []
        if nav.is_app_question or hits:
            text = app_map.answer_text(nav) if nav.places else ""
            actions = list(nav.places)
            if hits:
                text = (text + "\n\n" if text else "") + f"📘 {hits[0]['title']}:\n{hits[0]['excerpt'][:700]}"
                actions.append(app_map._link(f"ডকুমেন্টেশন — {hits[0]['title']}", f"/admin/settings?open=docs&doc={hits[0]['slug']}",
                                             "এই বিষয়ের পুরো গাইড", kind="docs"))
            return {"response": text, "provider": "docs", "model": "docs", "blocks": [], "actions": actions[:6],
                    "auto_navigate": nav.places[0]["to"] if (nav.wants_nav and nav.places) else None}

    # "মনে রাখো …" → the user's memory (AI চ্যাট → মেমরি), no model call
    remember = REMEMBER_RE.match(payload.message)
    if remember:
        from .ai_chat_store import add_memory

        note = add_memory(db, current_user, remember.group(1))
        db.commit()
        return {"response": f"মনে রাখলাম:\n• {note['text']}\n\nমেমরি দেখতে / বদলাতে: বাঁয়ের তালিকায় \"মেমরি\"।",
                "provider": "memory", "model": "", "blocks": [], "actions": [], "auto_navigate": None}

    # small talk: answer at once (no data look-up, no AI call, no "data not found")
    if retrieval.is_greeting(payload.message):
        return {"response": GREETING_REPLY, "provider": config["provider"], "model": config["model"],
                "blocks": [], "actions": [], "auto_navigate": None}

    # ── 1. "where is / how do I / take me to …" → the software map ──
    nav = app_map.resolve(db, current_user, payload.message)

    # ── Workflow intents are explained, never started from the AI chat. ──
    if not nav.is_app_question:
        task = _workflow_request_help(db, current_user, payload.message)
        if task is not None:
            return task

    # ── 0b. Google Sheet links (read-only), and
    #        filtered lists of any module ("Interested guest-দের তালিকা দাও") ──
    has_ai = bool(config["api_key"]) or config["provider"] == "openai_compatible"

    def spec_llm(message: str, system_prompt: str) -> str:
        return _llm({**config, "max_tokens": 500}, message, system_prompt)

    # On the Guest Profile page, short follow-up requests such as “যাদের
    # মাথাব্যথা আছে” should naturally be treated as a guest filter even when
    # the user does not repeat “guest/profile” in every sentence.
    filter_message = payload.message
    if payload.current_page.startswith("/admin/customers"):
        filter_message = f"{payload.message}\nContext: guest profile list"
    acted = agent_actions.handle(
        db, current_user, filter_message, _user_ai_access(db, current_user, stored),
        llm=spec_llm if has_ai else None,
        allow_list=not nav.wants_nav and _detect_analytics_intent(payload.message) is None,
        read_only=True,
    ) if may_read else None
    if acted is not None:
        acted["provider"], acted["model"] = config["provider"], config["model"]
        return acted
    lowered = payload.message.lower()
    wants_catalog = any(w in lowered for w in CATALOG_WORDS)
    data_plan = retrieval.plan(payload.message, db, current_user, payload.history)
    data_question = (bool(data_plan.entities) and (
        data_plan.count or bool(data_plan.stage) or (bool(data_plan.task_status) and not nav.wants_nav)
        or (bool(data_plan.phones) and not nav.wants_nav)
        or ("payments" in data_plan.entities and not (nav.wants_nav or nav.wants_help))
    )) or (data_plan.event_detail and not nav.wants_nav)  # "Orientation 2026 কোথায় হবে?" is about the event, not a page
    auto_to = nav.places[0]["to"] if (nav.wants_nav and nav.places) else None
    # the software's documentation (backend/app/docs) answers "where / how" questions too
    doc_hits = docs_store.search(db, current_user, payload.message, limit=2) if (nav.wants_help or nav.wants_nav or wants_catalog) else []
    if (nav.is_app_question and not data_question) or wants_catalog or (nav.wants_help and doc_hits and not data_question):
        catalog = app_map.catalog_for(current_user, db)
        actions = nav.places or [app_map._link(c["title"], c["route"], c["desc"]) for c in catalog[:8]]
        if doc_hits:
            top = doc_hits[0]
            actions = [*actions, app_map._link(f"ডকুমেন্টেশন — {top['title']}", f"/admin/settings?open=docs&doc={top['slug']}",
                                               "এই বিষয়ের পুরো গাইড", kind="docs")][:6]
        fallback = app_map.answer_text(nav) if nav.places else (
            "আপনি যা যা খুলতে পারেন:\n" + "\n".join(f"• {c['title']} — {c['desc']}" for c in catalog)
        )
        if doc_hits:  # no model: the guide's own words
            fallback = (fallback + "\n\n" if nav.places else "") + f"📘 {doc_hits[0]['title']}:\n{doc_hits[0]['excerpt'][:700]}"
        text = fallback
        if config["api_key"] or config["provider"] == "openai_compatible":
            try:
                prompt = _app_prompt(current_user, payload.message, nav.places, catalog, payload.current_page) + _memory(db, current_user)
                docs_ctx = docs_store.context_for_ai(db, current_user, payload.message)
                if docs_ctx:
                    prompt += "\n\n" + docs_ctx
                text = _llm(config, payload.message, prompt, payload.history) or fallback
            except (httpx.HTTPError, KeyError, ValueError):
                text = fallback
        return {"response": text, "provider": config["provider"], "model": config["model"], "blocks": [],
                "actions": actions, "auto_navigate": auto_to}
    if not may_read:  # a page the question names is still shown; data is not
        if nav.places and not data_question:
            return {**no_data, "response": app_map.answer_text(nav), "provider": "docs", "actions": nav.places, "auto_navigate": auto_to}
        return no_data

    blocks: list[dict] = []
    intent = _detect_analytics_intent(payload.message)
    # charts / trends / forecasts are the "AI data analysis" permission
    if intent and not (current_user.is_super_admin or "ai_analysis.use" in get_effective_permissions(db, current_user)):
        intent = None
    analytics_result = _run_analytics(db, current_user, intent, payload.message, payload.history) if intent else None

    if analytics_result and "denied" in analytics_result:
        return {
            "response": analytics_result["denied"],
            "provider": config["provider"],
            "model": config["model"],
            "blocks": [],
        }

    retrieved = None
    evidence = ""
    if analytics_result:
        system_prompt = _analytics_system_prompt(current_user, analytics_result)
        blocks = analytics_result["blocks"]
        evidence = json.dumps(analytics_result["facts"], ensure_ascii=False, default=str) + json.dumps(blocks, ensure_ascii=False, default=str)
    else:
        resource_access = _user_ai_access(db, current_user, stored)
        retrieved = retrieval.retrieve(db, current_user, resource_access, payload.message, payload.history, data_plan)
        blocks = retrieved["blocks"]
        # keep the prompt focused: overview stats + only what was retrieved
        # overview numbers only: the targeted look-ups are already done by retrieval
        # (the old free-text scan of every table took 20+ s on millions of rows)
        background = _build_data_context(db, current_user, resource_access, payload.message, header_only=True)
        retrieved_text = retrieval.blocks_as_context(blocks)
        system_prompt = _grounded_prompt(current_user, retrieved_text, background, retrieved["summary"], payload.message, payload.current_page)
        docs_ctx = docs_store.context_for_ai(db, current_user, payload.message)  # else it says "no such data" about the software
        if docs_ctx:
            system_prompt += "\n\n" + docs_ctx
        evidence = retrieved_text + "\n" + background + "\n" + retrieved["summary"] + "\n" + docs_ctx

    if not config["api_key"] and config["provider"] != "openai_compatible":
        if analytics_result:
            # no AI key: the computed chart/table is the answer
            return {"response": analytics_result.get("title") or "বিশ্লেষণ:", "provider": config["provider"],
                    "model": config["model"], "blocks": blocks, "actions": [], "auto_navigate": None}
        if retrieved and (blocks or retrieved["summary"]):
            # no AI key: the exact database answer is still useful
            return {"response": retrieved["summary"] or "ডেটাবেজ থেকে পাওয়া তথ্য:", "provider": config["provider"],
                    "model": config["model"], "blocks": blocks, "actions": nav.places, "auto_navigate": None}
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI API key সেট করা হয়নি। উইজেটের সেটিংস থেকে API key যোগ করুন।",
        )

    try:
        text = _llm(config, payload.message, system_prompt + _memory(db, current_user), payload.history)
    except httpx.HTTPStatusError as exc:
        detail = f"AI provider request failed ({exc.response.status_code})."
        try:
            provider_error = exc.response.json().get("error")
            if isinstance(provider_error, dict):
                detail = provider_error.get("message") or detail
            elif provider_error:
                detail = str(provider_error)
        except ValueError:
            pass
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI প্রোভাইডারের সঙ্গে সংযোগ করা যায়নি। Endpoint পরীক্ষা করুন।",
        ) from exc

    if not text:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI প্রোভাইডার কোনো লেখা উত্তর দেয়নি।",
        )
    # Accuracy guard: a number the data does not contain means the model made it up.
    exact = (retrieved or {}).get("summary") if retrieved else (analytics_result or {}).get("title", "")
    text, _ = retrieval.guard_answer(text, evidence, payload.message, payload.history, exact)
    return {"response": text, "provider": config["provider"], "model": config["model"], "blocks": blocks,
            "actions": nav.places, "auto_navigate": None}  # data answers stay in the chat; buttons offered
