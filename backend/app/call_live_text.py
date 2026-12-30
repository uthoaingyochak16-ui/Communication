"""Live text of a browser call, on the call card, while people talk (user, 29 Dec 2026).

Browser (utils/liveText.js) → /api/ws/call-live: binary frames, first byte who speaks (0 staff, 1 guest), the rest
100 ms of 16 kHz mono PCM16. Each voice has its own Gemini Live transcription session, so nobody has to guess who
spoke. Back: {"who", "text", "final"} — a not-final text replaces the one before it. The AI key never reaches the page.

The feature is on (Super Admin can turn it off, call settings), but every call starts WITHOUT it: only when the person
presses the button on the call card do the voices go to Google (user, 30 Dec 2026). Nothing is saved here.
Docs: https://ai.google.dev/gemini-api/docs/live-transcribe (one session = at most 10 minutes → a new one before that).
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import quote, urlsplit

from fastapi import WebSocket
from sqlalchemy.orm import Session
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, WebSocketException

from . import ai_audio, ai_usage, cpu_meter, models

logger = logging.getLogger(__name__)

SETTING_KEY = "call_live_text_enabled"
HOST = "generativelanguage.googleapis.com"
URL = f"wss://{HOST}/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
MODEL = "gemini-transcribe-live-1"
SETUP = {"setup": {"model": f"models/{MODEL}", "generationConfig": {"responseModalities": ["TEXT"]},
                   "inputAudioTranscription": {"languageCodes": ["bn-BD"]}}}
WHO = ("staff", "guest")
SESSION_SECONDS = 540
IDLE_SECONDS = 60    # no sound sent (call on hold): the session is closed, the next sound opens a new one
FLUSH_SECONDS = 3    # the last words after the sound stopped
MAX_WAITING = 150    # 15 s of sound while a session opens; older sound is dropped
MAX_FRAME = 32_000
BYTES_PER_SECOND, TOKENS_PER_SECOND = 32_000, 25
FAILED = "লাইভ লেখা বন্ধ হয়ে গেছে (AI সংযোগ পাওয়া যায়নি) — কল ঠিক আছে"

Say = Callable[[str, bool], Awaitable[None]]


def enabled(db: Session) -> bool:
    value = db.query(models.AppSetting.value).filter(models.AppSetting.key == SETTING_KEY).scalar()
    return str(value or "true").lower() == "true"


def set_enabled(db: Session, on: bool) -> None:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    if row is None:
        row = models.AppSetting(key=SETTING_KEY, label="Live text of calls", category="calls", is_secret=False)
        db.add(row)
    row.value = "true" if on else "false"


def config_for(db: Session) -> Optional[dict[str, Any]]:
    """The first Gemini key (main, then backups). A key of another Gemini-like address is never sent to Google."""
    return next((c for c in ai_audio.hearing_configs(db)
                 if c.get("provider") == "gemini" and urlsplit(str(c.get("endpoint") or "")).hostname == HOST), None)


def ready(db: Session) -> bool:
    return enabled(db) and config_for(db) is not None


def open_call(token: str, record_id: int) -> Optional[tuple[str, dict[str, Any]]]:
    """(user id, AI key config) when this person may have the text of this call: their own, still running."""
    from .auth import get_user_from_token, is_reviewer
    from .database import SessionLocal

    with SessionLocal() as db:
        user = get_user_from_token(token, db)
        row = db.get(models.CallRecord, record_id)
        if is_reviewer(user) or row is None or row.user_id != user.id or row.ended_at is not None or not enabled(db):
            return None
        config = config_for(db)
        return (str(user.id), config) if config else None


def _put(audio: asyncio.Queue, item: Optional[bytes]) -> None:
    if audio.full():
        audio.get_nowait()
    audio.put_nowait(item)


async def _listen(ws: Any, say: Say, leaving: asyncio.Event) -> None:
    async for raw in ws:
        message = json.loads(raw)
        if "goAway" in message:
            leaving.set()
        content = message.get("serverContent") or {}
        for field, final in (("interimInputTranscription", False), ("inputTranscription", True)):
            text = str((content.get(field) or {}).get("text") or "").strip()
            if text:
                await say(text, final)


async def _session(config: dict[str, Any], user_id: str, audio: asyncio.Queue, chunk: bytes, say: Say) -> None:
    """One provider session: until the call ends (None in the queue, left there), it is quiet, or the time is up."""
    sent = 0
    leaving = asyncio.Event()
    listener: Optional[asyncio.Task] = None
    try:
        async with connect(f"{URL}?key={quote(config['api_key'], safe='')}", open_timeout=10) as ws:
            await ws.send(json.dumps(SETUP))
            async with asyncio.timeout(10):
                while "setupComplete" not in json.loads(await ws.recv()):
                    pass
            listener = asyncio.create_task(_listen(ws, say, leaving))
            until = time.monotonic() + SESSION_SECONDS
            while True:
                await ws.send(json.dumps({"realtimeInput": {"audio": {
                    "data": base64.b64encode(chunk).decode("ascii"), "mimeType": "audio/pcm;rate=16000"}}}))
                sent += len(chunk)
                if leaving.is_set() or listener.done() or time.monotonic() > until:
                    break
                try:
                    chunk = await asyncio.wait_for(audio.get(), IDLE_SECONDS)
                except asyncio.TimeoutError:
                    break
                if chunk is None:
                    _put(audio, None)
                    break
            if not listener.done():
                await ws.send(json.dumps({"realtimeInput": {"audioStreamEnd": True}}))
                await asyncio.wait([listener], timeout=FLUSH_SECONDS)
            if listener.done():
                listener.result()  # closed with an error: counts as a failure
    finally:
        if listener is not None:
            listener.cancel()
            await asyncio.gather(listener, return_exceptions=True)
        if sent:
            # the docs do not say if Live usage numbers are per message or running totals: sound is counted by its length
            ai_usage.begin()
            ai_usage.set_user(user_id)
            with cpu_meter.track("ai", "call_live_text"):
                ai_usage.record({**config, "model": MODEL}, {"input": sent * TOKENS_PER_SECOND // BYTES_PER_SECOND})


async def _voice(config: dict[str, Any], user_id: str, audio: asyncio.Queue, say: Say) -> None:
    """One person's voice for the whole call. Returns early only when the provider keeps failing."""
    fails = 0
    while (chunk := await audio.get()) is not None:
        started = time.monotonic()
        try:
            await _session(config, user_id, audio, chunk, say)
        except (OSError, WebSocketException, asyncio.TimeoutError, ValueError) as exc:
            # the type and close code only: the address holds the key
            code = exc.rcvd.code if isinstance(exc, ConnectionClosed) and exc.rcvd else ""
            logger.warning("live call text failed: %s %s", type(exc).__name__, code)
            fails = 1 if time.monotonic() - started > 60 else fails + 1
            if fails >= 3:
                return
            await asyncio.sleep(fails)


