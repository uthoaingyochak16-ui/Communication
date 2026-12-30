"""Registration links that the Social Inbox agent sends in a chat.

1. Every link to one of the app's own programs that an automatic reply (AI / built-in answer / program card)
   sends is an "ads" link: the form filled through it becomes a NEW LEAD in the task list (not the
   "individual" kind, which only adds the program to one guest's profile).
2. The link also carries this conversation (a short signed token in `via`, e.g. `c123.ab12cd34ef56ab78`), so
   the registration is tied to the chat. When the guest submits the form while the platform's 24-hour
   messaging window is still open (24 h after their last message), they get a "registration complete — thank
   you" message in the same chat. After the window closes nothing is sent (the platform would refuse it).

No new table: the token is an HMAC over (program, conversation) with the app secret; the registration keeps the
conversation in `registrations.social_contact_id`; the thank-you that was sent is remembered in the
conversation's `bot_state["reg_thanked"]`.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
from datetime import timedelta
from typing import Optional

from sqlalchemy.orm import Session

from . import models
from .config import settings
from .models import bd_now

logger = logging.getLogger(__name__)

WINDOW = timedelta(hours=24)  # Messenger / Instagram / WhatsApp standard messaging window
_TOKEN = re.compile(r"c(\d{1,12})\.([0-9a-f]{16})")
_KEEP_THANKED = 30

THANKS_TEXT = (
    "ধন্যবাদ{name}! 🎉 \"{program}\" প্রোগ্রামে আপনার রেজিস্ট্রেশন সম্পন্ন হয়েছে।\n"
    "রেজিস্ট্রেশন নম্বর: {reg_id}"
)


def _sig(project_id: str, contact_id: int) -> str:
    key = (settings.jwt_secret or "").encode()
    return hmac.new(key, f"chat-link:{project_id}:{contact_id}".encode(), hashlib.sha256).hexdigest()[:16]


def token(project_id: str, contact_id: int) -> str:
    return f"c{int(contact_id)}.{_sig(project_id, int(contact_id))}"


def contact_of(share_token: str, project_id: str) -> Optional[int]:
    """The conversation a chat link belongs to (None = not a chat link, or forged / for another program)."""
    match = _TOKEN.fullmatch((share_token or "").strip())
    if not match:
        return None
    contact_id = int(match.group(1))
    return contact_id if hmac.compare_digest(match.group(2), _sig(project_id, contact_id)) else None


def chat_link(project: models.Project, contact: Optional[models.SocialContact]) -> str:
    """This conversation's program page link; its registration button carries the same chat attribution."""
    from . import social_live

    link = social_live.program_page_link(project)
    if not link or contact is None or not getattr(contact, "id", None):
        return link
    return f"{link}&via={token(project.id, contact.id)}"


def rewrite(db: Session, contact: Optional[models.SocialContact], text: str) -> str:
    """Links to the app's programs in an automatic reply open the program page with this chat's attribution."""
    from . import social_live

    base = social_live._base_url()
    if not text or not base or contact is None or not getattr(contact, "id", None):
        return text
    pattern = re.compile(
        re.escape(base.rstrip("/")) + r"/(?:register)?\?q=(?P<id>[A-Za-z0-9_-]{1,64})(?![A-Za-z0-9_-]|&via=)"
    )
    ids = {match.group("id") for match in pattern.finditer(text)}
    if not ids:
        return text
    known = {pid for (pid,) in db.query(models.Project.id).filter(models.Project.id.in_(sorted(ids))).all()}

    def swap(match: re.Match) -> str:
        pid = match.group("id")
        if pid not in known:
            return match.group(0)
        return f"{social_live.program_page_link_for_id(pid)}&via={token(pid, contact.id)}"

    return pattern.sub(swap, text)


# ── the thank-you after the form ─────────────────────────────────────────


def _thanked(contact: models.SocialContact) -> list[int]:
    return [int(x) for x in ((contact.bot_state or {}).get("reg_thanked") or []) if str(x).isdigit()]


def _mark_thanked(contact: models.SocialContact, registration_id: int) -> None:
    state = dict(contact.bot_state or {})
    state["reg_thanked"] = (_thanked(contact) + [int(registration_id)])[-_KEEP_THANKED:]
    contact.bot_state = state


def thanks_text(project: models.Project, registration: models.Registration) -> str:
    name = str((registration.data or {}).get("full_name") or "").strip()
    title = " ".join(x for x in (project.title_part1, project.title_part2) if x).strip() or project.name
    return THANKS_TEXT.format(name=f", {name}" if name else "", program=title, reg_id=registration.reg_id or "")


def window_open(contact: models.SocialContact, now=None) -> bool:
    last = contact.last_inbound_at
    if last is None:
        return False
    now = now or bd_now()
    if getattr(last, "tzinfo", None) is not None and getattr(now, "tzinfo", None) is None:
        last = last.replace(tzinfo=None)
    elif getattr(last, "tzinfo", None) is None and getattr(now, "tzinfo", None) is not None:
        now = now.replace(tzinfo=None)
    return now - last < WINDOW


def pending(db: Session) -> list[tuple[models.Registration, models.SocialContact]]:
    """Form registrations made through a chat link in the last day that have not been thanked yet."""
    since = bd_now() - WINDOW - timedelta(hours=1)
    regs = (db.query(models.Registration)
            .filter(models.Registration.social_contact_id.isnot(None), models.Registration.source == "form",
                    models.Registration.complete.is_(True), models.Registration.status == "active",
                    models.Registration.updated_at >= since)
            .order_by(models.Registration.id).limit(200).all())
    out = []
    for reg in regs:
        contact = db.get(models.SocialContact, reg.social_contact_id)
        if contact is not None and reg.id not in _thanked(contact):
            out.append((reg, contact))
    return out


async def send_pending(db: Session) -> int:
    """Thank every guest who registered through their chat link (called every 30 s by the scheduler).
    Outside the 24-hour window the message is skipped for good (marked, never retried)."""
    from . import social_bot, social_demo

    sent = 0
    for reg, contact in pending(db):
        project = db.get(models.Project, reg.project_id)
        _mark_thanked(contact, reg.id)  # first: a send failure is never repeated every 30 s
        db.commit()
        if project is None or not window_open(contact):
            logger.info("registration thanks skipped for reg %s: chat window closed", reg.id)
            continue
        text = thanks_text(project, reg)
        try:
            provider_id = None
            if not social_demo.is_demo(contact.external_id):
                provider_id = await social_bot.send_text(contact.channel, contact.external_id, text,
                                                         channel_id=contact.channel_id)
            social_bot.store_message(db, contact, direction="out", sender="bot", body=text,
                                     provider_id=provider_id, status="sent")
            sent += 1
        except social_bot.SocialSendError as exc:
            logger.warning("registration thanks for reg %s not sent: %s", reg.id, exc)
            social_bot.store_message(db, contact, direction="out", sender="bot", body=text, status="failed",
                                     error=str(exc)[:500])
        except Exception as exc:  # noqa: BLE001 - one guest must not stop the others
            logger.exception("registration thanks for reg %s crashed", reg.id)
            social_bot.store_message(db, contact, direction="out", sender="bot", body=text, status="failed",
                                     error=str(exc)[:500])
        db.commit()
        social_bot._publish(contact.id)
    return sent
