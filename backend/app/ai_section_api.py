"""The AI section, changed by an AI (user, 14 Dec 2026: "ai knowledge base gulo ai chat agent diya change, update korar
feature ... permission sapakha bairer ai agent ke diya edit, update, delete ... ekta protection layer thakbe: kon kon file
er access pabe, se file e kon kon operation chalete parbe ... ai agent section er bitorer sob kisu change korte parbe").

Nothing is re-implemented here: an AI's change is a call to the app's OWN endpoint for that page (the same one the
admin page uses), made in-process AS a person — so the endpoint's own permission check, validation, soft delete and
history (`knowledge_changes`) apply exactly as for a click. On top of that, two layers:

1. ROUTES — the only endpoints an AI may call: the AI section's knowledge base (Q&A, variables, sheets + rows, files,
   topic documents), teaching (rules / skills / lessons / memory) and reply settings. Never the AI keys / models, the
   access control board, imports / exports, or anything outside the AI section.
2. A RULE per caller — {target: {"ops": [read|create|update|delete], "ids": "all" | [ids]}}:
   * staff AI chat: every target and op (the person's own permissions still decide), and each change waits for the
     person's "নিশ্চিত করুন" on a card (widget_agent `change_ai_section`);
   * an outside AI agent: its partner key's `ai_access` (Settings → Partner API & MCP), acting as the person who made
     the key — never more than that person may do, and never more than the key's rule.
Deleting is always the soft delete of the page (restorable). Every outside change is written to `agent_audit_logs`.
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import models

OPS = ("read", "create", "update", "delete")
OP_BN = {"read": "দেখা", "create": "যোগ", "update": "বদল", "delete": "মুছে ফেলা"}
TARGETS: dict[str, tuple[str, str]] = {
    "qa": ("প্রশ্নোত্তর", "নলেজ বেস → প্রশ্নোত্তর (id = প্রশ্নোত্তরের id)"),
    "variable": ("ভেরিয়েবল", "নলেজ বেস → ভেরিয়েবল (id = ভেরিয়েবলের id)"),
    "sheet": ("শিট ও সারি", "নলেজ বেস → শিট, তার সারিসহ (id = শিটের id)"),
    "file": ("ফাইল", "নলেজ বেস → ফাইল (id = ফাইলের id)"),
    "topic": ("টপিক ডকুমেন্ট", "AI-এর টপিক ডকুমেন্ট (id = ডকুমেন্টের সারির id)"),
    "teach": ("নির্দেশ, নিয়ম ও স্কিল", "AI-কে শেখানো: নিয়ম, স্কিল, লেসন, মেমোরি (id = লেসনের id)"),
    "settings": ("উত্তরের সেটিংস", "আচরণ ও মডেল, রেডি উত্তর, নিষেধাজ্ঞা, অটো-মেসেজ, কমেন্ট AI, শেখার সেটিংস"),
    # read only (user, 14 Dec 2026: read the inbox, then update rules / skills / lessons): conversations in the key
    # maker's scope, phones / e-mails masked — tools inbox_list / inbox_thread / inbox_gaps (agent/inbox_brain.py)
    "inbox": ("সোশ্যাল ইনবক্স (শুধু পড়া)", "অতিথির কথোপকথন — কোথায় AI পারেনি, স্টাফ কী উত্তর দিয়েছে (ফোন / ইমেইল ঢাকা)"),
}
READ_ONLY_TARGETS = ("settings", "inbox")  # settings: read + update; inbox: read only
# targets whose items have ids (settings is one page each)
ID_TARGETS = ("qa", "variable", "sheet", "file", "topic", "teach")

# (method, path, target, op, what) — {id} = the target's item id. Only paths the app really has are used (routes()).
_ROUTES: list[tuple[str, str, str, str, str]] = [
    ("GET", "/api/knowledge/items", "qa", "read", "প্রশ্নোত্তরের তালিকা (q, status, category …)"),
    ("GET", "/api/knowledge/items/{id}", "qa", "read", "একটি প্রশ্নোত্তর"),
    ("GET", "/api/knowledge/items/{id}/history", "qa", "read", "প্রশ্নোত্তরের ইতিহাস"),
    ("POST", "/api/knowledge/items", "qa", "create", "নতুন প্রশ্নোত্তর"),
    ("PATCH", "/api/knowledge/items/{id}", "qa", "update", "প্রশ্নোত্তর বদল"),
    ("POST", "/api/knowledge/items/{id}/approve", "qa", "update", "প্রশ্নোত্তর অনুমোদন / বাতিল"),
    ("POST", "/api/knowledge/items/{id}/restore", "qa", "update", "মোছা প্রশ্নোত্তর ফেরানো"),
    ("POST", "/api/knowledge/items/{id}/rollback", "qa", "update", "আগের ভার্সনে ফেরানো"),
    ("DELETE", "/api/knowledge/items/{id}", "qa", "delete", "প্রশ্নোত্তর মুছে ফেলা (ফেরানো যায়)"),
    ("GET", "/api/knowledge/variables", "variable", "read", "ভেরিয়েবলের তালিকা"),
    ("GET", "/api/knowledge/variables/{id}/history", "variable", "read", "ভেরিয়েবলের ইতিহাস"),
    ("POST", "/api/knowledge/variables", "variable", "create", "নতুন ভেরিয়েবল"),
    ("PATCH", "/api/knowledge/variables/{id}", "variable", "update", "ভেরিয়েবল বদল (value, fresh_value + fresh_unit …)"),
    ("POST", "/api/knowledge/variables/{id}/confirm", "variable", "update", "মান এখনো ঠিক আছে"),
    ("POST", "/api/knowledge/variables/{id}/restore", "variable", "update", "মোছা ভেরিয়েবল ফেরানো"),
    ("POST", "/api/knowledge/variables/{id}/rollback", "variable", "update", "আগের ভার্সনে ফেরানো"),
    ("DELETE", "/api/knowledge/variables/{id}", "variable", "delete", "ভেরিয়েবল মুছে ফেলা (ফেরানো যায়)"),
    ("GET", "/api/knowledge/sheets", "sheet", "read", "শিটের তালিকা"),
    ("GET", "/api/knowledge/sheets/find", "sheet", "read", "সব শিটে একটি লেখা খোঁজা (q)"),
    ("GET", "/api/knowledge/sheets/{id}", "sheet", "read", "একটি শিট ও তার সারি (q = খোঁজা)"),
    ("GET", "/api/knowledge/sheets/{id}/history", "sheet", "read", "শিটের ইতিহাস"),
    ("POST", "/api/knowledge/sheets", "sheet", "create", "নতুন শিট"),
    ("PATCH", "/api/knowledge/sheets/{id}", "sheet", "update", "শিটের নাম / কলাম / বিবরণ বদল"),
    ("POST", "/api/knowledge/sheets/{id}/restore", "sheet", "update", "মোছা শিট ফেরানো"),
    ("POST", "/api/knowledge/sheets/{id}/rows/save", "sheet", "rows", "সারি যোগ / বদল / মুছে ফেলা: {create:[{key,data}], update:[{id,data}], delete:[id]}"),
    ("DELETE", "/api/knowledge/sheets/{id}", "sheet", "delete", "শিট মুছে ফেলা (ফেরানো যায়)"),
    ("GET", "/api/social/ai/knowledge/files", "file", "read", "ফাইলের তালিকা"),
    ("GET", "/api/social/ai/knowledge/files/{id}", "file", "read", "একটি ফাইলের লেখা (Markdown)"),
    ("PATCH", "/api/social/ai/knowledge/files/{id}", "file", "update", "ফাইলের লেখা / শিরোনাম / চালু-বন্ধ বদল"),
    ("DELETE", "/api/social/ai/knowledge/files/{id}", "file", "delete", "ফাইল মুছে ফেলা (ফেরানো যায়)"),
    ("GET", "/api/knowledge/topics", "topic", "read", "টপিক ডকুমেন্টের তালিকা"),
    ("PUT", "/api/knowledge/topics/docs/{id}", "topic", "update", "টপিক ডকুমেন্ট বদল"),
    ("DELETE", "/api/knowledge/topics/docs/{id}", "topic", "delete", "টপিক ডকুমেন্ট মুছে ফেলা"),
    ("GET", "/api/social/ai/lessons", "teach", "read", "নিয়ম / স্কিল / লেসন / মেমোরির তালিকা"),
    ("POST", "/api/social/ai/lessons", "teach", "create", "নতুন নিয়ম / স্কিল / লেসন"),
    ("PATCH", "/api/social/ai/lessons/{id}", "teach", "update", "নিয়ম / স্কিল / লেসন বদল"),
    ("DELETE", "/api/social/ai/lessons/{id}", "teach", "delete", "নিয়ম / স্কিল / লেসন মুছে ফেলা"),
    ("GET", "/api/social/ai/config", "settings", "read", "আচরণ ও মডেল, রেডি উত্তর, নিষেধাজ্ঞা"),
    ("PUT", "/api/social/ai/config", "settings", "update", "আচরণ ও মডেল, রেডি উত্তর, নিষেধাজ্ঞা বদল (পুরো config)"),
    ("GET", "/api/social/automation", "settings", "read", "অটো-মেসেজ"),
    ("PUT", "/api/social/automation", "settings", "update", "অটো-মেসেজ বদল"),
    ("GET", "/api/social/posts/ai-settings", "settings", "read", "কমেন্ট AI ও সাজেশন"),
    ("PUT", "/api/social/posts/ai-settings", "settings", "update", "কমেন্ট AI ও সাজেশন বদল"),
    ("GET", "/api/social/ai/learning-settings", "settings", "read", "শেখার সেটিংস"),
    ("PUT", "/api/social/ai/learning-settings", "settings", "update", "শেখার সেটিংস বদল"),
]
# never, whatever a rule says (keys, models, the access board, imports / exports, the trainer, other areas)
NEVER = re.compile(r"(/agent/|/access\b|api[-_]?key|/keys\b|/models?\b|secret|token|password|import|export|download|"
                   r"/trainer|/semantic|/builtin|webhook|\.\.)", re.I)

FULL_RULE = {t: {"ops": list(OPS), "ids": "all"} for t in TARGETS}


class Refused(Exception):
    """A call the routes or the rule do not allow (the message is shown to the AI / the person)."""


_compiled: list[dict[str, Any]] = []


def routes() -> list[dict[str, Any]]:
    """The allowed routes that the app really has (checked once against its OpenAPI paths)."""
    if _compiled:
        return _compiled
    from .main import app

    have = {(m.upper(), p) for p, ops in (app.openapi().get("paths") or {}).items() for m in ops}
    for method, path, target, op, what in _ROUTES:
        api_path = re.sub(r"\{id\}", "{x}", path)
        real = next((p for (m, p) in have if m == method and re.sub(r"\{[^}]+\}", "{x}", p) == api_path), None)
        if real is None or NEVER.search(path):
            continue
        pattern = "^" + re.escape(path).replace(r"\{id\}", r"(?P<id>[A-Za-z0-9_-]{1,64})") + "$"
        body = _body_fields(app, method, real)
        _compiled.append({"method": method, "path": path, "target": target, "op": op, "what": what,
                          "re": re.compile(pattern), "body": body})
    return _compiled


def _body_fields(app, method: str, path: str) -> list[str]:
    """The JSON fields an endpoint takes (from its schema), to show the AI what to send."""
    try:
        spec = app.openapi()
        op = spec["paths"][path][method.lower()]
        schema = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {})
        if "$ref" in schema:
            schema = spec["components"]["schemas"][schema["$ref"].rsplit("/", 1)[-1]]
        return sorted((schema.get("properties") or {}).keys())[:30]
    except (KeyError, TypeError):
        return []


def clean_rule(rule: Any) -> dict[str, dict[str, Any]]:
    """A stored / posted rule made safe: only known targets / ops, ids as a list of short strings or "all"."""
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(rule, dict):
        return out
    for target, item in rule.items():
        if target not in TARGETS or not isinstance(item, dict):
            continue
        ops = [o for o in OPS if o in (item.get("ops") or [])]
        if target == "settings":
            ops = [o for o in ops if o in ("read", "update")]
        if target == "inbox":
            ops = [o for o in ops if o == "read"]
        if not ops:
            continue
        ids = item.get("ids", "all")
        if ids != "all":
            ids = sorted({str(i).strip()[:64] for i in (ids or []) if str(i).strip()})[:500]
        if target in READ_ONLY_TARGETS:
            ids = "all"
        out[target] = {"ops": ops, "ids": ids}
    return out


def match(method: str, path: str) -> tuple[dict[str, Any], Optional[str]]:
    method, path = method.upper(), (path or "").split("?")[0].rstrip("/") or "/"
    if NEVER.search(path):
        raise Refused("এই পথ AI সেকশনের বাইরে / নিষিদ্ধ")
    for r in routes():
        if r["method"] == method:
            m = r["re"].match(path)
            if m:
                return r, m.groupdict().get("id")
    raise Refused(f"{method} {path} — AI সেকশনের অনুমোদিত পথ নয় (ai_section_routes দেখুন)")


def ops_needed(route: dict[str, Any], body: Any) -> list[str]:
    if route["op"] != "rows":
        return [route["op"]]
    body = body if isinstance(body, dict) else {}
    need = [op for key, op in (("create", "create"), ("update", "update"), ("delete", "delete")) if body.get(key)]
    return need or ["update"]


def check(rule: dict[str, Any], route: dict[str, Any], item_id: Optional[str], body: Any) -> None:
    """Refuse what the caller's rule does not allow: the target, each operation, the item id."""
    allowed = rule.get(route["target"])
    label = TARGETS[route["target"]][0]
    if not allowed:
        raise Refused(f"'{label}'-এ এই এজেন্টের কোনো অনুমতি নেই")
    for op in ops_needed(route, body):
        if op not in allowed["ops"]:
            raise Refused(f"'{label}'-এ {OP_BN[op]}-এর অনুমতি নেই")
    ids = allowed.get("ids", "all")
    if ids == "all" or route["target"] == "settings":
        return
    if item_id is None:
        if route["op"] == "read":
            return  # a list: filtered afterwards to the allowed ids (filter_list)
        raise Refused(f"'{label}'-এ শুধু নির্দিষ্ট কয়েকটিতে অনুমতি — নতুন যোগ করা যায় না")
    if str(item_id) not in ids:
        raise Refused(f"'{label}' #{item_id}-এ এই এজেন্টের অনুমতি নেই")


