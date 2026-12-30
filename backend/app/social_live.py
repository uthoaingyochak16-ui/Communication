"""LIVE_DATA for the Social Inbox AI agent: what is true right now.

Built fresh for every reply from the published events (date, venue, fee, seats, registration
link) plus the manager's own "live notes" (fee tiers, venues, schedules that are not in the
event records). The prompt tells the model this is the ONLY source for prices, dates, venues,
links and phone numbers, so anything missing, expired or full is stated as such instead of
being left out silently.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from . import models
from .config import settings


def _base_url() -> str:
    """Where the app runs (see site_url.py)."""
    from . import site_url

    return site_url.public_base()


def registration_link_for_id(project_id: str) -> str:
    base = _base_url()
    return f"{base.rstrip('/')}/register?q={project_id}" if base else ""


def program_page_link_for_id(project_id: str) -> str:
    base = _base_url()
    return f"{base.rstrip('/')}/?q={project_id}" if base else ""


def registration_link(project: models.Project) -> str:
    return registration_link_for_id(project.id)


def program_page_link(project: models.Project) -> str:
    return program_page_link_for_id(project.id)


def _now_bd() -> datetime:
    return datetime.now(models.BD_TZ).replace(tzinfo=None)


def _event_status(project: models.Project) -> str:
    """A fresh live variable tied to this event (source_ref "event:<id>:status"), e.g. "postponed"."""
    from sqlalchemy.orm import object_session

    from . import knowledge

    db = object_session(project)
    if db is None:
        return ""
    row = (db.query(models.KnowledgeVariable)
           .filter(models.KnowledgeVariable.source_ref == f"event:{project.id}:status",
                   models.KnowledgeVariable.deleted_at.is_(None), models.KnowledgeVariable.visibility != "internal")
           .first())
    return knowledge.effective(row)[0] if row is not None and knowledge.var_state(row) == "fresh" else ""


def _event_block(project: models.Project, now: datetime) -> str:
    title = " ".join(part for part in (project.title_part1, project.title_part2) if part).strip() or project.name
    lines = [f"EVENT [id {project.id}]: {title}" + (f" (program: {project.name})" if project.name and project.name != title else "")]
    when = " ".join(part for part in (project.display_date, project.display_time) if part).strip()
    if project.event_date:
        stamp = project.event_date.strftime("%d %B %Y, %I:%M %p")
        # the ISO date is what ai_time.annotate() marks with "(আজ)", "(আগামীকাল)", "(২ দিন পর)" … — without it the model
        # did the date arithmetic itself and called a program two days away "আগামীকাল" (a reported bug)
        iso = project.event_date.date().isoformat()
        lines.append(f"- date/time: {when or stamp}" + ("" if when == stamp else f" ({stamp})") + f" — date {iso}")
    else:
        lines.append(f"- date/time: {when or 'NOT SET - team will confirm'}")
    lines.append(f"- venue/location: {project.place or 'NOT SET - team will confirm'}")
    if project.enable_payment and (project.payment_amount or 0) > 0:
        lines.append(f"- registration fee: {project.payment_amount} BDT (online payment)")
    else:
        lines.append("- registration fee: NOT LISTED - team will confirm")
    seats_full = bool(project.max_registrations) and int(project.registration_total or 0) >= int(project.max_registrations)
    if seats_full:
        lines.append("- seats: FULL - registration closed")
    elif project.max_registrations:
        left = int(project.max_registrations) - int(project.registration_total or 0)
        lines.append(f"- seats left right now: {left} of {project.max_registrations}")
    else:
        lines.append("- seats: open")
    status = _event_status(project)
    if status:
        lines.append(f"- STATUS NOW (newest, overrides the date above): {status}")
    link = registration_link(project)
    lines.append(f"- registration link: {link}" if link else "- registration link: NOT AVAILABLE")
    if project.helpline_number:
        lines.append(f"- helpline: {project.helpline_number}")
    note = re.sub(r"\s+", " ", project.registration_instruction or "").strip()
    if note:
        lines.append(f"- note: {note[:300]}")
    return "\n".join(lines)


def build_live_data(db: Session, cfg: dict[str, Any]) -> str:
    """Plain-text LIVE_DATA block. Past events and unpublished ones are left out and reported as such."""
    now = _now_bd()
    projects = (
        db.query(models.Project)
        .filter(models.Project.published.is_(True))
        .order_by(models.Project.event_date.is_(None), models.Project.event_date.asc(), models.Project.created_at.desc())
        .limit(60)
        .all()
    )
    upcoming = [p for p in projects if p.event_date is None or p.event_date >= now]
    expired = len(projects) - len(upcoming)

    parts: list[str] = [f"as of: {now.strftime('%d %B %Y, %I:%M %p')} (Bangladesh time)"]
    phone = (cfg.get("contact_phone") or "").strip() or next((p.helpline_number for p in upcoming if p.helpline_number), "")
    parts.append(f"contact phone: {phone}" if phone else "contact phone: NOT SET - team will confirm")
    if upcoming:
        parts.append("OPEN EVENTS (registration open now):\n" + "\n\n".join(_event_block(p, now) for p in upcoming[:30]))
    else:
        parts.append("OPEN EVENTS: none listed right now - do not invent one; ask the guest's district and say the team will share the next schedule.")
    if expired:
        parts.append(f"({expired} past event(s) are intentionally not listed - their dates have passed.)")
    notes = (cfg.get("live_notes") or "").strip()
    if notes:
        parts.append("MANAGER'S LIVE NOTES (fee tiers, venues, schedules):\n" + notes)
    return "\n\n".join(parts)
