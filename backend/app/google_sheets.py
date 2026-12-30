"""Google Sheets for the AI agent: read a sheet, create one from software data,
edit / append / restyle it.

Two ways in:

* **Service account** (Settings → Google Sheets): the JSON key of a Google Cloud
  service account with the Sheets + Drive APIs enabled. The software can then
  create sheets (shared with the person who asked) and read / edit any sheet
  shared with the service-account e-mail.
* **No setup**: a sheet shared as "Anyone with the link can view" can still be
  read (through Google's CSV export).

Only Google's own hosts are ever called (no user-supplied URLs are fetched).
Values are written RAW, so a cell like "=IMPORTXML(…)" stays plain text.
"""
from __future__ import annotations

import csv
import io
import json
import re
import threading
import time
from typing import Any, Optional
from urllib.parse import quote

import httpx
import jwt
from sqlalchemy.orm import Session

from . import models

SETTING_KEY = "google_service_account_json"
SCOPES = "https://www.googleapis.com/auth/spreadsheets https://www.googleapis.com/auth/drive.file"
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"
DRIVE_API = "https://www.googleapis.com/drive/v3/files"
MAX_READ_ROWS = 5000
MAX_WRITE_ROWS = 20000
TIMEOUT = 30

_token_lock = threading.Lock()
_token_cache: dict[str, tuple[str, float]] = {}


def _r(a1_range: str) -> str:
    """A1 range for a URL path (tab names may hold spaces, # or /)."""
    return quote(a1_range, safe="'!:")


class SheetError(Exception):
    """A message the user can act on (Bangla)."""


# ── settings ─────────────────────────────────────────────────────────────


def _service_account(db: Session) -> Optional[dict]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    if row is None or not (row.value or "").strip():
        return None
    try:
        info = json.loads(row.value)
    except ValueError:
        return None
    if not isinstance(info, dict) or not info.get("client_email") or not info.get("private_key"):
        return None
    return info


def service_account_email(db: Session) -> str:
    info = _service_account(db)
    return info.get("client_email", "") if info else ""


def save_service_account(db: Session, raw_json: str) -> str:
    """Validate and store the service-account key. Returns its e-mail."""
    raw_json = (raw_json or "").strip()
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    if not raw_json:
        if row is not None:
            row.value = ""
        db.commit()
        return ""
    try:
        info = json.loads(raw_json)
    except ValueError as exc:
        raise SheetError("JSON ঠিক নয় — Google Cloud থেকে ডাউনলোড করা পুরো key ফাইলটি পেস্ট করুন") from exc
    if info.get("type") != "service_account" or not info.get("client_email") or not info.get("private_key"):
        raise SheetError("এটি service account-এর key নয় (type, client_email, private_key লাগবে)")
    if row is None:
        db.add(models.AppSetting(key=SETTING_KEY, label="Google service account (JSON)", category="google",
                                 is_secret=True, value=json.dumps(info)))
    else:
        row.value = json.dumps(info)
        row.is_secret = True
    db.commit()
    _token_cache.pop(info["client_email"], None)
    return info["client_email"]


def _access_token(info: dict) -> str:
    email = info["client_email"]
    with _token_lock:
        cached = _token_cache.get(email)
        if cached and cached[1] - 60 > time.time():
            return cached[0]
    now = int(time.time())
    token_uri = info.get("token_uri") or "https://oauth2.googleapis.com/token"
    if not token_uri.startswith("https://oauth2.googleapis.com/"):
        token_uri = "https://oauth2.googleapis.com/token"
    assertion = jwt.encode(
        {"iss": email, "scope": SCOPES, "aud": token_uri, "iat": now, "exp": now + 3600},
        info["private_key"], algorithm="RS256",
    )
    try:
        res = httpx.post(token_uri, data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion},
                         timeout=TIMEOUT)
    except httpx.HTTPError as exc:
        raise SheetError("Google-এর সাথে সংযোগ করা যায়নি") from exc
    if res.status_code != 200:
        raise SheetError("Google service account দিয়ে লগইন করা যায়নি — key ঠিক আছে কিনা দেখুন")
    data = res.json()
    token = data["access_token"]
    with _token_lock:
        _token_cache[email] = (token, time.time() + int(data.get("expires_in", 3600)))
    return token


