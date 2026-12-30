"""দৈনিক পরিবর্তন (রিপোর্ট → দৈনিক পরিবর্তন, /admin/activity): the day's summary, its change list, software versions.

Everyone with the Reports page (reports.view) — each sees only their own scope (app/activity_journal.py):
Super Admin everything + the foundation's numbers; a group admin their group(s) + global; others their own changes.
The keep time of the main list (before rows move to the archive) is Super Admin only.
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import activity_journal as aj, models
from ..database import get_db
from ..permissions import require_perm, require_super_admin

router = APIRouter(prefix="/api/activity", tags=["activity"])


def _day(value: Optional[str]) -> str:
    try:
        return aj.parse_day(value)
    except ValueError:
        raise HTTPException(status_code=400, detail="তারিখ এভাবে দিন: YYYY-MM-DD")


@router.get("/digest")
def get_digest(date: Optional[str] = None, db: Session = Depends(get_db),
               me: models.User = Depends(require_perm("reports.view"))):
    return aj.view(db, me, _day(date))


@router.get("/days")
def get_days(limit: int = Query(30, ge=1, le=120), db: Session = Depends(get_db),
             me: models.User = Depends(require_perm("reports.view"))):
    return {"days": aj.days_list(db, me, limit), "scope": aj.scope_of(db, me)["kind"]}


@router.get("/events")
def get_events(date: Optional[str] = None, kind: str = "", offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200),
               db: Session = Depends(get_db), me: models.User = Depends(require_perm("reports.view"))):
    return aj.events_list(db, me, _day(date), kind.strip()[:30], offset, limit)


@router.get("/releases")
def get_releases(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db),
                 me: models.User = Depends(require_perm("reports.view"))):
    rows = (db.query(models.AppRelease).filter(models.AppRelease.environment == "production")  # host changes only; test / dev runs are hidden
            .order_by(models.AppRelease.at.desc(), models.AppRelease.id.desc()).limit(limit))
    return {"results": [{"id": r.id, "at": r.at.isoformat(), "version": r.fingerprint[:10], "migration": r.migration,
                         **{k: (r.changed or {}).get(k) or [] for k in ("added", "changed", "removed")},
                         "first": bool((r.changed or {}).get("first"))} for r in rows]}


class KeepIn(BaseModel):
    keep_days: int


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), me: models.User = Depends(require_perm("reports.view"))):
    archived = db.query(models.ActivityEventArchive.id).count()
    return {"keep_days": aj.keep_days(db), "min": aj.KEEP_MIN, "max": aj.KEEP_MAX, "archived": archived,
            "can_change": bool(me.is_super_admin)}


@router.put("/settings")
def put_settings(payload: KeepIn, db: Session = Depends(get_db), me: models.User = Depends(require_super_admin)):
    try:
        days = aj.save_keep_days(db, payload.keep_days)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"keep_days": days}
