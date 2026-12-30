"""Social Inbox → chat → request button → "নাম ও নম্বর চান" (user's request 14 Dec 2026): a staff member asks the guest
for the lead details now, the way "অনুমতি চান" asks for the news permission.

The question is the AI settings' own name / number text (`social_ai._ask_text`, only what is still missing; both when
the profile already has them and the staff member asks anyway). On Messenger Meta's one-tap buttons share the number /
e-mail on the guest's Facebook profile (`social_bot.share_for`, switch `share_buttons`); WhatsApp / Instagram get the
text only. The guest's answer is read as usual (`social_ai.asked_last` sees our question; `guest_understanding` saves
name / number / district into the empty profile fields), so the staff member's "লিড" form is filled from it.
Rules: never in a test / demo chat, never after the 24-hour window, never twice within LEAD_GAP_MINUTES.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy.orm import Session

from . import models, social_ai, social_bot, social_optin
from .models import bd_now

logger = logging.getLogger(__name__)

LEAD_GAP_MINUTES = 10  # a staff click never sends the request twice within this time
STATE_KEY = "lead_asked_at"  # contact.bot_state: when a staff member last asked (Dhaka time, ISO)


def _now() -> datetime:
    return bd_now().replace(tzinfo=None)


class _Unsaved:
    """The contact as if no number were saved: asks `share_for` only "Messenger + switch on?"."""

    def __init__(self, contact: models.SocialContact):
        self.channel, self.guest, self.phone, self.profile = contact.channel, None, None, {}


def missing(contact: models.SocialContact) -> list[str]:
    return [f for f in ("name", "phone") if not social_ai.has_detail(contact, f)]


def block(db: Session, contact: models.SocialContact) -> Optional[str]:
    """Why the request cannot go now, or None."""
    if social_optin._test_chat(contact):
        return "পরীক্ষার / ডেমো চ্যাটে তথ্য চাওয়া যায় না।"
    if not social_optin._window_open(db, contact):
        return "২৪ ঘণ্টার সময়সীমা শেষ — অতিথি নতুন মেসেজ দিলে তবেই তথ্য চাওয়া যাবে।"
    raw = (contact.bot_state or {}).get(STATE_KEY)
    if raw:
        try:
            if datetime.fromisoformat(raw) > _now() - timedelta(minutes=LEAD_GAP_MINUTES):
                return "এইমাত্র তথ্য চাওয়া হয়েছে — অতিথির উত্তরের অপেক্ষা করুন।"
        except ValueError:
            pass
    return None


def preview(db: Session, contact: models.SocialContact) -> dict[str, Any]:
    """What the pop-card shows before sending: the text, which one-tap buttons go with it, why it cannot go."""
    want = missing(contact) or ["name", "phone"]
    share = social_bot.share_for(db, contact, ["phone", "email"])
    if "phone" not in share and social_bot.share_for(db, _Unsaved(contact), ["phone"]):
        # bug (user, 14 Dec 2026): a staff member asked a guest whose number was already saved → the question went
        # with NO one-tap button. A staff member asking on purpose always gets the phone button (switch still rules).
        share = ["phone"] + share
    text = social_ai._ask_text(social_ai.load_config(db), want)
    return {"text": text, "asks": want, "has": [f for f in ("name", "phone") if f not in missing(contact)],
            "share": share, "consent": social_bot.SHARE_CONSENT if share else "", "blocked": block(db, contact) or ""}


TEXT_MAX = 1000  # the staff member's own wording (pop-card, user's request 14 Dec 2026)


async def ask_now(db: Session, contact: models.SocialContact, user: models.User, text: str = "") -> dict[str, Any]:
    """`text`: the question as the staff member changed it in the pop-card (empty = the settings' text). The one-tap
    consent line and buttons are added by the code, never typed by the staff member."""
    reason = block(db, contact)
    if reason:
        raise ValueError(reason)
    info = preview(db, contact)
    share = info["share"]
    text = (text or "").strip()[:TEXT_MAX] or info["text"]
    body = text + ("\n\n" + social_bot.SHARE_CONSENT if share else "")
    try:
        try:
            provider_id = await social_bot.send_text(contact.channel, contact.external_id, body,
                                                     channel_id=contact.channel_id, **({"share": share} if share else {}))
        except social_bot.SocialSendError:
            if not share:
                raise
            body = text  # Meta refused the one-tap buttons: the question itself still goes
            provider_id = await social_bot.send_text(contact.channel, contact.external_id, body, channel_id=contact.channel_id)
    except social_bot.SocialSendError as exc:
        logger.warning("lead ask for contact %s failed: %s", contact.id, exc)
        raise ValueError("প্রশ্নটি অতিথির কাছে পাঠানো যায়নি (Meta মেসেজ নেয়নি) — কিছুক্ষণ পরে আবার চেষ্টা করুন।") from exc
    social_bot.store_message(db, contact, direction="out", sender="agent", body=body, provider_id=provider_id,
                             status="sent", user_id=user.id)
    state = dict(contact.bot_state or {})
    state[STATE_KEY] = _now().isoformat(timespec="seconds")
    contact.bot_state = state
    db.commit()
    return {"ok": True, "text": body, "share": share}
