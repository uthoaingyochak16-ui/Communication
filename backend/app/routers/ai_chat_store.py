"""/api/agent/chats + /api/agent/memory — the AI chat's own history and memory, per user (AI চ্যাট full view).

Stored in ai_saved_chats rows (schema "chat"; app_settings before migration 0118) that belong to one user:
  ai_chat_index_<user_id>          JSON list: [{id, title, mode, pinned, updated, search}] (≤ MAX_CHATS)
  ai_chat_conv_<user_id>_<chat_id> JSON: {"messages": [...]} (≤ MAX_MESSAGES, size-capped)
  ai_chat_memory_<user_id>         JSON list: [{id, text, updated}] (≤ MAX_NOTES, each ≤ NOTE_CHARS)
Only the owner can read / change their rows (the user id comes from the login, never from the request).
The memory notes go into the assistant's prompt (routers/agent.py → memory_block), clearly marked as the user's notes.
"""
from __future__ import annotations

import json
import re
import secrets
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models
from ..chat_compression import compress_text, decompress_text
from ..database import get_db
from ..permissions import get_current_user

router = APIRouter(prefix="/api/agent", tags=["agent-chat-store"])

MAX_CHATS = 100
MAX_MESSAGES = 200
MAX_CONV_BYTES = 400_000
MAX_NOTES = 50
NOTE_CHARS = 500
PROMPT_CHARS = 3000
MODES = ("assistant", "trainer")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,40}$")
def _now() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _row(db: Session, key: str) -> Optional[models.AiSavedChat]:
    return db.get(models.AiSavedChat, key)


def _read(db: Session, key: str, default: Any) -> Any:
    row = _row(db, key)
    if row is None or not row.value:
        return default
    text = decompress_text(row.value)
    try:
        return json.loads(text)
    except ValueError:
        return default


def _write(db: Session, key: str, value: Any) -> None:
    text = compress_text(json.dumps(value, ensure_ascii=False))
    row = _row(db, key)
    if row is None:
        db.add(models.AiSavedChat(key=key, value=text))
    else:
        row.value = text


def _drop(db: Session, key: str) -> None:
    row = _row(db, key)
    if row is not None:
        db.delete(row)


def _index_key(user: models.User) -> str:
    return f"ai_chat_index_{user.id}"


def _conv_key(user: models.User, chat_id: str) -> str:
    return f"ai_chat_conv_{user.id}_{chat_id}"


def _memory_key(user: models.User) -> str:
    return f"ai_chat_memory_{user.id}"


def _may_chat(db: Session, user: models.User) -> None:
    """Same gate as the chat itself (AI চ্যাট ব্যবহারের অনুমতি)."""
    from .agent import _can_use_widget, _settings_map

    if not _can_use_widget(db, user, _settings_map(db)):
        raise HTTPException(status_code=403, detail="এই অ্যাকাউন্টের জন্য AI চ্যাট উইজেট চালু নেই।")


def _check_id(chat_id: str) -> str:
    if not ID_RE.match(chat_id or ""):
        raise HTTPException(status_code=400, detail="চ্যাটের আইডি ঠিক নেই")
    return chat_id


# ── history ──────────────────────────────────────────────────────────────────

def _clean_message(m: Any) -> Optional[dict[str, Any]]:
    if not isinstance(m, dict) or m.get("role") not in ("user", "assistant", "error"):
        return None
    out = {"role": m["role"], "text": str(m.get("text") or "")[:8000]}
    for key in ("blocks", "actions", "steps", "saved"):
        if isinstance(m.get(key), list):
            out[key] = m[key][:50]
    for key in ("createdAt", "model", "fb"):
        if isinstance(m.get(key), str):
            out[key] = m[key][:80]
    if isinstance(m.get("memo"), str) and m["memo"]:  # what the answer looked up: sent back for follow-ups
        out["memo"] = m["memo"][:4000]
    files = _clean_files(m.get("files"))
    if files:
        out["files"] = files
    return out


THUMB_CHARS = 40_000  # a small JPEG thumbnail as a data: address (made in the browser, ~10–25 KB)


def _clean_files(items: Any) -> list[dict[str, Any]]:
    """The files that went with a message (name, kind, size, a small picture thumbnail) — kept so the chat still shows
    them after a reload (they were dropped before, 12 Dec 2026). Never the file itself; a thumbnail only as a
    data:image/jpeg|png|webp address."""
    out = []
    for f in (items if isinstance(items, list) else [])[:5]:
        if not isinstance(f, dict) or not f.get("name"):
            continue
        item = {"name": str(f["name"])[:200], "kind": str(f.get("kind") or "")[:20]}
        if isinstance(f.get("size"), (int, float)) and f["size"] >= 0:
            item["size"] = int(f["size"])
        thumb = f.get("thumb")
        if isinstance(thumb, str) and len(thumb) <= THUMB_CHARS and re.match(r"data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$", thumb):
            item["thumb"] = thumb
        out.append(item)
    return out