def filter_list(rule: dict[str, Any], route: dict[str, Any], data: Any) -> Any:
    """A list read with an id-limited rule keeps only the allowed items."""
    allowed = rule.get(route["target"]) or {}
    ids = allowed.get("ids", "all")
    if ids == "all" or route["op"] != "read":
        return data

    def keep(items):
        return [i for i in items if isinstance(i, dict) and str(i.get("id")) in ids]

    if isinstance(data, list):
        return keep(data)
    if isinstance(data, dict):
        return {k: (keep(v) if isinstance(v, list) and v and isinstance(v[0], dict) and "id" in v[0] else v)
                for k, v in data.items()}
    return data


def call(user: models.User, method: str, path: str, body: Any = None, params: Optional[dict] = None) -> tuple[int, Any]:
    """The app's own endpoint, called in-process as `user` (same middleware and permission checks as the browser)."""
    from fastapi.testclient import TestClient

    from .auth import create_access_token
    from .config import settings
    from .main import app

    host = next((h for h in settings.allowed_host_list if "*" not in h), "localhost")
    token = create_access_token(user.id, user.role, user.password_hash)
    client = TestClient(app, base_url=f"http://{host}", raise_server_exceptions=False)
    headers = {"Authorization": f"Bearer {token}"}
    if method == "GET":
        r = client.get(path, params=params or {}, headers=headers)
    elif method == "DELETE":
        r = client.delete(path, params=params or {}, headers=headers)
    else:
        r = client.request(method, path, json=body if body is not None else {}, params=params or {}, headers=headers)
    try:
        data = r.json()
    except ValueError:
        data = r.text
    return r.status_code, data


