"""Scheduled reminders and event-triggered internal actions."""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models, permissions
from .models import bd_now

log = logging.getLogger(__name__)

EVENTS = {"task_completed", "task_due", "guest_created", "registration_created", "guest_stage_changed"}
ACTIONS = {"notify", "task", "chat"}
MAX_RECIPIENTS = 30


def _now() -> datetime:
    return bd_now().replace(tzinfo=None)


def _parse_datetime(value: Any) -> datetime:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    except (TypeError, ValueError):
        raise ValueError("তারিখ ও সময় ঠিকভাবে দিন।")


def next_occurrence(config: dict[str, Any], now: datetime | None = None) -> datetime | None:
    now = now or _now()
    frequency = config.get("frequency")
    if frequency == "once":
        return _parse_datetime(config.get("at"))
    try:
        hour, minute = map(int, str(config.get("time", "")).split(":"))
        if not 0 <= hour <= 23 or not 0 <= minute <= 59:
            raise ValueError
        start = date.fromisoformat(str(config.get("start_date") or now.date().isoformat()))
    except (TypeError, ValueError):
        raise ValueError("সঠিক শুরু-তারিখ ও ২৪-ঘণ্টার সময় দিন (যেমন 10:30)।")
    if frequency == "daily":
        candidate = datetime.combine(max(start, now.date()), time(hour, minute))
        if candidate <= now:
            candidate += timedelta(days=1)
        return candidate
    if frequency != "weekly":
        raise ValueError("সময়সূচি একবার, প্রতিদিন, বা সাপ্তাহিক হতে হবে।")
    weekdays = config.get("weekdays")
    if not isinstance(weekdays, list) or not weekdays or any(
        not isinstance(day, int) or day < 0 or day > 6 for day in weekdays
    ):
        raise ValueError("সাপ্তাহিক রিমাইন্ডারের weekday বাছুন।")
    try:
        interval = int(config.get("interval_weeks", 1))
    except (TypeError, ValueError):
        raise ValueError("সপ্তাহের ব্যবধান ১ থেকে ৫২-এর মধ্যে দিন।")
    if not 1 <= interval <= 52:
        raise ValueError("সপ্তাহের ব্যবধান ১ থেকে ৫২-এর মধ্যে দিন।")
    anchor = start - timedelta(days=start.weekday())
    first = max(start, now.date())
    for offset in range(7 * interval * 2 + 7):
        day = first + timedelta(days=offset)
        elapsed_weeks = (day - anchor).days // 7
        if day.weekday() in set(weekdays) and elapsed_weeks % interval == 0:
            candidate = datetime.combine(day, time(hour, minute))
            if candidate > now:
                return candidate
    raise ValueError("এই সময়সূচির পরের তারিখ বের করা যায়নি।")


def _managed_groups(db: Session, user: models.User) -> set[str] | None:
    if user.is_super_admin or permissions.is_legacy_admin(user):
        return None
    return permissions.managed_group_ids(db, user, "group.manage_members") or set()


def _validate_recipients(db: Session, user: models.User, group_id: str | None,
                         recipients: Any, action_type: str) -> list[str]:
    if not isinstance(recipients, list) or not recipients or len(recipients) > MAX_RECIPIENTS:
        raise ValueError(f"এক থেকে {MAX_RECIPIENTS} জন প্রাপক বাছুন।")
    recipient_ids = list(dict.fromkeys(str(item) for item in recipients))
    if group_id is None:
        if recipient_ids != [user.id]:
            raise PermissionError("ব্যক্তিগত রিমাইন্ডারে শুধু নিজের জন্য প্রাপক বাছা যাবে।")
        allowed_ids = {user.id}
    else:
        groups = _managed_groups(db, user)
        if groups is not None and group_id not in groups:
            raise PermissionError("এই গ্রুপের রিমাইন্ডার পরিচালনার অনুমতি নেই।")
        allowed_ids = {uid for (uid,) in db.query(models.GroupMember.user_id).filter(
            models.GroupMember.group_id == group_id)}
    users = db.query(models.User).filter(models.User.id.in_(recipient_ids),
                                         models.User.is_active.is_(True),
                                         models.User.deleted_at.is_(None)).all()
    if {item.id for item in users} != set(recipient_ids) or not set(recipient_ids) <= allowed_ids:
        raise PermissionError("এক বা একাধিক প্রাপক সক্রিয় নন বা আপনার পরিচালনার scope-এর বাইরে।")
    if action_type == "chat":
        if not permissions.has_perm(db, user, "chat.use"):
            raise PermissionError("Internal chat action-এর জন্য chat.use permission লাগবে।")
        if user.id in recipient_ids:
            raise ValueError("Internal chat action-এ নিজেকে প্রাপক হিসেবে বাছা যাবে না।")
        for recipient in users:
            if not permissions.has_perm(db, recipient, "chat.use"):
                raise ValueError(f"{recipient.name or recipient.username}-এর chat.use permission নেই।")
    return recipient_ids


