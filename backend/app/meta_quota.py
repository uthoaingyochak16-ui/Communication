"""Meta's hourly call limit for the whole app (bug 29 Dec 2026: 100 % used, because comments were read every 20 s).

Meta sends the share used with every answer (`X-App-Usage`). From STOP_AT % the background reading waits, so what is
left goes to the replies guests are waiting for. Sending is never held back here."""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime

import httpx
from sqlalchemy.orm import Session

from . import models
from .models import bd_now

logger = logging.getLogger(__name__)

STOP_AT = 75
PAUSE = 15 * 60
LIMIT_CODES = {4, 17, 32, 613}  # app / user / Page limit reached, calls too fast
# shortcut: each server worker keeps its own pause (it learns it from its first call), share it if workers grow past a few
_paused_until = 0.0


def paused() -> bool:
    return time.monotonic() < _paused_until


async def note(response: httpx.Response) -> None:
    """httpx response hook: remembers when the app is near, or over, Meta's limit."""
    global _paused_until
    try:
        usage = json.loads(response.headers.get("x-app-usage") or "{}")
        used = max((float(v) for v in usage.values()), default=0.0)
        if response.status_code >= 400:
            await response.aread()
            if ((response.json() or {}).get("error") or {}).get("code") in LIMIT_CODES:
                used = max(used, 100.0)
    except (ValueError, TypeError, AttributeError):
        return  # not Meta's usual answer: nothing to learn from it
    if used >= STOP_AT:
        if not paused():
            logger.warning("Meta call limit %.0f%% used: background reading waits %s minutes", used, PAUSE // 60)
        _paused_until = time.monotonic() + PAUSE


def due(db: Session, job: str, minutes: float) -> bool:
    """Whether a background job may read from Meta now: not paused, and no server worker did it in the last
    `minutes`. Call it inside the job's lock; it notes the run."""
    if paused():
        return False
    key, now = f"meta_job_at:{job}", bd_now()
    row = db.query(models.AppSetting).filter(models.AppSetting.key == key).first()
    try:
        # half a minute of slack: the scheduler's own ticks are not exact
        if row is not None and 0 <= (now - datetime.fromisoformat(row.value)).total_seconds() < minutes * 60 - 30:
            return False
    except (TypeError, ValueError):
        pass
    if row is None:
        db.add(models.AppSetting(key=key, label="Meta background job", category="internal", is_secret=False, value=now.isoformat()))
    else:
        row.value = now.isoformat()
    db.commit()
    return True
