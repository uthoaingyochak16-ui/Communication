"""How often the same data may be entered again — set by the Super Admin (Social Inbox → অতিথি লিড → এন্ট্রির সীমা).

- social_lead_gap_days     Social Inbox lead: after one entry of a guest, the next one only after this many days
                           (default 4; 1 = once a day; a lead is one per conversation per day in any case)
- reg_duplicate_days       program form: the same mobile / e-mail registers for the same program again only after
                           this many days (old fixed value: 7)
- reg_device_limit         program form: at most this many registrations for one program from one device
                           (old fixed value: 3)

Stored as one app setting (JSON). Missing / broken values fall back to the defaults.
"""
from __future__ import annotations

import json
from datetime import timedelta
from typing import Optional

from sqlalchemy.orm import Session

from . import models

SETTING_KEY = "entry_limits"
DEFAULTS = {"social_lead_gap_days": 4, "reg_duplicate_days": 7, "reg_device_limit": 3}
BOUNDS = {"social_lead_gap_days": (1, 365), "reg_duplicate_days": (1, 3650), "reg_device_limit": (1, 100)}


def _clamp(key: str, value) -> int:
    low, high = BOUNDS[key]
    try:
        number = int(value)
    except (TypeError, ValueError):
        return DEFAULTS[key]
    return max(low, min(high, number))


def load(db: Session) -> dict[str, int]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    try:
        stored = json.loads(row.value) if row is not None and row.value else {}
    except (TypeError, ValueError):
        stored = {}
    return {key: _clamp(key, stored.get(key, default)) for key, default in DEFAULTS.items()}


def save(db: Session, values: dict) -> dict[str, int]:
    current = load(db)
    for key in DEFAULTS:
        if key in values and values[key] is not None:
            current[key] = _clamp(key, values[key])
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    if row is None:
        db.add(models.AppSetting(key=SETTING_KEY, label="Entry limits", category="social", is_secret=False,
                                 value=json.dumps(current)))
    else:
        row.value = json.dumps(current)
    return current


def recent_social_lead(db: Session, guest_id: Optional[int], contact_id: int) -> Optional[models.SocialLead]:
    """A lead of this guest (any of their platforms) inside the gap, or None. Gap 1 = today only."""
    from . import social_lead_rules as rules

    gap = load(db)["social_lead_gap_days"]
    since = rules.today() - timedelta(days=gap - 1)
    query = db.query(models.SocialLead).filter(models.SocialLead.lead_date >= since)
    if guest_id:
        contact_ids = [c for (c,) in db.query(models.SocialContact.id).filter(models.SocialContact.guest_id == guest_id)]
        query = query.filter((models.SocialLead.guest_id == guest_id) | models.SocialLead.contact_id.in_(contact_ids or [contact_id]))
    else:
        query = query.filter(models.SocialLead.contact_id == contact_id)
    return query.order_by(models.SocialLead.lead_date.desc()).first()