def error_text(status: int, data: Any) -> str:
    detail = data.get("detail") if isinstance(data, dict) else data
    if isinstance(detail, list):  # validation errors
        detail = "; ".join(f"{'.'.join(str(x) for x in d.get('loc', [])[1:])}: {d.get('msg')}" for d in detail if isinstance(d, dict))
    if status in (401, 403):
        return f"অনুমতি নেই: {detail}"
    return f"করা যায়নি ({status}): {str(detail)[:400]}"


def run(db: Session, user: models.User, rule: dict[str, Any], method: str, path: str, body: Any = None,
        params: Optional[dict] = None, *, audit: str = "") -> dict[str, Any]:
    """Check the routes + the rule, then call. Returns {"ok", "status", "data" | "error"}."""
    method = (method or "GET").upper()
    route, item_id = match(method, path)
    check(rule, route, item_id, body)
    body = merged_settings(user, route, path, body)
    status, data = call(user, method, path.split("?")[0], body, params)
    ok = status < 400
    out = {"ok": ok, "status": status, "target": route["target"], "op": ops_needed(route, body)}
    if ok:
        out["data"] = filter_list(rule, route, data)
    else:
        out["error"] = error_text(status, data)
    if audit and method != "GET":
        db.add(models.AgentAuditLog(
            user_id=user.id, tool_name=f"{audit}:ai_section",
            input_params={"method": method, "path": path, "body": body, "_ok": ok},
            result_summary=json.dumps(out.get("error") or out.get("data"), ensure_ascii=False, default=str)[:1000],
        ))
        db.commit()
    return out