def _validate(db: Session, user: models.User, data: dict[str, Any]) -> dict[str, Any]:
    title = str(data.get("title") or "").strip()
    if not title or len(title) > 160:
        raise ValueError("নিয়মের নাম ১–১৬০ অক্ষরের মধ্যে দিন।")
    group_id = str(data["group_id"]) if data.get("group_id") else None
    trigger = data.get("trigger")
    action = data.get("action")
    if not isinstance(trigger, dict) or not isinstance(action, dict):
        raise ValueError("Trigger ও action-এর সেটিং দিন।")
    trigger_type = trigger.get("type")
    if trigger_type == "schedule":
        config = {key: trigger.get(key) for key in ("frequency", "at", "time", "start_date", "weekdays", "interval_weeks")}
        next_at = next_occurrence(config)
        if config["frequency"] == "once" and next_at <= _now():
            raise ValueError("একবারের reminder-এর তারিখ ও সময় ভবিষ্যতের হতে হবে।")
        condition = None
    elif trigger_type == "event":
        event_type = trigger.get("event")
        if event_type not in EVENTS:
            raise ValueError("Event condition তালিকার একটি বাছুন।")
        config = {"event": event_type}
        if event_type == "guest_stage_changed":
            config["stage"] = str(trigger.get("stage") or "").strip()[:100]
        next_at = None
        condition = event_type
    else:
        raise ValueError("Trigger type schedule বা event হতে হবে।")
    action_type = action.get("type")
    if action_type not in ACTIONS:
        raise ValueError("Action bell notification, internal task, বা internal chat হতে হবে।")
    recipients = _validate_recipients(db, user, group_id, action.get("recipients"), action_type)
    action_config: dict[str, Any] = {"recipients": recipients}
    if action_type in ("notify", "chat"):
        message = str(action.get("message") or "").strip()
        if not message or len(message) > 1000:
            raise ValueError("Action message ১–১০০০ অক্ষরের মধ্যে দিন।")
        action_config["message"] = message
    elif action_type == "task":
        task_title = str(action.get("title") or "").strip()
        description = str(action.get("description") or "").strip()
        try:
            due_days = int(action.get("due_days", 1))
        except (TypeError, ValueError):
            raise ValueError("Task-এর due দিন ০ থেকে ৩৬৫-এর মধ্যে দিন।")
        if not task_title or len(task_title) > 160 or len(description) > 1000 or not 0 <= due_days <= 365:
            raise ValueError("Task-এর title, বিবরণ বা due দিন ঠিক নেই।")
        action_config.update({"title": task_title, "description": description, "due_days": due_days})
    return {"title": title, "group_id": group_id, "trigger_type": trigger_type, "trigger_config": config,
            "condition_type": condition, "action_type": action_type, "action_config": action_config,
            "next_run_at": next_at}


def _event_cursor(db: Session) -> int:
    return int(db.query(models.ActivityEvent.id).order_by(models.ActivityEvent.id.desc()).limit(1).scalar() or 0)


def create(db: Session, user: models.User, data: dict[str, Any]) -> models.ReminderAutomation:
    values = _validate(db, user, data)
    rule = models.ReminderAutomation(created_by=user.id, title=values["title"], group_id=values["group_id"],
                                     enabled=True, trigger_type=values["trigger_type"],
                                     trigger_config=values["trigger_config"], action_type=values["action_type"],
                                     action_config=values["action_config"], next_run_at=values["next_run_at"],
                                     last_event_id=_event_cursor(db))
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


def _can_manage(db: Session, user: models.User, rule: models.ReminderAutomation) -> bool:
    if rule.created_by == user.id and rule.group_id is None:
        return True
    if rule.group_id is None:
        return rule.created_by == user.id
    groups = _managed_groups(db, user)
    return groups is None or rule.group_id in groups