async def run(websocket: WebSocket, token: str, record_id: int) -> None:
    await websocket.accept()
    try:
        allowed = await asyncio.to_thread(open_call, token, record_id)
    except Exception:  # noqa: BLE001 - a bad / expired token
        allowed = None
    if allowed is None:
        await websocket.close(code=4403, reason="Not allowed")
        return
    user_id, config = allowed
    voices = [asyncio.Queue(MAX_WAITING) for _ in WHO]

    def sayer(who: str) -> Say:
        async def say(text: str, final: bool) -> None:
            await websocket.send_json({"who": who, "text": text, "final": final})
        return say

    async def read() -> bool:
        """True = the page said the call ended, False = it went away."""
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return False
            data = message.get("bytes")
            if data is None:
                return True
            if data and data[0] < len(WHO) and 3 <= len(data) <= MAX_FRAME and len(data) % 2:
                _put(voices[data[0]], data[1:])

    reader = asyncio.create_task(read())
    workers = [asyncio.create_task(_voice(config, user_id, q, sayer(who))) for who, q in zip(WHO, voices)]
    try:
        await asyncio.wait([reader, *workers], return_when=asyncio.FIRST_COMPLETED)
        if not reader.done():
            await websocket.send_json({"error": FAILED})
        elif not reader.exception() and reader.result():
            for q in voices:
                _put(q, None)
            await asyncio.wait(workers, timeout=FLUSH_SECONDS + 5)
        await websocket.close()
    except RuntimeError:
        pass  # the page is already gone
    finally:
        for task in (reader, *workers):
            task.cancel()
        await asyncio.gather(reader, *workers, return_exceptions=True)
