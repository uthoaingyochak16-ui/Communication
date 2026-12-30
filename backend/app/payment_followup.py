"""Unpaid registrations of paid programs (scheduled job, every 10 minutes).

A payment whose success page / IPN never reached us is asked for at SSLCommerz again, so a guest who paid is never left
"pending". A registration nobody paid for within SEAT_HOURS gives its seat back (status "expired"): the row stays, and
paying or sending the form again makes it active.
"""
import logging
from datetime import timedelta

from . import counters, job_lock, models
from .models import bd_now

logger = logging.getLogger(__name__)

LOOK_BACK = timedelta(days=2)
SEAT_HOURS = 2
OFTEN = timedelta(hours=3)  # a new payment is asked for on every run, an older one once an hour
LIMIT = 100  # shortcut: payments asked per run, raise it when more than 100 people an hour leave without paying


def _due(db, now):
    P, R = models.Payment, models.Registration
    recent = P.created_at >= now - OFTEN
    return (db.query(P).join(R, R.id == P.registration_id)
            .filter(R.complete.is_(False), R.device_review_pending.is_(False), P.status != "success",
                    P.created_at >= now - LOOK_BACK, recent | (P.updated_at < now - timedelta(hours=1)))
            .order_by(P.updated_at).limit(LIMIT).all())


def _free_seat(db, registration_id: int, project_id: str, now) -> bool:
    R = models.Registration
    freed = (db.query(R).filter(R.id == registration_id, R.complete.is_(False), R.status == "active",
                                R.created_at < now - timedelta(hours=SEAT_HOURS))
             .update({R.status: "expired"}, synchronize_session=False))
    if freed:
        counters.release_seat(db, project_id)
    db.commit()
    return bool(freed)


def run(db) -> dict[str, int]:
    from .routers import public

    now, out, answers = bd_now(), {"paid": 0, "freed": 0}, {}
    for payment in _due(db, now):
        key = (payment.registration_id, payment.project_id)
        try:
            paid = public._reconcile_payment(db, payment)
            if payment.status != "success":
                payment.updated_at = now  # asked now: the next one in line comes first
            db.commit()
        except Exception:  # noqa: BLE001 - one payment's trouble must not stop the others
            db.rollback()
            logger.exception("payment re-check failed")
            paid = None
        out["paid"] += paid is True
        answers.setdefault(key, []).append(paid)
    for (registration_id, project_id), paid in answers.items():
        if all(p is False for p in paid):  # SSLCommerz answered for every one: nothing was paid
            out["freed"] += _free_seat(db, registration_id, project_id, now)
    return out


@job_lock.single(job_lock.PAYMENT_FOLLOWUP)
def run_job() -> None:
    from .database import SessionLocal

    with SessionLocal() as db:
        out = run(db)
    if any(out.values()):
        logger.info("payment follow-up: %s", out)