def update(db: Session, user: models.User, rule: models.ReminderAutomation, data: dict[str, Any]) -> models.ReminderAutomation:
    if not _can_manage(db, user, rule):
        raise PermissionError("এই reminder/automation বদলানোর অনুমতি নেই।")
    values = _validate(db, user, {**data, "group_id": rule.group_id})
    rule.title = values["title"]
    rule.trigger_type = values["trigger_type"]
    rule.trigger_config = values["trigger_config"]
    rule.action_type = values["action_type"]
    rule.action_config = values["action_config"]
    rule.next_run_at = values["next_run_at"]
    rule.last_event_id = _event_cursor(db)
    rule.enabled = True
    db.commit()
    db.refresh(rule)
    return rule


def set_enabled(db: Session, user: models.User, rule: models.ReminderAutomation, enabled: bool) -> models.ReminderAutomation:
    if not _can_manage(db, user, rule):
        raise PermissionError("এই reminder/automation চালু বা বন্ধ করার অনুমতি নেই।")
    if enabled and rule.trigger_type == "schedule" and rule.trigger_config.get("frequency") == "once":
        if rule.next_run_at is None:
            raise ValueError("একবারের reminder ইতিমধ্যে চলেছে; নতুন করে তৈরি করুন।")
        if rule.next_run_at <= _now():
            raise ValueError("একবারের reminder-এর সময় পেরিয়ে গেছে; নতুন করে তৈরি করুন।")
    rule.enabled = enabled
    db.commit()
    return rule


def _event_matches(db: Session, rule: models.ReminderAutomation, event: models.ActivityEvent) -> bool:
    kind = rule.trigger_config.get("event")
    if rule.group_id is None:
        if event.actor_id != rule.created_by:
            return False
    elif event.group_id != rule.group_id:
        return False
    if kind == "task_completed":
        if event.kind != "task" or event.action != "update" or "status" not in (event.fields or []):
            return False
        task = db.get(models.Task, event.entity_id)
        return bool(task and task.status == "completed")
    if kind == "guest_created":
        return event.kind == "guest" and event.action == "create"
    if kind == "registration_created":
        return event.kind == "registration" and event.action == "create"
    if kind == "guest_stage_changed":
        if event.kind != "guest" or event.action != "update" or "stage" not in (event.fields or []):
            return False
        expected = rule.trigger_config.get("stage")
        if not expected:
            return True
        guest = db.get(models.Customer, event.entity_id)
        return bool(guest and guest.stage == expected)
    return False


def _add_run(db: Session, rule: models.ReminderAutomation, dedupe_key: str, triggered_at: datetime) -> None:
    db.add(models.ReminderAutomationRun(automation_id=rule.id, dedupe_key=dedupe_key,
                                        status="pending", triggered_at=triggered_at))


def _queue_schedule_runs(db: Session, now: datetime) -> None:
    rules = db.query(models.ReminderAutomation).filter(
        models.ReminderAutomation.enabled.is_(True),
        models.ReminderAutomation.trigger_type == "schedule",
        models.ReminderAutomation.next_run_at.isnot(None),
        models.ReminderAutomation.next_run_at <= now,
    ).all()
    for rule in rules:
        due = rule.next_run_at
        if due is None:
            continue
        key = f"schedule:{due.isoformat(timespec='minutes')}"
        try:
            _add_run(db, rule, key, due)
            if rule.trigger_config.get("frequency") == "once":
                rule.enabled = False
                rule.next_run_at = None
            else:
                rule.next_run_at = next_occurrence(rule.trigger_config, due)
            db.commit()
        except IntegrityError:
            db.rollback()
        except Exception:
            db.rollback()
            log.exception("reminder automation schedule could not be queued: %s", rule.id)


