"""Our own Asterisk PBX, managed from the app (Settings → SIP নম্বর তালিকা → PBX সার্ভার; user, 20 Dec 2026:
"pbx maintain er jonno GUI ... app thakai sob maintain kora jai").

Two ways to run it (`connection`):
* "app" (default; user, 21 Dec 2026: "sob kisu jeno ami frontend thake setup korte pari"): the `asterisk` service of
  this app's own docker-compose. Browsers reach it through the app's own address (`/pbx/ws`, forwarded by the
  frontend server to asterisk:8088), so it needs no domain / TLS certificate of its own; it talks to the backend over
  the internal network with a token the backend writes into the shared `pbx_link` volume (`ensure_local_token`).
  The public IP for audio is set here or found by the PBX itself.
* "domain": a PBX on another server with its own domain + certificate (wss://domain:8089/ws), sync token by hand.

Either way the PBX PULLS its config (`GET /api/pbx/sync`, Bearer sync token) every few seconds, reloads Asterisk when it
changed, and pushes its status back (`POST /api/pbx/status`). The app never needs a way into the PBX.

What the app writes:
* one WebRTC endpoint per SIP number on the trunk (Settings → SIP নম্বর তালিকা), when that trunk IS this PBX
* the carrier (IPTSP) trunk: registration with username + password, or IP auth
* the dial plan: extensions call each other, 600 = echo test, Bangladeshi numbers go out (mobile, and landline when
  allowed), at most `max_calls` outgoing calls at once. Foreign numbers (user, 20 Dec 2026: "foriegn number e o call
  dewar feature") only when switched on AND only to the country codes an admin listed, each call cut after
  `max_minutes`. Nothing else is dialable.
"""
from __future__ import annotations

import array
import hashlib
import io
import json
import os
import re
import secrets
import subprocess
import tempfile
import wave
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import quote

from sqlalchemy.orm import Session

from . import ai_audio, call_center, call_providers, models
from .config import settings

SETTINGS = "pbx_server"
TOKEN = "pbx_sync_token"  # sha256 of the token; the token itself is shown once
STATUS = "pbx_status"
FORWARDS = "pbx_forwards"  # {user_id: {"when": "always" | "noanswer", "to": 01XXXXXXXXX or an extension}}
MIN_PASSWORD = 24
EXT_RANGE = range(1000, 1100)
APP_WS_PATH = "/pbx/ws"         # the app's own address → frontend server → asterisk:8088 (connection "app")
APP_SIP_DOMAIN = "pbx.local"    # SIP realm for connection "app" (the PBX matches by extension, not by domain)
LINK_DIR = os.environ.get("PBX_LINK_DIR", "/app/pbx_link")  # shared with the asterisk service (docker-compose)
DEFAULTS: dict[str, Any] = {
    "connection": "app", "trunk_id": "", "domain": "", "public_ip": "", "max_calls": 20, "allow_landline": True,
    "carrier": {"mode": "none", "host": "", "port": 5060, "transport": "udp", "username": "", "password": "",
                "caller_id": "", "number_format": "local", "dial_prefix": ""},
    # calls from the carrier: "none" = refused, "ring" = these extensions ring together
    "incoming": {"mode": "none", "extensions": []},
    # outside office hours (user, 22 Dec 2026): the PBX answers with the staff's recorded voice and takes a message.
    # days: 0 = Monday; owner = the staff member whose call list gets it; voices = the uploaded files (id = hash),
    # greeting = the one for a closed office, holiday_greeting = on the holiday dates ("" = greeting),
    # no_answer_greeting = everyone busy / nobody picks up, at any hour, when no_answer is on ("" = greeting)
    "after_hours": {"enabled": False, "days": [], "start": "", "end": "", "holidays": [], "no_answer": False, "owner": "",
                    "voices": [], "greeting": "", "holiday_greeting": "", "no_answer_greeting": ""},
    # foreign calls: off by default; only the listed country codes; prefix the carrier wants before the country code
    "international": {"enabled": False, "countries": [], "max_minutes": 10, "prefix": "00"},
}
MAX_COUNTRIES = 30
MAX_VOICES = 10
SPOOL = "/var/spool/asterisk/qf"  # in the PBX container (pbx/sync.sh)
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_HOST = re.compile(r"^[A-Za-z0-9.-]{1,200}$")
_SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,40}$")


def _row(db: Session, key: str) -> models.AppSetting | None:
    return db.query(models.AppSetting).filter(models.AppSetting.key == key).first()


def _put(db: Session, key: str, value: str, secret: bool) -> None:
    row = _row(db, key)
    if row is None:
        db.add(models.AppSetting(key=key, label=key, category="call", is_secret=secret, value=value))
    else:
        row.value, row.is_secret = value, secret


def load(db: Session) -> dict[str, Any]:
    row = _row(db, SETTINGS)
    try:
        data = json.loads(row.value) if row and row.value else {}
    except ValueError:
        data = {}
    out = {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}
    out["carrier"] = {**DEFAULTS["carrier"], **(data.get("carrier") or {})}
    out["international"] = {**DEFAULTS["international"], **(data.get("international") or {})}
    out["incoming"] = {**DEFAULTS["incoming"], **(data.get("incoming") or {})}
    hours = out["after_hours"] = {**DEFAULTS["after_hours"], **(data.get("after_hours") or {})}
    name = hours.pop("greeting_name", "")  # first version: one voice, no list
    if hours["greeting"] and not hours["voices"]:
        hours["voices"] = [{"id": hours["greeting"], "name": name}]
    return out


