"""Every model of every AI key, and who may use which (সেটিংস → AI মডেল ও API কী → a key's "মডেল").

Stored on the key item of the AI key list (ai_keys.py, one JSON setting — no migration):
    item["models"] = [{"id", "name", "enabled", "roles": [role keys], "users": [user ids]}]
- "মডেল লোড করুন" asks the provider for the key's models (routers.agent._fetch_provider_models) and merges them in:
  a model seen before keeps its switch and its people; a new one starts switched on, for everyone.
- Who may use a model: the key is switched on, the model is switched on, and either nobody is named (roles and users
  both empty = everyone who may use AI chat) or the person has one of the roles (the Roles page's keys: super_admin,
  admin, communicator, users, new_user and every custom role — through their group memberships, or the old account
  role when not in a group) or is named. A Super Admin is never held back by roles / users (a switched-off model is
  off for everyone).
- A key whose models were never loaded offers only its own default model.
"""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy.orm import Session

from . import models

PROVIDER_LABELS = {
    "anthropic": "Claude", "openai": "ChatGPT", "gemini": "Gemini", "openrouter": "OpenRouter", "groq": "Groq",
    "deepseek": "DeepSeek", "mistral": "Mistral", "together": "Together", "openai_compatible": "কাস্টম",
}
LEGACY_ROLE = {"admin": "admin", "executive": "communicator", "user": "users"}
MAX_MODELS = 1000


def clean(entries: Any) -> list[dict[str, Any]]:
    """A stored list made safe to use (unknown fields dropped, ids unique)."""
    out, seen = [], set()
    for m in entries or []:
        if not isinstance(m, dict) or not str(m.get("id") or "").strip():
            continue
        mid = str(m["id"]).strip()[:200]
        if mid in seen:
            continue
        seen.add(mid)
        out.append({"id": mid, "name": str(m.get("name") or mid)[:200], "enabled": m.get("enabled", True) is not False,
                    "roles": [str(r)[:64] for r in (m.get("roles") or []) if str(r).strip()][:50],
                    "users": [str(u)[:64] for u in (m.get("users") or []) if str(u).strip()][:500]})
    return out[:MAX_MODELS]


def merge(existing: Any, fetched: list[dict[str, Any]], default_model: str = "") -> list[dict[str, Any]]:
    """The provider's list, keeping what an admin set on models seen before. The key's default model is always in."""
    old = {m["id"]: m for m in clean(existing)}
    out = []
    for f in fetched:
        mid = str(f.get("id") or "").strip()
        if not mid:
            continue
        prev = old.get(mid)
        out.append({"id": mid, "name": str(f.get("label") or f.get("name") or mid)[:200],
                    "enabled": prev["enabled"] if prev else True,
                    "roles": prev["roles"] if prev else [], "users": prev["users"] if prev else []})
    if default_model and default_model not in {m["id"] for m in out}:
        prev = old.get(default_model)
        out.insert(0, prev or {"id": default_model, "name": default_model, "enabled": True, "roles": [], "users": []})
    return clean(out)


def offered(item: dict[str, Any]) -> list[dict[str, Any]]:
    """A key's models; never loaded → just its own default model."""
    from .routers.agent import _key_config

    listed = clean(item.get("models"))
    if listed:
        return listed
    default = _key_config(item)["model"]
    return [{"id": default, "name": default, "enabled": True, "roles": [], "users": []}] if default else []


# which work a model suits — read from its name (no provider tells this); shown under the model in every model menu
TIERS = {
    "fast": "দ্রুত ও কম খরচ — ছোট প্রশ্ন, খোঁজা, তালিকা, সারাংশ",
    "balanced": "প্রতিদিনের সব কাজ — উত্তর, লেখা, রিপোর্ট; গতি ও মান দুটোই ভালো",
    "deep": "জটিল বিশ্লেষণ, লম্বা লেখা, পরিকল্পনা ও AI শেখানো — একটু ধীর, খরচ বেশি",
    "other": "চ্যাটের জন্য নয় (ছবি / শব্দ / embedding মডেল)",
}
_NOT_CHAT = ("embed", "whisper", "tts", "dall-e", "dalle", "imagen", "image", "audio", "transcribe", "moderation",
             "rerank", "veo", "speech")