def _queue_event_runs(db: Session, now: datetime) -> None:
    rules = db.query(models.ReminderAutomation).filter(
        models.ReminderAutomation.enabled.is_(True),
        models.ReminderAutomation.trigger_type == "event",
    ).all()
    for rule in rules:
        try:
            cursor = int(rule.last_event_id or 0)
            rows = db.query(models.ActivityEvent).filter(models.ActivityEvent.id > cursor).order_by(
                models.ActivityEvent.id.asc()).limit(200).all()
            for event in rows:
                if _event_matches(db, rule, event):
                    _add_run(db, rule, f"event:{event.id}", event.at or now)
                rule.last_event_id = event.id
            if rows:
                db.commit()
            if rule.trigger_config.get("event") == "task_due":
                query = db.query(models.Task).filter(models.Task.status == "pending",
                                                       models.Task.due_date.isnot(None),
                                                       models.Task.due_date <= now)
                if rule.group_id:
                    members = select(models.GroupMember.user_id).where(
                        models.GroupMember.group_id == rule.group_id)
                    query = query.filter(models.Task.assigned_to.in_(members))
                    query = query.filter(or_(models.Task.group_id == rule.group_id,
                                             models.Task.group_id.is_(None)))
                else:
                    query = query.filter(models.Task.assigned_to == rule.created_by)
                for task in query.limit(500).all():
                    _add_run(db, rule, f"task_due:{task.id}", task.due_date or now)
                db.commit()
        except IntegrityError:
            db.rollback()
        except Exception:
            db.rollback()
            log.exception("reminder automation event scan failed: %s", rule.id)


def _direct_message(db: Session, sender: models.User, recipient_id: str, body: str) -> None:
    from .routers import chat as chat_router

    a, b = sorted((sender.id, recipient_id))
    conversation = db.query(models.ChatConversation).filter_by(user_a_id=a, user_b_id=b).first()
    if conversation is None:
        conversation = models.ChatConversation(user_a_id=a, user_b_id=b)
        db.add(conversation)
        db.flush()
    message = models.ChatMessage(conversation_id=conversation.id, sender_id=sender.id, body=body)
    conversation.last_message_at = bd_now()
    db.add(message)
    chat_router._notify_recipient(db, conversation, sender, body)


def _perform(db: Session, rule: models.ReminderAutomation, event_id: str | None) -> None:
    recipients = rule.action_config.get("recipients") or []
    now = _now()
    if rule.action_type == "notify":
        from .routers.notifications import notify

        message = str(rule.action_config["message"])
        for user_id in recipients:
            notify(db, user_id, message, "reminder", "/admin/tasks")
    elif rule.action_type == "task":
        title = str(rule.action_config["title"])
        description = str(rule.action_config.get("description") or "")
        due = now + timedelta(days=int(rule.action_config.get("due_days", 1)))
        for user_id in recipients:
            db.add(models.Task(title=title, description=description, assigned_to=user_id, created_by=rule.created_by,
                               status="pending", due_date=due))
    elif rule.action_type == "chat":
        sender = db.get(models.User, rule.created_by)
        if sender is None or not sender.is_active or not permissions.has_perm(db, sender, "chat.use"):
            raise ValueError("Rule-এর creator-এর active account বা chat.use permission নেই।")
        body = str(rule.action_config["message"])
        for user_id in recipients:
            _direct_message(db, sender, user_id, body)
    else:
        raise ValueError("অজানা automation action।")


def run_due(db: Session | None = None, now: datetime | None = None) -> None:
    from .database import SessionLocal

    close = db is None
    db = db or SessionLocal()
    now = (now or _now()).replace(tzinfo=None)
    try:
        _queue_schedule_runs(db, now)
        _queue_event_runs(db, now)
        pending = db.query(models.ReminderAutomationRun).filter(
            models.ReminderAutomationRun.status == "pending").order_by(
                models.ReminderAutomationRun.triggered_at.asc()).limit(100).all()
        for run in pending:
            claimed = db.query(models.ReminderAutomationRun).filter(
                models.ReminderAutomationRun.id == run.id,
                models.ReminderAutomationRun.status == "pending",
            ).update({models.ReminderAutomationRun.status: "working"}, synchronize_session=False)
            db.commit()
            if not claimed:
                continue
            try:
                rule = db.get(models.ReminderAutomation, run.automation_id)
                if rule is None:
                    raise ValueError("Automation আর নেই।")
                _perform(db, rule, run.dedupe_key)
                run.status = "done"
                db.commit()
            except Exception as exc:
                db.rollback()
                failed = db.get(models.ReminderAutomationRun, run.id)
                if failed is not None:
                    failed.status = "failed"
                    failed.error = f"{type(exc).__name__}: {exc}"[:1000]
                    db.commit()
                log.exception("reminder automation action failed: run=%s", run.id)
    finally:
        if close:
            db.close()
