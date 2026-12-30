from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, permissions, reminder_automations
from ..auth import get_current_user
from ..database import get_db

router = APIRouter(prefix="/api/reminder-automations", tags=["reminder automations"])


class ReminderAutomationIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    group_id: Optional[str] = None
    trigger: dict[str, Any]
    action: dict[str, Any]


class EnabledIn(BaseModel):
    enabled: bool


def _require_settings_access(db: Session, user: models.User) -> None:
    if permissions.is_ungrouped_new_user(db, user):
        raise HTTPException(status_code=403, detail="এই Settings option ব্যবহারের অনুমতি নেই।")


def _groups(db: Session, user: models.User) -> list[models.Group]:
    managed = reminder_automations._managed_groups(db, user)
    query = db.query(models.Group).filter(models.Group.is_active.is_(True))
    if managed is not None:
        query = query.filter(models.Group.id.in_(managed or [""]))
    return query.order_by(models.Group.name.asc()).all()


def _targets(db: Session, user: models.User) -> list[models.User]:
    group_ids = {group.id for group in _groups(db, user)}
    ids = {user.id}
    if group_ids:
        ids.update(uid for (uid,) in db.query(models.GroupMember.user_id).filter(
            models.GroupMember.group_id.in_(group_ids)))
    return db.query(models.User).filter(models.User.id.in_(ids), models.User.is_active.is_(True),
                                        models.User.deleted_at.is_(None)).order_by(
        models.User.name.asc(), models.User.username.asc()).all()


def _target_groups(db: Session, target_ids: set[str]) -> dict[str, list[str]]:
    output = {target_id: [] for target_id in target_ids}
    for group_id, user_id in db.query(models.GroupMember.group_id, models.GroupMember.user_id).filter(
        models.GroupMember.user_id.in_(target_ids or [""])):
        output[user_id].append(group_id)
    return output


def _visible(db: Session, user: models.User, rules: list[models.ReminderAutomation]) -> list[dict[str, Any]]:
    visible_groups = {group.id for group in _groups(db, user)}
    member_groups = {group_id for (group_id,) in db.query(models.GroupMember.group_id).filter(
        models.GroupMember.user_id == user.id)}
    target_ids = {target.id for target in _targets(db, user)}
    output = []
    for rule in rules:
        can_manage = reminder_automations._can_manage(db, user, rule)
        if not (can_manage or rule.created_by == user.id or
                (rule.group_id and rule.group_id in member_groups) or
                (rule.group_id is None and user.id in (rule.action_config or {}).get("recipients", []))):
            continue
        if rule.group_id and rule.group_id not in visible_groups and not can_manage:
            continue
        recipients = (rule.action_config or {}).get("recipients", [])
        output.append({
            "id": rule.id,
            "title": rule.title,
            "group_id": rule.group_id,
            "trigger": {"type": rule.trigger_type, **(rule.trigger_config or {})},
            "action": {"type": rule.action_type, **(rule.action_config or {})},
            "enabled": bool(rule.enabled),
            "next_run_at": rule.next_run_at.isoformat() if rule.next_run_at else None,
            "created_by": rule.created_by,
            "can_manage": can_manage,
            "recipient_names": [target.name or target.username for target in _targets(db, user)
                                if target.id in recipients and target.id in target_ids],
        })
    return output


@router.get("")
def list_automations(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    _require_settings_access(db, user)
    rules = db.query(models.ReminderAutomation).order_by(models.ReminderAutomation.created_at.desc()).all()
    targets = _targets(db, user)
    group_map = _target_groups(db, {target.id for target in targets})
    return {
        "rules": _visible(db, user, rules),
        "groups": [{"id": group.id, "name": group.name} for group in _groups(db, user)],
        "targets": [{"id": target.id, "name": target.name or target.username,
                     "group_ids": group_map.get(target.id, [])} for target in targets],
        "current_user_id": user.id,
        "today": models.bd_now().date().isoformat(),
    }


@router.post("")
def create_automation(payload: ReminderAutomationIn, db: Session = Depends(get_db),
                      user: models.User = Depends(get_current_user)):
    _require_settings_access(db, user)
    try:
        rule = reminder_automations.create(db, user, payload.model_dump())
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _visible(db, user, [rule])[0]


@router.put("/{rule_id}")
def update_automation(rule_id: int, payload: ReminderAutomationIn, db: Session = Depends(get_db),
                      user: models.User = Depends(get_current_user)):
    _require_settings_access(db, user)
    rule = db.get(models.ReminderAutomation, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Reminder/automation পাওয়া যায়নি।")
    try:
        reminder_automations.update(db, user, rule, payload.model_dump())
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _visible(db, user, [rule])[0]


@router.patch("/{rule_id}/enabled")
def toggle_automation(rule_id: int, payload: EnabledIn, db: Session = Depends(get_db),
                      user: models.User = Depends(get_current_user)):
    _require_settings_access(db, user)
    rule = db.get(models.ReminderAutomation, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Reminder/automation পাওয়া যায়নি।")
    try:
        reminder_automations.set_enabled(db, user, rule, payload.enabled)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _visible(db, user, [rule])[0]
