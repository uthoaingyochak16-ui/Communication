"""Guest stages — one configurable list (Settings → Guest Stages), stored in
app_settings. Two stages carry meaning in the follow-up cycle:

* NEW_STAGE — "" (no stage yet): every new guest, and a dropped guest who
  registers again. It is not a list entry (the old "New" stage was removed);
* DROP_STAGE — the cycle ends: no next follow-up, no more reminders. Always
  stays in the list (an admin can reorder / add / remove the rest).
"""

import json

from sqlalchemy.orm import Session

from . import models

NEW_STAGE = ""  # no stage yet
LEGACY_NEW_STAGE = "New"  # the removed stage (see drop_legacy_new_stage)
DROP_STAGE = "Dropped"
SETTING_KEY = "guest_stages"

DEFAULT_STAGES = [
    "Interested",
    DROP_STAGE,
    "Counselling",
    "Associate",
    "Course Acc",
    "Potential Batch",
    "QG",
    "Quantier",
    "QPM",
    "Ardentiar",
    "Organier",
    "Foreigner",
]


def get_stages(db: Session) -> list[str]:
    row = db.query(models.AppSetting.value).filter(models.AppSetting.key == SETTING_KEY).scalar()
    try:
        stored = json.loads(row) if row else None
    except ValueError:
        stored = None
    if not isinstance(stored, list) or not stored:
        return list(DEFAULT_STAGES)
    return [str(s) for s in stored]


def is_valid(db: Session, stage: str) -> bool:
    return stage in get_stages(db)


def clean(values: list[str]) -> list[str]:
    """Trimmed, de-duplicated, with Dropped kept in."""
    out: list[str] = []
    for value in values:
        stage = str(value or "").strip()[:60]
        if stage and stage.lower() not in {s.lower() for s in out}:
            out.append(stage)
    if DROP_STAGE not in out:
        out.append(DROP_STAGE)
    return out


def set_stages(db: Session, values: list[str]) -> list[str]:
    stages = clean(values)
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    if row is None:
        row = models.AppSetting(key=SETTING_KEY, label="Guest Stages", category="other", is_secret=False)
        db.add(row)
    row.value = json.dumps(stages, ensure_ascii=False)
    return stages


def drop_legacy_new_stage(db: Session) -> None:
    """Once: the "New" stage is gone — take it out of a saved stage list and
    give guests / tasks / follow-ups that were on it "no stage" instead."""
    marker = "stage_new_removed_v1"
    if db.query(models.AppSetting.id).filter(models.AppSetting.key == marker).first() is not None:
        return
    row = db.query(models.AppSetting).filter(models.AppSetting.key == SETTING_KEY).first()
    if row is not None:
        try:
            stored = json.loads(row.value or "[]")
        except ValueError:
            stored = []
        if isinstance(stored, list) and LEGACY_NEW_STAGE in stored:
            row.value = json.dumps(clean([s for s in stored if s != LEGACY_NEW_STAGE]), ensure_ascii=False)
    for model in (models.Customer, models.Task, models.CustomerFollowUp):
        db.query(model).filter(model.stage == LEGACY_NEW_STAGE).update({"stage": NEW_STAGE}, synchronize_session=False)
    db.add(models.AppSetting(key=marker, label="internal", category="internal", is_secret=False, value="1"))
    db.commit()
