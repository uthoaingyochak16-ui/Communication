"""Which model does which work (user, 20 Dec 2026: "ai api key setting page e, kon kaj er jonno kon model use kora jabe
seta fix korar feature").

Settings → AI মডেল ও API কী → "কোন কাজে কোন মডেল": for each kind of work a switched-on key of the main list and one of
its models. Not set = the main AI (the first switched-on key), as before.

How a call knows its work: every request / job / AI reply is already labelled by `cpu_meter` (feature, task); the
model call reads that label (`apply`, called by routers/agent `_call_llm` / stream / vision) — no caller has to pass it.
A model the person picked in the AI chat's menu, and a personal / group key, are never replaced. The main AI and the
other switched-on keys stay the backups of the chosen one (tried in order when it fails).

Stored as AppSetting `ai_task_models` = {task: {"key_id", "model"}} (no migration).
"""
from __future__ import annotations

import json
import threading
import time
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import models

SETTING_KEY = "ai_task_models"

# the work a person can give its own model: key → (label, what it covers). Order = the settings page order.
TASKS: list[tuple[str, str, str]] = [
    ("guest_reply", "অতিথিকে উত্তর (Social Inbox AI)", "Messenger / WhatsApp / Instagram / Telegram-এ অতিথির মেসেজের উত্তর, অতিথির ছবি পড়া, অতিথি-টেস্ট চ্যাট"),
    ("comment_agent", "কমেন্টের উত্তর", "Facebook / Instagram পোস্টের কমেন্ট পড়া ও উত্তর"),
    ("youtube_ai", "YouTube কমেন্ট", "YouTube কমেন্টে AI উত্তর"),
    ("ai_chat", "AI চ্যাট (সহকারী)", "কর্মীদের AI চ্যাট, পাশের AI প্যানেল ও ছোট উইজেট (মেনু থেকে নিজে মডেল বাছলে সেটিই চলে)"),
    ("trainer_chat", "AI-কে নির্দেশ (ট্রেইনার)", "AI-কে নির্দেশ দিন / শেখান চ্যাট"),
    ("reply_suggestions", "রিপ্লাই সাজেশন", "ইনবক্সে কর্মীর জন্য উত্তরের খসড়া"),
    ("call_summary", "কলের AI সারাংশ", "কল রেকর্ডিংয়ের সারাংশ (লেখা বানানো অংশ)"),
    ("knowledge_builder", "AI-এর নলেজ বানানো", "না-পারা / বারবার আসা প্রশ্ন থেকে নতুন প্রশ্নোত্তরের খসড়া"),
    ("chat_compact", "পুরোনো চ্যাট সারাংশ", "পুরোনো অতিথি-চ্যাট ছোট করা (সেটিংস → ডেটা কমপ্রেশন)"),
    ("topic_docs", "AI-এর টপিক ডকুমেন্ট", "টপিক ডকুমেন্ট লেখা"),
    ("workflow_runs", "ওয়ার্কফ্লো", "ওয়ার্কফ্লো চালানোর সময় AI ধাপ"),
]
TASK_KEYS = {t[0] for t in TASKS}
# work that is the same thing seen from another place: it follows that task's choice
ALIASES = {"test_chat": "guest_reply", "incoming_message": "guest_reply", "auto_reply": "guest_reply",
           "webhook": "guest_reply"}
# Hermes keeps its own model setting (AI এজেন্ট → Hermes এজেন্ট) — not listed here

_cache: dict[str, Any] = {"at": 0.0, "value": None}
_lock = threading.Lock()
CACHE_SECONDS = 20


def _parse(raw: Optional[str]) -> dict[str, dict[str, str]]:
    try:
        data = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    out = {}
    for task, choice in (data.items() if isinstance(data, dict) else []):
        if task in TASK_KEYS and isinstance(choice, dict) and choice.get("key_id"):
            out[task] = {"key_id": str(choice["key_id"])[:80], "model": str(choice.get("model") or "")[:160]}
    return out


def load(db: Session) -> dict[str, dict[str, str]]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    return _parse(row.value if row else None)


def save(db: Session, choices: dict[str, Any]) -> dict[str, dict[str, str]]:
    clean = _parse(json.dumps(choices or {}))
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    if row is None:
        row = models.AppSetting(key=SETTING_KEY, label="কোন কাজে কোন AI মডেল", category="ai", value="{}")
        db.add(row)
    row.value = json.dumps(clean, ensure_ascii=False)
    db.commit()
    forget()
    return clean


def forget() -> None:
    with _lock:
        _cache["at"], _cache["value"] = 0.0, None


def _choices_and_keys() -> tuple[dict, list[dict]]:
    """The saved choices + the switched-on keys, read at most every CACHE_SECONDS (a call must stay fast)."""
    with _lock:
        if _cache["value"] is not None and time.monotonic() - _cache["at"] < CACHE_SECONDS:
            return _cache["value"]
    from . import ai_keys
    from .database import SessionLocal

    with SessionLocal() as db:
        value = (load(db), ai_keys.enabled(db))
    with _lock:
        _cache["at"], _cache["value"] = time.monotonic(), value
    return value


def task_now() -> str:
    from . import cpu_meter

    task = cpu_meter.current()[1]
    return ALIASES.get(task, task)


def apply(config: dict[str, Any], task: Optional[str] = None) -> dict[str, Any]:
    """The config this call really uses: the task's own model when one is set (main-key configs only)."""
    if not isinstance(config, dict) or config.get("picked") or config.get("task_model") or not config.get("key_id"):
        return config
    try:
        task = task or task_now()
        if not task:
            return config
        choices, active = _choices_and_keys()
        choice = choices.get(task)
        if not choice:
            return config
        item = next((k for k in active if k["id"] == choice["key_id"]), None)
        if item is None:  # the key was switched off / removed: the main AI answers
            return config
        from .routers.agent import _key_config

        entry = _key_config(item)
        model = choice.get("model") or entry["model"]
        main = {k: config[k] for k in ("provider", "model", "endpoint", "api_key") if k in config}
        backups = ([] if config.get("key_id") == item["id"] and config.get("model") == model else [main]) + [
            b for b in (config.get("fallbacks") or []) if not (b.get("api_key") == entry["api_key"] and b.get("model") == model)]
        return {**config, **entry, "model": model, "key_id": item["id"], "key_name": item.get("name") or "",
                "fallbacks": backups, "task_model": task}
    except Exception:  # noqa: BLE001 - choosing a model must never stop a reply: the main AI answers
        return config


def overview(db: Session) -> dict[str, Any]:
    """For the settings page: every task with its choice (or the main AI) and the keys / models one may pick."""
    from . import ai_keys, ai_models
    from .routers.agent import _key_config

    active = ai_keys.enabled(db)
    keys = [{"id": k["id"], "name": k.get("name") or "", "provider": k.get("provider") or "",
             "model": _key_config(k)["model"],
             "models": [{"id": m["id"], "name": m.get("name") or m["id"], "hint": ai_models.hint(m["id"], m.get("name") or "")}
                        for m in ai_models.offered(k) if m.get("enabled", True)]} for k in active]
    main = keys[0] if keys else None
    choices = load(db)
    tasks = []
    for key, label, covers in TASKS:
        choice = choices.get(key)
        ok = bool(choice) and any(k["id"] == choice["key_id"] for k in keys)
        tasks.append({"key": key, "label": label, "covers": covers, "choice": choice if ok else None,
                      "stale": bool(choice) and not ok})
    return {"tasks": tasks, "keys": keys, "main": main and {"key_id": main["id"], "name": main["name"], "model": main["model"]}}