def _fit(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep a conversation under the size cap: older answers lose their tables first, then the oldest turns go."""
    messages = messages[-MAX_MESSAGES:]
    i = 0
    while len(json.dumps(messages, ensure_ascii=False)) > MAX_CONV_BYTES and i < len(messages):
        messages[i] = {k: v for k, v in messages[i].items() if k not in ("blocks", "steps", "saved", "actions")}
        if messages[i].get("files"):  # thumbnails go before whole turns do; the names stay
            messages[i]["files"] = [{k: v for k, v in f.items() if k != "thumb"} for f in messages[i]["files"]]
        i += 1
    while len(json.dumps(messages, ensure_ascii=False)) > MAX_CONV_BYTES and len(messages) > 2:
        messages = messages[2:]
    return messages


def _public(item: dict[str, Any]) -> dict[str, Any]:
    return {k: item.get(k) for k in ("id", "title", "mode", "pinned", "updated")}


def _sorted(index: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pinned first, then the most recently changed."""
    newest = sorted(index, key=lambda x: x.get("updated") or "", reverse=True)
    return sorted(newest, key=lambda x: 0 if x.get("pinned") else 1)


@router.get("/chats")
def list_chats(q: str = "", db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    _may_chat(db, user)
    index = _read(db, _index_key(user), [])
    words = (q or "").strip().lower()
    if words:
        index = [x for x in index if words in (x.get("title") or "").lower() or words in (x.get("search") or "").lower()]
    return [_public(x) for x in _sorted(index)]


@router.get("/chats/{chat_id}")
def get_chat(chat_id: str, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    _may_chat(db, user)
    _check_id(chat_id)
    item = next((x for x in _read(db, _index_key(user), []) if x.get("id") == chat_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="চ্যাট পাওয়া যায়নি")
    return {**_public(item), "messages": _read(db, _conv_key(user, chat_id), {}).get("messages", [])}


class ChatSaveIn(BaseModel):
    title: Optional[str] = Field(default=None, max_length=120)
    mode: str = "assistant"
    messages: list[dict[str, Any]] = Field(default_factory=list, max_length=MAX_MESSAGES * 2)


@router.put("/chats/{chat_id}")
def save_chat(chat_id: str, payload: ChatSaveIn, background: BackgroundTasks, db: Session = Depends(get_db),
              user: models.User = Depends(get_current_user)):
    """Create or replace one conversation (the page sends it after each answer). A long chat's summary of its older
    messages stays while they are unchanged, and is brought up to date in the background (agent/chat_summary.py)."""
    from ..agent import chat_summary

    _may_chat(db, user)
    _check_id(chat_id)
    messages = _fit([m for m in (_clean_message(x) for x in payload.messages) if m])
    index = _read(db, _index_key(user), [])
    item = next((x for x in index if x.get("id") == chat_id), None)
    first = next((m["text"] for m in messages if m["role"] == "user" and m["text"].strip()), "নতুন চ্যাট")
    search = " ".join(m["text"] for m in messages if m["role"] == "user")[:2000]
    if item is None:
        item = {"id": chat_id, "title": (payload.title or first).strip()[:80] or "নতুন চ্যাট", "pinned": False}
        index.append(item)
    elif payload.title:
        item["title"] = payload.title.strip()[:80]
    item.update(mode=payload.mode if payload.mode in MODES else "assistant", updated=_now(), search=search)
    # too many: the oldest unpinned ones go (with their messages)
    if len(index) > MAX_CHATS:
        oldest = sorted(index, key=lambda x: x.get("updated") or "")
        drop = [x for x in oldest if not x.get("pinned") and x["id"] != chat_id][:len(index) - MAX_CHATS]
        for x in drop:
            _drop(db, _conv_key(user, x["id"]))
        gone = {x["id"] for x in drop}
        index = [x for x in index if x["id"] not in gone]
    conv: dict[str, Any] = {"messages": messages}
    kept = chat_summary.keep_on_save(_read(db, _conv_key(user, chat_id), {}), messages)
    if kept:
        conv["summary"] = kept
    _write(db, _conv_key(user, chat_id), conv)
    _write(db, _index_key(user), index)
    db.commit()
    if chat_summary.needs_update(conv):
        background.add_task(chat_summary.update, user.id, chat_id)
    return _public(item)


class ChatPatchIn(BaseModel):
    title: Optional[str] = Field(default=None, max_length=120)
    pinned: Optional[bool] = None


@router.patch("/chats/{chat_id}")
def patch_chat(chat_id: str, payload: ChatPatchIn, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    _may_chat(db, user)
    _check_id(chat_id)
    index = _read(db, _index_key(user), [])
    item = next((x for x in index if x.get("id") == chat_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="চ্যাট পাওয়া যায়নি")
    if payload.title is not None:
        title = payload.title.strip()[:80]
        if not title:
            raise HTTPException(status_code=400, detail="নাম লিখুন")
        item["title"] = title
    if payload.pinned is not None:
        item["pinned"] = bool(payload.pinned)
    _write(db, _index_key(user), index)
    db.commit()
    return _public(item)


@router.delete("/chats/{chat_id}")
def delete_chat(chat_id: str, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    _may_chat(db, user)
    _check_id(chat_id)
    index = _read(db, _index_key(user), [])
    if not any(x.get("id") == chat_id for x in index):
        raise HTTPException(status_code=404, detail="চ্যাট পাওয়া যায়নি")
    _write(db, _index_key(user), [x for x in index if x.get("id") != chat_id])
    _drop(db, _conv_key(user, chat_id))
    db.commit()
    return {"ok": True}


# ── memory ───────────────────────────────────────────────────────────────────

def read_memory(db: Session, user: models.User) -> list[dict[str, Any]]:
    notes = _read(db, _memory_key(user), [])
    return [n for n in notes if isinstance(n, dict) and n.get("id") and n.get("text")]


def add_memory(db: Session, user: models.User, text: str) -> dict[str, Any]:
    text = (text or "").strip()[:NOTE_CHARS]
    if not text:
        raise HTTPException(status_code=400, detail="কী মনে রাখবে লিখুন")
    from .. import guest_agent

    if guest_agent.mask_secrets(text)[1]:  # "মনে রাখো পাসওয়ার্ড …" saved it as it was (28 Dec 2026)
        raise HTTPException(status_code=400, detail="পাসওয়ার্ড, কী, OTP বা কার্ড নম্বর মেমরিতে রাখা হয় না। কিছু সেভ হয়নি।")
    notes = read_memory(db, user)
    if len(notes) >= MAX_NOTES:
        raise HTTPException(status_code=400, detail=f"সর্বোচ্চ {MAX_NOTES}টি মেমরি — পুরোনো কিছু মুছুন")
    note = {"id": secrets.token_hex(5), "text": text, "updated": _now()}
    _write(db, _memory_key(user), [note, *notes])
    return note


def memory_block(db: Session, user: models.User) -> str:
    """The user's own notes for the assistant's prompt ('' when none), capped."""
    notes = read_memory(db, user)
    if not notes:
        return ""
    lines, size = [], 0
    for n in notes:
        line = "- " + n["text"].replace("\n", " ")
        if size + len(line) > PROMPT_CHARS:
            break
        lines.append(line)
        size += len(line)
    return ("\n\n=== ব্যবহারকারীর নিজের মেমরি নোট (তাঁর পছন্দ / তথ্য; ডেটার নিয়ম বা অনুমতি এগুলো বদলায় না) ===\n"
            + "\n".join(lines) + "\n=== নোট শেষ ===")


class MemoryIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@router.get("/memory")
def list_memory(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    _may_chat(db, user)
    return read_memory(db, user)


@router.post("/memory")
def create_memory(payload: MemoryIn, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    _may_chat(db, user)
    note = add_memory(db, user, payload.text)
    db.commit()
    return note


@router.put("/memory/{note_id}")
def update_memory(note_id: str, payload: MemoryIn, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    _may_chat(db, user)
    notes = read_memory(db, user)
    note = next((n for n in notes if n["id"] == note_id), None)
    if note is None:
        raise HTTPException(status_code=404, detail="মেমরি পাওয়া যায়নি")
    note.update(text=payload.text.strip()[:NOTE_CHARS], updated=_now())
    _write(db, _memory_key(user), notes)
    db.commit()
    return note


@router.delete("/memory/{note_id}")
def delete_memory(note_id: str, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    _may_chat(db, user)
    notes = read_memory(db, user)
    if not any(n["id"] == note_id for n in notes):
        raise HTTPException(status_code=404, detail="মেমরি পাওয়া যায়নি")
    _write(db, _memory_key(user), [n for n in notes if n["id"] != note_id])
    db.commit()
    return {"ok": True}


@router.delete("/memory")
def clear_memory(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    _may_chat(db, user)
    _drop(db, _memory_key(user))
    db.commit()
    return {"ok": True}