def _api(db: Session, method: str, url: str, **kwargs) -> dict:
    info = _service_account(db)
    if info is None:
        raise SheetError("Google Sheets সংযোগ সেট করা নেই — Settings → Google Sheets-এ service account যোগ করুন")
    headers = {"Authorization": f"Bearer {_access_token(info)}"}
    try:
        res = httpx.request(method, url, headers=headers, timeout=TIMEOUT, **kwargs)
    except httpx.HTTPError as exc:
        raise SheetError("Google Sheets-এর সাথে সংযোগ করা যায়নি") from exc
    if res.status_code in (403, 404):
        raise SheetError(f"Sheet টি খোলা যায়নি — sheet-টি {info['client_email']} ঠিকানার সাথে share করুন")
    if res.status_code >= 400:
        try:
            message = res.json().get("error", {}).get("message", "")
        except ValueError:
            message = ""
        raise SheetError(f"Google Sheets ত্রুটি: {message or res.status_code}")
    return res.json() if res.content else {}


# ── reading ──────────────────────────────────────────────────────────────

_ID_RE = re.compile(r"/spreadsheets/d/([a-zA-Z0-9_-]{20,})")
_GID_RE = re.compile(r"[#&?]gid=(\d+)")
URL_RE = re.compile(r"https?://docs\.google\.com/spreadsheets/d/[a-zA-Z0-9_-]{20,}[^\s)>\]]*")


def parse_url(url: str) -> tuple[str, Optional[str]]:
    match = _ID_RE.search(url or "")
    if not match:
        raise SheetError("এটি Google Sheet-এর লিংক নয় (docs.google.com/spreadsheets/d/… হতে হবে)")
    gid = _GID_RE.search(url)
    return match.group(1), gid.group(1) if gid else None


def find_url(text: str) -> Optional[str]:
    match = URL_RE.search(text or "")
    return match.group(0) if match else None


def _rows_out(values: list[list[Any]], limit: int) -> dict:
    values = [[("" if v is None else str(v)).strip() for v in row] for row in values]
    while values and not any(values[-1]):
        values.pop()
    if not values:
        return {"columns": [], "rows": [], "total_rows": 0}
    header = values[0]
    width = max(len(r) for r in values)
    columns = [(header[i] if i < len(header) and header[i] else f"কলাম {i + 1}") for i in range(width)]
    body = [r + [""] * (width - len(r)) for r in values[1:] if any(r)]
    return {"columns": columns, "rows": body[:limit], "total_rows": len(body)}


def read_sheet(db: Session, url: str, limit: int = MAX_READ_ROWS) -> dict:
    """{title, sheet_title, columns, rows, total_rows, via}"""
    sheet_id, gid = parse_url(url)
    if _service_account(db) is not None:
        try:
            meta = _api(db, "GET", f"{SHEETS_API}/{sheet_id}", params={"fields": "properties.title,sheets.properties"})
            sheets = meta.get("sheets") or []
            chosen = next((s["properties"] for s in sheets if gid is not None and str(s["properties"].get("sheetId")) == gid), None)
            chosen = chosen or (sheets[0]["properties"] if sheets else {"title": "Sheet1"})
            rng = f"'{chosen['title']}'!A1:ZZ{limit + 1}"
            values = _api(db, "GET", f"{SHEETS_API}/{sheet_id}/values/{_r(rng)}").get("values") or []
            return {"title": meta.get("properties", {}).get("title", ""), "sheet_title": chosen["title"],
                    "url": f"https://docs.google.com/spreadsheets/d/{sheet_id}", "via": "api", **_rows_out(values, limit)}
        except SheetError:
            pass  # not shared with the service account → try the public link
    export = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export"
    try:
        res = httpx.get(export, params={"format": "csv", **({"gid": gid} if gid else {})}, timeout=TIMEOUT, follow_redirects=True)
    except httpx.HTTPError as exc:
        raise SheetError("Google Sheet পড়া যায়নি — সংযোগ সমস্যা") from exc
    content_type = res.headers.get("content-type", "")
    if res.status_code != 200 or "text/html" in content_type:
        hint = service_account_email(db)
        raise SheetError("Sheet টি পড়া যায়নি — sheet-টি 'Anyone with the link can view' করে শেয়ার করুন"
                         + (f" অথবা {hint} ঠিকানার সাথে share করুন" if hint else ""))
    text = res.content.decode("utf-8-sig", errors="replace")
    values = list(csv.reader(io.StringIO(text)))
    return {"title": "", "sheet_title": "", "url": f"https://docs.google.com/spreadsheets/d/{sheet_id}", "via": "link",
            **_rows_out(values, limit)}


# ── writing ──────────────────────────────────────────────────────────────


def _values(columns: list[Any], rows: list[list[Any]]) -> list[list[str]]:
    clean = lambda v: "" if v is None else str(v)[:5000]  # noqa: E731
    return [[clean(c) for c in columns]] + [[clean(v) for v in row] for row in rows[:MAX_WRITE_ROWS]]


