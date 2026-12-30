"""Settings → ডেটা কমপ্রেশন (Super Admin): chat text is always stored compressed (chat_compression);
old chat / inbox files and (opt-in) big photos are compressed by upload_compression."""
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import chat_compact, models, upload_compression
from ..chat_compression import COMPRESSED_PREFIX
from ..database import get_db
from ..permissions import require_super_admin

router = APIRouter(prefix="/api/admin/data-compression", tags=["data-compression"],
                   dependencies=[Depends(require_super_admin)])

_TEXT_TABLES = (
    ("অভ্যন্তরীণ চ্যাট", models.ChatMessage, models.ChatMessage.body),
    ("গ্রুপ চ্যাট", models.GroupMessage, models.GroupMessage.body),
    ("নোটিশ", models.BroadcastMessage, models.BroadcastMessage.body),
    ("সোশ্যাল ইনবক্স", models.SocialMessage, models.SocialMessage.body),
)


class CompressionSettings(BaseModel):
    files_enabled: Optional[bool] = None
    files_after_days: Optional[int] = None
    images_enabled: Optional[bool] = None
    images_after_days: Optional[int] = None
    image_max_side: Optional[int] = None
    image_quality: Optional[int] = None
    compact_enabled: Optional[bool] = None
    compact_after_days: Optional[int] = None
    compact_keep_last: Optional[int] = None


def _text_stats(db: Session) -> list[dict]:
    from sqlalchemy import literal_column

    out = []
    for label, model, column in _TEXT_TABLES:
        raw = literal_column(f'"{model.__tablename__}"."{column.key}"')  # the stored text, not the decoded one
        total = db.query(func.count(model.id)).scalar() or 0
        packed = db.query(func.count(model.id)).filter(raw.like(f"{COMPRESSED_PREFIX}%")).scalar() or 0
        out.append({"label": label, "messages": int(total), "compressed": int(packed)})
    return out


@router.get("")
def get_status(db: Session = Depends(get_db)):
    return {**upload_compression.status(db), "text": _text_stats(db), "compact": chat_compact.status(db)}


@router.put("")
def update_settings(payload: CompressionSettings, db: Session = Depends(get_db)):
    changes = {k: v for k, v in payload.model_dump().items() if v is not None}
    compact = {k.removeprefix("compact_"): changes.pop(k) for k in list(changes) if k.startswith("compact_")}
    if compact:
        chat_compact.save_settings(db, **compact)
    if changes:
        upload_compression.save_settings(db, **changes)
    return get_status(db)


@router.post("/run")
def run_now(db: Session = Depends(get_db)):
    result = upload_compression.run(db)
    return {"result": result, **get_status(db)}


@router.post("/restore")
def restore(db: Session = Depends(get_db)):
    result = upload_compression.restore_all(db)
    return {"result": result, **get_status(db)}
