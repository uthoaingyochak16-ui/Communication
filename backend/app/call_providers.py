"""Direct-call providers (Settings → Direct Call).

v9: calls go through a **SIP provider from inside the software** (WebRTC
softphone in the browser, JsSIP). A `sip` provider has the provider's
WebSocket (WSS) server, SIP domain, optional STUN/TURN servers and one SIP
account (extension) per communicator — or a shared account. The browser
registers with that account and places the call itself; audio flows
browser ⇄ provider. The older `dialer` / `http` kinds still work for
existing setups but are no longer offered in the UI.


Three kinds of provider, any number of each, one marked default:

* ``dialer`` – opens the device's own phone app with ``tel:`` → a real
  cellular call from the SIM of the phone the communicator is using.
* ``sip``    – opens a softphone / IP-phone app with a ``sip:``/``sips:``/
  ``callto:`` URI (any Bangladeshi IPTSP / hosted-PBX account).
* ``http``   – server-side *click-to-call* API of any Bangladeshi provider
  (IPTSP, hosted PBX, call-centre / bulk-voice vendor). The server sends one
  HTTP request built from the admin's template; the provider rings the
  agent's phone and bridges it to the guest. Placeholders:
  ``{agent_phone} {customer_phone} {customer_phone_local}
  {customer_phone_intl} {agent_name} {agent_id} {task_id} {customer_id}``.

Providers live in one AppSetting row (``call_providers``, JSON) because they
are a list; secrets in headers/body stay server-side (non-admins only see
id/name/type/URI template).
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any, Optional
from urllib.parse import quote

from sqlalchemy.orm import Session

from . import models

SETTINGS_KEY = "call_providers"
DEFAULT_KEY = "call_default_provider"
TYPES = ("dialer", "sip", "http")
URI_SCHEMES = re.compile(r"^(tel|sip|sips|callto):", re.I)
BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def _setting(db: Session, key: str) -> models.AppSetting | None:
    return db.query(models.AppSetting).filter(models.AppSetting.key == key).first()


def _legacy_providers(db: Session) -> list[dict[str, Any]]:
    """First run: no provider until the admin adds their SIP provider.
    (The old Zoiper / tel: default is gone.)"""
    return []


def _legacy_providers_old(db: Session) -> list[dict[str, Any]]:
    values = {
        row.key: row.value or ""
        for row in db.query(models.AppSetting)
        .filter(models.AppSetting.key.in_(("call_provider", "call_uri_template", "call_country_code")))
        .all()
    }
    country = values.get("call_country_code") or "+880"
    providers = [
        {
            "id": "sim",
            "name": "মোবাইল সিম (সরাসরি মোবাইল কল)",
            "type": "dialer",
            "uri_template": "tel:{phone}",
            "country_code": country,
            "enabled": True,
        }
    ]
    template = (values.get("call_uri_template") or "").strip()
    if template and not template.lower().startswith(("tel:", "zoiper:")) and URI_SCHEMES.match(template):
        name = values.get("call_provider") or "SIP Softphone"
        if "zoiper" in name.lower():
            name = "SIP Softphone"
        providers.append(
            {"id": "sip1", "name": name, "type": "sip", "uri_template": template, "country_code": country, "enabled": True}
        )
    return providers


def load(db: Session) -> tuple[list[dict[str, Any]], str]:
    row = _setting(db, SETTINGS_KEY)
    providers: list[dict[str, Any]] = []
    if row and row.value:
        try:
            parsed = json.loads(row.value)
            providers = [p for p in parsed if isinstance(p, dict)] if isinstance(parsed, list) else []
        except ValueError:
            providers = []
    if not row:
        providers = _legacy_providers(db)
    default_row = _setting(db, DEFAULT_KEY)
    default_id = (default_row.value if default_row else "") or ""
    enabled = [p for p in providers if p.get("enabled", True)]
    if not any(p.get("id") == default_id for p in enabled):
        default_id = enabled[0]["id"] if enabled else ""
    return providers, default_id


def _clean_headers(value: Any) -> dict[str, str]:
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return {}
        try:
            value = json.loads(value)
        except ValueError as exc:
            raise ValueError("Headers অবশ্যই JSON object হতে হবে, যেমন {\"Authorization\": \"Bearer …\"}") from exc
    if not isinstance(value, dict):
        raise ValueError("Headers অবশ্যই JSON object হতে হবে")
    return {str(k).strip(): str(v) for k, v in value.items() if str(k).strip()}


def validate(provider: dict[str, Any]) -> dict[str, Any]:
    kind = str(provider.get("type") or "dialer").strip().lower()
    if kind not in TYPES:
        raise ValueError(f"প্রোভাইডারের ধরন অবশ্যই {', '.join(TYPES)} এর একটি")
    name = str(provider.get("name") or "").strip()[:80]
    if not name:
        raise ValueError("প্রোভাইডারের নাম দিন")
    out: dict[str, Any] = {
        "id": re.sub(r"[^A-Za-z0-9_-]", "", str(provider.get("id") or ""))[:40] or uuid.uuid4().hex[:10],
        "name": name,
        "type": kind,
        "country_code": str(provider.get("country_code") or "+880").strip()[:6],
        "enabled": bool(provider.get("enabled", True)),
        "notes": str(provider.get("notes") or "")[:500],
    }
    if kind == "sip" and (provider.get("ws_url") or provider.get("mode") == "webrtc"):
        ws_url = str(provider.get("ws_url") or "").strip()
        # "/pbx/ws" = our own PBX through the app's own address (pbx_manager.APP_WS_PATH)
        if not re.match(r"^wss?://[^\s/]+", ws_url, re.I) and ws_url != "/pbx/ws":
            raise ValueError(f"{name}: WebSocket সার্ভার wss://… দিন (প্রোভাইডারের WebRTC/WSS ঠিকানা)")
        domain = str(provider.get("domain") or "").strip().lower()
        if not re.match(r"^[a-z0-9.-]+(:\d+)?$", domain):
            raise ValueError(f"{name}: SIP ডোমেইন দিন, যেমন sip.provider.com.bd")
        template = str(provider.get("uri_template") or "sip:{phone_local}@{domain}").strip()
        if not template.lower().startswith(("sip:", "sips:")):
            raise ValueError(f"{name}: Dial template sip: দিয়ে শুরু হবে")
        ice = provider.get("ice_servers") or []
        if isinstance(ice, str):
            ice = [x.strip() for x in re.split(r"[\s,]+", ice) if x.strip()]
        ice = [str(x)[:300] for x in ice if re.match(r"^(stun|turns?):", str(x), re.I)][:6]
        accounts_in = provider.get("accounts") or {}
        accounts: dict[str, dict[str, str]] = {}
        if isinstance(accounts_in, dict):
            for uid, acc in accounts_in.items():
                if not isinstance(acc, dict) or not str(acc.get("username") or "").strip():
                    continue
                accounts[str(uid)[:64]] = {
                    "username": str(acc.get("username")).strip()[:120],
                    "password": str(acc.get("password") or "")[:200],
                    "display_name": str(acc.get("display_name") or "")[:120],
                }
        out.update({
            "mode": "webrtc",
            "ws_url": ws_url[:300],
            "domain": domain[:200],
            "uri_template": template[:300],
            "ice_servers": ice,
            "turn_username": str(provider.get("turn_username") or "")[:120],
            "turn_password": str(provider.get("turn_password") or "")[:200],
            "shared_username": str(provider.get("shared_username") or "").strip()[:120],
            "shared_password": str(provider.get("shared_password") or "")[:200],
            "accounts": accounts,
        })
        return out
    if kind in ("dialer", "sip"):
        template = str(provider.get("uri_template") or ("tel:{phone}" if kind == "dialer" else "")).strip()
        if not URI_SCHEMES.match(template):
            raise ValueError(f"{name}: URI template অবশ্যই tel:, sip:, sips: অথবা callto: দিয়ে শুরু হবে")
        if kind == "dialer" and not template.lower().startswith("tel:"):
            raise ValueError(f"{name}: মোবাইল সিম ডায়ালারের template tel: দিয়ে শুরু হবে")
        out["uri_template"] = template[:300]
        return out
    url = str(provider.get("url") or "").strip()
    if not re.match(r"^https?://[^\s/]+", url, re.I):
        raise ValueError(f"{name}: API URL অবশ্যই http:// বা https:// দিয়ে শুরু হবে")
    method = str(provider.get("method") or "POST").upper()
    if method not in ("GET", "POST", "PUT"):
        raise ValueError(f"{name}: Method অবশ্যই GET, POST বা PUT হতে হবে")
    body_type = str(provider.get("body_type") or "json").lower()
    if body_type not in ("json", "form", "none"):
        body_type = "json"
    out.update(
        {
            "url": url[:1000],
            "method": method,
            "headers": _clean_headers(provider.get("headers") or {}),
            "body_type": body_type,
            "body": str(provider.get("body") or "")[:4000],
            "success_contains": str(provider.get("success_contains") or "")[:200],
            "agent_phone_source": "user_phone",
        }
    )
    return out


def save(db: Session, providers: list[dict[str, Any]], default_id: str) -> tuple[list[dict[str, Any]], str]:
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    existing, _ = load(db)
    existing_by_id = {p.get("id"): p for p in existing}
    for raw in providers:
        old_p = existing_by_id.get(raw.get("id")) or {}
        # masked passwords ("••••") keep their stored value
        for key in ("shared_password", "turn_password"):
            if str(raw.get(key) or "").startswith("••••"):
                raw = {**raw, key: old_p.get(key, "")}
        # each user's SIP number is set from their own account (set_user_account),
        # never from the trunk form: saving the trunk keeps them as they are
        raw = {**raw, "accounts": old_p.get("accounts") or {}}
        if raw.get("type") == "http" and isinstance(raw.get("headers"), dict):
            old = (existing_by_id.get(raw.get("id")) or {}).get("headers") or {}
            raw = {**raw, "headers": {k: (old.get(k, "") if str(v).startswith("••••") else v) for k, v in raw["headers"].items()}}
        item = validate(raw)
        while item["id"] in seen:
            item["id"] = uuid.uuid4().hex[:10]
        seen.add(item["id"])
        cleaned.append(item)
    for key, value, label in (
        (SETTINGS_KEY, json.dumps(cleaned, ensure_ascii=False), "Direct call providers"),
        (DEFAULT_KEY, default_id or "", "Default call provider"),
    ):
        row = _setting(db, key)
        # the provider list holds SIP passwords: kept encrypted (vault) like other secrets
        secret = key == SETTINGS_KEY
        if row is None:
            row = models.AppSetting(key=key, label=label, category="call", is_secret=secret, value=value)
            db.add(row)
        else:
            row.value = value
            row.is_secret = secret
    db.commit()
    return load(db)


def trunk(db: Session) -> Optional[dict[str, Any]]:
    """The SIP trunk calls go through: the default enabled WebRTC provider."""
    providers, default_id = load(db)
    enabled = [p for p in providers if p.get("enabled", True) and p.get("mode") == "webrtc"]
    return next((p for p in enabled if p["id"] == default_id), None) or (enabled[0] if enabled else None)


def set_user_account(db: Session, user_id: str, username: str, password: str, display_name: str,
                     enabled: Optional[bool] = None) -> dict[str, Any]:
    """A user's SIP number (extension) on the trunk — set for them by an admin / Super Admin. Empty username
    removes it; an empty or masked password keeps the stored one; `enabled` None keeps the on/off switch.
    Two users never share a number."""
    providers, default_id = load(db)
    current = trunk(db)
    if current is None:
        raise ValueError("SIP ট্রাঙ্ক এখনো সেট করা হয়নি — সুপার এডমিনকে বলুন")
    username = re.sub(r"\s+", "", username or "")[:120]
    for provider in providers:
        if provider.get("id") != current["id"]:
            continue
        accounts = dict(provider.get("accounts") or {})
        if not username:
            accounts.pop(user_id, None)
        else:
            if not re.fullmatch(r"[A-Za-z0-9._+*#-]+", username):
                raise ValueError("SIP নম্বরে শুধু ইংরেজি অক্ষর, সংখ্যা ও . _ - + দেওয়া যাবে")
            taken = next((uid for uid, acc in accounts.items() if uid != user_id and acc.get("username") == username), None)
            if taken:
                raise ValueError("এই SIP নম্বর অন্য একজন ব্যবহার করছেন")
            old = accounts.get(user_id) or {}
            keep_password = not password or password.startswith("••••")
            new_password = old.get("password", "") if keep_password else password[:200]
            if not new_password:
                raise ValueError("SIP পাসওয়ার্ড দিন")
            switch = old.get("enabled", True) if enabled is None else bool(enabled)
            accounts[user_id] = {"username": username, "password": new_password,
                                 "display_name": (display_name or "")[:120], "enabled": switch}
        provider["accounts"] = accounts
    row = _setting(db, SETTINGS_KEY)
    row.value = json.dumps(providers, ensure_ascii=False)
    row.is_secret = True
    db.commit()
    return trunk(db) or current


def public_view(provider: dict[str, Any]) -> dict[str, Any]:
    """What every signed-in communicator may see (no URLs / secrets)."""
    keep = ("id", "name", "type", "mode", "uri_template", "country_code", "enabled", "domain")
    return {k: provider.get(k) for k in keep if k in provider}


def _mask(v: str) -> str:
    return "••••" if v else ""


def admin_view(provider: dict[str, Any]) -> dict[str, Any]:
    out = dict(provider)
    for key in ("shared_password", "turn_password"):
        if key in out:
            out[key] = _mask(out[key])
    if isinstance(out.get("accounts"), dict):
        out["accounts"] = {uid: {**acc, "password": _mask(acc.get("password", ""))} for uid, acc in out["accounts"].items()}
    if isinstance(out.get("headers"), dict):
        out["headers"] = {
            k: (("••••" + v[-4:]) if len(v) > 8 and _looks_secret(k) else v) for k, v in out["headers"].items()
        }
    return out


def _looks_secret(header: str) -> bool:
    return bool(re.search(r"auth|token|key|secret|pass", header, re.I))


# ── phone formatting ────────────────────────────────────────────────────


def clean_phone(raw: str) -> str:
    text = str(raw or "").translate(BN_DIGITS).strip()
    plus = text.startswith("+")
    digits = re.sub(r"\D", "", text)
    return f"+{digits}" if plus and digits else digits


def is_internal(raw: str) -> bool:
    """A number inside our own PBX (pbx/config/extensions.conf): 600 = echo test, 1000-1099 = extensions."""
    return bool(re.fullmatch(r"600|10\d\d", clean_phone(raw)))


def phone_formats(raw: str, country_code: str = "+880") -> dict[str, str]:
    """01712345678 → local 01712345678, intl +8801712345678, e164 8801712345678."""
    phone = clean_phone(raw)
    if is_internal(phone):
        return {"local": phone, "intl": phone, "e164": phone}  # dialled as it is: no 0 / +880 in front
    cc = re.sub(r"\D", "", country_code or "880") or "880"
    if phone.startswith("00") and len(phone) > 9:
        phone = "+" + phone[2:]
    digits = phone.lstrip("+")
    if phone.startswith("+") and not digits.startswith(cc):
        return {"local": phone, "intl": phone, "e164": digits}  # a foreign number: +91…, +971…
    if phone.startswith("+") or (digits.startswith(cc) and len(digits) > len(cc) + 6):
        national = digits[len(cc):] if digits.startswith(cc) else digits
    else:
        national = digits.lstrip("0")
    local = ("0" + national) if cc == "880" and national and not national.startswith("0") else national
    return {"local": local, "intl": f"+{cc}{national}" if national else "", "e164": f"{cc}{national}" if national else ""}


def render(template: str, values: dict[str, str], *, url: bool = False, json_body: bool = False) -> str:
    def repl(match: re.Match[str]) -> str:
        value = values.get(match.group(1), match.group(0))
        if url:
            return quote(value, safe="+")
        if json_body:
            return json.dumps(value, ensure_ascii=False)[1:-1]
        return value

    return re.sub(r"\{([a-z_]+)\}", repl, template or "")


def sip_session_for(provider: dict[str, Any], user_id: str, user_name: str = "") -> Optional[dict[str, Any]]:
    """The one SIP account this user may register with: the number an admin set for them, while it is
    switched on. Nobody gets a number by default (no shared account fallback). None = no account."""
    acc = (provider.get("accounts") or {}).get(user_id)
    if not (acc and acc.get("username")) or acc.get("enabled") is False:
        return None
    username, password, display = acc["username"], acc.get("password", ""), acc.get("display_name") or user_name
    ice = []
    for url in provider.get("ice_servers") or []:
        entry: dict[str, Any] = {"urls": url}
        if url.lower().startswith("turn") and provider.get("turn_username"):
            entry.update(username=provider["turn_username"], credential=provider.get("turn_password", ""))
        ice.append(entry)
    return {
        "provider_id": provider["id"],
        "provider": provider["name"],
        "ws_url": provider["ws_url"],
        "domain": provider["domain"],
        "uri": f"sip:{username}@{provider['domain']}",
        "username": username,
        "password": password,
        "display_name": display,
        "ice_servers": ice,
        "country_code": provider.get("country_code") or "+880",
        "uri_template": provider.get("uri_template") or "sip:{phone_local}@{domain}",
    }
