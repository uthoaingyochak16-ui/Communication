"""Prebuilt workflow templates (seeded into `workflow_templates` on startup).

Step DSL — every step has an `id` and a `type`:
  params          ask for missing template params (e.g. which event)      [no LLM]
  fetch_data      snapshot recipients from a named source (sources.py)     [no LLM]
  ask_user        a form (subject/body …); "AI draft" button is optional  [0–1 LLM]
  human_approval  freeze payload + recipients, wait for a reviewer         [no LLM]
  mail_merge_send send in the background worker, one row per recipient    [no LLM]
  create_reminder reminder for the requester (Tier 1, no approval)         [no LLM]
  report          counts + failure reasons, notify requester               [no LLM]
Placeholders: {{name}} {{event_name}} {{event_date}} {{event_place}} {{reg_id}} {{amount}}
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from .. import models

EVENT_PARAM = {"event_id": {"type": "event", "label": "কোন event?"}}

_EMAIL_FIELDS = lambda subject, body: [  # noqa: E731
    {"key": "subject", "label": "Email subject", "type": "text", "default": subject},
    {"key": "body", "label": "Email body", "type": "textarea", "default": body},
]

PREBUILT: list[dict] = [
    {
        "key": "guest_congrats_email",
        "name": "Payment সফল guest-দের অভিনন্দন email",
        "description": "যাদের payment সফল হয়েছে তাদের সবাইকে একটি অভিনন্দন / ধন্যবাদ email",
        "tier": 2,
        "version": 2,
        "trigger_keywords": [
            "congrats", "congratulation", "congratulate", "অভিনন্দন", "obhinondon", "ovinondon", "shuvechha",
            "শুভেচ্ছা", "thank", "ধন্যবাদ", "dhonnobad",
            "valid payment", "paid guest", "payment successful", "পেমেন্ট সফল", "পেইড", "paid",
        ],
        "params_schema": EVENT_PARAM,
        "steps": [
            {"id": "params", "type": "params"},
            {"id": "recipients", "type": "fetch_data", "source": "registrations.paid"},
            {"id": "compose", "type": "ask_user", "fields": _EMAIL_FIELDS(
                "অভিনন্দন {{name}} — {{event_name}}",
                "প্রিয় {{name}},\n\n{{event_name}}-এ আপনার registration ও payment সফল হয়েছে। আপনাকে অভিনন্দন!\n"
                "Registration ID: {{reg_id}}\nতারিখ: {{event_date}}\nস্থান: {{event_place}}\n\nধন্যবাদ,\nQuantum Foundation")},
            {"id": "approval", "type": "human_approval"},
            {"id": "send", "type": "mail_merge_send"},
            {"id": "report", "type": "report"},
        ],
    },
    {
        "key": "event_all_email",
        "name": "Event-এর সব guest-কে email",
        "description": "একটি event-এ registration করা সবাইকে (payment যাই হোক) একটি email",
        "tier": 2,
        "version": 2,
        "trigger_keywords": [
            "all guest", "all registrant", "everyone", "সবাইকে", "sobaike", "shobaike", "sabaike", "সব guest",
            "সকল", "notice", "নোটিশ", "update", "announcement", "ঘোষণা",
        ],
        "params_schema": EVENT_PARAM,
        "steps": [
            {"id": "params", "type": "params"},
            {"id": "recipients", "type": "fetch_data", "source": "registrations.all"},
            {"id": "compose", "type": "ask_user", "fields": _EMAIL_FIELDS(
                "{{event_name}} — গুরুত্বপূর্ণ তথ্য",
                "প্রিয় {{name}},\n\n{{event_name}} সম্পর্কে একটি গুরুত্বপূর্ণ তথ্য:\n\n...\n\nতারিখ: {{event_date}}\nস্থান: {{event_place}}\n\nধন্যবাদ,\nQuantum Foundation")},
            {"id": "approval", "type": "human_approval"},
            {"id": "send", "type": "mail_merge_send"},
            {"id": "report", "type": "report"},
        ],
    },
    {
        "key": "payment_reminder_email",
        "name": "Payment বাকি guest-দের reminder email",
        "description": "Registration করেছে কিন্তু payment সম্পন্ন হয়নি — তাদের মনে করিয়ে দেওয়া",
        "tier": 2,
        "version": 2,
        "trigger_keywords": [
            "unpaid", "not paid", "payment pending", "pending payment", "payment reminder", "বাকি", "baki",
            "পেমেন্ট করেনি", "payment koreni", "pay koreni", "টাকা দেয়নি", "taka deyni", "due",
        ],
        "params_schema": EVENT_PARAM,
        "steps": [
            {"id": "params", "type": "params"},
            {"id": "recipients", "type": "fetch_data", "source": "registrations.unpaid"},
            {"id": "compose", "type": "ask_user", "fields": _EMAIL_FIELDS(
                "{{event_name}} — payment সম্পন্ন করুন",
                "প্রিয় {{name}},\n\n{{event_name}}-এ আপনার registration হয়েছে (ID: {{reg_id}}), কিন্তু ৳{{amount}} payment এখনো সম্পন্ন হয়নি।\n"
                "Registration link থেকে আবার payment করুন।\n\nধন্যবাদ,\nQuantum Foundation")},
            {"id": "approval", "type": "human_approval"},
            {"id": "send", "type": "mail_merge_send"},
            {"id": "report", "type": "report"},
        ],
    },
    {
        "key": "self_reminder",
        "name": "নিজের জন্য reminder",
        "description": "নির্দিষ্ট সময়ে আপনাকে notification দিয়ে মনে করিয়ে দেবে",
        "tier": 1,
        "version": 1,
        "requires_approval": False,
        "trigger_keywords": ["remind me", "reminder", "মনে করিয়ে", "mone koriye", "mone koriyo", "রিমাইন্ডার", "alarm"],
        "params_schema": {},
        "steps": [
            {"id": "compose", "type": "ask_user", "fields": [
                {"key": "message", "label": "কী মনে করাবে?", "type": "text", "default": ""},
                {"key": "remind_at", "label": "কখন?", "type": "datetime", "default": ""},
            ]},
            {"id": "reminder", "type": "create_reminder"},
            {"id": "report", "type": "report"},
        ],
    },
]

SEND_WORDS = (
    "send", "mail", "email", "e-mail", "পাঠাও", "পাঠান", "pathao", "pathan", "pathau", "ইমেইল", "মেইল",
    "remind", "reminder", "মনে করিয়ে", "mone koriye", "রিমাইন্ডার",
)


def seed_templates(db: Session) -> None:
    """Idempotent upsert of prebuilt templates (a newer `version` replaces the steps;
    an admin's enable/disable choice is kept)."""
    existing = {t.key: t for t in db.query(models.WorkflowTemplate).filter(
        models.WorkflowTemplate.key.in_([p["key"] for p in PREBUILT])).all()}
    for spec in PREBUILT:
        row = existing.get(spec["key"])
        if row is None:
            db.add(models.WorkflowTemplate(
                key=spec["key"], name=spec["name"], description=spec["description"],
                trigger_keywords=spec["trigger_keywords"], params_schema=spec["params_schema"],
                steps=spec["steps"], tier=spec["tier"], source="prebuilt",
                requires_approval=spec.get("requires_approval", True), enabled=True, version=spec["version"],
            ))
        elif (row.version or 0) < spec["version"]:
            row.name, row.description = spec["name"], spec["description"]
            row.trigger_keywords, row.params_schema, row.steps = spec["trigger_keywords"], spec["params_schema"], spec["steps"]
            row.tier, row.version = spec["tier"], spec["version"]
            row.requires_approval = spec.get("requires_approval", True)
    db.commit()