def _ipv4(text: str) -> bool:
    parts = text.split(".")
    return len(parts) == 4 and all(p.isdigit() and int(p) <= 255 and len(p) <= 3 for p in parts)


def _incoming(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    mode = str(raw.get("mode") or "none")
    if mode not in ("none", "ring"):
        raise ValueError("ইনকামিং কলের নিয়ম ঠিক নেই")
    exts = [str(e).strip() for e in (raw.get("extensions") or []) if str(e).strip()]
    if any(not _SAFE_NAME.match(e) for e in exts):
        raise ValueError("ইনকামিং কলের এক্সটেনশন ঠিক নেই")
    exts = list(dict.fromkeys(exts))[:20]
    if mode == "ring" and not exts:
        raise ValueError("ইনকামিং কল কোন এক্সটেনশনে বাজবে — অন্তত একটি বেছে নিন")
    return {"mode": mode, "extensions": exts}


def _after_hours(db: Session, raw: Any, old: dict[str, Any]) -> dict[str, Any]:
    """The voices are changed only by upload / remove (`save_greeting`); here one of them is chosen."""
    raw = raw if isinstance(raw, dict) else {}
    try:
        days = sorted({int(d) for d in raw.get("days") or []})
        holidays = sorted({date.fromisoformat(str(d)).isoformat() for d in raw.get("holidays") or []})
    except (TypeError, ValueError):
        raise ValueError("অফিসের দিন বা ছুটির তারিখ ঠিক নেই") from None
    if any(not 0 <= d <= 6 for d in days) or len(holidays) > 100:
        raise ValueError("অফিসের দিন ঠিক নেই, অথবা ছুটির তারিখ ১০০টির বেশি")
    start, end, owner = (str(raw.get(k) or "").strip() for k in ("start", "end", "owner"))
    if any(t and not _TIME.match(t) for t in (start, end)):
        raise ValueError("অফিসের সময় ঠিক নেই (যেমন 09:00)")
    greeting = str(raw.get("greeting") or old["greeting"])
    holiday, busy = (str(raw.get(k) or "") for k in ("holiday_greeting", "no_answer_greeting"))
    if {greeting, holiday, busy} - {"", *(v["id"] for v in old["voices"])}:
        raise ValueError("বেছে নেওয়া ভয়েসটি আর নেই — আরেকটি বাছুন")
    enabled, no_answer = bool(raw.get("enabled")), bool(raw.get("no_answer"))
    if no_answer and not (busy or greeting):
        raise ValueError("অটো ভয়েস চালু করতে আগে ভয়েস ফাইল আপলোড করুন")
    if enabled:
        if not greeting:
            raise ValueError("অটো ভয়েস চালু করতে আগে ভয়েস ফাইল আপলোড করুন")
        if not days or not start or not end or start >= end:
            raise ValueError("অফিসের দিন ও সময় দিন (শুরু আগে, শেষ পরে)")
    if enabled or no_answer:
        user = db.get(models.User, owner) if owner else None
        if user is None or not user.is_active or user.deleted_at is not None:
            raise ValueError("বার্তা কার কল তালিকায় যাবে বেছে নিন")
    return {"enabled": enabled, "days": days, "start": start, "end": end, "holidays": holidays,
            "no_answer": no_answer, "owner": owner, "voices": old["voices"],
            "greeting": greeting, "holiday_greeting": holiday, "no_answer_greeting": busy}


def office_open(hours: dict[str, Any], now: datetime | None = None) -> bool:
    now = now or models.bd_now()
    return (now.weekday() in hours["days"] and now.date().isoformat() not in hours["holidays"]
            and hours["start"] <= now.strftime("%H:%M") < hours["end"])


def voices_in_use(hours: dict[str, Any]) -> dict[str, str]:
    """{why the PBX takes the call: the voice it plays} — only what is switched on."""
    out = {}
    if hours["enabled"] and hours["greeting"]:
        out["closed"] = hours["greeting"]
        if hours["holiday_greeting"]:
            out["holiday"] = hours["holiday_greeting"]
    if hours["no_answer"] and (hours["no_answer_greeting"] or hours["greeting"]):
        out["noanswer"] = hours["no_answer_greeting"] or hours["greeting"]
    return out


def greeting_path(digest: str) -> str:
    return os.path.join(settings.call_recordings_dir, f"pbx-greeting-{digest}.wav")


def save_greeting(db: Session, data: bytes, name: str) -> None:
    """Any audio file → what a phone line plays (WAV 8 kHz mono, at most 2 minutes), added to the voices. The first
    one is chosen at once; later ones only when the person chooses them."""
    ffmpeg = ai_audio.ffmpeg_exe()
    if not ffmpeg:
        raise ValueError("সার্ভারে অডিও রূপান্তরের প্রোগ্রাম (ffmpeg) নেই")
    with tempfile.TemporaryDirectory(prefix="qf_greeting_") as tmp:
        src, out = os.path.join(tmp, "in"), os.path.join(tmp, "out.wav")
        with open(src, "wb") as fh:
            fh.write(data)
        try:
            subprocess.run([ffmpeg, "-nostdin", "-loglevel", "error", "-y", "-i", src, "-vn", "-t", "120", "-ac", "1", "-ar", "8000",
                            "-c:a", "pcm_s16le", "-map_metadata", "-1", "-fflags", "+bitexact", out],
                           capture_output=True, timeout=60, check=True)
            with open(out, "rb") as fh:
                wav = fh.read()
        except (OSError, subprocess.SubprocessError):
            raise ValueError("ফাইলটি অডিও হিসেবে পড়া গেল না — mp3, m4a বা wav দিন") from None
    if not has_sound(wav):
        raise ValueError("ফাইলটিতে কোনো শব্দ নেই")
    digest = hashlib.sha256(wav).hexdigest()[:16]
    current = load(db)
    others = [v for v in current["after_hours"]["voices"] if v["id"] != digest]
    if len(others) >= MAX_VOICES:
        raise ValueError(f"সর্বোচ্চ {MAX_VOICES}টি ভয়েস রাখা যায় — আগে একটি মুছুন")
    os.makedirs(settings.call_recordings_dir, exist_ok=True)
    with open(greeting_path(digest), "wb") as fh:
        fh.write(wav)
    current["after_hours"].update(voices=[*others, {"id": digest, "name": os.path.basename(name)[:120]}],
                                  greeting=current["after_hours"]["greeting"] or digest)
    _put(db, SETTINGS, json.dumps(current, ensure_ascii=False), secret=True)
    db.commit()


def remove_greeting(db: Session, digest: str) -> None:
    current = load(db)
    hours = current["after_hours"]
    if digest not in {v["id"] for v in hours["voices"]}:
        raise ValueError("ভয়েসটি নেই")
    if digest in voices_in_use(hours).values():
        raise ValueError("এই ভয়েসটি এখন চালু — আগে আরেকটি বেছে সংরক্ষণ করুন")
    for key in ("greeting", "holiday_greeting", "no_answer_greeting"):
        if hours[key] == digest:
            hours[key] = ""
    hours["voices"] = [v for v in hours["voices"] if v["id"] != digest]
    _put(db, SETTINGS, json.dumps(current, ensure_ascii=False), secret=True)
    db.commit()
    if os.path.isfile(greeting_path(digest)):
        os.remove(greeting_path(digest))


def has_sound(wav: bytes) -> bool:
    """False = nobody spoke (hung up at the beep). shortcut: loudness only, a noisy line counts as speech."""
    try:
        with wave.open(io.BytesIO(wav)) as fh:
            samples = array.array("h", fh.readframes(fh.getnframes()))
    except (wave.Error, EOFError, ValueError):
        return False
    return len(samples) > 4000 and max(map(abs, samples)) > 500


def _international(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    codes = raw.get("countries") or []
    if isinstance(codes, str):
        codes = codes.replace("+", " ").replace(",", " ").split()
    countries: list[str] = []
    for code in codes:
        code = str(code).strip().lstrip("+")
        if not code:
            continue
        if not code.isdigit() or not 1 <= len(code) <= 3 or code.startswith("0"):
            raise ValueError(f"দেশের কোড '{code}' ঠিক নেই — যেমন 91, 971, 44 (১–৩ সংখ্যা)")
        if code == "880":
            raise ValueError("880 বাংলাদেশ — বিদেশি দেশের তালিকায় দেবেন না")
        if code not in countries:
            countries.append(code)
    if len(countries) > MAX_COUNTRIES:
        raise ValueError(f"সর্বোচ্চ {MAX_COUNTRIES}টি দেশ")
    try:
        minutes = int(raw.get("max_minutes") or 10)
    except (TypeError, ValueError):
        raise ValueError("বিদেশি কলের সর্বোচ্চ মিনিট ঠিক নেই") from None
    if not 1 <= minutes <= 120:
        raise ValueError("বিদেশি কলের সর্বোচ্চ মিনিট ১ থেকে ১২০-এর মধ্যে দিন")
    prefix = str(raw.get("prefix") if raw.get("prefix") is not None else "00")
    if prefix not in ("00", "+", ""):
        raise ValueError("বিদেশি নম্বরের আগে কী যাবে — 00, + অথবা কিছু না")
    enabled = bool(raw.get("enabled"))
    if enabled and not countries:
        raise ValueError("বিদেশে কল চালু করতে অন্তত একটি দেশের কোড দিন")
    return {"enabled": enabled, "countries": countries, "max_minutes": minutes, "prefix": prefix}


def save(db: Session, raw: dict[str, Any]) -> dict[str, Any]:
    old = load(db)
    connection = str(raw.get("connection") or old["connection"] or "app")
    if connection not in ("app", "domain"):
        raise ValueError("PBX কোথায় চলবে — ঠিক নেই")
    domain = str(raw.get("domain") or "").strip().lower()
    if domain and not _HOST.match(domain):
        raise ValueError("PBX ডোমেইন ঠিক নেই (যেমন pbx.example.com)")
    if connection == "domain" and not domain:
        raise ValueError("আলাদা সার্ভারের PBX-এর ডোমেইন দিন (যেমন pbx.example.com)")
    public_ip = str(raw.get("public_ip") or "").strip()
    if public_ip and not _ipv4(public_ip):
        raise ValueError("পাবলিক IP ঠিক নেই (যেমন 203.0.113.10) — খালি রাখলে PBX নিজে খুঁজে নেয়")
    try:
        max_calls = int(raw.get("max_calls") or 20)
    except (TypeError, ValueError):
        raise ValueError("একসাথে কল সংখ্যা ঠিক নেই") from None
    if not 1 <= max_calls <= 100:
        raise ValueError("একসাথে কল ১ থেকে ১০০-এর মধ্যে দিন")
    c = raw.get("carrier") or {}
    mode = str(c.get("mode") or "none")
    if mode not in ("none", "register", "ip"):
        raise ValueError("ক্যারিয়ারের ধরন ঠিক নেই")
    host = str(c.get("host") or "").strip()
    username = str(c.get("username") or "").strip()
    password = str(c.get("password") or "")
    if password.startswith("••••"):
        password = old["carrier"]["password"]
    caller_id = re.sub(r"[^\d+]", "", str(c.get("caller_id") or ""))[:20]
    dial_prefix = str(c.get("dial_prefix") or "").strip()
    if not re.fullmatch(r"[0-9*#]{0,10}", dial_prefix):
        raise ValueError("নম্বরের আগের কোড শুধু সংখ্যা / * / # (সর্বোচ্চ ১০টি)")
    transport = str(c.get("transport") or "udp")
    number_format = str(c.get("number_format") or "local")
    try:
        port = int(c.get("port") or 5060)
    except (TypeError, ValueError):
        raise ValueError("ক্যারিয়ারের পোর্ট ঠিক নেই") from None
    if mode != "none":
        if not _HOST.match(host):
            raise ValueError("ক্যারিয়ারের সার্ভার (host / IP) দিন")
        if not 1 <= port <= 65535 or transport not in ("udp", "tcp") or number_format not in ("local", "intl", "plus"):
            raise ValueError("ক্যারিয়ারের পোর্ট / ট্রান্সপোর্ট / নম্বরের ধরন ঠিক নেই")
    if mode == "register":
        if not re.fullmatch(r"[A-Za-z0-9._+-]{1,80}", username):
            raise ValueError("ক্যারিয়ারের ইউজারনেম দিন (ইংরেজি অক্ষর / সংখ্যা)")
        if not password or re.search(r"[\r\n]", password):
            raise ValueError("ক্যারিয়ারের পাসওয়ার্ড দিন")
    international = _international(raw.get("international", old["international"]))
    incoming = _incoming(raw.get("incoming", old["incoming"]))
    after_hours = _after_hours(db, raw.get("after_hours", old["after_hours"]), old["after_hours"])
    data = {"connection": connection, "trunk_id": old["trunk_id"], "domain": domain, "public_ip": public_ip, "max_calls": max_calls,
            "allow_landline": bool(raw.get("allow_landline", True)), "international": international,
            "incoming": incoming, "after_hours": after_hours,
            "carrier": {"mode": mode, "host": host, "port": port, "transport": transport, "username": username,
                        "password": password[:200], "caller_id": caller_id, "number_format": number_format,
                        "dial_prefix": dial_prefix}}
    _put(db, SETTINGS, json.dumps(data, ensure_ascii=False), secret=True)
    db.commit()
    return data


def admin_view(data: dict[str, Any]) -> dict[str, Any]:
    return {**data, "carrier": {**data["carrier"], "password": "••••" if data["carrier"]["password"] else ""}}


# ── sync token ──
def new_token(db: Session) -> str:
    token = secrets.token_urlsafe(32)
    _put(db, TOKEN, hashlib.sha256(token.encode()).hexdigest(), secret=True)
    db.commit()
    return token


def _link_file() -> str:
    return os.path.join(LINK_DIR, "token")


def ensure_local_token() -> bool:
    """The token the PBX next to this app uses (docker-compose: pbx_link volume). Written once at start-up; nobody
    types or copies it. False = no shared folder here (tests, a separate PBX server)."""
    if not os.path.isdir(LINK_DIR):
        return False
    path = _link_file()
    if os.path.isfile(path) and os.path.getsize(path) >= 32:
        return True
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)  # several workers start at once
    except FileExistsError:
        return True
    except OSError:
        return False
    with os.fdopen(fd, "w") as fh:
        fh.write(secrets.token_urlsafe(32))
    return True


def _local_token() -> str:
    try:
        with open(_link_file(), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def token_ok(db: Session, token: str) -> bool:
    if not token:
        return False
    local = _local_token()
    if local and len(local) >= 32 and secrets.compare_digest(local, token):
        return True
    row = _row(db, TOKEN)
    return bool(row and row.value and secrets.compare_digest(row.value, hashlib.sha256(token.encode()).hexdigest()))


# ── the trunk = this PBX? ──
def ws_url_for(data: dict[str, Any]) -> str:
    return f"wss://{data['domain']}:8089/ws" if data["connection"] == "domain" else APP_WS_PATH


def sip_domain_for(data: dict[str, Any]) -> str:
    return data["domain"] if data["connection"] == "domain" else APP_SIP_DOMAIN


def trunk_is_pbx(db: Session) -> bool:
    data, trunk = load(db), call_providers.trunk(db)
    if data["connection"] == "domain" and not data["domain"]:
        return False
    return bool(trunk and trunk.get("ws_url") == ws_url_for(data))


def use_as_trunk(db: Session) -> dict[str, Any]:
    """Point the app's SIP trunk at this PBX (the app's own /pbx/ws, or wss://domain:8089/ws). The SIP numbers
    already given stay."""
    data = load(db)
    if data["connection"] == "domain" and not data["domain"]:
        raise ValueError("আগে PBX ডোমেইন দিন")
    providers, default_id = call_providers.load(db)
    ws_url = ws_url_for(data)
    ours = {APP_WS_PATH, *(f"wss://{d}:8089/ws" for d in [data["domain"]] if d)}
    mine = next((p for p in providers if data["trunk_id"] and p.get("id") == data["trunk_id"]), None) \
        or next((p for p in providers if p.get("ws_url") in ours), None)
    item = {**(mine or {}), "type": "sip", "mode": "webrtc", "name": "নিজস্ব PBX", "enabled": True,
            "ws_url": ws_url, "domain": sip_domain_for(data),
            "uri_template": "sip:{phone_local}@{domain}"}
    providers = [item if p is mine else p for p in providers] if mine else [*providers, item]
    providers, _ = call_providers.save(db, providers, default_id)
    pbx = next(p for p in providers if p.get("ws_url") == ws_url)
    call_providers.save(db, providers, pbx["id"])
    if data["trunk_id"] != pbx["id"]:  # remembered: switching app ↔ own domain keeps the same trunk + its SIP numbers
        _put(db, SETTINGS, json.dumps({**data, "trunk_id": pbx["id"]}, ensure_ascii=False), secret=True)
        db.commit()
    return pbx


def extensions(db: Session) -> list[dict[str, Any]]:
    """The SIP numbers on the trunk, with whether the PBX can use them."""
    trunk = call_providers.trunk(db) or {}
    users = {u.id: u for u in db.query(models.User).filter(models.User.id.in_(list((trunk.get("accounts") or {}).keys()))).all()}
    out = []
    for uid, acc in (trunk.get("accounts") or {}).items():
        name = acc.get("username", "")
        problem = ("নম্বরে শুধু ইংরেজি অক্ষর, সংখ্যা, . _ -" if not _SAFE_NAME.match(name)
                   else "পাসওয়ার্ড অন্তত ২৪ অক্ষর হতে হবে — 'নতুন পাসওয়ার্ড' চাপুন"
                   if len(acc.get("password", "")) < MIN_PASSWORD else "")
        user = users.get(uid)
        out.append({"user_id": uid, "name": user.name if user else "মুছে ফেলা ইউজার", "extension": name,
                    "display_name": acc.get("display_name") or (user.name if user else ""),
                    "enabled": acc.get("enabled", True), "problem": problem})
    return sorted(out, key=lambda e: e["extension"])


def give_extensions(db: Session, user_ids: list[str]) -> list[str]:
    """A free extension 1000-1099 + a strong random password for each user without one. Returns who got one."""
    if not trunk_is_pbx(db):
        raise ValueError("আগে 'এই PBX-কে SIP ট্রাঙ্ক বানান' চাপুন")
    trunk = call_providers.trunk(db) or {}
    accounts = trunk.get("accounts") or {}
    used = {a.get("username") for a in accounts.values()}
    given = []
    for uid in user_ids:
        user = db.get(models.User, uid)
        if user is None or uid in accounts:
            continue
        free = next((str(n) for n in EXT_RANGE if str(n) not in used), None)
        if free is None:
            raise ValueError("1000-1099-এর সব এক্সটেনশন দেওয়া হয়ে গেছে")
        call_providers.set_user_account(db, uid, free, secrets.token_hex(20), user.name or "", True)
        used.add(free)
        given.append(uid)
    return given


def new_password(db: Session, user_id: str) -> None:
    acc = ((call_providers.trunk(db) or {}).get("accounts") or {}).get(user_id)
    if not acc:
        raise ValueError("এই ইউজারের SIP নম্বর নেই")
    call_providers.set_user_account(db, user_id, acc["username"], secrets.token_hex(20), acc.get("display_name", ""))


# ── call forwarding (user, 22 Dec 2026): each person sets their own ──
def load_forwards(db: Session) -> dict[str, dict[str, str]]:
    row = _row(db, FORWARDS)
    try:
        return json.loads(row.value) if row and row.value else {}
    except ValueError:
        return {}


def save_forward(db: Session, user_id: str, when: str, to: str) -> None:
    own = next((e for e in extensions(db) if e["user_id"] == user_id), None) if trunk_is_pbx(db) else None
    if own is None:
        raise ValueError("কল ফরওয়ার্ড শুধু নিজস্ব PBX-এর এক্সটেনশনে চলে — আপনার এক্সটেনশন নেই")
    # one writer at a time: two people saving together must not lose each other's setting
    db.query(models.AppSetting).filter(models.AppSetting.key == FORWARDS).with_for_update().populate_existing().first()
    forwards = load_forwards(db)
    if when == "off":
        forwards.pop(user_id, None)
    else:
        to = call_providers.phone_formats(to)["local"]
        if call_providers.is_internal(to):
            if to == own["extension"] or not any(e["extension"] == to and e["enabled"] and not e["problem"] for e in extensions(db)):
                raise ValueError("সহকর্মীর চালু থাকা এক্সটেনশন দিন (নিজেরটা নয়)")
        elif not re.fullmatch(r"01[3-9]\d{8}", to):
            raise ValueError("বাংলাদেশের মোবাইল নম্বর (01XXXXXXXXX) বা সহকর্মীর এক্সটেনশন দিন")
        elif load(db)["carrier"]["mode"] == "none":
            raise ValueError("ক্যারিয়ার এখনো যুক্ত নেই — এখন শুধু সহকর্মীর এক্সটেনশনে ফরওয়ার্ড করা যায়")
        forwards[user_id] = {"when": when, "to": to}
    _put(db, FORWARDS, json.dumps(forwards), secret=False)
    db.commit()


# ── Asterisk config ──
def _value(text: str) -> str:
    """A safe Asterisk config value: one line, ';' escaped (it starts a comment)."""
    return re.sub(r"[\r\n]", "", str(text)).replace(";", r"\;")


def _caller(name: str) -> str:
    return re.sub(r'["<>\\\r\n;]', "", name)[:60]


# after a Dial: rang, nobody answered → cause 19, so the caller's app says "nobody answered" and not "rejected"
HANGUP = 'Hangup(${IF($["${DIALSTATUS}" = "NOANSWER"]?19)})'


def render(db: Session, now: datetime | None = None) -> dict[str, Any]:
    data = load(db)
    hours = data["after_hours"]
    voices = voices_in_use(hours)
    # worked out here, not in the dial plan: the PBX asks every few seconds, so it changes over by itself
    closed = ""
    if "closed" in voices and not office_open(hours, now):
        closed = "holiday" if "holiday" in voices and (now or models.bd_now()).date().isoformat() in hours["holidays"] else "closed"
    c = data["carrier"]
    send = c["dial_prefix"] + {"local": "${EXTEN}", "intl": "88${EXTEN}", "plus": "+88${EXTEN}"}[c["number_format"]]
    good = {e["extension"]: e["user_id"] for e in extensions(db) if not e["problem"] and e["enabled"]} if trunk_is_pbx(db) else {}
    saved = load_forwards(db)
    forwards = {ext: saved[uid] for ext, uid in good.items() if uid in saved
                and (saved[uid]["to"] in good or (c["mode"] != "none" and not call_providers.is_internal(saved[uid]["to"])))}
    always = {ext for ext, f in forwards.items() if f["when"] == "always"}
    pj = ["; written by the app (Settings → SIP নম্বর তালিকা → PBX সার্ভার) — do not edit here"]
    dp = ["; written by the app — do not edit here", "[from-app]"]
    for e in extensions(db) if trunk_is_pbx(db) else []:
        if e["problem"] or not e["enabled"]:
            continue
        ext = e["extension"]
        acc = (call_providers.trunk(db) or {})["accounts"][e["user_id"]]
        pj += ["", f"[{ext}](webrtc-endpoint)", f"auth={ext}-auth", f"aors={ext}",
               "moh_passthrough=yes",  # put on hold by a colleague: the app is told, shows it and says it
               f'callerid="{_caller(e["display_name"])}" <{ext}>',
               f"[{ext}-auth](webrtc-auth)", f"username={ext}", f"password={_value(acc['password'])}",
               f"[{ext}](webrtc-aor)"]
        if ext not in always:
            # already in a call → "183 with sound" to the caller, whose call card then says "on another call, you are waiting"
            dp += [f'exten => {ext},1,ExecIf($[${{REGEX("^(INU|BUSY|RING|ONHOLD)" ${{DEVICE_STATE(PJSIP/{ext})}})}}]?Progress())',
                   f" same => n,Dial(PJSIP/{ext},30)"]
        first = f"exten => {ext},1" if ext in always else " same => n"
        dp.append(f"{first},Goto(pbx-forward,{ext},1)" if ext in forwards else f"{first},{HANGUP}")
    if c["mode"] != "none":
        hostport = f"{c['host']}:{c['port']}"
        transport = f"transport-{c['transport']}"
        register = c["mode"] == "register"
        pj += ["", "[carrier]", "type=aor", f"contact=sip:{hostport}",
               "", "[carrier]", "type=endpoint", "context=from-carrier", "disallow=all", "allow=ulaw,alaw",
               "aors=carrier", f"transport={transport}", "direct_media=no", "rtp_symmetric=yes", "force_rport=yes",
               "rewrite_contact=yes", f"from_domain={c['host']}",
               *(["outbound_auth=carrier-auth", f"from_user={c['username']}"] if register else []),
               "", "[carrier]", "type=identify", "endpoint=carrier", f"match={c['host']}"]
        if register:
            pj += ["", "[carrier-auth]", "type=auth", "auth_type=userpass", f"username={c['username']}",
                   f"password={_value(c['password'])}",
                   "", "[carrier-reg]", "type=registration", "outbound_auth=carrier-auth", f"transport={transport}",
                   f"server_uri=sip:{hostport}", f"client_uri=sip:{c['username']}@{c['host']}",
                   f"contact_user={c['username']}", "retry_interval=60", "forbidden_retry_interval=600"]
        # only Bangladeshi numbers: mobile 01[3-9] + 8 digits, landline 0[2-9] + 7..9 digits (if allowed)
        dp += ["exten => _01[3-9]XXXXXXXX,1,Goto(pbx-out,${EXTEN},1)",
               "exten => _+8801[3-9]XXXXXXXX,1,Goto(pbx-out,${EXTEN:3},1)",
               "exten => _8801[3-9]XXXXXXXX,1,Goto(pbx-out,${EXTEN:2},1)"]
        if data["allow_landline"]:
            for n in ("XXXXXXX", "XXXXXXXX", "XXXXXXXXX"):
                dp += [f"exten => _0[2-9]{n},1,Goto(pbx-out,${{EXTEN}},1)",
                       f"exten => _+880[2-9]{n},1,Goto(pbx-out,${{EXTEN:3}},1)"]
        intl = data["international"]
        if intl["enabled"]:
            # foreign: +CC… or 00CC…, only the listed country codes, at least 7 digits after the code
            for cc in intl["countries"]:
                dp += [f"exten => _+{cc}XXXXXX.,1,Goto(pbx-intl,${{EXTEN:1}},1)",
                       f"exten => _00{cc}XXXXXX.,1,Goto(pbx-intl,${{EXTEN:2}},1)"]
        dp += ["", "[pbx-out]", "exten => _0X.,1,Set(GROUP()=pbx_out)",
               f" same => n,GotoIf($[${{GROUP_COUNT(pbx_out)}} > {data['max_calls']}]?busy)"]
        if c["caller_id"]:
            dp.append(f" same => n,Set(CALLERID(num)={c['caller_id']})")
        dp += [f" same => n,Dial(PJSIP/{send}@carrier,60)", f" same => n,{HANGUP}", " same => n(busy),Congestion(5)"]
        if intl["enabled"]:
            dp += ["", "[pbx-intl]", "exten => _X.,1,Set(GROUP()=pbx_out)",
                   f" same => n,GotoIf($[${{GROUP_COUNT(pbx_out)}} > {data['max_calls']}]?busy)",
                   " same => n,GotoIf($[${LEN(${EXTEN})} > 15]?busy)"]  # E.164: at most 15 digits
            if c["caller_id"]:
                dp.append(f" same => n,Set(CALLERID(num)={c['caller_id']})")
            dp += [f" same => n,Dial(PJSIP/{intl['prefix']}${{EXTEN}}@carrier,60,L({intl['max_minutes'] * 60000}))",
                   f" same => n,{HANGUP}", " same => n(busy),Congestion(5)"]
        dp += ["", "[from-carrier]"]
        ring = [e for e in data["incoming"]["extensions"] if e in good] if data["incoming"]["mode"] == "ring" else []
        legs = "&".join(f"Local/{e}@pbx-forward/n" if e in always else f"PJSIP/{e}" for e in ring)
        later = "&".join(f"Local/{e}@pbx-forward/n" for e in ring if e in forwards and e not in always)
        for pattern in ("_[+0-9a-zA-Z].", "s"):
            if closed:
                dp.append(f"exten => {pattern},1,Goto(pbx-message,{closed},1)")
            elif ring:  # all ring at once, 30 s; then the numbers forwarded to; then the voice (when on) or busy
                dp += [f"exten => {pattern},1,Dial({legs},30)",
                       *([f" same => n,Dial({later},45)"] if later else []),
                       " same => n,Goto(pbx-message,noanswer,1)" if "noanswer" in voices else " same => n,Congestion(5)"]
            elif "noanswer" in voices:
                dp.append(f"exten => {pattern},1,Goto(pbx-message,noanswer,1)")
            else:
                dp.append(f"exten => {pattern},1,Hangup()")
        if voices:
            # <id>.txt = who called and when, <id>.wav = what they said (up to 2 min, 5 s of silence or # ends it),
            # <id>.done = hung up: pbx-sync.sh sends it to the app. A caller who says nothing is still listed.
            dp += ["", "[pbx-message]"]
        for why, voice in voices.items():
            dp += [f"exten => {why},1,Answer()", f" same => n,Set(QF={SPOOL}/calls/${{UNIQUEID}})",
                   " same => n,Set(FILE(${QF}.txt,,,al,u)=${EPOCH}|${FILTER(0-9+,${CALLERID(num)})}|${EXTEN})",
                   " same => n,Wait(1)", f" same => n,Playback({SPOOL}/greeting-{voice})",
                   " same => n,Record(${QF}.wav,5,120,k)", " same => n,Hangup()"]
        if voices:
            dp.append("exten => h,1,Set(FILE(${QF}.done,,,al,u)=1)")
    if forwards:
        # hung up (h) → who called, when, and how the forwarded call went, to the app the same way as a message
        dp += ["", "[pbx-forward]"]
        for ext, f in sorted(forwards.items()):
            dp += [f"exten => {ext},1,Set(QF={SPOOL}/calls/${{UNIQUEID}})", f" same => n,Set(QFX={ext})", " same => n,Set(QFAT=${EPOCH})",
                   " same => n,Set(QFC=${FILTER(0-9+,${CALLERID(num)})})"]
            if f["to"] in good:  # rings there only: a colleague's own forwarding is not followed, so no loop
                dp.append(f" same => n,Dial(PJSIP/{f['to']},30)")
            else:
                dp += [" same => n,Set(GROUP()=pbx_out)", f" same => n,ExecIf($[${{GROUP_COUNT(pbx_out)}} > {data['max_calls']}]?Hangup())"]
                if c["caller_id"]:
                    dp.append(f" same => n,Set(CALLERID(num)={c['caller_id']})")
                dp.append(f" same => n,Dial(PJSIP/{send.replace('${EXTEN}', f['to'])}@carrier,45)")
            dp.append(f" same => n,{HANGUP}")
        dp += ["exten => h,1,Set(FILE(${QF}.txt,,,al,u)=${QFAT}|${QFC}|fwd-${QFX}-${DIALSTATUS}-${ANSWEREDTIME})",
               " same => n,Set(FILE(${QF}.done,,,al,u)=1)"]
    files = {"pjsip_app.conf": "\n".join(pj) + "\n", "extensions_app.conf": "\n".join(dp) + "\n"}
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:16]
    # public_ip: "" = the PBX finds its own (pbx-sync.sh); not part of the hash (it is applied separately)
    return {"hash": digest, "files": files, "public_ip": data["public_ip"], "greetings": sorted(set(voices.values()))}


# ── a call the auto voice took ──
def save_message(db: Session, at: int, phone: str, why: str, wav: bytes) -> int:
    """A missed incoming call in the chosen person's list, with what the caller said. Sent again → the same record."""
    from .routers.call_logs import incoming_match

    now = models.bd_now()
    when = datetime.fromtimestamp(at, models.BD_TZ).replace(tzinfo=None)
    phone = phone or "অজানা নম্বর"
    if why.startswith("fwd-"):
        return _save_forwarded(db, when, phone, *why.split("-")[1:4])
    C = models.CallRecord
    row = db.query(C).filter(C.provider == call_center.MESSAGE_PROVIDER, C.started_at == when, C.phone == phone).first()
    if row is not None:
        return row.id
    owner = db.get(models.User, load(db)["after_hours"]["owner"])  # gone → no owner: only Super Admin sees it
    match = incoming_match(db, owner, phone) if owner else {"customer_id": None, "task_id": None, "name": ""}
    row = C(user_id=owner.id if owner else None, customer_id=match["customer_id"], task_id=match["task_id"], phone=phone,
            provider=call_center.MESSAGE_PROVIDER, direction="in", status="missed", started_at=when, ended_at=now,
            end_cause={"closed": "অফিস বন্ধ ছিল", "holiday": "অফিসের ছুটি ছিল"}.get(why, "কেউ ধরেননি"))
    db.add(row)
    db.flush()
    spoke = has_sound(wav)
    if spoke:
        os.makedirs(settings.call_recordings_dir, exist_ok=True)
        row.recording_file, row.recording_size, row.recording_mime = f"{row.id}-{secrets.token_hex(16)}.wav", len(wav), "audio/wav"
        with open(os.path.join(settings.call_recordings_dir, row.recording_file), "wb") as fh:
            fh.write(wav)
    call_center.apply_price(db, row)
    if owner:
        db.add(models.Notification(user_id=owner.id, type="missed_call", target_url=f"/admin/calls?tab=recents&q={quote(phone)}",
                                   message=f"{row.end_cause}: {match['name'] or phone} কল করেছিলেন"
                                           + (" ও বার্তা রেখেছেন — শুনুন" if spoke else " — কল ব্যাক করুন")))
    db.commit()
    return row.id


def _save_forwarded(db: Session, when: datetime, phone: str, ext: str, dialed: str = "", seconds: str = "") -> int:
    """A call the PBX passed on to someone's other number, in that person's own call list."""
    from .routers.call_logs import incoming_match

    C = models.CallRecord
    uid = next((e["user_id"] for e in extensions(db) if e["extension"] == ext), None)
    user = db.get(models.User, uid) if uid else None
    row = db.query(C).filter(C.provider == call_center.FORWARD_PROVIDER, C.started_at == when, C.phone == phone, C.user_id == uid).first()
    if row is not None:
        return row.id
    answered = dialed == "ANSWER"
    talked = int(seconds) if answered and seconds.isdigit() else 0
    match = incoming_match(db, user, phone) if user else {"customer_id": None, "task_id": None}
    row = C(user_id=uid, customer_id=match["customer_id"], task_id=match["task_id"], phone=phone, provider=call_center.FORWARD_PROVIDER,
            direction="in", status="answered" if answered else "missed", started_at=when, ended_at=models.bd_now(),
            duration_seconds=talked, end_cause="ফরওয়ার্ড করা নম্বরে ধরেছেন" if answered else "ফরওয়ার্ড করা নম্বরে কেউ ধরেননি")
    call_center.apply_price(db, row)
    db.add(row)
    db.commit()
    return row.id


# ── status from the PBX ──
def save_status(db: Session, raw: dict[str, Any]) -> dict[str, Any]:
    contacts = {}
    for m in re.finditer(r"Contact:\s+([^/\s]+)/\S+\s+\S+\s+(\w+)", str(raw.get("contacts") or "")):
        contacts[m.group(1)] = m.group(2)
    reg = re.search(r"carrier-reg/\S+\s+\S+\s+(\w+)", str(raw.get("registrations") or ""))
    calls = re.search(r"(\d+)\s+active call", str(raw.get("channels") or ""))
    status = {"at": datetime.now(timezone.utc).isoformat(), "hash": str(raw.get("hash") or "")[:32],
              "version": str(raw.get("version") or "")[:120], "error": str(raw.get("error") or "")[:500],
              "public_ip": str(raw.get("public_ip") or "")[:45],
              "online": sorted(k for k, v in contacts.items() if v.lower() in ("avail", "reachable")),
              "carrier": reg.group(1) if reg else "", "active_calls": int(calls.group(1)) if calls else 0}
    _put(db, STATUS, json.dumps(status, ensure_ascii=False), secret=False)
    db.commit()
    return status


def status(db: Session) -> dict[str, Any]:
    row = _row(db, STATUS)
    try:
        st = json.loads(row.value) if row and row.value else {}
    except ValueError:
        st = {}
    if st.get("at"):
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(st["at"])).total_seconds()
        st["connected"] = age < 90
        st["seconds_ago"] = int(age)
    return st
