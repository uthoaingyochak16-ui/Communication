"""The app's main AI keys as a list (সেটিংস → AI মডেল ও API কী).

Every entry: a name (project / API name or number), provider, endpoint, model, the key, and an on/off switch.
- The FIRST switched-on entry (list order) is the main AI for everything (Social Inbox agent, AI chat, trainer…).
- The other switched-on entries are backups: when the main one fails (quota, down, wrong key) the next one is tried
  (`routers.agent._call_llm`).
- All switched off → no AI key (the built-in answers without a model take over).

Stored as one secret app setting (JSON), so no migration is needed. The old single key
(agent_provider / agent_model / agent_api_endpoint / agent_api_key) is moved into the list once, the first
time the list is read, and then emptied so a deleted key never comes back.
"""
from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy.orm import Session

from . import models

SETTING_KEY = "agent_api_keys"
LEGACY = {"provider": "agent_provider", "model": "agent_model", "endpoint": "agent_api_endpoint",
          "api_key": "agent_api_key"}
FIELDS = ("id", "name", "provider", "endpoint", "model", "api_key", "enabled", "created_at", "updated_at",
          "models")  # models: every model of the key + who may use it (ai_models.py)


def _row(db: Session) -> models.AppSetting | None:
    return db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()


def _parse(value: str | None) -> list[dict]:
    try:
        items = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    return [{k: item.get(k) for k in FIELDS} for item in items if isinstance(item, dict) and item.get("id")]


def _import_legacy(db: Session) -> list[dict]:
    """The old single main key becomes the first list entry (once)."""
    rows = {r.key: r for r in db.query(models.AppSetting).filter(models.AppSetting.key.in_(LEGACY.values())).all()}
    key_row = rows.get(LEGACY["api_key"])
    if key_row is None or not (key_row.value or "").strip():
        return []
    now = datetime.utcnow().isoformat()
    item = {
        "id": "legacy",  # fixed: a request that never commits imports the same entry again
        "name": "মূল কী",
        "provider": (rows.get(LEGACY["provider"]).value if rows.get(LEGACY["provider"]) else "") or "anthropic",
        "endpoint": (rows.get(LEGACY["endpoint"]).value if rows.get(LEGACY["endpoint"]) else "") or "",
        "model": (rows.get(LEGACY["model"]).value if rows.get(LEGACY["model"]) else "") or "",
        "api_key": key_row.value.strip(),
        "enabled": True,
        "created_at": now,
        "updated_at": now,
    }
    key_row.value = ""  # lives in the list from now on
    return [item]


def load(db: Session) -> list[dict]:
    row = _row(db)
    if row is not None:
        return _parse(row.value)
    items = _import_legacy(db)
    if items:  # kept when the caller commits (the key list page does at once)
        save(db, items)
        db.flush()
    return items


def save(db: Session, items: list[dict]) -> None:
    value = json.dumps([{k: item.get(k) for k in FIELDS} for item in items], ensure_ascii=False)
    row = _row(db)
    if row is None:
        db.add(models.AppSetting(key=SETTING_KEY, label="AI API keys", category="ai", is_secret=True, value=value))
    else:
        row.value = value
        row.is_secret = True
        row.category = "ai"


def find(items: list[dict], key_id: str) -> dict | None:
    return next((item for item in items if item["id"] == key_id), None)


def enabled(db: Session) -> list[dict]:
    """Switched-on entries with what a call needs, in list order (first = main, rest = backups)."""
    return [item for item in load(db) if item.get("enabled") and (item.get("api_key") or item.get("provider") == "openai_compatible")]


def has_list(db: Session) -> bool:
    """True once the list exists with at least one entry: it then decides alone (env keys are not used)."""
    return bool(load(db))


def masked(key: str) -> str:
    key = key or ""
    return f"…{key[-4:]}" if len(key) > 8 else ("••••" if key else "")


def _models_out(entries) -> list[dict]:
    from .ai_models import clean

    return clean(entries)


def public(item: dict, main_id: str = "") -> dict:
    """What the page may see: never the key itself."""
    return {
        "id": item["id"],
        "name": item.get("name") or "",
        "provider": item.get("provider") or "",
        "endpoint": item.get("endpoint") or "",
        "model": item.get("model") or "",
        "enabled": bool(item.get("enabled")),
        "has_api_key": bool(item.get("api_key")),
        "key_hint": masked(item.get("api_key") or ""),
        "is_main": item["id"] == main_id,
        # the key's model list with its switches and people (ai_models.py); empty = never loaded
        "models": _models_out(item.get("models")),
        "created_at": item.get("created_at") or "",
        "updated_at": item.get("updated_at") or "",
    }
