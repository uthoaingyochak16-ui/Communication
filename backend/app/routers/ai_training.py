"""ট্রেন ডেটা (AI এজেন্ট → AI-কে শেখানো → ট্রেন ডেটা): what the AI was taught, as one file, from one app to another
(ai_data.py). Super Admin only.

GET  /api/knowledge/training                  how much there is here, and the last upload
GET  /api/knowledge/training/export           the file
POST /api/knowledge/training/import/preview   upload a file; answers what would change, changes nothing
POST /api/knowledge/training/import/commit    replace this app's AI data with that file (in the background)
GET  /api/knowledge/training/before/download  the AI data that was here before the last upload
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import threading
import uuid

import sqlalchemy as sa
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from .. import ai_data, models
from ..config import settings
from ..database import SessionLocal, engine, get_db
from ..permissions import require_super_admin

router = APIRouter(prefix="/api/knowledge/training", tags=["knowledge"])
logger = logging.getLogger(__name__)
STATE_KEY = "ai_training_upload"
MAX_BYTES = 30 * 1024 * 1024  # below the web server's 32 MB
STUCK_AFTER = dt.timedelta(minutes=20)  # the app was restarted in the middle: the database undid the upload


def _folder() -> str:
    # private (never served by address), kept over an app update, shared by all server workers
    path = os.path.join(settings.call_recordings_dir, "ai_data")
    os.makedirs(path, exist_ok=True)
    return path


def _state(db: Session) -> dict:
    row = db.query(models.AppSetting).filter_by(key=STATE_KEY).first()
    state = json.loads(row.value) if row and row.value else {}
    if state.get("status") == "running" and models.bd_now().replace(tzinfo=None) - dt.datetime.fromisoformat(state["at"]) > STUCK_AFTER:
        state["status"] = "failed"
    return state


def _save(db: Session, state: dict) -> None:
    row = db.query(models.AppSetting).filter_by(key=STATE_KEY).first()
    if row is None:
        row = models.AppSetting(key=STATE_KEY, label="AI training upload", category="internal", is_secret=False)
        db.add(row)
    row.value = json.dumps(state, ensure_ascii=False)
    db.commit()


@router.get("")
def overview(db: Session = Depends(get_db), _me: models.User = Depends(require_super_admin)):
    state = _state(db)
    counts = {t.name: db.execute(sa.select(sa.func.count()).select_from(t)).scalar() for t in ai_data.TABLES}
    return {"counts": counts, "last": {k: v for k, v in state.items() if k != "before"},
            "has_before": bool(state.get("before")) and os.path.exists(os.path.join(_folder(), state["before"]))}


@router.get("/export")
def download(_me: models.User = Depends(require_super_admin)):
    path = os.path.join(_folder(), f"export-{uuid.uuid4().hex}.gz")
    with engine.connect() as conn:
        ai_data.export(conn, path, slim=True)
    return FileResponse(path, media_type="application/gzip", filename=f"ai-train-data-{models.bd_now():%Y%m%d-%H%M}.gz",
                        background=BackgroundTask(os.remove, path))


@router.get("/before/download")
def download_before(db: Session = Depends(get_db), _me: models.User = Depends(require_super_admin)):
    name = _state(db).get("before")
    path = os.path.join(_folder(), name or "")
    if not name or not os.path.exists(path):
        raise HTTPException(status_code=404, detail="আগের ডেটার কোনো ফাইল নেই")
    return FileResponse(path, media_type="application/gzip", filename=name)


@router.post("/import/preview")
def preview(file: UploadFile = File(...), _me: models.User = Depends(require_super_admin)):
    body = file.file.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="ফাইলটি ৩০ MB-র বেশি")
    token = uuid.uuid4().hex
    folder = _folder()
    for name in os.listdir(folder):  # a file someone uploaded but never confirmed
        if name.startswith("upload-"):
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass
    path = os.path.join(folder, f"upload-{token}.gz")
    with open(path, "wb") as fh:
        fh.write(body)
    try:
        head, data = ai_data.read(path)
        made_at = str(head["made_at"])
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - whatever is wrong with the file, the answer is the same
        os.remove(path)
        raise HTTPException(status_code=400, detail="এটি ট্রেন ডেটার ফাইল নয়, অথবা ফাইলটি অসম্পূর্ণ। আবার ডাউনলোড করে দিন।") from exc
    with engine.connect() as conn:
        try:
            ai_data.check_revision(conn, head)
        except SystemExit as exc:
            os.remove(path)
            raise HTTPException(status_code=400, detail="ফাইলটি অ্যাপের আরও নতুন ভার্সনের। আগে এই server-এর অ্যাপ আপডেট করুন।") from exc
        return {"token": token, "made_at": made_at, "counts": ai_data.compare(conn, data)}


class CommitIn(BaseModel):
    token: str


@router.post("/import/commit")
def commit(payload: CommitIn, db: Session = Depends(get_db), me: models.User = Depends(require_super_admin)):
    if not re.fullmatch(r"[0-9a-f]{32}", payload.token):
        raise HTTPException(status_code=400, detail="ফাইলটি আবার দিন")
    if _state(db).get("status") == "running":
        raise HTTPException(status_code=409, detail="একটি আপলোড এখনো বসছে, একটু অপেক্ষা করুন")
    path = os.path.join(_folder(), f"running-{payload.token}.gz")
    try:
        os.rename(os.path.join(_folder(), f"upload-{payload.token}.gz"), path)  # only one click gets the file
    except OSError as exc:
        raise HTTPException(status_code=409, detail="ফাইলটি আর নেই। আবার আপলোড করুন।") from exc
    now = models.bd_now().replace(tzinfo=None)
    old_before = _state(db).get("before")
    state = {"status": "running", "at": now.isoformat(), "by": me.name, "before": old_before}
    _save(db, state)
    # in the background: a big import takes longer than the web server waits for an answer (75 s)
    threading.Thread(target=_run, args=(path, state), daemon=True).start()
    return {"status": "running"}


def _run(path: str, state: dict) -> None:
    before = f"ai-data-before-{models.bd_now():%Y%m%d-%H%M%S}.gz"
    try:
        head, data = ai_data.read(path)
        ai_data.replace(head, data, os.path.join(_folder(), before))
        state = {**state, "status": "done", "before": before, "file_made_at": head["made_at"]}
    except (Exception, SystemExit):  # noqa: BLE001 - all or nothing: the old data is still there
        logger.exception("AI training upload failed")
        state = {**state, "status": "failed"}
    finally:
        os.remove(path)
    with SessionLocal() as db:
        _save(db, state)
