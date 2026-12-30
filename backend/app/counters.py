"""O(1) per-event registration counters (see Project.registration_total)."""
from __future__ import annotations

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from . import models

P = models.Project


# registrations that hold no seat: cancelled in chat, or never paid (payment_followup.py)
SEAT_FREE = ("cancelled", "expired")


def take_seat(db: Session, project_id: str) -> bool:
    """Atomically +1 unless the event is full. False = no seat left.
    One UPDATE … WHERE total < max, so two visitors can never both take the
    last seat."""
    updated = (
        db.query(P)
        .filter(
            P.id == project_id,
            or_(P.max_registrations.is_(None), P.max_registrations <= 0,
                func.coalesce(P.registration_total, 0) < P.max_registrations),
        )
        .update({P.registration_total: func.coalesce(P.registration_total, 0) + 1}, synchronize_session=False)
    )
    return bool(updated)


def release_seat(db: Session, project_id: str, n: int = 1) -> None:
    db.query(P).filter(P.id == project_id).update(
        {P.registration_total: func.greatest(func.coalesce(P.registration_total, 0) - n, 0)
         if db.get_bind().dialect.name == "postgresql" else func.max(func.coalesce(P.registration_total, 0) - n, 0)},
        synchronize_session=False,
    )


def give_back(db: Session, registration) -> None:
    """The registration is being deleted: its seat is free again, unless it was given back already."""
    if registration.status not in SEAT_FREE:
        release_seat(db, registration.project_id)


def totals(db: Session, ids: list[str] | None = None) -> dict[str, int]:
    q = db.query(P.id, P.registration_total)
    if ids is not None:
        if not ids:
            return {}
        q = q.filter(P.id.in_(ids))
    return {pid: int(n or 0) for pid, n in q.all()}


def recount_all(db: Session) -> None:
    """Rebuild every counter from the table (migration / dev init / repair)."""
    sub = (
        db.query(func.count(models.Registration.id))
        .filter(models.Registration.project_id == P.id, models.Registration.status.notin_(SEAT_FREE))
        .correlate(P)
        .scalar_subquery()
    )
    db.query(P).update({P.registration_total: sub}, synchronize_session=False)
    db.commit()
