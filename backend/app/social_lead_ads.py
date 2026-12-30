"""Facebook Lead Ads (Instant Forms) → Social Inbox → অতিথি লিড, automatically.

Meta sends a `leadgen` webhook (object page) when someone fills an Instant Form; we then read the lead
(GET {leadgen_id}: field_data, form, ad, campaign) with the Page token. "Lead Ads থেকে আনুন" (and a job every 30
minutes) also reads each form's latest leads, for webhooks that were missed. Each Meta lead is taken once.

What happens to one lead:
  * a contact row `leadad-<leadgen id>` on the Page's Messenger channel (hidden from the conversation list: the person
    never wrote to us, and Meta gives no way to message them from a form) holds name / phone and the source
  * the guest profile is found by phone / e-mail (or made), empty fields filled (never overwriting staff's entries)
  * today's lead entry (created_via "lead_ad") with every form answer, unless the guest already has one today
    — then the answers are added to that lead's extra fields

Token permissions: leads_retrieval, pages_manage_ads, pages_read_engagement, pages_manage_metadata (webhook field
`leadgen`). Permission here: social.leads (sync button).
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import job_lock, meta_quota, models, social_bot, social_comments, social_config, social_guests
from .models import bd_now

logger = logging.getLogger(__name__)

PREFIX = "leadad-"
LEAD_FIELDS = "id,created_time,field_data,form_id,ad_id,ad_name,adset_name,campaign_name,platform,is_organic"
_NAME = ("full_name", "name", "পূর্ণ_নাম", "নাম")
_PHONE = ("phone_number", "phone", "mobile", "mobile_number", "মোবাইল", "ফোন")
_EMAIL = ("email", "e-mail", "ইমেইল")
_DISTRICT = ("city", "district", "state", "জেলা", "শহর")


def parse_webhook(payload: dict[str, Any]) -> list[dict[str, str]]:
    """leadgen changes of a `page` webhook: [{page_id, leadgen_id, form_id, ad_id}]."""
    if payload.get("object") != "page":
        return []
    out = []
    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            v = change.get("value") or {}
            if change.get("field") == "leadgen" and v.get("leadgen_id"):
                out.append({"page_id": str(v.get("page_id") or entry.get("id") or ""), "leadgen_id": str(v["leadgen_id"]),
                            "form_id": str(v.get("form_id") or ""), "ad_id": str(v.get("ad_id") or "")})
    return out


def _key(name: str) -> str:
    return re.sub(r"\s+", "_", (name or "").strip().lower())


def _label(name: str) -> str:
    return (name or "").replace("_", " ").strip().capitalize()[:60]


def answers(lead: dict[str, Any]) -> dict[str, Any]:
    """Meta's field_data → {name, phone, email, district, extra: [{label, value}]}."""
    out: dict[str, Any] = {"name": "", "phone": "", "email": "", "district": "", "extra": []}
    first = last = ""
    for item in lead.get("field_data") or []:
        key = _key(item.get("name") or "")
        value = ", ".join(str(v).strip() for v in item.get("values") or [] if str(v).strip())[:1000]
        if not value:
            continue
        if key in _NAME and not out["name"]:
            out["name"] = value[:120]
        elif key == "first_name":
            first = value
        elif key == "last_name":
            last = value
        elif key in _PHONE and not out["phone"]:
            out["phone"] = social_bot.normalize_phone(value) or value[:30]
        elif key in _EMAIL and not out["email"]:
            out["email"] = social_guests.clean_email(value)
        elif key in _DISTRICT and not out["district"]:
            out["district"] = value[:80]
        else:
            out["extra"].append({"label": _label(item.get("name") or ""), "value": value})
    if not out["name"] and (first or last):
        out["name"] = f"{first} {last}".strip()[:120]
    return out


def _when(raw: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(raw).replace("+0000", "+00:00")).astimezone(models.BD_TZ).replace(tzinfo=None)
    except (TypeError, ValueError):
        return None


