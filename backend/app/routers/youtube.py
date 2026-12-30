"""/api/social/youtube — YouTube in the Social Inbox (see app/youtube_inbox.py).

Connect / client keys: social.setup. Videos, comments, replies: social.comments. The OAuth callback carries no login
(Google sends the browser back): it is trusted only through the one-time `state` made by a social.setup user.
"""
from __future__ import annotations

from urllib.parse import quote, urlparse

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import models, youtube_inbox as yt
from ..database import get_db
from ..permissions import require_perm

router = APIRouter(prefix="/api/social/youtube", tags=["youtube"])
SETTINGS_PAGE = "/admin/settings?open=social"


def _fail(db: Session, exc: Exception) -> HTTPException:
    db.rollback()
    return HTTPException(status_code=400, detail=str(exc))


@router.get("")
def status(db: Session = Depends(get_db), _: models.User = Depends(require_perm("social.setup"))):
    return yt.status(db)


class ClientIn(BaseModel):
    client_id: str
    client_secret: str = ""


@router.put("/client")
def save_client(payload: ClientIn, db: Session = Depends(get_db), _: models.User = Depends(require_perm("social.setup"))):
    try:
        out = yt.save_client(db, payload.client_id, payload.client_secret)
    except yt.YouTubeError as exc:
        raise _fail(db, exc)
    db.commit()
    return out


class ConnectIn(BaseModel):
    origin: str  # the address the admin has the app open at (window.location.origin)


@router.post("/connect")
def connect(payload: ConnectIn, db: Session = Depends(get_db), me: models.User = Depends(require_perm("social.setup"))):
    try:
        out = yt.consent_url(db, me, payload.origin)
    except yt.YouTubeError as exc:
        raise _fail(db, exc)
    db.commit()
    return out


@router.get("/callback")
async def callback(state: str = "", code: str = "", error: str = Query(""), db: Session = Depends(get_db)):
    """Google sends the browser here. Back to the settings page either way, with a short result."""
    pending = (yt._json(db, yt.STATE, {}) or {}).get(state) or {}
    redirect = pending.get("redirect") or ""
    base = f"{urlparse(redirect).scheme}://{urlparse(redirect).netloc}" if redirect else ""
    if error or not code:
        note = "Google-এ অনুমতি দেওয়া হয়নি" if error else "Google কোনো কোড পাঠায়নি"
        return RedirectResponse(f"{base}{SETTINGS_PAGE}&youtube=fail&note={quote(note)}", status_code=302)
    try:
        await yt.finish(db, state, code)
    except yt.YouTubeError as exc:
        db.commit()  # the used state stays used
        return RedirectResponse(f"{base}{SETTINGS_PAGE}&youtube=fail&note={quote(str(exc)[:200])}", status_code=302)
    db.commit()
    return RedirectResponse(f"{base}{SETTINGS_PAGE}&youtube=ok", status_code=302)


@router.delete("")
def disconnect(channel: str = "", db: Session = Depends(get_db), _: models.User = Depends(require_perm("social.setup"))):
    """`channel` = remove that one channel; none = every channel."""
    try:
        out = yt.disconnect(db, channel)
    except yt.YouTubeError as exc:
        raise _fail(db, exc)
    db.commit()
    return out


@router.get("/channels")
def channels(db: Session = Depends(get_db), _: models.User = Depends(require_perm("social.comments"))):
    """The connected channels (for the posts list's filter); no keys."""
    return {"channels": yt.status(db)["channels"]}


@router.get("/videos")
async def videos(page: str = "", channel: str = "", db: Session = Depends(get_db), _: models.User = Depends(require_perm("social.comments"))):
    try:
        return await yt.videos(db, page, channel)
    except yt.YouTubeError as exc:
        raise _fail(db, exc)


@router.get("/comments")
async def comments(video: str = "", page: str = "", channel: str = "", db: Session = Depends(get_db),
                   _: models.User = Depends(require_perm("social.comments"))):
    try:
        return await yt.comments(db, video, page, channel)
    except yt.YouTubeError as exc:
        raise _fail(db, exc)


class ReplyIn(BaseModel):
    text: str
    channel: str = ""  # the channel the comment is on ("" = the first)


@router.post("/comments/{thread_id}/reply")
async def reply(thread_id: str, payload: ReplyIn, db: Session = Depends(get_db),
                me: models.User = Depends(require_perm("social.comments"))):
    try:
        out = await yt.reply(db, me, thread_id, payload.text, payload.channel)
    except yt.YouTubeError as exc:
        raise _fail(db, exc)
    db.commit()
    return out