def _deep_merge(base: Any, change: Any) -> Any:
    if isinstance(base, dict) and isinstance(change, dict):
        out = dict(base)
        for k, v in change.items():
            out[k] = _deep_merge(base.get(k), v)
        return out
    return change


def merged_settings(user: models.User, route: dict[str, Any], path: str, body: Any) -> Any:
    """A settings page is saved whole (PUT): the AI sends only what it changes, merged here onto what is saved now —
    a long settings object never has to be read and sent back in full (nothing else is lost)."""
    if route["target"] != "settings" or route["method"] != "PUT" or not isinstance(body, dict):
        return body
    status, now = call(user, "GET", path.split("?")[0])
    return _deep_merge(now, body) if status < 400 and isinstance(now, dict) else body


def catalog(rule: dict[str, Any]) -> list[dict[str, Any]]:
    """The routes a rule allows (for the AI: method, path, what, body fields)."""
    out = []
    for r in routes():
        allowed = rule.get(r["target"])
        if not allowed:
            continue
        need = ["create", "update", "delete"] if r["op"] == "rows" else [r["op"]]
        if not any(op in allowed["ops"] for op in need):
            continue
        out.append({"method": r["method"], "path": r["path"], "target": r["target"], "what": r["what"],
                    "body_fields": r["body"], "ids": allowed.get("ids", "all")})
    return out


def describe(rule: dict[str, Any]) -> str:
    """One line per target, in Bangla (shown on the key's card)."""
    lines = []
    for target, item in clean_rule(rule).items():
        ids = "সবগুলো" if item["ids"] == "all" else ("শুধু #" + ", #".join(item["ids"][:10]) + (" …" if len(item["ids"]) > 10 else ""))
        lines.append(f"{TARGETS[target][0]}: {', '.join(OP_BN[o] for o in item['ops'])} — {ids}")
    return "\n".join(lines)