def store(db: Session, channel: dict, lead: dict[str, Any], form_name: str = "") -> Optional[models.SocialLead]:
    """One Meta lead into the CRM. Returns the lead entry it made / filled (None = already taken or no contact data)."""
    leadgen_id = str(lead.get("id") or "")
    if not leadgen_id:
        return None
    external = f"{PREFIX}{leadgen_id}"
    if db.query(models.SocialContact.id).filter(models.SocialContact.external_id == external).first():
        return None  # taken before
    info = answers(lead)
    if not (info["name"] or info["phone"] or info["email"]):
        return None
    source = {k: v for k, v in {
        "kind": "lead_ad", "leadgen_id": leadgen_id, "form_id": str(lead.get("form_id") or ""), "form_name": form_name,
        "ad_id": str(lead.get("ad_id") or ""), "ad_name": lead.get("ad_name") or "", "adset_name": lead.get("adset_name") or "",
        "campaign_name": lead.get("campaign_name") or "", "platform": lead.get("platform") or "",
        "organic": bool(lead.get("is_organic")) if "is_organic" in lead else None,
    }.items() if v not in ("", None)}
    when = _when(lead.get("created_time")) or bd_now()
    contact = models.SocialContact(
        channel="messenger", channel_id=channel["id"], external_id=external, profile_name=info["name"], source=source,
        name=info["name"], phone=info["phone"] if social_bot.normalize_phone(info["phone"]) else "",
        details="", status="complete", bot_paused=True, bot_state={"lead_ad": True}, created_at=when,
    )
    try:
        with db.begin_nested():  # the webhook and the 30-minute check may take the same lead at the same moment
            db.add(contact)
            db.flush()
    except IntegrityError:
        return None
    guest = social_guests.sync_contact(db, contact, email=info["email"])
    contact.guest_id = guest.id
    if info["district"]:
        profile = dict(guest.profile or {})
        if not profile.get("district"):
            profile["district"] = info["district"]
            guest.profile = profile
    from . import social_lead_rules

    extra = [{"label": "Lead Ads ফর্ম", "value": form_name or source.get("form_id", "")}] if (form_name or source.get("form_id")) else []
    if source.get("ad_name") or source.get("campaign_name"):
        extra.append({"label": "বিজ্ঞাপন", "value": " · ".join(x for x in (source.get("campaign_name"), source.get("ad_name")) if x)})
    extra += info["extra"]
    lead_row = social_lead_rules.today_lead(db, guest.id, contact.id)
    if lead_row is not None:  # the guest already has today's entry: the form answers are added to it
        lead_row.extra = list(lead_row.extra or []) + [e for e in extra if e not in (lead_row.extra or [])][:30]
        db.commit()
        return lead_row
    data = {k: v for k, v in {"email": info["email"], "district": info["district"]}.items() if v}
    lead_row = models.SocialLead(
        contact_id=contact.id, guest_id=guest.id, lead_date=bd_now().date(), name=info["name"], phone=contact.phone or info["phone"],
        channel="messenger", channel_id=channel["id"], channel_name=channel.get("display_name") or "", source=source,
        data=data, extra=extra[:30], created_via="lead_ad", created_at=bd_now(),
    )
    db.add(lead_row)
    db.commit()
    return lead_row


async def fetch_lead(channel: dict, leadgen_id: str) -> dict[str, Any]:
    return await social_comments._call(channel, "GET", leadgen_id, params={"fields": LEAD_FIELDS})


async def handle_webhook(payload: dict[str, Any], allowed_channel_ids: set[str | None] | None = None) -> int:
    """Background task of the Meta webhook. Returns how many leads were stored."""
    from .database import SessionLocal

    stored = 0
    for item in parse_webhook(payload):
        try:
            with SessionLocal() as db:
                channel = social_config.resolve_channel(db, "messenger", item["page_id"], allowed_channel_ids)
                if channel is None:
                    logger.warning("lead ad ignored: no active Page %s", item["page_id"])
                    continue
                if db.query(models.SocialContact.id).filter(models.SocialContact.external_id == PREFIX + item["leadgen_id"]).first():
                    continue
            lead = await fetch_lead(channel, item["leadgen_id"])
            with SessionLocal() as db:
                if store(db, channel, lead) is not None:
                    stored += 1
        except social_bot.SocialSendError as exc:
            logger.warning("lead ad %s could not be read: %s", item["leadgen_id"], exc)
        except Exception:  # noqa: BLE001 - one bad lead must not stop the rest
            logger.exception("lead ad %s failed", item["leadgen_id"])
    return stored


def _pages(db: Session, channel_id: Optional[str] = None) -> list[dict]:
    return [c for c in social_config.list_channels(db, active_only=True)
            if c["channel"] == "messenger" and c["id"] and c["external_id"] and c["access_token"]
            and not (c["display_name"] or "").startswith("[ডেমো]") and (channel_id is None or c["id"] == channel_id)]


async def sync(db: Session, channel_id: Optional[str] = None, per_form: int = 50) -> dict[str, Any]:
    """Read every Instant Form's latest leads of each connected Page (or one) and store the new ones."""
    forms = found = new = 0
    errors: list[str] = []
    for channel in _pages(db, channel_id):
        name = channel["display_name"] or channel["external_id"]
        try:
            listing = await social_comments._call(channel, "GET", f"{channel['external_id']}/leadgen_forms",
                                                  params={"fields": "id,name,status", "limit": 50})
        except social_bot.SocialSendError as exc:
            errors.append(f"{name}: {exc}")
            continue
        for form in listing.get("data") or []:
            forms += 1
            try:
                leads = await social_comments._call(channel, "GET", f"{form['id']}/leads",
                                                    params={"fields": LEAD_FIELDS, "limit": per_form})
            except social_bot.SocialSendError as exc:
                errors.append(f"{name} · {form.get('name') or form['id']}: {exc}")
                continue
            for lead in leads.get("data") or []:
                found += 1
                if store(db, channel, {**lead, "form_id": lead.get("form_id") or form["id"]}, form.get("name") or "") is not None:
                    new += 1
    return {"pages": len(_pages(db, channel_id)), "forms": forms, "leads": found, "new": new, "errors": errors}


async def run_job() -> None:
    """Scheduled every 30 minutes: leads whose webhook was missed."""
    from .database import SessionLocal

    try:
        async with job_lock.only_one(job_lock.LEAD_ADS) as mine:
            if not mine:
                return  # another worker is already reading
            with SessionLocal() as db:
                if not meta_quota.paused() and _pages(db):
                    result = await sync(db)
                    if result["new"]:
                        logger.info("lead ads: %s new lead(s)", result["new"])
    except Exception:  # noqa: BLE001 - a scheduled job must never crash the scheduler
        logger.exception("lead ads sync failed")
