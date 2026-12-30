"""The follow-up form's two dropdowns: সমস্যা (Problem) and পরামর্শ (Suggestion) — like the team's Google Sheet columns.

The option lists are one shared setting (AppSetting `followup_options`), edited by whoever may edit the guest stage
list (stages.manage, see routers/stages.can_edit_stage_list). The value a communicator picks is kept on the task in
`followup_extra_data` under the keys below, so it shows in the guest's history and in the follow-up edit form without a
schema change. A value that is later removed from the list stays on old follow-ups as it was.
"""
from __future__ import annotations

import json

from sqlalchemy.orm import Session

from . import models

SETTING_KEY = "followup_options"
# every value the পরামর্শ (Suggestion) list ever had: a program type removed from the list keeps its sheet
KNOWN_TYPES_KEY = "program_type_sheets_known"
KINDS = {"problem": "Problem", "suggestion": "Suggestion"}  # list name -> key in followup_extra_data
MAX_OPTIONS = 100
MAX_LEN = 80

DEFAULTS = {
    "problem": ["Insomnia", "Migraine", "OCD", "Panic Attack", "Several", "Stress/ Depression/", "Child", "Unspecified",
                "lack of attention", "Over Weight", "Schizophrenia", "Distress", "Medical Issues", "Over thinking",
                "Backpain"],
    "suggestion": ["Quantum Method Course", "Associate Total Fitness", "Sadakaion", "Dr Diwan Wasif Jalal", "Webinar",
                   "Yoga", "Heart", "Counselling"],
}


def clean(values) -> list[str]:
    """Trimmed, one line each, no empty / repeated (case ignored) entries, at most MAX_OPTIONS."""
    out: list[str] = []
    seen: set[str] = set()
    for value in values if isinstance(values, list) else []:
        text = " ".join(str(value or "").split())[:MAX_LEN]
        if text and text.casefold() not in seen:
            seen.add(text.casefold())
            out.append(text)
    return out[:MAX_OPTIONS]


def get(db: Session) -> dict[str, list[str]]:
    row = db.query(models.AppSetting.value).filter(models.AppSetting.key == SETTING_KEY).scalar()
    try:
        stored = json.loads(row) if row else {}
    except ValueError:
        stored = {}
    stored = stored if isinstance(stored, dict) else {}
    # a list never saved yet uses the shipped one; a list an admin emptied stays empty
    return {kind: clean(stored[kind]) if isinstance(stored.get(kind), list) else list(DEFAULTS[kind]) for kind in KINDS}


def save(db: Session, kind: str, values) -> dict[str, list[str]]:
    """Replace one list (problem / suggestion). The caller checks the permission and commits."""
    current = get(db)
    if kind == "suggestion":
        _remember_types(db, current["suggestion"] + clean(values))
    current[kind] = clean(values)
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    if row is None:
        row = models.AppSetting(key=SETTING_KEY, label="Follow-up form options (Problem / Suggestion)", category="other",
                                is_secret=False)
        db.add(row)
    row.value = json.dumps(current, ensure_ascii=False)
    return current


def _known(db: Session) -> tuple[models.AppSetting | None, list[str]]:
    row = db.query(models.AppSetting).filter(models.AppSetting.key == KNOWN_TYPES_KEY).first()
    try:
        values = json.loads(row.value) if row and row.value else []
    except ValueError:
        values = []
    return row, [str(v) for v in values] if isinstance(values, list) else []


def _remember_types(db: Session, values: list[str]) -> None:
    row, known = _known(db)
    merged = known + [v for v in values if v.casefold() not in {k.casefold() for k in known}]
    if merged == known:
        return
    if row is None:
        row = models.AppSetting(key=KNOWN_TYPES_KEY, label="Program types that have a sheet (kept after removal)",
                                category="other", is_secret=False)
        db.add(row)
    row.value = json.dumps(merged[:1000], ensure_ascii=False)


def removed_types(db: Session) -> list[str]:
    """Program types once in the Suggestion list and removed since — their sheets stay."""
    _, known = _known(db)
    now = {v.casefold() for v in get(db)["suggestion"]}
    return [v for v in known if v.casefold() not in now]
