"""Recipient sources for the `fetch_data` step — the ONLY data an agent workflow
can pull. Each source is a named, permission-checked, keyset-batched query; a
workflow can never pass SQL, filters or URLs.

A source yields dicts: {customer_id, address, name, merge: {...placeholders}}.
"""
from __future__ import annotations

import re
from typing import Callable, Iterator

from sqlalchemy.orm import Session

from .. import models, permissions

BATCH = 2000
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class SourceError(Exception):
    """User-facing (Bengali) reason a source cannot run."""


def _event_for(db: Session, user: models.User, event_id: str) -> models.Project:
    project = db.query(models.Project).filter(models.Project.id == str(event_id or "")).first()
    if project is None or not permissions.project_visible(db, user, project):
        raise SourceError("প্রোগ্রাম পাওয়া যায়নি বা এই প্রোগ্রাম দেখার অনুমতি নেই।")
    perms = permissions.get_effective_permissions(db, user)
    if not (user.is_super_admin or perms & {"events.registrations", "guests.view"}):
        raise SourceError("রেজিস্ট্রেশন / অতিথি দেখার অনুমতি আপনার নেই।")
    return project


def _merge(project: models.Project, reg: models.Registration, customer: models.Customer | None) -> dict:
    data = reg.data or {}
    title = f"{project.title_part1 or ''} {project.title_part2 or ''}".strip() or project.name
    return {
        "name": (customer.full_name if customer else "") or str(data.get("full_name") or "") or "অতিথি",
        "event_name": title,
        "event_date": str(project.display_date or project.event_date or ""),
        "event_place": project.place or "",
        "reg_id": reg.reg_id or "",
        "mobile": (customer.mobile if customer else "") or str(data.get("mobile") or ""),
        "amount": str(project.payment_amount or ""),
    }


def _registrations(db: Session, project: models.Project, *, paid: bool | None) -> Iterator[dict]:
    """paid=True → only registrations with a successful payment, False → none, None → all."""
    last_id = 0
    while True:
        q = db.query(models.Registration).filter(
            models.Registration.project_id == project.id, models.Registration.id > last_id
        )
        success = db.query(models.Payment.registration_id).filter(
            models.Payment.project_id == project.id, models.Payment.status == "success"
        )
        if paid is True:
            q = q.filter(models.Registration.id.in_(success))
        elif paid is False:
            q = q.filter(~models.Registration.id.in_(success))
        rows = q.order_by(models.Registration.id).limit(BATCH).all()
        if not rows:
            return
        ids = [r.customer_id for r in rows if r.customer_id]
        customers = {c.id: c for c in db.query(models.Customer).filter(models.Customer.id.in_(ids)).all()} if ids else {}
        for reg in rows:
            c = customers.get(reg.customer_id)
            address = ((c.email if c else "") or str((reg.data or {}).get("email") or "")).strip().lower()
            yield {
                "customer_id": c.id if c else None,
                "address": address,
                "opt_out": bool(c and c.email_opt_out),
                "name": _merge(project, reg, c)["name"],
                "merge": _merge(project, reg, c),
            }
        last_id = rows[-1].id


def paid_registrants(db, user, params):
    return _registrations(db, _event_for(db, user, params.get("event_id")), paid=True)


def all_registrants(db, user, params):
    return _registrations(db, _event_for(db, user, params.get("event_id")), paid=None)


def unpaid_registrants(db, user, params):
    project = _event_for(db, user, params.get("event_id"))
    if not (project.enable_payment and int(project.payment_amount or 0) > 0):
        raise SourceError("এই প্রোগ্রামে পেমেন্ট চালু নেই, তাই 'পেমেন্ট বাকি' অতিথি নেই।")
    return _registrations(db, project, paid=False)


# name -> (label, generator)
SOURCES: dict[str, tuple[str, Callable]] = {
    "registrations.paid": ("পেমেন্ট সফল হওয়া অতিথি", paid_registrants),
    "registrations.all": ("প্রোগ্রামে রেজিস্ট্রেশন করা সব অতিথি", all_registrants),
    "registrations.unpaid": ("পেমেন্ট বাকি থাকা অতিথি", unpaid_registrants),
}


def valid_email(address: str) -> bool:
    return bool(address) and EMAIL_RE.match(address) is not None