_FAST = {"haiku", "mini", "nano", "lite", "small", "tiny", "micro", "instant", "8b", "7b", "9b", "3b", "1b", "2b",
         "4b", "12b", "flash-8b"}
_DEEP = {"opus", "pro", "large", "reasoner", "r1", "thinking", "o1", "o3", "o4", "70b", "72b", "405b", "235b",
         "max", "ultra"}
_CHAT_FAMILIES = ("sonnet", "claude", "gpt", "gemini", "flash", "chat", "llama", "mistral", "qwen", "deepseek",
                  "command", "grok", "kimi", "glm", "medium", "mixtral", "gemma")


def tier(model_id: str, name: str = "") -> str:
    """fast | balanced | deep | other | "" (unknown) — from the model's id / name."""
    import re

    text = f"{model_id} {name}".lower()
    if any(w in text for w in _NOT_CHAT):
        return "other"
    words = set(re.split(r"[\s/:_.\-]+", text)) - {""}
    if words & _FAST:
        return "fast"
    if words & _DEEP or re.search(r"gpt-5(?![\w.-]*(mini|nano))", text):
        return "deep"
    if any(w in text for w in _CHAT_FAMILIES):
        return "balanced"
    return ""


def hint(model_id: str, name: str = "") -> dict[str, str]:
    t = tier(model_id, name)
    return {"tier": t, "note": TIERS.get(t, "")}


def user_role_keys(db: Session, user: models.User) -> set[str]:
    """The Roles page's keys this person holds (group roles, or the old account role outside groups)."""
    from .permissions import get_memberships

    keys: set[str] = set()
    if user.is_super_admin:
        keys.add("super_admin")
    memberships = get_memberships(db, user.id)
    if memberships:
        ids = {m.role_id for m in memberships}
        keys |= {k for (k,) in db.query(models.Role.key).filter(models.Role.id.in_(ids))}
    else:
        keys.add(LEGACY_ROLE.get(user.role or "", "new_user"))
    if user.role == "admin":
        keys.add("admin")
    return keys


def _allows(entry: dict[str, Any], user: models.User, roles: set[str]) -> bool:
    if not entry["enabled"]:
        return False
    if user.is_super_admin or not (entry["roles"] or entry["users"]):
        return True
    return bool(roles & set(entry["roles"])) or user.id in entry["users"]


def may_use(db: Session, user: models.User, item: dict[str, Any], model_id: str) -> bool:
    entry = next((m for m in offered(item) if m["id"] == model_id), None)
    return entry is not None and _allows(entry, user, user_role_keys(db, user))


def catalog(db: Session, user: models.User, default: Optional[dict[str, str]] = None) -> dict[str, Any]:
    """The AI chat's model menu for this person: switched-on keys → their usable models (never a key itself)."""
    from . import ai_keys

    roles = user_role_keys(db, user)
    active = ai_keys.enabled(db)
    count: dict[str, int] = {}
    for item in active:
        count[item.get("provider") or ""] = count.get(item.get("provider") or "", 0) + 1
    groups = []
    for item in active:
        provider = item.get("provider") or ""
        label = PROVIDER_LABELS.get(provider, provider or "AI")
        if count[provider] > 1 and item.get("name"):
            label = f"{label} · {item['name']}"
        usable = [{"id": m["id"], "name": m["name"], **hint(m["id"], m["name"])}
                  for m in offered(item) if _allows(m, user, roles)]
        if usable:
            groups.append({"key_id": item["id"], "provider": provider, "label": label, "models": usable})
    chosen = None
    if default and default.get("key_id"):
        g = next((g for g in groups if g["key_id"] == default["key_id"]), None)
        if g and any(m["id"] == default.get("model") for m in g["models"]):
            chosen = {"key_id": g["key_id"], "model": default["model"]}
    if chosen is None and groups:
        chosen = {"key_id": groups[0]["key_id"], "model": groups[0]["models"][0]["id"]}
    return {"groups": groups, "default": chosen}