def _style_header(db: Session, sheet_id: str, tab_id: int, width: int) -> None:
    _api(db, "POST", f"{SHEETS_API}/{sheet_id}:batchUpdate", json={"requests": [
        {"repeatCell": {
            "range": {"sheetId": tab_id, "startRowIndex": 0, "endRowIndex": 1},
            "cell": {"userEnteredFormat": {"textFormat": {"bold": True, "foregroundColor": {"red": 1, "green": 1, "blue": 1}},
                                           "backgroundColor": {"red": 0.145, "green": 0.33, "blue": 0.78}}},
            "fields": "userEnteredFormat(textFormat,backgroundColor)",
        }},
        {"updateSheetProperties": {"properties": {"sheetId": tab_id, "gridProperties": {"frozenRowCount": 1}},
                                   "fields": "gridProperties.frozenRowCount"}},
        {"autoResizeDimensions": {"dimensions": {"sheetId": tab_id, "dimension": "COLUMNS", "startIndex": 0, "endIndex": max(1, width)}}},
    ]})


def share(db: Session, sheet_id: str, email: str, role: str = "writer") -> bool:
    if not email:
        return False
    try:
        _api(db, "POST", f"{DRIVE_API}/{sheet_id}/permissions", params={"sendNotificationEmail": "false"},
             json={"role": role, "type": "user", "emailAddress": email})
        return True
    except SheetError:
        return False


def create_sheet(db: Session, title: str, columns: list[Any], rows: list[list[Any]], share_with: str = "") -> dict:
    """A new spreadsheet with this table (header styled, first row frozen),
    shared as editor with `share_with`. → {id, url, rows, shared}"""
    title = (title or "Quantum Foundation data").strip()[:150]
    created = _api(db, "POST", SHEETS_API, json={"properties": {"title": title},
                                                 "sheets": [{"properties": {"title": "Data"}}]})
    sheet_id = created["spreadsheetId"]
    tab_id = created["sheets"][0]["properties"]["sheetId"]
    values = _values(columns, rows)
    _api(db, "PUT", f"{SHEETS_API}/{sheet_id}/values/{_r("'Data'!A1")}", params={"valueInputOption": "RAW"}, json={"values": values})
    _style_header(db, sheet_id, tab_id, len(columns))
    shared = share(db, sheet_id, share_with)
    return {"id": sheet_id, "url": created.get("spreadsheetUrl") or f"https://docs.google.com/spreadsheets/d/{sheet_id}",
            "rows": len(values) - 1, "shared": shared, "title": title}


def update_sheet(db: Session, url: str, columns: list[Any], rows: list[list[Any]], mode: str = "replace",
                 tab_title: str = "") -> dict:
    """Edit an existing sheet: replace a tab's data, append rows below, or add
    the table as a new tab (mode = replace | append | new_tab)."""
    sheet_id, gid = parse_url(url)
    meta = _api(db, "GET", f"{SHEETS_API}/{sheet_id}", params={"fields": "sheets.properties"})
    tabs = [s["properties"] for s in meta.get("sheets") or []]
    if mode == "new_tab" or (tab_title and not any(t["title"] == tab_title for t in tabs)):
        name = (tab_title or f"Data {len(tabs) + 1}")[:90]
        added = _api(db, "POST", f"{SHEETS_API}/{sheet_id}:batchUpdate",
                     json={"requests": [{"addSheet": {"properties": {"title": name}}}]})
        tab = added["replies"][0]["addSheet"]["properties"]
        mode = "replace"
    else:
        tab = next((t for t in tabs if tab_title and t["title"] == tab_title), None) \
            or next((t for t in tabs if gid is not None and str(t.get("sheetId")) == gid), None) \
            or (tabs[0] if tabs else {"title": "Sheet1", "sheetId": 0})
    rng = f"'{tab['title']}'"
    if mode == "append":
        values = [[("" if v is None else str(v)[:5000]) for v in row] for row in rows[:MAX_WRITE_ROWS]]
        _api(db, "POST", f"{SHEETS_API}/{sheet_id}/values/{_r(rng + '!A1')}:append",
             params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"}, json={"values": values})
        written = len(values)
    else:
        _api(db, "POST", f"{SHEETS_API}/{sheet_id}/values/{_r(rng)}:clear", json={})
        values = _values(columns, rows)
        _api(db, "PUT", f"{SHEETS_API}/{sheet_id}/values/{_r(rng + '!A1')}", params={"valueInputOption": "RAW"}, json={"values": values})
        _style_header(db, sheet_id, tab["sheetId"], len(columns))
        written = len(values) - 1
    return {"id": sheet_id, "url": f"https://docs.google.com/spreadsheets/d/{sheet_id}", "tab": tab["title"], "rows": written}
