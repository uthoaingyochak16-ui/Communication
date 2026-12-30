"""Voice messages a guest sends in the Social Inbox: the AI model LISTENS, writes them down, and the agent answers.

Before, a voice message arrived as "[audio]" and the agent skipped it. Now (social_bot.process_inbound):
  1. the voice file (saved in /uploads by social_bot.save_inbound_files) goes to a key that can hear (ai_audio:
     Gemini or OpenAI-compatible — Anthropic cannot);
  2. what was said is kept on the attachment (`transcript`, shown under the player in the inbox) — a second run of
     the same message (the overdue reply) reads it from there and never pays twice;
  3. those words ARE the guest's message: name / place / phone extraction, knowledge, rules — as for typed text.
Without a key that hears, with the access board's "ভয়েস শোনা" off, or when nothing could be understood, the guest
gets an honest reply and staff are asked to listen.
"""
from __future__ import annotations

import logging
import os
from typing import Optional

from sqlalchemy.orm import Session

from . import ai_audio, cpu_meter, models
from .config import settings

logger = logging.getLogger(__name__)

VOICE_TYPES = {"audio"}
MAX_VOICES = 2

NO_MODEL_REPLY = ("ভয়েস মেসেজটি পেয়েছি, ধন্যবাদ। আমাদের দায়িত্বশীল ব্যক্তি শুনে আপনাকে জানাবেন। "
                  "তাড়াতাড়ি উত্তর পেতে লিখে জানাতে পারেন।")
UNHEARD_REPLY = ("ভয়েস মেসেজটি পেয়েছি, কিন্তু ঠিকমতো বুঝতে পারছি না। কী জানতে চান লিখে জানালে সাহায্য করতে পারব; "
                 "আমাদের দায়িত্বশীল ব্যক্তিও মেসেজটি শুনবেন।")


def any_voice(message: Optional[models.SocialMessage]) -> int:
    if message is None:
        return 0
    return sum(1 for a in (message.attachments or []) if isinstance(a, dict) and a.get("type") in VOICE_TYPES)


@cpu_meter.tracked("ai", "voice_message")
async def transcribe_message(db: Session, message: models.SocialMessage) -> str:
    """What the guest said in the voice message(s) of this message ("" = not understood). Each voice's words are kept
    on its attachment (`transcript`). Raises ai_audio.NoHearing when no key can take audio."""
    items = [dict(a) if isinstance(a, dict) else a for a in (message.attachments or [])]
    said: list[str] = []
    changed = False
    done = 0
    for item in items:
        if not isinstance(item, dict) or item.get("type") not in VOICE_TYPES or done >= MAX_VOICES:
            continue
        done += 1
        if item.get("transcript"):
            said.append(str(item["transcript"]))
            continue
        url = str(item.get("url") or "")
        if not url.startswith("/uploads/"):
            continue
        path = os.path.join(settings.upload_dir, os.path.basename(url))
        try:
            with open(path, "rb") as fh:
                data = fh.read(ai_audio.MAX_SOURCE_BYTES)
        except OSError:
            continue
        try:
            text = await ai_audio.transcribe(db, data, ai_audio.mime_of(path, item.get("mime") or ""), "guest")
        except ValueError:  # too long for one call
            text = ""
        if text:
            item["transcript"] = text
            changed = True
            said.append(text)
    if changed:
        message.attachments = items  # a new list: SQLAlchemy sees the JSON change
        db.flush()
    return "\n".join(said).strip()


def staff_note(contact: models.SocialContact, why: str) -> None:
    from . import handoff_text

    handoff_text.mark(contact, kind="other", text=f"অতিথি ভয়েস মেসেজ পাঠিয়েছেন — {why}", reason="guest sent a voice message")
